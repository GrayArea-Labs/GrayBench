"""Exercise independent time receipts without exposing prompts or contacting a TSA."""

import json
import os
import runpy
import sqlite3
import subprocess
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import pytest
from graybench.fs_paths import executable_on_absolute_path
from graybench.identity import canonical
from graybench.ledger import Ledger
from graybench.ledger_bundle import export_ledger_bundle
from test_batch_pair import (
    CACHE,
    CODES,
    IMAGE,
    KEY_ENV,
    LEFT,
    RIGHT,
    finish_pair_side,
    register_pair_side,
)
from test_binary_comparison import binary_fixture
from test_comparison import setup
from test_protocol_identity import archived_run

from graybench.providers import Ollama

SCRIPT = Path(__file__).parents[2] / "docs/reliability-evidence/verify_comparison_timestamp.py"
BATCH_SCRIPT = SCRIPT.with_name("verify_batch_comparison_timestamp.py")


@pytest.fixture(scope="module")
def authority(tmp_path_factory):
    executable = os.environ.get("GRAYBENCH_TEST_OPENSSL") or executable_on_absolute_path("openssl")
    if not executable:
        pytest.skip("Requires an OpenSSL executable for the local timestamp authority")
    directory = tmp_path_factory.mktemp("authority")

    def run(*args):
        subprocess.run(
            [executable, *args], cwd=directory, check=True, capture_output=True, timeout=30
        )

    run(
        "req",
        "-new",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-noenc",
        "-subj",
        "/CN=Fixture Root",
        "-days",
        "2",
        "-keyout",
        "root.key",
        "-out",
        "root.pem",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
    )
    run(
        "req",
        "-new",
        "-newkey",
        "rsa:2048",
        "-noenc",
        "-subj",
        "/CN=Fixture TSA",
        "-keyout",
        "tsa.key",
        "-out",
        "tsa.csr",
    )
    (directory / "extensions.cnf").write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=critical,timeStamping\n",
        encoding="ascii",
    )
    run(
        "x509",
        "-req",
        "-in",
        "tsa.csr",
        "-CA",
        "root.pem",
        "-CAkey",
        "root.key",
        "-CAcreateserial",
        "-out",
        "tsa.pem",
        "-days",
        "2",
        "-extfile",
        "extensions.cnf",
    )
    config = (
        "[tsa]\ndefault_tsa = local\n[local]\n"
        "serial = serial.txt\nsigner_cert = tsa.pem\nsigner_key = tsa.key\n"
        "signer_digest = sha256\ncerts = root.pem\ndefault_policy = 1.2.3.4.5\n"
        "digests = sha256\naccuracy = secs:1,millisecs:23,microsecs:456\n"
        "ordering = no\ntsa_name = yes\ness_cert_id_chain = no\ness_cert_id_alg = sha256\n"
    )
    (directory / "tsa.cnf").write_text(config, encoding="ascii")
    return directory, run, executable


def trust_with_crl(directory, run):
    (directory / "crl-index").write_bytes(b"")
    (directory / "crl.cnf").write_text(
        "[ca]\ndefault_ca = local\n[local]\n"
        "database = crl-index\nprivate_key = root.key\ncertificate = root.pem\n"
        "default_md = sha256\ndefault_crl_days = 2\n",
        encoding="ascii",
    )
    run("ca", "-config", "crl.cnf", "-gencrl", "-out", "root.crl")
    return (directory / "root.pem").read_bytes() + (directory / "root.crl").read_bytes()


@pytest.mark.parametrize("planner", [setup, binary_fixture])
def test_timestamp_binds_plan_and_exact_runs(
    authority, protocol, task, tmp_path, monkeypatch, planner
):
    module = runpy.run_path(str(SCRIPT))
    directory, run, executable = authority
    plan, tasks = planner(protocol, task)
    frozen = canonical(plan.model_dump(mode="json"))
    left_path, right_path = (tmp_path / f"{side}.sqlite" for side in ("left", "right"))
    with closing(Ledger(left_path)) as left, closing(Ledger(right_path)) as right:
        a, b = left.create_run(plan.left), right.create_run(plan.right)
        pair = (left_path, a, right_path, b)
        committed = canonical(module["freeze_preregistration"](frozen, *pair))
        (directory / "commitment.json").write_bytes(committed)
        trust = trust_with_crl(directory, run)
        run("ts", "-query", "-data", "commitment.json", "-sha256", "-cert", "-out", "plan.tsq")
        run("ts", "-reply", "-config", "tsa.cnf", "-queryfile", "plan.tsq", "-out", "plan.tsr")
        receipt = (directory / "plan.tsr").read_bytes()
        trusted = (directory / "root.pem").read_bytes()
        inputs = (frozen, committed, receipt, trusted, executable)
        verify = module["verify_preregistration"]
        empty = verify(*inputs, *pair)
        stamp = empty["timestamp"]
        assert stamp["accuracy_microseconds"] == 1023456
        assert empty["ordering"] == "no_recorded_attempts"
        altered = json.loads(committed)
        altered["runs"][0]["creation_event_digest"] = "0" * 64
        with pytest.raises(ValueError, match="commitment differs"):
            verify(frozen, canonical(altered), receipt, trusted, executable, *pair)
        time = datetime.fromisoformat(stamp["signed_utc_time"])

        alternate = left.create_run(plan.left)
        with pytest.raises(ValueError, match="commitment differs"):
            verify(*inputs, left_path, alternate, right_path, b)
        with pytest.raises(ValueError, match="Recorded run differs"):
            verify(*inputs, right_path, b, left_path, a)

        monkeypatch.setattr(
            "graybench.ledger.now", lambda: (time + timedelta(seconds=2)).isoformat()
        )
        sample = left.samples(a)[0]
        left.begin_attempt(sample["id"], Ollama().prepare(plan.left.model, tasks[0].public, None))
        checked = verify(*inputs, *pair)
        assert checked["ordering"] == "timestamp_bound_before_recorded_attempts"
        assert checked["runs"][0]["attempts"] == 1 and checked["runs"][1]["attempts"] == 0
        query = (directory / "plan.tsq").read_bytes()
        with_query = verify(frozen, committed, receipt, trust, executable, *pair, query=query)
        assert with_query["ordering"] == checked["ordering"]
        assert with_query["timestamp"]["nonce_and_revocation_verified"]
        assert with_query["timestamp"]["query_sha256"] == module["sha256"](query)
        with pytest.raises(ValueError, match="certificate or imprint"):
            verify(*inputs, *pair, query=query)
        run("ts", "-query", "-data", "commitment.json", "-sha256", "-out", "alternate.tsq")
        with pytest.raises(ValueError, match="query imprint or nonce"):
            verify(
                frozen,
                committed,
                receipt,
                trust,
                executable,
                *pair,
                query=(directory / "alternate.tsq").read_bytes(),
            )
        with pytest.raises(ValueError, match="before recording any attempts"):
            module["freeze_preregistration"](frozen, *pair)

        monkeypatch.setattr(
            "graybench.ledger.now", lambda: (time + timedelta(seconds=1)).isoformat()
        )
        sample = right.samples(b)[0]
        right.begin_attempt(sample["id"], Ollama().prepare(plan.right.model, tasks[0].public, None))
        overlap = verify(*inputs, *pair)
        assert overlap["ordering"] == "timestamp_accuracy_overlaps_recorded_attempt"

        changed_plan = canonical(
            plan.model_copy(update={"configuration_comparison": "changed"}).model_dump(mode="json")
        )
        with pytest.raises(ValueError, match="commitment differs"):
            verify(changed_plan, committed, receipt, trusted, executable, *pair)
        with pytest.raises(ValueError, match="certificate or imprint"):
            module["verify_timestamp"](committed + b" ", receipt, trusted, executable)
        with pytest.raises(ValueError, match="certificate or imprint"):
            module["verify_timestamp"](
                committed, receipt, (directory / "tsa.pem").read_bytes(), executable
            )


def test_verify_rejects_serialization_drift(tmp_path, protocol):
    module = runpy.run_path(str(SCRIPT))
    path = tmp_path / "archived.sqlite"
    with closing(Ledger(path)) as ledger:
        run, _ = archived_run(ledger, protocol)
        assert ledger.verify()["integrity"] == "verified"
    with pytest.raises(ValueError, match="Recorded run differs"):
        module["ledger_snapshot"](path, run, protocol)


def test_optional_accuracy_and_explicit_zero_subseconds_are_distinct():
    module = runpy.run_path(str(SCRIPT))
    prefix = "Policy OID: 1.2.3\nHash Algorithm: sha256\nTime stamp: Nov 29 03:33:59 2026 GMT\n"
    describe = module["describe_timestamp"]
    assert describe(prefix + "Accuracy: unspecified")[1] is None
    with pytest.raises(ValueError, match="Invalid timestamp accuracy"):
        describe(prefix + "Accuracy: unspecified seconds, 0x00 millis, unspecified micros")


def test_timestamp_commitment_requires_distinct_runs(tmp_path, protocol, task):
    from graybench.comparison import make_plan

    module = runpy.run_path(str(SCRIPT))
    original, tasks = setup(protocol, task)
    same_protocol = make_plan(
        original.left, original.left, tasks, seed=5, configuration_comparison="repeat fixture"
    )
    path = tmp_path / "one.sqlite"
    with closing(Ledger(path)) as book:
        run = book.create_run(same_protocol.left)
        with pytest.raises(ValueError, match="distinct run identities"):
            module["freeze_preregistration"](
                canonical(same_protocol.model_dump(mode="json")), path, run, path, run
            )


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
def test_batch_timestamp_binds_plan_archives_and_first_dispatch(authority, tmp_path, monkeypatch):
    from graybench.batch_journal import BatchJournal
    from graybench.batch_pair import commit_batch_pair, make_batch_pair_plan

    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    module = runpy.run_path(str(BATCH_SCRIPT))
    cache = Path(CACHE)
    verify = partial(module["verify_batch_preregistration"], cache=cache)
    directory, run, executable = authority
    trusted = trust_with_crl(directory, run)
    monkeypatch.setenv(KEY_ENV, "fixture-key-for-local-tsa")
    with (
        closing(Ledger(tmp_path / "left.sqlite")) as left,
        closing(Ledger(tmp_path / "right.sqlite")) as right,
    ):
        a, b = BatchJournal(left), BatchJournal(right)
        side = register_pair_side(a, LEFT, "model-left", cache)
        register_pair_side(b, RIGHT, "model-right", cache)
        plan = make_batch_pair_plan(
            a, LEFT, b, RIGHT, side[2], seed=5, configuration_comparison="declared settings"
        )
        commit_batch_pair(plan, a, b, tasks=side[2])
        frozen = canonical(plan.model_dump(mode="json"))
        (directory / "batch-plan.json").write_bytes(frozen)
        for name in ("batch", "alternate"):
            run(
                "ts",
                "-query",
                "-data",
                "batch-plan.json",
                "-sha256",
                "-cert",
                "-out",
                f"{name}.tsq",
            )
        run("ts", "-reply", "-config", "tsa.cnf", "-queryfile", "batch.tsq", "-out", "batch.tsr")
        receipt = (directory / "batch.tsr").read_bytes()
        query = (directory / "batch.tsq").read_bytes()
        left_path, right_path = tmp_path / "left-bundle", tmp_path / "right-bundle"
        left_hash = export_ledger_bundle(left.path, left_path)["manifest_sha256"]
        right_hash = export_ledger_bundle(right.path, right_path)["manifest_sha256"]
        checked = verify(
            frozen,
            receipt,
            query,
            trusted,
            executable,
            left_path,
            left_hash,
            right_path,
            right_hash,
        )
        assert checked["ordering"] == "no_recorded_dispatches"
        assert checked["timestamp"]["query_sha256"]
        assert checked["timestamp"]["nonce_and_revocation_verified"]
        assert not checked["publication_eligible"]
        assert checked["plan_digest"] == plan.digest
        roots_only = (directory / "root.pem").read_bytes()
        with pytest.raises(ValueError, match="certificate or imprint"):
            verify(
                frozen,
                receipt,
                query,
                roots_only,
                executable,
                left_path,
                left_hash,
                right_path,
                right_hash,
            )
        run(
            "ts",
            "-query",
            "-data",
            "batch-plan.json",
            "-sha256",
            "-no_nonce",
            "-cert",
            "-out",
            "nonce-free.tsq",
        )
        with pytest.raises(ValueError, match="must contain a nonce"):
            verify(
                frozen,
                receipt,
                (directory / "nonce-free.tsq").read_bytes(),
                trusted,
                executable,
                left_path,
                left_hash,
                right_path,
                right_hash,
            )
        with pytest.raises(ValueError, match="nonce"):
            verify(
                frozen,
                receipt,
                (directory / "alternate.tsq").read_bytes(),
                trusted,
                executable,
                left_path,
                left_hash,
                right_path,
                right_hash,
            )
        with pytest.raises(ValueError, match="external anchor"):
            verify(
                frozen, receipt, query, trusted, executable, left_path, None, right_path, right_hash
            )
        invalid = canonical(
            plan.model_copy(update={"host_contract": "0" * 64}).model_dump(mode="json")
        )
        (directory / "wrong-host-plan.json").write_bytes(invalid)
        run(
            "ts",
            "-query",
            "-data",
            "wrong-host-plan.json",
            "-sha256",
            "-cert",
            "-out",
            "wrong-host.tsq",
        )
        run(
            "ts",
            "-reply",
            "-config",
            "tsa.cnf",
            "-queryfile",
            "wrong-host.tsq",
            "-out",
            "wrong-host.tsr",
        )
        with pytest.raises(ValueError, match="frozen registrations and analysis"):
            verify(
                invalid,
                (directory / "wrong-host.tsr").read_bytes(),
                (directory / "wrong-host.tsq").read_bytes(),
                trusted,
                executable,
                left_path,
                left_hash,
                right_path,
                right_hash,
            )
        stamp = datetime.fromisoformat(checked["timestamp"]["signed_utc_time"])
        dispatch = (stamp + timedelta(seconds=2)).isoformat()
        monkeypatch.setattr("graybench.batch_journal.now", lambda: dispatch)
        finish_pair_side(a, LEFT, side, cache, CODES[0])
        left_path = tmp_path / "dispatched-bundle"
        left_hash = export_ledger_bundle(left.path, left_path)["manifest_sha256"]
        verified = verify(
            frozen,
            receipt,
            query,
            trusted,
            executable,
            left_path,
            left_hash,
            right_path,
            right_hash,
        )
        assert verified["ordering"] == "timestamp_bound_before_recorded_dispatches"
        assert verified["runs"][0]["first_recorded_dispatch_utc"] == dispatch
        assert verified["runs"][1]["first_recorded_dispatch_utc"] is None


def test_batch_dispatch_order_includes_file_uploads(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    first_dispatch = runpy.run_path(str(BATCH_SCRIPT))["first_recorded_dispatch"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(
            "CREATE TABLE batch_job_steps (run_id TEXT, stage TEXT, recorded_at TEXT);"
            "CREATE TABLE batch_input_steps (run_id TEXT, stage TEXT, created_at TEXT);"
        )
        assert first_dispatch(db, LEFT) is None
        db.execute(
            "INSERT INTO batch_job_steps VALUES (?, 'claimed', '2026-11-29T13:05:00+00:00')",
            (LEFT,),
        )
        db.execute(
            "INSERT INTO batch_input_steps VALUES (?, 'claimed', '2026-11-29T14:00:00+02:00')",
            (LEFT,),
        )
        assert first_dispatch(db, LEFT) == datetime(2026, 11, 29, 12, tzinfo=UTC)
        db.execute(
            "INSERT INTO batch_job_steps VALUES (?, 'claimed', '2026-11-29T15:05:00')",
            (LEFT,),
        )
        with pytest.raises(ValueError, match="timezone-aware"):
            first_dispatch(db, LEFT)
