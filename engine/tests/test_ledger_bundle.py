"""The portable bundle can be replayed independently of its live source ledger."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess

import pytest
from test_evaluation_campaign import configured, saved_answer

from graybench import ledger_bundle
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.provenance import source_manifest

SIGNATURE_NAMESPACE = "graybench-ledger-bundle-v1@github.com"
SIGNER = "fixture-reviewer"


def jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


@pytest.fixture
def populated(ledger, protocol, task):
    protocol, task, _ = configured(protocol, task)
    protocol = protocol.model_copy(update={"analysis_digest": source_manifest()["digest"]})
    complete = saved_answer(ledger, protocol, task)
    sample = ledger.samples(complete)[0]["id"]
    # Example historical evidence. Export should preserve its exact value and
    # retain the ledger's original unbound status.
    evidence = {"samples": ["11", "00", "11", "00"], "note": "ordered sample fixture"}
    ledger.judge(sample, protocol.judge_digest, "pass", evidence)
    incomplete = ledger.create_run(protocol)
    return protocol, complete, incomplete, evidence


def test_public_cli_bundles_live_wal_state_and_replays_with_external_anchor(
    ledger, populated, tmp_path, monkeypatch, capsys
):
    from graybench.cli import main

    protocol, complete, incomplete, evidence = populated
    source, folder = tmp_path / "ledger.sqlite", tmp_path / "bundle"
    assert (tmp_path / "ledger.sqlite-wal").stat().st_size > 0
    before = ledger.verify()
    monkeypatch.setattr("sys.argv", ["graybench", "ledger-bundle", str(source), str(folder)])
    main()
    export = json.loads(capsys.readouterr().out)
    assert ledger.verify() == before
    assert export["chain_head"] == before["chain_head"]
    assert (
        export["manifest_sha256"]
        == hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    )
    assert {p.name for p in folder.iterdir()} == {
        "ledger.sqlite",
        "summaries.jsonl",
        "judgments.jsonl",
        "manifest.json",
    }
    summaries = {row["run_id"]: row for row in jsonl(folder / "summaries.jsonl")}
    assert set(summaries) == {complete, incomplete}
    assert summaries[complete] == ledger.summary(complete)
    assert summaries[complete]["pass_at_1"] == 1
    assert summaries[complete]["judgment_evidence_binding"]["legacy_unbound"] == 1
    assert summaries[incomplete]["pass_at_1"] is None
    judgments = jsonl(folder / "judgments.jsonl")
    assert len(judgments) == 1
    assert judgments[0]["run_id"] == complete and judgments[0]["evidence"] == evidence
    assert judgments[0]["outcome"] == "pass"

    # The source is still open and moves forward after the snapshot.
    ledger.create_run(protocol)
    assert ledger.verify()["chain_head"] != export["chain_head"]
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "ledger-bundle-verify",
            str(folder),
            "--expected-manifest-digest",
            export["manifest_sha256"],
        ],
    )
    main()
    check = json.loads(capsys.readouterr().out)
    assert check["chain_head"] == export["chain_head"]
    assert check["external_anchor"] == "matched_manifest_digest"
    assert "signature_verification" not in check
    assert check["runs"] == 2 and check["judgments"] == 1


@pytest.mark.parametrize("command", ["summary", "verify-ledger"])
def test_inspection_preserves_bundle(populated, tmp_path, monkeypatch, capsys, command):
    from graybench.cli import main

    _, complete, _, _ = populated
    bundle = tmp_path / "bundle"
    frozen = export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    arguments = ["graybench", command, str(bundle / "ledger.sqlite")]
    if command == "summary":
        arguments.append(complete)
    monkeypatch.setattr("sys.argv", arguments)

    main()

    result = json.loads(capsys.readouterr().out)
    if command == "summary":
        assert result["pass_at_1"] == 1
    else:
        assert result["chain_head"] == frozen["chain_head"]
    verify_ledger_bundle(bundle, expected_manifest_digest=frozen["manifest_sha256"])


@pytest.mark.parametrize("name", ["summaries.jsonl", "judgments.jsonl"])
def test_rehashed_projection_still_has_to_replay_from_ledger(ledger, populated, tmp_path, name):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    records = jsonl(bundle / name)
    if name == "summaries.jsonl":
        records[0]["passes"] += 1
    else:
        records[0]["evidence"]["samples"] = list(reversed(records[0]["evidence"]["samples"]))
    raw = b"".join(canonical(row) + b"\n" for row in records)
    (bundle / name).write_bytes(raw)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest_path.write_bytes(canonical(manifest))
    with pytest.raises(ValueError, match="projection"):
        verify_ledger_bundle(bundle)


def test_projection_replay_must_hash_the_bytes_it_reads(ledger, populated, tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    summary = bundle / "summaries.jsonl"
    original = summary.read_bytes()
    changed = original.replace(b'"passes":1', b'"passes":9')
    assert changed != original
    summary.write_bytes(changed)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][summary.name]["sha256"] = hashlib.sha256(changed).hexdigest()
    manifest_path.write_bytes(canonical(manifest))
    project = ledger_bundle._project

    def briefly_restore_projection(path, rows, *, replay):
        if path != summary:
            return project(path, rows, replay=replay)
        path.write_bytes(original)
        try:
            return project(path, rows, replay=replay)
        finally:
            path.write_bytes(changed)

    monkeypatch.setattr(ledger_bundle, "_project", briefly_restore_projection)
    with pytest.raises(ValueError, match="manifest differs from the verified replay"):
        verify_ledger_bundle(bundle)


def test_bundle_rejects_changes_wrong_anchor_sidecars_and_overwrite(ledger, populated, tmp_path):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    manifest = (bundle / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    assert (bundle / "manifest.json").read_bytes() == manifest
    with pytest.raises(ValueError, match="anchor"):
        verify_ledger_bundle(bundle, expected_manifest_digest="0" * 64)
    (bundle / "ledger.sqlite-wal").write_bytes(b"untracked")
    with pytest.raises(ValueError, match="file roster"):
        verify_ledger_bundle(bundle)


def test_corrupt_source_leaves_no_complete_bundle(ledger, populated, tmp_path):
    ledger.db.execute("DROP TRIGGER immutable_events_UPDATE")
    ledger.db.execute("UPDATE events SET previous=? WHERE seq=1", ("e" * 64,))
    bundle = tmp_path / "failed"
    with pytest.raises(StateError, match="Event chain is corrupt"):
        export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    assert not (bundle / "manifest.json").exists()
    with pytest.raises(ValueError, match="file roster"):
        verify_ledger_bundle(bundle)


def test_database_corruption_is_checked_even_after_file_rehash(ledger, populated, tmp_path):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    with sqlite3.connect(bundle / "ledger.sqlite") as db:
        db.execute("DROP TRIGGER immutable_events_UPDATE")
        db.execute("UPDATE events SET previous=? WHERE seq=1", ("e" * 64,))
    db.close()
    raw = (bundle / "ledger.sqlite").read_bytes()
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"]["ledger.sqlite"] = {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    manifest_path.write_bytes(canonical(manifest))
    with pytest.raises(StateError, match="Event chain is corrupt"):
        verify_ledger_bundle(bundle)


@pytest.fixture
def signed_bundle(ledger, populated, tmp_path, request):
    executable = shutil.which("ssh-keygen")
    if executable is None:
        pytest.skip("OpenSSH ssh-keygen is required for the signature integration test")
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    key = tmp_path / "fixture-key"
    subprocess.run(
        [executable, "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
        capture_output=True,
        timeout=15,
        check=True,
    )
    manifest = bundle / "manifest.json"
    namespace = getattr(request, "param", SIGNATURE_NAMESPACE)
    signed = subprocess.run(
        [executable, "-Y", "sign", "-f", str(key), "-n", namespace],
        input=manifest.read_bytes(),
        capture_output=True,
        timeout=15,
        check=True,
    )
    signature = tmp_path / "manifest.sig"
    signature.write_bytes(signed.stdout)
    signers = tmp_path / "trusted-signers"
    public_key = key.with_suffix(".pub").read_bytes().split(None, 2)[:2]
    signers.write_bytes(SIGNER.encode() + b" " + b" ".join(public_key) + b"\n")
    return bundle, signature, signers


def signed_cli_args(bundle, signature, signers, *, signer=SIGNER):
    return [
        "graybench",
        "ledger-bundle-verify",
        str(bundle),
        "--signature",
        str(signature),
        "--allowed-signers",
        str(signers),
        "--signer",
        signer,
    ]


def test_signed_bundle_cli_replays_exact_signed_manifest(
    ledger, signed_bundle, monkeypatch, capsys
):
    from graybench.cli import main

    bundle, signature, signers = signed_bundle
    expected = hashlib.sha256((bundle / "manifest.json").read_bytes()).hexdigest()
    args = signed_cli_args(*signed_bundle) + ["--expected-manifest-digest", expected]
    monkeypatch.setattr("sys.argv", args)
    before = ledger.verify()
    main()
    check = json.loads(capsys.readouterr().out)
    assert check["integrity"] == "verified"
    assert check["chain_head"] == before["chain_head"]
    assert check["manifest_sha256"] == expected and check["judgments"] == 1
    assert check["external_anchor"] == "matched_manifest_digest"
    assert check["signature_verification"] == {
        "scheme": "openssh-sshsig-v1",
        "verified": True,
        "signer": SIGNER,
        "namespace": SIGNATURE_NAMESPACE,
        "signature_sha256": hashlib.sha256(signature.read_bytes()).hexdigest(),
        "allowed_signers_sha256": hashlib.sha256(signers.read_bytes()).hexdigest(),
    }
    assert ledger.verify() == before


@pytest.mark.parametrize(
    "defect,error",
    [
        ("wrong_signer", "signature did not verify"),
        ("wrong_key", "signature did not verify"),
        ("wrong_manifest", "signature did not verify"),
        ("wrong_digest", "external anchor"),
        ("changed_projection", "projection differs"),
        ("missing_signer", "required together"),
    ],
)
def test_signature_and_full_replay_are_independently_required(
    defect, error, ledger, populated, signed_bundle, tmp_path, monkeypatch, capsys
):
    from graybench.cli import main

    bundle, signature, signers = signed_bundle
    args = signed_cli_args(*signed_bundle)
    if defect == "wrong_signer":
        args[-1] = "unauthorized"
    elif defect == "wrong_key":
        other_key = tmp_path / "other-fixture-key"
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(other_key)],
            capture_output=True,
            timeout=15,
            check=True,
        )
        signers.write_bytes(SIGNER.encode() + b" " + other_key.with_suffix(".pub").read_bytes())
    elif defect == "wrong_manifest":
        ledger.create_run(populated[0])
        newer = tmp_path / "newer-bundle"
        export_ledger_bundle(tmp_path / "ledger.sqlite", newer)
        # Fully consistent newer ledger and manifest. The old signature must still fail.
        assert verify_ledger_bundle(newer)["integrity"] == "verified"
        args = signed_cli_args(newer, signature, signers)
    elif defect == "wrong_digest":
        args += ["--expected-manifest-digest", "0" * 64]
    elif defect == "changed_projection":
        summary = bundle / "summaries.jsonl"
        original = summary.read_bytes()
        changed = original.replace(b'"passes":1', b'"passes":9')
        assert changed != original
        summary.write_bytes(changed)
    elif defect == "missing_signer":
        del args[-2:]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(SystemExit) as failure:
        main()
    captured = capsys.readouterr()
    assert failure.value.code == 2
    assert error in captured.err and not captured.out


@pytest.mark.parametrize("signed_bundle", ["git"], indirect=True)
def test_signature_namespace_is_specific_to_ledger_bundles(signed_bundle, monkeypatch, capsys):
    from graybench.cli import main

    monkeypatch.setattr("sys.argv", signed_cli_args(*signed_bundle))
    with pytest.raises(SystemExit) as failure:
        main()
    assert failure.value.code == 2
    assert "signature did not verify" in capsys.readouterr().err


def test_signature_verifier_ignores_implicit_working_directory_lookup(tmp_path, monkeypatch):
    from graybench.bundle_signature import ssh_keygen_path

    leaf = "ssh-keygen.exe" if os.name == "nt" else "ssh-keygen"
    candidate = tmp_path / leaf
    candidate.write_bytes(b"not a verifier")
    candidate.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join((".", "bin", str(tmp_path / "missing"))))
    with pytest.raises(ValueError, match="OpenSSH ssh-keygen"):
        ssh_keygen_path()


@pytest.mark.parametrize("change", ["blob", "table"])
def test_new_ledger_refuses_unreferenced_blob_or_side_table(ledger, populated, tmp_path, change):
    from graybench.identity import identity
    from graybench.ledger import LEDGER_POLICY

    first = ledger.db.execute("SELECT payload FROM events WHERE seq=1").fetchone()[0]
    assert ledger.blob(first)["ledger_policy"] == LEDGER_POLICY
    head = ledger.verify()["chain_head"]
    if change == "blob":
        value = {"side": "channel"}
        ledger.db.execute("INSERT INTO blobs VALUES (?,?)", (identity(value), canonical(value)))
    else:
        ledger.db.execute("CREATE TABLE side_channel (content TEXT)")
        ledger.db.execute("INSERT INTO side_channel VALUES ('extra')")
    with pytest.raises(StateError, match="no ledger row references|outside its schema"):
        ledger.verify()
    with pytest.raises(StateError):
        export_ledger_bundle(ledger.path, tmp_path / "bundle")
    assert ledger.db.execute("SELECT digest FROM events ORDER BY seq DESC").fetchone()[0] == head


def test_ledger_without_policy_keeps_its_original_verification(tmp_path, protocol, monkeypatch):
    from graybench.identity import identity
    from graybench.ledger import Ledger

    # Simulate a ledger whose first event an earlier engine wrote without a policy.
    monkeypatch.setattr(Ledger, "_unreferenced_blobs", lambda self: {"legacy"})
    book = Ledger(tmp_path / "legacy.sqlite")
    try:
        book.create_run(protocol)
        monkeypatch.undo()
        first = book.db.execute("SELECT payload FROM events WHERE seq=1").fetchone()[0]
        assert "ledger_policy" not in book.blob(first)
        value = {"older": "engine"}
        book.db.execute("INSERT INTO blobs VALUES (?,?)", (identity(value), canonical(value)))
        assert book.verify()["integrity"] == "verified"
        book.create_run(protocol)
        assert book.verify()["integrity"] == "verified"
    finally:
        book.close()
