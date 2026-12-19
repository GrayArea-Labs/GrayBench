import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / "docs/reliability-evidence/make_qualification_checkout.py"
)
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="Requires Git")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args]).decode().strip()


@pytest.fixture
def repository(tmp_path):
    repo = tmp_path / "original"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "core.autocrlf", "true")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "user.name", "Test fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    fixture = repo / "docs/reliability-evidence/fixture.py"
    fixture.parent.mkdir(parents=True)
    fixture.write_bytes(b"answer = 4\n")
    (repo / "engine").mkdir()
    (repo / "engine/test.py").write_bytes(b"# test bytes\n")
    git(repo, "add", "--all")
    git(repo, "commit", "-m", "Initial fixture")
    return repo


def prepare(repo, output):
    return subprocess.run(
        [sys.executable, "-IB", str(SCRIPT), str(repo), "HEAD", str(output)],
        capture_output=True,
        text=True,
    )


def test_qualification_checkout_verifies_complete_commit_bytes(repository, tmp_path):
    fixture = repository / "docs/reliability-evidence/fixture.py"
    fixture.write_bytes(b"answer = 999\r\n")
    output = tmp_path / "qualification check"
    run = prepare(repository, output)
    assert run.returncode == 0, run.stderr
    assert (output / "repo/docs/reliability-evidence/fixture.py").read_bytes() == b"answer = 4\n"
    receipt = json.loads((output / "source.json").read_bytes())
    assert receipt["checkpoint"] == git(repository, "rev-parse", "HEAD")
    assert receipt["tree"] == git(repository, "rev-parse", "HEAD^{tree}")
    assert receipt["engine_tree"] == git(repository, "rev-parse", "HEAD:engine")
    assert receipt["verified_repository_files"] == 2
    assert receipt["verified_engine_files"] == 1
    assert (
        receipt["archive_sha256"] == hashlib.sha256((output / "repo.tar").read_bytes()).hexdigest()
    )
    before = (output / "source.json").read_bytes()
    assert prepare(repository, output).returncode != 0
    assert (output / "source.json").read_bytes() == before


def test_qualification_checkout_rejects_archive_missing_a_tracked_fixture(repository, tmp_path):
    (repository / ".git/info/attributes").write_bytes(
        b"docs/reliability-evidence/fixture.py export-ignore\n"
    )
    output = tmp_path / "incomplete"
    run = prepare(repository, output)
    assert run.returncode != 0
    assert "Archive file set differs from the Git tree" in run.stderr
    assert not (output / "source.json").exists()


def test_qualification_checkout_rejects_changed_archive_bytes(repository, tmp_path):
    path = repository / "engine/test.py"
    path.write_bytes(b"# $Format:%H$\n")
    (repository / ".git/info/attributes").write_bytes(b"engine/test.py export-subst\n")
    git(repository, "add", "--", "engine/test.py")
    git(repository, "commit", "-m", "Add archive substitution")
    output = tmp_path / "changed"
    run = prepare(repository, output)
    assert run.returncode != 0
    assert "Extracted bytes differ from the Git blob: engine/test.py" in run.stderr
    assert not (output / "source.json").exists()
