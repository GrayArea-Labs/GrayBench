"""A candidate case has a fresh worker and a source-bound host receipt."""

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from test_protected_campaign import MODEL, handler
from test_protected_value_runner import IMAGE, contract

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.ledger import StateError
from graybench.protected_campaign import (
    ProtectedCampaign,
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_semantic_judge import ProtectedSemanticJudge
from graybench.protected_task_registry import revised_value_task
from graybench.protected_value_contract import FRESH_CASE_CONTAINERS, SHARED_CASE_WORKER, ValueCall
from graybench.protected_value_runner import (
    READY_MARKER,
    ValueExecution,
    ValueRunner,
    value_payload,
)
from graybench.transport import Transport

UNIFORM_COMPLETION = "def shannon_entropy_data(epsilon):\n    return [[1/16]*16]*10\n"
SEPARATE_TIMING = "fresh_container_per_case_v2"
STARTUP_RECOVERY = "fresh_container_per_case_v3"


@pytest.fixture
def authored_worker(monkeypatch, fixture_docker_endpoint, request):
    """Use the real staged worker under local processes for trusted fixtures."""
    launches = []
    cleanups = []
    popen = subprocess.Popen
    startup_failures, cleanup_result = getattr(request, "param", (0, "removed"))
    first_cleanup_observed = False

    def launch(command, **kwargs):
        env = kwargs["env"]
        assert env["DOCKER_HOST"] == fixture_docker_endpoint and "DOCKER_CONTEXT" not in env
        assert "--pull=never" in command
        config = Path(env["DOCKER_CONFIG"])
        assert (config / "config.json").read_bytes() == b"{}"
        name = command[command.index("--name") + 1]
        mount = command[command.index("--mount") + 1]
        source = Path(mount.split(",source=", 1)[-1].split(",target=", 1)[0])
        assert list(source.iterdir()) == [source / "protected_value_worker.py"]
        entry = {"name": name, "command": command, "config": config}
        launches.append(entry)
        worker_args = command[command.index("/worker/protected_value_worker.py") + 1 :]
        worker = [sys.executable, "-u", str(source / "protected_value_worker.py"), *worker_args]
        startup_failure = len(launches) <= startup_failures
        if startup_failure and cleanup_result == "output_kill":
            worker = [
                sys.executable,
                "-c",
                "import sys, time; sys.stderr.write('x' * 8192); sys.stderr.flush(); time.sleep(5)",
            ]
        elif startup_failure:
            worker = [sys.executable, "-c", "raise SystemExit(1)"]
        process = popen(worker, **kwargs)
        if startup_failure and cleanup_result == "late_client_exit":
            poll = process.poll
            process.poll = lambda: poll() if first_cleanup_observed else None
            process.kill = lambda: None
        original = process.stdin
        stderr = process.stderr

        class CaptureReady:
            def read1(self, size):
                if startup_failure and cleanup_result != "output_kill":
                    raise OSError("fixture lost the first worker capture")
                chunk = stderr.read1(size)
                if READY_MARKER.rstrip() in chunk:
                    entry["marker_observed"] = True
                return chunk

            read = stderr.read
            close = stderr.close

        class CaptureInput:
            def write(self, raw):
                entry["released_after_marker"] = entry.get("marker_observed", False)
                entry["payload"] = json.loads(raw)
                return original.write(raw)

            def flush(self):
                original.flush()

            def close(self):
                original.close()

        process.stdin = CaptureInput()
        process.stderr = CaptureReady()
        return process

    def cleanup(command, **kwargs):
        nonlocal first_cleanup_observed
        assert kwargs["env"]["DOCKER_HOST"] == fixture_docker_endpoint
        assert Path(kwargs["env"]["DOCKER_CONFIG"]) == launches[-1]["config"]
        if command[1:3] == ["container", "ls"]:
            assert f"name=^/{launches[-1]['name']}$" in command
            names = b"" if cleanup_result == "absent" else launches[-1]["name"].encode()
            return SimpleNamespace(returncode=0, stdout=names)
        assert command[1:3] == ["rm", "--force"]
        cleanups.append(command[3])
        first_cleanup_observed = True
        if cleanup_result == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        removed = cleanup_result in ("removed", "late_client_exit", "output_kill")
        return SimpleNamespace(returncode=0 if removed else 1)

    monkeypatch.setattr("graybench.protected_value_runner.subprocess.Popen", launch)
    monkeypatch.setattr("graybench.protected_value_runner.subprocess.run", cleanup)
    return launches, cleanups


def test_fresh_case_payload_and_process_state_are_independent(authored_worker):
    launched, cleaned = authored_worker
    completion = (
        "counter = 0\ndef answer(n):\n    global counter\n"
        "    counter += 1\n    return n + counter\n"
    )
    calls = (ValueCall(args=(3,)), ValueCall(args=(5,)))
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)
    result = runner.execute(contract(), completion, calls)
    assert result.outcome == "returned", result.evidence["case_receipts"]
    assert result.values == (4, 6)
    assert len({entry["name"] for entry in launched}) == 2
    assert len({entry["config"] for entry in launched}) == 1
    assert cleaned == [entry["name"] for entry in launched]
    assert [entry["payload"]["calls"] for entry in launched] == [
        [{"args": [3], "kwargs": {}}],
        [{"args": [5], "kwargs": {}}],
    ]
    assert all("--pull=never" in entry["command"] for entry in launched)
    receipts = result.evidence["case_receipts"]
    assert [receipt["call_digest"] for receipt in receipts] == [call.digest for call in calls]
    assert [receipt["value_digest"] for receipt in receipts] == [identity(4), identity(6)]
    assert [receipt["value"] for receipt in receipts] == [4, 6]
    assert ValueRunner(image=IMAGE).execute(contract(), completion, calls).values == (4, 7)


def test_separate_timing_records_only_observed_worker_time(authored_worker):
    calls = (ValueCall(args=(3,)), ValueCall(args=(5,)))
    runner = ValueRunner(image=IMAGE, case_execution=SEPARATE_TIMING)
    result = runner.execute(contract(), "def answer(n):\n    return n\n", calls)
    assert result.outcome == "returned", result.evidence
    assert result.values == (3, 5)
    assert result.evidence["manifest"]["startup_timeout_seconds"] == 15.0
    assert authored_worker[1] == [entry["name"] for entry in authored_worker[0]]
    assert all(entry["released_after_marker"] for entry in authored_worker[0])
    elapsed = [case["capture"]["candidate_elapsed_ns"] for case in result.evidence["case_receipts"]]
    assert all(type(value) is int and value >= 0 for value in elapsed)
    assert sum(elapsed) < runner.timeout * 1_000_000_000


@pytest.mark.parametrize(
    ("authored_worker", "cleanup_result"),
    [((1, "removed"), "removed"), ((1, "absent"), "absent")],
    indirect=["authored_worker"],
)
def test_startup_recovery_keeps_a_single_payload_release(authored_worker, cleanup_result):
    launches, cleanups = authored_worker
    runner = ValueRunner(image=IMAGE, case_execution=STARTUP_RECOVERY)
    outcome = runner.execute(contract(), "def answer(n): return n", (ValueCall(args=(3,)),))
    assert outcome.outcome == "returned"
    assert outcome.values == (3,)
    assert len(launches) == 2
    first, second = launches
    assert first["name"] != second["name"]
    assert all("--rm" not in launch["command"] for launch in launches)
    assert outcome.evidence["manifest"]["container_cleanup_policy"] == "host_managed_removal_v1"
    assert cleanups == [first["name"], second["name"]]
    assert "payload" not in first
    assert second["released_after_marker"]
    capture = outcome.evidence["case_receipts"][0]["capture"]
    initial = capture["startup_recheck"]
    assert initial["worker_name"] == first["name"]
    assert initial["payload_writer_started"] is False
    assert initial["worker_cleanup"] == cleanup_result
    assert initial["client_exited_before_cleanup"] is True
    assert initial["reason"] == "worker_capture_incomplete"
    assert initial["payload_sha256"] == capture["payload_sha256"]
    assert capture["worker_name"] == second["name"]


@pytest.mark.parametrize(
    ("authored_worker", "attempts"),
    [((1, "unverified"), 1), ((2, "removed"), 2), ((1, "late_client_exit"), 1)],
    indirect=["authored_worker"],
)
def test_startup_recovery_stops_after_unverified_cleanup_or_one_recheck(authored_worker, attempts):
    launches, _ = authored_worker
    runner = ValueRunner(image=IMAGE, case_execution=STARTUP_RECOVERY)
    result = runner.execute(contract(), "def answer(n): return n", (ValueCall(args=(3,)),))
    assert result.outcome == "infrastructure_error"
    assert len(launches) == attempts
    assert all("payload" not in worker for worker in launches)
    capture = result.evidence["case_receipts"][0]["capture"]
    assert ("startup_recheck" in capture) == (attempts == 2)


@pytest.mark.parametrize(
    ("authored_worker", "body", "outcome"),
    [
        ((0, "removed"), "raise ValueError(n)", "candidate_error"),
        ((0, "timeout"), "return n", "infrastructure_error"),
        ((0, "unverified"), "return n", "infrastructure_error"),
    ],
    indirect=["authored_worker"],
)
def test_startup_recovery_preserves_outcome_after_handoff(authored_worker, body, outcome):
    launches, _ = authored_worker
    runner = ValueRunner(image=IMAGE, case_execution=STARTUP_RECOVERY)
    result = runner.execute(contract(), f"def answer(n): {body}", (ValueCall(args=(3,)),))
    assert result.outcome == outcome
    assert len(launches) == 1
    assert launches[0]["released_after_marker"]
    capture = result.evidence["case_receipts"][0]["capture"]
    assert capture["payload_writer_started"] is True
    assert "startup_recheck" not in capture


@pytest.mark.parametrize("authored_worker", [(1, "output_kill")], indirect=True)
def test_worker_reader_records_host_kill_on_startup_output_overflow(authored_worker):
    launches, _ = authored_worker
    runner = ValueRunner(image=IMAGE, case_execution=STARTUP_RECOVERY, output_limit=1024)
    result = runner.execute(contract(), "def answer(n): return n", (ValueCall(args=(3,)),))
    assert result.outcome == "infrastructure_error"
    assert len(launches) == 1
    assert "payload" not in launches[0]
    capture = result.evidence["case_receipts"][0]["capture"]
    assert capture["output_truncated"] is True
    assert capture["client_killed_by_host"] is True


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_middle_case_startup_recheck_keeps_prefix_and_remaining_budgets(monkeypatch):
    runner = ValueRunner(image=IMAGE, case_execution=STARTUP_RECOVERY, timeout=2, output_limit=1024)
    launches = []

    def execute(_contract, wire, _count, evidence, *, output_limit, candidate_budget_ns, **_other):
        argument = json.loads(wire)["calls"][0]["args"][0]
        launches.append((argument, output_limit, candidate_budget_ns))
        if len(launches) == 2:
            return ValueExecution(
                "infrastructure_error",
                (),
                {
                    **evidence,
                    "reason": "worker_startup_timeout",
                    "client_exited_before_cleanup": True,
                    "client_killed_by_host": True,
                    "payload_writer_started": False,
                    "worker_started": False,
                    "worker_cleanup": "removed",
                    "exit_code": -9,
                    "output_bytes": 200,
                    "output_truncated": False,
                    "stdout_sha256": "0" * 64,
                    "stderr_sha256": "1" * 64,
                    "stderr_excerpt": "startup fixture",
                },
            )
        spent_ns, output_bytes = {3: (1_250_000_000, 100), 5: (600_000_000, 150), 7: (0, 50)}[
            argument
        ]
        return ValueExecution(
            "returned",
            (argument,),
            {**evidence, "output_bytes": output_bytes, "candidate_elapsed_ns": spent_ns},
        )

    monkeypatch.setattr(runner, "_execute", execute)
    calls = tuple(ValueCall(args=(value,)) for value in (3, 5, 7))
    result = runner.execute(contract(), "def answer(n): return n", calls)
    assert result.values == (3, 5, 7)
    assert launches == [
        (3, 1024, 2_000_000_000),
        (5, 924, 1_750_000_000),
        (5, 924, 1_750_000_000),
        (7, 774, 1_150_000_000),
    ]
    receipts = result.evidence["case_receipts"]
    assert [receipt["call_digest"] for receipt in receipts] == [call.digest for call in calls]
    assert [i for i, row in enumerate(receipts) if "startup_recheck" in row["capture"]] == [1]


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_separate_timing_preserves_the_remaining_candidate_budget(monkeypatch):
    runner = ValueRunner(image=IMAGE, case_execution=SEPARATE_TIMING, timeout=2)
    budgets = []

    def execute(_contract, _wire, _count, evidence, *, candidate_budget_ns, **_host_limits):
        budgets.append(candidate_budget_ns)
        if len(budgets) < 3:
            elapsed_ns = (1_750_000_000, 1_000_000_000)[len(budgets) - 1]
            return ValueExecution(
                "returned", (3,), {**evidence, "candidate_elapsed_ns": elapsed_ns}
            )
        return ValueExecution(
            "timeout",
            (),
            {
                **evidence,
                "candidate_elapsed_ns": candidate_budget_ns,
                "reason": "candidate_timeout",
            },
        )

    monkeypatch.setattr(runner, "_execute", execute)
    result = runner.execute(
        contract(), "def answer(n):\n    return n\n", tuple(ValueCall(args=(n,)) for n in (3, 5, 7))
    )
    assert result.outcome == "timeout"
    assert budgets == [2_000_000_000, 1_250_000_000, 250_000_000]
    first, second, third = result.evidence["case_receipts"]
    assert first["value"] == second["value"] == 3
    assert third["capture"]["reason"] == "candidate_timeout"


def test_separate_timing_enforces_the_per_case_candidate_limit(authored_worker):
    runner = ValueRunner(image=IMAGE, case_execution=SEPARATE_TIMING, timeout=0.25)
    result = runner.execute(
        contract(),
        "import time\ndef answer(n):\n    time.sleep(2)\n    return n\n",
        (ValueCall(args=(3,)), ValueCall(args=(5,))),
    )
    assert result.outcome == "timeout", result.evidence
    (receipt,) = result.evidence["case_receipts"]
    assert receipt["capture"]["worker_started"] is True
    assert receipt["capture"]["reason"] == "candidate_timeout"
    assert receipt["capture"]["candidate_elapsed_ns"] == 250_000_000


def test_separate_timing_does_not_release_after_its_deadline(authored_worker, monkeypatch):
    def writer_scheduled_late():
        ticks = time.monotonic_ns()
        if threading.current_thread().name.endswith("(send)"):
            ticks += 60_000_000_000
        return ticks

    monkeypatch.setattr(
        "graybench.protected_value_runner.time",
        SimpleNamespace(monotonic=time.monotonic, monotonic_ns=writer_scheduled_late),
    )
    runner = ValueRunner(image=IMAGE, timeout=10, case_execution=SEPARATE_TIMING)
    result = runner.execute(contract(), "def answer(n):\n    return n\n", (ValueCall(args=(3,)),))
    assert result.outcome == "infrastructure_error", result.evidence
    (launched,) = authored_worker[0]
    assert "payload" not in launched
    (receipt,) = result.evidence["case_receipts"]
    assert receipt["capture"]["reason"] == "worker_payload_not_delivered"
    assert "candidate_elapsed_ns" not in receipt["capture"]


def test_separate_timing_does_not_charge_startup_output_as_candidate_output(authored_worker):
    spec = contract()
    runner = ValueRunner(image=IMAGE, case_execution=SEPARATE_TIMING)
    wire = canonical(value_payload(spec, "def answer(n):\n    return n\n", (ValueCall(args=(3,)),)))
    result = runner._execute(
        spec,
        wire,
        1,
        {"manifest": runner.manifest(spec)},
        candidate_budget_ns=1,
        output_limit=1,
    )
    assert result.outcome == "infrastructure_error", result.evidence
    assert result.evidence["reason"] == "worker_startup_output_limit"
    assert "candidate_elapsed_ns" not in result.evidence
    (launched,) = authored_worker[0]
    assert "payload" not in launched


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_fresh_execution_applies_one_output_budget_to_the_receipt_prefix(monkeypatch):
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS, output_limit=1024)
    remaining = []

    def execute(_contract, _wire, count, evidence, *, deadline, output_limit, docker_runtime):
        remaining.append(output_limit)
        assert count == 1 and deadline > 0
        return ValueExecution("returned", (4,), {**evidence, "output_bytes": output_limit})

    monkeypatch.setattr(runner, "_execute", execute)
    result = runner.execute(
        contract(),
        "def answer(n):\n    return n\n",
        (ValueCall(args=(4,)), ValueCall(args=(5,))),
    )
    assert remaining == [1024]
    assert result.outcome == "candidate_error" and not result.values
    assert result.evidence["reason"] == "aggregate_output_limit"
    assert result.evidence["case_receipts"][0]["value"] == 4


def test_fresh_mode_validates_later_calls_before_starting_the_first(authored_worker):
    launched, _ = authored_worker
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)
    result = runner.execute(
        contract(),
        "def answer(n):\n    return n\n",
        (ValueCall(args=(4,)), ValueCall(args=(True,))),
    )
    assert result.outcome == "infrastructure_error"
    assert not launched and not result.evidence["case_receipts"]


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_aggregate_deadline_between_calls_keeps_the_returned_prefix(monkeypatch):
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS, timeout=1)
    clock = iter((8.0, 8.0, 8.0, 9.0))
    monkeypatch.setattr(
        "graybench.protected_value_runner.time", SimpleNamespace(monotonic=lambda: next(clock))
    )
    executed = []

    def execute(_contract, _wire, count, evidence, *, deadline, output_limit, docker_runtime):
        assert count == 1 and deadline == 9.0 and output_limit == runner.output_limit
        executed.append(4)
        return ValueExecution("returned", (4,), {**evidence, "output_bytes": 100})

    monkeypatch.setattr(runner, "_execute", execute)
    result = runner.execute(
        contract(), "def answer(n):\n    return n\n", (ValueCall(args=(4,)), ValueCall(args=(5,)))
    )
    assert executed == [4] and result.outcome == "infrastructure_error"
    assert result.evidence["reason"] == "aggregate_deadline_between_cases"
    assert result.evidence["case_receipts"][0]["value"] == 4


def test_deadline_during_staging_does_not_launch_a_container(monkeypatch, authored_worker):
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS, timeout=1)
    clock = iter((8.0, 8.0, 8.0, 9.0))
    monkeypatch.setattr(
        "graybench.protected_value_runner.time", SimpleNamespace(monotonic=lambda: next(clock))
    )
    result = runner.execute(contract(), "def answer(n):\n    return n\n", (ValueCall(args=(3,)),))
    assert not authored_worker[0] and not authored_worker[1]
    assert result.outcome == "infrastructure_error"
    assert result.evidence["case_receipts"][0]["capture"]["reason"] == (
        "aggregate_deadline_before_container_launch"
    )


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_staging_or_teardown_exception_keeps_a_successful_earlier_receipt(monkeypatch):
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)

    def execute(_contract, wire, _count, evidence, **_limits):
        args = json.loads(wire)["calls"][0]["args"]
        if args == [5]:
            raise OSError("fixture host failure")
        return ValueExecution("returned", (3,), {**evidence, "output_bytes": 100})

    monkeypatch.setattr(runner, "_execute", execute)
    result = runner.execute(
        contract(), "def answer(n):\n    return n\n", (ValueCall(args=(3,)), ValueCall(args=(5,)))
    )
    assert result.outcome == "infrastructure_error"
    first, second = result.evidence["case_receipts"]
    assert first["value"] == 3 and second["capture"]["reason"] == "case_host_error"


def test_ready_marker_is_classified_outside_the_retained_byte_budget(authored_worker):
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)
    spec = contract()
    wire = canonical(value_payload(spec, "def answer(n):\n    return n\n", (ValueCall(args=(3,)),)))
    result = runner._execute(
        spec,
        wire,
        1,
        {"manifest": runner.manifest(spec)},
        deadline=time.monotonic() + 10,
        output_limit=1,
    )
    assert result.outcome == "candidate_error", result.evidence
    assert result.evidence["reason"] == "output_limit"
    assert result.evidence["worker_started"] is True
    assert result.evidence["output_bytes"] == 1


@pytest.mark.parametrize(
    "extraction", ("raw_or_single_python_fence_v1", "unique_entrypoint_fence_v4")
)
@pytest.mark.parametrize(
    ("case_execution", "authored_worker"),
    [
        (FRESH_CASE_CONTAINERS, (0, "removed")),
        (SEPARATE_TIMING, (0, "removed")),
        (STARTUP_RECOVERY, (1, "removed")),
    ],
    indirect=["authored_worker"],
)
def test_frozen_judgment_rejects_changed_case_receipt(authored_worker, extraction, case_execution):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    source = load_suite("normal", Path(cache))[140]
    task = revised_value_task(source, extraction=extraction)
    completion = UNIFORM_COMPLETION
    if extraction == "unique_entrypoint_fence_v4":
        completion = f"```python\n{completion}```\n\n```bash\npython example.py\n```\n"
    judge = ProtectedSemanticJudge(ValueRunner(image=IMAGE, case_execution=case_execution))
    judgment = judge.evaluate(task, source, completion)
    assert judgment.outcome == "pass"
    assert judgment.evidence["manifest"]["case_input_contract"]["extraction"] == extraction
    validate_judgment_result(
        "pass", judgment.evidence, judgment.judge_digest, completion=completion
    )
    partial = copy.deepcopy(judgment.evidence)
    partial.pop("case_results")
    run = partial["candidate_execution"]
    run["case_receipts"] = run["case_receipts"][:1]
    run.update(execution_outcome="infrastructure_error", reason="aggregate_deadline_between_cases")
    if case_execution in (SEPARATE_TIMING, STARTUP_RECOVERY):
        with pytest.raises(ValueError, match="receipt stop reason"):
            validate_judgment_result(
                "infrastructure_error", partial, judgment.judge_digest, completion=completion
            )
        altered_timing = copy.deepcopy(judgment.evidence)
        capture = altered_timing["candidate_execution"]["case_receipts"][0]["capture"]
        capture["candidate_elapsed_ns"] = 120_000_000_000
        with pytest.raises(ValueError, match="remaining candidate budget"):
            validate_judgment_result(
                "pass", altered_timing, judgment.judge_digest, completion=completion
            )
    else:
        validate_judgment_result(
            "infrastructure_error", partial, judgment.judge_digest, completion=completion
        )
    if case_execution == STARTUP_RECOVERY:
        altered_cleanup = copy.deepcopy(judgment.evidence)
        capture = altered_cleanup["candidate_execution"]["case_receipts"][0]["capture"]
        capture["worker_cleanup"] = "unverified"
        with pytest.raises(ValueError, match="worker cleanup"):
            validate_judgment_result(
                "pass", altered_cleanup, judgment.judge_digest, completion=completion
            )
        for field, value in (
            ("payload_writer_started", True),
            ("worker_cleanup", "unverified"),
            ("payload_sha256", "0" * 64),
            ("candidate_elapsed_ns", 1),
            ("client_exited_before_cleanup", False),
            ("stdout_sha256", "bad"),
            ("stderr_excerpt", 4),
        ):
            altered_retry = copy.deepcopy(judgment.evidence)
            first = altered_retry["candidate_execution"]["case_receipts"][0]["capture"]
            first["startup_recheck"][field] = value
            with pytest.raises(ValueError, match="unreleased worker startup capture"):
                validate_judgment_result(
                    "pass", altered_retry, judgment.judge_digest, completion=completion
                )
    altered = copy.deepcopy(judgment.evidence)
    altered["candidate_execution"]["case_receipts"][0]["value"][0][0] = 0.125
    with pytest.raises(ValueError, match="case receipt"):
        validate_judgment_result("pass", altered, judgment.judge_digest, completion=completion)
    reordered = copy.deepcopy(judgment.evidence)
    reordered["candidate_execution"]["case_receipts"].reverse()
    with pytest.raises(ValueError, match="ordered call"):
        validate_judgment_result("pass", reordered, judgment.judge_digest, completion=completion)
    wrong_payload = copy.deepcopy(judgment.evidence)
    wrong_payload["candidate_execution"]["case_receipts"][0]["capture"]["payload_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="prepared payload"):
        validate_judgment_result(
            "pass", wrong_payload, judgment.judge_digest, completion=completion
        )
    with pytest.raises(ValueError, match="completion"):
        validate_judgment_result(
            "pass", judgment.evidence, judgment.judge_digest, completion=completion + "\n"
        )
    with pytest.raises(ValueError, match="receipt results"):
        validate_judgment_result(
            "infrastructure_error", judgment.evidence, judgment.judge_digest, completion=completion
        )
    wrong_shape = copy.deepcopy(judgment.evidence)
    receipt = wrong_shape["candidate_execution"]["case_receipts"][0]
    raw = canonical({"protocol": "protected-value-v1", "completed": True, "values": [True]})
    receipt["value"], receipt["value_digest"] = True, identity(True)
    receipt["capture"]["stdout_text"] = raw.decode("utf-8")
    receipt["capture"]["stdout_sha256"] = hashlib.sha256(raw).hexdigest()
    wrong_shape["case_results"][0]["submitted_value_digest"] = receipt["value_digest"]
    with pytest.raises(ValueError, match="declared array shape"):
        validate_judgment_result("pass", wrong_shape, judgment.judge_digest, completion=completion)


@pytest.mark.parametrize(
    ("marker", "outcome", "reason"),
    [
        (b"", "infrastructure_error", "worker_startup_timeout"),
        (READY_MARKER, "timeout", "candidate_timeout"),
    ],
)
@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_fresh_timeout_distinguishes_worker_startup(monkeypatch, marker, outcome, reason):
    class Process:
        def __init__(self):
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO()
            self.stderr = io.BytesIO(marker)
            self.returncode = None

        def wait(self, timeout):
            if self.returncode is None:
                raise subprocess.TimeoutExpired("fixture", timeout)
            return self.returncode

        def poll(self):
            return self.returncode

        def kill(self):
            self.returncode = -9

    monkeypatch.setattr(
        "graybench.protected_value_runner.subprocess.Popen", lambda *_a, **_k: Process()
    )
    monkeypatch.setattr("graybench.protected_value_runner.subprocess.run", lambda *_a, **_k: None)
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)
    result = runner.execute(
        contract(), "def answer(n):\n    return n\n", (ValueCall(args=(3,)), ValueCall(args=(5,)))
    )
    assert result.outcome == outcome
    assert len(result.evidence["case_receipts"]) == 1
    assert result.evidence["case_receipts"][0]["capture"]["reason"] == reason


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_preflight_requires_the_exact_local_image(monkeypatch):
    calls = []
    result = SimpleNamespace(returncode=0, stdout=(IMAGE + "\r\n").encode("ascii"))

    def inspect(command, **_kwargs):
        calls.append(command)
        return result

    monkeypatch.setattr("graybench.protected_value_runner.subprocess.run", inspect)
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS)
    assert runner.local_image_ready()
    assert calls == [["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE]]
    result.stdout = b"sha256:unexpected\n"
    assert not runner.local_image_ready()


@pytest.mark.parametrize("staging_time", [0.025, 0.06])
def test_fresh_runtime_lookup_respects_deadline_and_retains_verifiable_evidence(
    monkeypatch, staging_time
):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    calls = []
    clock = iter((100.0, 100.0 + staging_time))
    monkeypatch.setattr(
        "graybench.protected_value_runner.time", SimpleNamespace(monotonic=lambda: next(clock))
    )

    def inspect(command, *, timeout, **_):
        calls.append(timeout)
        assert command[1:3] == ["context", "inspect"]
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr("graybench.docker_runtime.subprocess.run", inspect)
    source = load_suite("normal", Path(cache))[140]
    task = revised_value_task(source)
    runner = ValueRunner(image=IMAGE, case_execution=FRESH_CASE_CONTAINERS, timeout=0.05)
    result = ProtectedSemanticJudge(runner).evaluate(task, source, UNIFORM_COMPLETION)
    assert result.outcome == "infrastructure_error"
    execution = result.evidence["candidate_execution"]
    if staging_time < runner.timeout:
        assert calls == pytest.approx([runner.timeout - staging_time])
        assert execution["reason"] == "docker_runtime_unavailable"
    else:
        assert not calls
        assert execution["reason"] == "aggregate_deadline_before_runtime"
    assert not execution["case_receipts"]
    validate_judgment_result(
        result.outcome, result.evidence, result.judge_digest, completion=UNIFORM_COMPLETION
    )


def test_fresh_campaign_freezes_policy_and_stops_before_dispatch_or_judgment_claim(
    ledger, authored_worker, monkeypatch
):
    root = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not root:
        pytest.skip("Pinned source cache required")
    cache = Path(root)
    sources = load_suite("normal", cache)
    task = revised_value_task(sources[140])
    excluded = {
        f"normal/{source.public.task_id}": "unreviewed_or_unsupported"
        for source in sources
        if source.public.task_id != task.contract.public.task_id
    }
    cohort = freeze_protected_cohort(
        (task,),
        cache=cache,
        suite="normal",
        image=IMAGE,
        label="fresh fixture",
        excluded=excluded,
    )
    setup = build_protected_setup(
        "fresh",
        MODEL,
        cohort,
        (task,),
        cache=cache,
        case_execution=FRESH_CASE_CONTAINERS,
        judge_timeout=45,
    )
    restored = ProtectedCampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored == setup and restored.judge_timeout == 45
    shared = restored.model_copy(update={"case_execution": SHARED_CASE_WORKER})
    with pytest.raises(StateError, match="Frozen protected cohort mismatch"):
        shared.validate_for_run(cache, restored.protocol)
    run = ledger.create_run(restored.protocol, {"setup": restored.model_dump(mode="json")})
    requests = []

    def response(request):
        requests.append(request.url.path)
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "model": "fixture",
                    "done": True,
                    "message": {
                        "role": "assistant",
                        "content": UNIFORM_COMPLETION,
                    },
                },
            )
        return handler(request)

    available = False
    monkeypatch.setattr(ValueRunner, "local_image_ready", lambda _: available)
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        campaign = ProtectedCampaign(ledger, run, restored, cache, Transport(MODEL, client=client))
        initial = ledger.verify()
        expected = {"state": "stopped", "reason": "frozen_judge_image_unavailable"}
        assert campaign.step() == expected
        assert not requests and ledger.verify() == initial
        available = True
        assert campaign.step()["state"] == "dispatched"
        available = False
        generated = ledger.verify()
        assert campaign.step() == expected and ledger.verify() == generated
        assert not authored_worker[0]
        available = True
        assert campaign.step()["outcome"] == "pass"
    assert ledger.verify()["integrity"] == "verified"
    assert ledger.summary(run)["judgment_evidence_binding"] == {"bound": 1, "legacy_unbound": 0}
