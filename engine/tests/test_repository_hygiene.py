"""Keep local home-directory paths out of newly committed files."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOME_PATH = re.compile(
    rb"[A-Za-z]:(?:\\\\?|/)Users(?:\\\\?|/)[A-Za-z0-9_.-]+|/home/[A-Za-z0-9_.-]+/"
)

# Frozen evidence captured before this check existed. Editing these files would change
# digests that receipts bind, so they stay as committed. Do not add new entries.
FROZEN_EVIDENCE = frozenset(
    {
        "docs/reliability-evidence/artifacts/bell-shot-diagnostics-2026-10-07/clean-verification.json",
        "docs/reliability-evidence/artifacts/bell-shot-diagnostics-2026-10-07/full.xml",
        "docs/reliability-evidence/artifacts/exact-binary-analysis-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/exact-binary-analysis-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/kimiK25/e86b3315_attempts.jsonl",
        "docs/reliability-evidence/artifacts/loopback-campaign-2026-10-07/full-suite.xml",
        "docs/reliability-evidence/artifacts/qhe-pair-audit-2026-10-07/admission-related.xml",
        "docs/reliability-evidence/artifacts/run-abandonment-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/run-abandonment-2026-10-07/full-offline.xml",
        "docs/reliability-evidence/artifacts/rust-storage-source-2026-10-07/stock-required-control.txt",
        "docs/reliability-evidence/artifacts/sample-metrics-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/sample-metrics-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/task11-statevector-action-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/task11-statevector-action-2026-10-07/full.xml",
        "docs/reliability-evidence/artifacts/task12-explicit-operator-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/task12-explicit-operator-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/task12-explicit-operator-2026-10-07/full.xml",
        "docs/reliability-evidence/artifacts/task41-explicit-subsystems-2026-10-07/clean-related.xml",
        "docs/reliability-evidence/artifacts/task41-explicit-subsystems-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/task41-explicit-subsystems-2026-10-07/full.xml",
        "docs/reliability-evidence/artifacts/task66-initialize-transport-2026-10-07/clean-verification.json",
        "docs/reliability-evidence/artifacts/task66-initialize-transport-2026-10-07/clean.xml",
        "docs/reliability-evidence/artifacts/task66-initialize-transport-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/task66-initialize-transport-2026-10-07/full.xml",
        "docs/reliability-evidence/artifacts/task66-symmetric-w-2026-10-07/clean-verification.json",
        "docs/reliability-evidence/artifacts/task66-symmetric-w-2026-10-07/clean.xml",
        "docs/reliability-evidence/artifacts/task66-symmetric-w-2026-10-07/focused.xml",
        "docs/reliability-evidence/artifacts/task66-symmetric-w-2026-10-07/full.xml",
    }
)


# Tests that deliberately contain a private-looking path to check that it is rejected.
FIXTURES = frozenset({"engine/tests/test_adapter_provenance.py"})


def tracked_files():
    git = shutil.which("git")
    if git is None or not (ROOT / ".git").exists():
        pytest.skip("Needs a git checkout")
    listed = subprocess.run(
        [git, "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    return [name.decode("utf-8") for name in listed.split(b"\0") if name]


def test_new_files_do_not_record_local_home_paths():
    offenders = []
    for name in tracked_files():
        path = ROOT / name
        if name in FROZEN_EVIDENCE or name in FIXTURES or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue
        if HOME_PATH.search(data):
            offenders.append(name)
    assert offenders == [], f"Replace local home paths with ~ or a placeholder: {offenders}"


def test_frozen_evidence_list_has_no_stale_entries():
    tracked = set(tracked_files())
    assert sorted((FROZEN_EVIDENCE | FIXTURES) - tracked) == []
