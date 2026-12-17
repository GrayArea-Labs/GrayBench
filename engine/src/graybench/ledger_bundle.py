"""Export and replay a complete, transaction-consistent ledger snapshot."""

import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from graybench.bundle_signature import BundleSignature
from graybench.checkout_provenance import capture_checkout, validate_checkout
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.provenance import source_manifest

FORMAT = "graybench-ledger-bundle-v1"
DATABASE = "ledger.sqlite"
MANIFEST = "manifest.json"
SUMMARIES = "summaries.jsonl"
JUDGMENTS = "judgments.jsonl"
ARTIFACTS = (DATABASE, SUMMARIES, JUDGMENTS)
MAX_MANIFEST_BYTES = 64 * 1024


def _copy_snapshot(source, destination):
    """Pin a committed source view and compact only the exported database."""
    with closing(Ledger(source, readonly=True)) as ledger:
        destination.parent.mkdir(exist_ok=False)
        with destination.open("xb"):
            pass
        with closing(sqlite3.connect(destination, isolation_level=None)) as copied:
            ledger.db.execute("BEGIN")
            ledger.db.execute("SELECT COUNT(*) FROM sqlite_schema").fetchone()
            deadline = time.monotonic() + 120

            def check_deadline(_status, _remaining, _total):
                if time.monotonic() >= deadline:
                    raise TimeoutError("SQLite ledger backup exceeded its copy deadline")

            ledger.db.backup(copied, pages=256, progress=check_deadline)
            ledger.db.execute("ROLLBACK")
            if copied.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise StateError("Could not seal the snapshot without WAL sidecars")
            copied.execute("VACUUM")


def _fingerprint(path, *, copy_to=None):
    digest = hashlib.sha256()
    size = 0
    with (
        path.open("rb") as stream,
        copy_to.open("xb") if copy_to is not None else nullcontext() as copied,
    ):
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if copied is not None:
                copied.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return {"sha256": digest.hexdigest(), "bytes": size}


def _check_roster(directory):
    if not directory.is_dir() or directory.is_symlink() or directory.is_junction():
        raise ValueError("Ledger bundle must be a regular directory")
    paths = list(directory.iterdir())
    if {path.name for path in paths} != {*ARTIFACTS, MANIFEST} or any(
        not path.is_file() or path.is_symlink() or path.is_junction() for path in paths
    ):
        raise ValueError("Invalid ledger bundle file roster")


def _check_sealed_database(path):
    with path.open("rb") as stream:
        header = stream.read(100)
    # SQLite header fields 18 and 19 must both be rollback-journal versions.
    # Refuse WAL files before opening them, so replay never creates sidecars.
    if len(header) != 100 or header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01":
        raise ValueError("Expected a sealed rollback-mode SQLite ledger snapshot")


def _summaries(ledger, integrity):
    with closing(ledger.db.execute("SELECT id FROM runs ORDER BY id")) as cursor:
        for row in cursor:
            yield ledger._summary(row["id"], verified_integrity=integrity)


def _judgments(ledger):
    query = (
        "SELECT s.run_id,s.id AS sample_id,s.task_key,s.replicate,"
        "j.judge_digest,j.outcome,j.evidence AS evidence_digest FROM judgments j "
        "JOIN samples s ON s.id=j.sample_id "
        "ORDER BY s.run_id,s.task_key,s.replicate,j.judge_digest"
    )
    with closing(ledger.db.execute(query)) as cursor:
        for row in cursor:
            yield {**dict(row), "evidence": ledger.blob(row["evidence_digest"])}


def _project(path, rows, *, replay):
    count = 0
    digest = hashlib.sha256()
    size = 0
    with closing(rows), path.open("rb" if replay else "xb") as stream:
        for row in rows:
            raw = canonical(row) + b"\n"
            if replay:
                if stream.read(len(raw)) != raw:
                    raise ValueError(f"Saved {path.name} projection differs from the ledger")
            else:
                stream.write(raw)
            digest.update(raw)
            size += len(raw)
            count += 1
        if replay:
            if stream.read(1):
                raise ValueError(f"Saved {path.name} projection has unexpected trailing data")
        else:
            stream.flush()
            os.fsync(stream.fileno())
    return count, {"sha256": digest.hexdigest(), "bytes": size}


def _read_snapshot(directory, database, *, replay, database_fingerprint=None):
    _check_sealed_database(database)
    source = source_manifest()["digest"]
    with closing(Ledger(database, readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        if [row[0] for row in ledger.db.execute("PRAGMA integrity_check")] != ["ok"]:
            raise StateError("SQLite snapshot failed its integrity check")
        if database_fingerprint is None:
            database_fingerprint = _fingerprint(database)
        integrity = ledger.verify()
        runs, summaries_fingerprint = _project(
            directory / SUMMARIES, _summaries(ledger, integrity), replay=replay
        )
        judgments, judgments_fingerprint = _project(
            directory / JUDGMENTS, _judgments(ledger), replay=replay
        )
        batch_rosters = (
            ledger.db.execute("SELECT count(*) FROM batch_registrations").fetchone()[0]
            if "batch_registrations" in integrity["row_bindings"]["tables"]
            else 0
        )
        batch_judgments = (
            ledger.db.execute(
                "SELECT count(*) FROM batch_judgment_steps WHERE stage='recorded'"
            ).fetchone()[0]
            if "batch_judgment_steps" in integrity["row_bindings"]["tables"]
            else 0
        )
    if source_manifest()["digest"] != source:
        raise StateError("Engine source changed during ledger bundle analysis")
    return {
        "format": FORMAT,
        "scope": "entire_ledger",
        "analysis_source_digest": source,
        "runs": runs,
        "judgments": judgments,
        **({"batch_rosters": batch_rosters} if batch_rosters else {}),
        **({"batch_judgments": batch_judgments} if batch_judgments else {}),
        "ledger_integrity": integrity,
        "files": {
            DATABASE: database_fingerprint,
            SUMMARIES: summaries_fingerprint,
            JUDGMENTS: judgments_fingerprint,
        },
    }


def _result(manifest, raw, anchor):
    return {
        "format": manifest["format"],
        **(
            {"analysis_checkout": manifest["analysis_checkout"]}
            if "analysis_checkout" in manifest
            else {}
        ),
        "scope": manifest["scope"],
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "chain_head": manifest["ledger_integrity"]["chain_head"],
        "runs": manifest["runs"],
        "judgments": manifest["judgments"],
        **({"batch_rosters": manifest["batch_rosters"]} if "batch_rosters" in manifest else {}),
        **(
            {"batch_judgments": manifest["batch_judgments"]}
            if "batch_judgments" in manifest
            else {}
        ),
        "integrity": "verified",
        "external_anchor": "matched_manifest_digest" if anchor is not None else "not_checked",
    }


def export_ledger_bundle(source: Path, directory: Path) -> dict:
    """Capture the ledger and finish by writing its canonical manifest."""
    database = directory / DATABASE
    _copy_snapshot(source, database)
    manifest = _read_snapshot(directory, database, replay=False)
    engine = source_manifest()
    if engine["digest"] != manifest["analysis_source_digest"]:
        raise StateError("Engine source changed after ledger bundle analysis")
    manifest["analysis_checkout"] = capture_checkout(engine, package=Path(__file__).parent)
    if manifest["files"] != {name: _fingerprint(directory / name) for name in ARTIFACTS}:
        raise ValueError("Ledger bundle files changed during export")
    raw = canonical(manifest)
    staged = directory / "manifest.pending"
    with staged.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    staged.rename(directory / MANIFEST)
    _check_roster(directory)
    return _result(manifest, raw, None)


def _read_manifest(directory):
    with (directory / MANIFEST).open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Ledger bundle manifest exceeds its size limit")
    return raw


def verify_ledger_bundle(
    directory: Path,
    *,
    expected_manifest_digest: str | None = None,
    signature: BundleSignature | None = None,
) -> dict:
    """Verify exact package bytes and reconstruct summaries and judgments."""
    with verified_ledger_bundle_snapshot(
        directory, expected_manifest_digest=expected_manifest_digest, signature=signature
    ) as (_database, result):
        return result


@contextmanager
def verified_ledger_bundle_snapshot(
    directory: Path,
    *,
    expected_manifest_digest: str | None = None,
    signature: BundleSignature | None = None,
):
    """Yield the verified database copy for use within the verification scope."""
    _check_roster(directory)
    raw = _read_manifest(directory)
    if expected_manifest_digest is not None and (
        hashlib.sha256(raw).hexdigest() != expected_manifest_digest
    ):
        raise ValueError("Ledger bundle manifest does not match the supplied external anchor")
    manifest = json.loads(raw)
    if type(manifest) is not dict or canonical(manifest) != raw or manifest.get("format") != FORMAT:
        raise ValueError("Invalid ledger bundle manifest")
    authentication = signature.verify(raw) if signature is not None else None
    if manifest.get("analysis_source_digest") != source_manifest()["digest"]:
        raise ValueError("Ledger bundle replay requires its recorded engine analysis source")
    checkout = (
        validate_checkout(manifest["analysis_checkout"], manifest["analysis_source_digest"])
        if "analysis_checkout" in manifest
        else None
    )
    files = manifest.get("files")
    if type(files) is not dict or set(files) != set(ARTIFACTS):
        raise ValueError("Invalid ledger bundle manifest files")
    # Read and hash the database once into a private copy. Even if the file at
    # the original path is replaced, SQLite replays the bytes that were hashed.
    with TemporaryDirectory(prefix="graybench-ledger-replay-") as temporary:
        database = Path(temporary) / DATABASE
        fingerprint = _fingerprint(directory / DATABASE, copy_to=database)
        if canonical(fingerprint) != canonical(files[DATABASE]):
            raise ValueError("Ledger bundle database hash differs from its manifest")
        expected = _read_snapshot(
            directory, database, replay=True, database_fingerprint=fingerprint
        )
        if checkout is not None:
            expected["analysis_checkout"] = checkout
        if canonical(expected) != raw:
            raise ValueError("Ledger bundle manifest differs from the verified replay")
        if canonical(files) != canonical(
            {name: _fingerprint(directory / name) for name in ARTIFACTS}
        ):
            raise ValueError("Ledger bundle file hashes differ from its manifest")
        _check_roster(directory)
        if _read_manifest(directory) != raw:
            raise ValueError("Ledger bundle manifest changed during verification")
        result = _result(expected, raw, expected_manifest_digest)
        if authentication is not None:
            result["signature_verification"] = authentication
        yield database, result
