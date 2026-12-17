"""Verify the Native and Protected components of the GrayBench reviewer handoff."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

MANIFEST = "MANIFEST.json"
NATIVE = "components/GrayBench-private-Native-standard-1144-controls.zip"
PROTECTED = "components/GrayBench-private-Protected-review-handoff-v2-2026-12-08.zip"
BASE = "packets/GrayBench-private-Protected-review-05ebc74.zip"
REFERENCES = "packets/GrayBench-private-Protected-V3-reference-supplement.zip"


def require(valid, explanation):
    if not valid:
        raise ValueError(explanation)


def read(path):
    return json.loads(path.read_bytes())


def file_sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def unpack(archive, destination, expected_sha):
    require(file_sha(archive) == expected_sha, f"Archive hash differs: {archive.name}")
    with ZipFile(archive) as source:
        manifest = json.loads(source.read(MANIFEST))
        records = manifest["files"]
        names = source.namelist()
        require(len(names) == len(set(names)), "Duplicate archive members")
        require(set(names) == records.keys() | {MANIFEST}, "Archive roster differs")
        for name, record in records.items():
            path = PurePosixPath(name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in name
                and ":" not in name
                and name == path.as_posix(),
                "Unexpected archive member path",
            )
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            require(source.getinfo(name).file_size == record["bytes"], "Archive size differs")
            with source.open(name) as body, target.open("xb") as output:
                shutil.copyfileobj(body, output)
            require(file_sha(target) == record["sha256"], f"Archive member hash differs: {name}")
    return manifest


def check_rosters(native, base, reference, native_receipt, protected_receipt):
    registration = read(native / "registration.json")
    source = native_receipt["engine_source_digest"]
    require(
        source
        == registration["engine_source_digest"]
        == protected_receipt["summary"]["engine_source_digest"],
        "Tracks use different engine sources",
    )
    matrix = read(reference / "reference-task-matrix.json")
    coverage = read(base / "packet/coverage.json")["tasks"]
    excluded_total = {}
    task_counts = {}
    for suite in ("normal", "hard"):
        protected = read(base / f"v3-{suite}.json")
        require(
            protected["protocol"]["generation_code_digest"] == source,
            "Protected setup uses another engine",
        )
        require(
            protected["image"] == registration["image"] == native_receipt["image"],
            "Tracks use different evaluator images",
        )
        require(
            protected["protocol"]["extraction"]
            == registration["extraction"]
            == native_receipt["extraction"],
            "Tracks use different extraction policies",
        )
        protected_roster = {key: card["source_task_digest"] for key, card in matrix[suite].items()}
        excluded = {
            key
            for key, card in coverage.items()
            if key.startswith(suite + "/") and card["disposition"] == "excluded_external_service"
        }
        require(
            len(protected_roster) == 143 and len(excluded) == 8,
            f"Unexpected Protected population size for {suite}",
        )
        require(
            set(protected["protocol"]["task_keys"]) == protected_roster.keys(),
            f"Protected plan and reference matrix differ for {suite}",
        )
        for namespace in ("shared", "separate"):
            cohort = read(native / f"{namespace}-{suite}" / "setup.json")["cohort"]
            require(
                cohort["task_digests"] == protected_roster and set(cohort["excluded"]) == excluded,
                f"Native and Protected source tasks differ for {namespace}/{suite}",
            )
        task_counts[suite] = len(protected_roster)
        excluded_total[suite] = len(excluded)
    return {
        "engine_source_digest": source,
        "evaluator_image": registration["image"],
        "extraction": registration["extraction"],
        "source_tasks_per_suite": task_counts,
        "excluded_external_service_tasks": excluded_total,
    }


def verify(archive, expected_sha, cache):
    with tempfile.TemporaryDirectory(prefix="graybench-dual-track-") as temp:
        root = Path(temp)
        manifest = unpack(archive, root, expected_sha)
        require(
            manifest["schema"] == "graybench_native_protected_review_handoff_v1",
            "Unexpected handoff format",
        )
        native_receipt = read(root / "receipts/native.json")
        protected_receipt = read(root / "receipts/protected.json")
        native, protected, base, reference = (
            root / name for name in ("native", "protected", "base", "references")
        )
        unpack(root / NATIVE, native, native_receipt["private_archive"]["sha256"])
        unpack(root / PROTECTED, protected, protected_receipt["archive_sha256"])
        unpack(protected / BASE, base, protected_receipt["components"]["review"]["sha256"])
        unpack(
            protected / REFERENCES,
            reference,
            protected_receipt["components"]["references"]["sha256"],
        )
        common = check_rosters(native, base, reference, native_receipt, protected_receipt)
        commands = [sys.executable, "-BP"]
        protected_summary = json.loads(
            subprocess.check_output(
                [
                    *commands,
                    str(protected / "verify_handoff.py"),
                    str(root / PROTECTED),
                    "--expected-sha256",
                    protected_receipt["archive_sha256"],
                ],
                cwd=root,
            )
        )
        require(
            protected_summary == protected_receipt["summary"], "Protected archive summary differs"
        )
        environment = {**os.environ, "PYTHONPATH": str(base / "source/engine/src")}
        prior_native = (native / "windows-terminal.json").read_bytes()
        (native / "windows-terminal.json").unlink()
        subprocess.run(
            [*commands, str(native / "verify-sealed-controls.py")],
            env=environment,
            cwd=native,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        require(
            (native / "windows-terminal.json").read_bytes() == prior_native,
            "Native replay summary differs",
        )
        expected_matrix = reference / "reference-task-matrix.json"
        expected_protected = reference / "reference-summary.json"
        matrix, summary = root / "replayed-matrix.json", root / "replayed-summary.json"
        args = [
            reference / "verify_protected_reference_packet.py",
            reference / "v3-reference-anchor.json",
            base / "packet",
            reference / "reference-registered.json",
            reference / "reference-terminal.json",
            reference / "reference-independently-verified.json",
            cache.resolve(),
            reference / "normal",
            reference / "hard",
            matrix,
            summary,
        ]
        subprocess.run(
            [*commands, *map(str, args)],
            env=environment,
            cwd=root,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        require(file_sha(matrix) == file_sha(expected_matrix), "Protected reference matrix differs")
        require(
            file_sha(summary) == file_sha(expected_protected), "Protected reference summary differs"
        )
        return {
            **common,
            "native_controls": native_receipt["verified_controls"],
            "native_namespace_outcome_changes": native_receipt["namespace_outcome_changes"],
            "protected_reference_controls": protected_summary["reference_controls"],
            "protected_cards_with_draft_notes": protected_summary["cards_with_draft_notes"],
            "protected_distinct_task_requirements": protected_summary["distinct_task_requirements"],
            "protected_independent_assessments": protected_summary["independent_assessments"],
            "provider_requests": 0,
            "candidate_executions": 0,
            "publication_eligible": False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.expected_sha256, args.cache), sort_keys=True))


if __name__ == "__main__":
    main()
