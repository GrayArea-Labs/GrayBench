import hashlib
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from graybench import native_judge
from graybench.contracts import PublicTask
from graybench.datasets import PINS, JudgeTask, load_suite
from graybench.native_assembly import native_payload
from graybench.native_cohort import NativeCohort, freeze_native_cohort
from graybench.native_judge import NativeJudge, native_command
from graybench.provenance import source_manifest

IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
DOCKER = os.environ.get("GRAYBENCH_TEST_DOCKER", "docker")
WORKER = Path(__file__).parents[1] / "src/graybench/native_worker.py"


def synthetic_task():
    return JudgeTask(
        public=PublicTask(
            suite="hard",
            task_id="qiskitHumanEval/0",
            family_id="qhe/0",
            prompt="Return one using answer().",
            entry_point="answer",
            prompt_format="standalone_function",
        ),
        canonical_solution="def answer(): return 1",
        upstream_test="def check(candidate): assert candidate() == 1\ncheck(answer)",
        upstream_difficulty="fixture",
    )


def synthetic_cohort(task):
    key = f"hard/{task.public.task_id}"
    return NativeCohort(
        suite="hard",
        population="custom_development",
        label="fixture",
        task_keys=(key,),
        task_digests={key: task.digest},
        excluded={
            f"hard/qiskitHumanEval/{number}": "out_of_scope_development" for number in range(1, 151)
        },
        dataset_pin=PINS["hard"],
        image="sha256:" + "a" * 64,
        extraction="raw_or_single_python_fence_v1",
        source_digest=source_manifest()["digest"],
    )


def test_native_command_has_isolation_and_bounded_resources(tmp_path):
    command = native_command(
        docker="docker",
        image="sha256:" + "a" * 64,
        name="graybench-native-fixture",
        mount_dir=tmp_path,
        result_dir=tmp_path / "result",
        memory_bytes=2 * 1024**3,
        cpus=2,
        pids_limit=64,
        tmpfs_bytes=64 * 1024**2,
    )
    text = " ".join(command)
    assert command[:2] == ["docker", "run"]
    assert "-i" in command
    assert "--network none" in text
    assert "--read-only" in command
    assert "--cap-drop ALL" in text
    assert "--security-opt no-new-privileges" in text
    assert "--user 65534:65534" in text
    assert "--memory 2147483648" in text
    assert "--cpus 2" in text
    assert "--pids-limit 64" in text
    assert "--tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=67108864" in text
    assert "readonly" in text
    assert "target=/result" in text
    assert "docker.sock" not in text and "docker_engine" not in text
    assert command[-4:] == [
        "python",
        "-u",
        "/native/native_worker.py",
        "/result/result.json",
    ]


def test_native_manifest_binds_task_worker_image_and_limits(tmp_path):
    task = synthetic_task()
    cohort = synthetic_cohort(task)
    judge = NativeJudge(cohort, (task,), cache=tmp_path)
    _, manifest = judge.configuration(task)
    assert manifest["track"] == "qhe-pinned-native-v1"
    assert manifest["suite"] == "hard"
    assert manifest["cohort_digest"] == cohort.digest
    assert manifest["task_digest"] == task.digest
    assert manifest["image"] == cohort.image
    assert manifest["worker_sha256"] == hashlib.sha256(WORKER.read_bytes()).hexdigest()
    assert manifest["release_eligible"] is False
    assert manifest["timeout_seconds"] > 0
    assert manifest["output_limit"] > 0


def test_unencodable_completion_is_a_format_error_with_stable_digest():
    payload = native_payload(synthetic_task(), "\ud800", "unique_entrypoint_fence_v2")
    assert payload["extraction_error"] == "Response is not UTF-8 encodable"
    assert (
        payload["completion_sha256"]
        == hashlib.sha256("\ud800".encode("utf-8", "surrogatepass")).hexdigest()
    )
    assert payload["completion_digest_encoding"] == "utf-8-surrogatepass"


@pytest.mark.skipif(not CACHE, reason="Pinned source cache not supplied")
def test_native_judge_records_unencodable_answer_without_launching_candidate():
    cache = Path(CACHE)
    task = load_suite("normal", cache)[0]
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="normal",
        population="custom_development",
        image=IMAGE or "sha256:" + "a" * 64,
        extraction="exact_prompt_suffix_v1",
        label="unicode fixture",
        excluded={
            f"normal/qiskitHumanEval/{number}": "out_of_scope_development"
            for number in range(1, 151)
        },
    )
    result = NativeJudge(cohort, (task,), cache=cache, docker="no-such-docker").evaluate(
        task, "\ud800"
    )
    assert result.outcome == "candidate_error"
    assert result.evidence["completion_digest_encoding"] == "utf-8-surrogatepass"


def test_native_result_rejects_symlink_and_oversized_file(tmp_path):
    task = synthetic_task()
    judge = NativeJudge(synthetic_cohort(task), (task,), cache=tmp_path)
    target = tmp_path / "target.json"
    target.write_text('{"status":"pass","phase":"test","completed":true}')
    linked = tmp_path / "result.json"
    try:
        linked.symlink_to(target)
    except OSError:
        pass
    else:
        assert judge._result(linked, "a" * 64, {}).outcome == "infrastructure_error"
        linked.unlink()
    linked.write_bytes(b"x" * (16 * 1024 + 1))
    assert judge._result(linked, "a" * 64, {}).outcome == "infrastructure_error"


@pytest.mark.parametrize(
    ("script", "startup_timeout", "outcome", "reason", "started"),
    [
        ("time.sleep(60)", 0.35, "infrastructure_error", "native_startup_timeout", False),
        (
            "sys.stdout.buffer.write(b'graybench-native-worker-ready-v1\\n');"
            "sys.stdout.flush();sys.stdin.buffer.read();"
            "sys.stdout.buffer.write(b'graybench-native-execution-start-v1\\n');"
            "sys.stdout.flush();time.sleep(60)",
            3,
            "timeout",
            "native_timeout",
            True,
        ),
        (
            "sys.stdout.buffer.write(b'pre-worker output' * 2048);sys.stdout.flush()",
            3,
            "infrastructure_error",
            "native_startup_output_limit",
            False,
        ),
        (
            "time.sleep(0.35);sys.stdout.buffer.write(b'graybench-native-worker-ready-v1\\n');"
            "sys.stdout.flush();sys.stdin.buffer.read();"
            "sys.stdout.buffer.write(b'graybench-native-execution-start-v1\\n');"
            "sys.stdout.flush()",
            3,
            "candidate_error",
            "missing_native_completion",
            True,
        ),
    ],
)
def test_native_deadline_and_output_require_worker_execution_start(
    tmp_path, monkeypatch, script, startup_timeout, outcome, reason, started
):
    task = synthetic_task()
    runtime = SimpleNamespace(executable="fixture-docker", environment=lambda: os.environ.copy())
    monkeypatch.setattr(native_judge, "bind_local_docker", lambda *_: runtime)

    def spawn(_command, **kwargs):
        return subprocess.Popen([sys.executable, "-c", "import sys, time;" + script], **kwargs)

    monkeypatch.setattr(
        native_judge,
        "subprocess",
        SimpleNamespace(
            Popen=spawn,
            PIPE=subprocess.PIPE,
            DEVNULL=subprocess.DEVNULL,
            TimeoutExpired=subprocess.TimeoutExpired,
            run=lambda *_args, **_kwargs: SimpleNamespace(returncode=0),
        ),
    )
    judge = NativeJudge(
        synthetic_cohort(task),
        (task,),
        cache=tmp_path,
        timeout=0.2,
        startup_timeout=startup_timeout,
        output_limit=1024,
    )
    result = judge._execute(b"synthetic payload", "a" * 64, {})
    assert result.outcome == outcome, result.evidence
    assert result.evidence["reason"] == reason
    assert result.evidence["native_execution_started"] is started
    if outcome == "timeout":
        assert result.evidence["output_bytes"] == 0


@pytest.mark.parametrize(
    ("first", "removed", "recover", "released", "second_stalls"),
    [
        ("time.sleep(60)", True, True, False, False),
        ("time.sleep(60)", True, True, False, True),
        ("time.sleep(60)", False, False, False, False),
        (
            "sys.stdout.buffer.write(b'graybench-native-worker-ready-v1\\n');"
            "sys.stdout.flush();sys.stdin.buffer.read();time.sleep(60)",
            True,
            False,
            True,
            False,
        ),
    ],
)
def test_native_rechecks_only_an_unreleased_and_removed_startup(
    tmp_path, monkeypatch, first, removed, recover, released, second_stalls
):
    task = synthetic_task()
    names = []
    runtime = SimpleNamespace(executable="fixture-docker", environment=lambda: os.environ.copy())
    monkeypatch.setattr(native_judge, "bind_local_docker", lambda *_: runtime)
    monkeypatch.setattr(native_judge, "validate_native_cohort", lambda *_args, **_kwargs: None)

    def spawn(command, **kwargs):
        names.append(command[command.index("--name") + 1])
        if len(names) == 1 or second_stalls:
            program = [sys.executable, "-c", "import sys, time;" + first]
        else:
            result_mount = next(arg for arg in command if arg.endswith(",target=/result"))
            result_dir = Path(
                result_mount.removeprefix("type=bind,source=").removesuffix(",target=/result")
            )
            program = [sys.executable, str(WORKER), str(result_dir / "result.json"), command[-1]]
        return subprocess.Popen(program, **kwargs)

    monkeypatch.setattr(
        native_judge,
        "subprocess",
        SimpleNamespace(
            Popen=spawn,
            PIPE=subprocess.PIPE,
            DEVNULL=subprocess.DEVNULL,
            TimeoutExpired=subprocess.TimeoutExpired,
            run=lambda *_args, **_kwargs: SimpleNamespace(returncode=0 if removed else 1),
        ),
    )
    judge = NativeJudge(synthetic_cohort(task), (task,), cache=tmp_path, startup_timeout=0.75)
    result = judge.evaluate(task, task.canonical_solution)
    if recover:
        assert result.outcome == ("infrastructure_error" if second_stalls else "pass"), (
            result.evidence
        )
        assert len(set(names)) == len(names) == 2
        prior = result.evidence["native_startup_recheck"]
        assert prior["native_container"] == names[0]
        assert prior["native_payload_sha256"] == result.evidence["native_payload_sha256"]
        assert prior["native_payload_released"] is False
        assert prior["native_cleanup_verified"] is True
    else:
        assert result.outcome == "infrastructure_error", result.evidence
        assert len(names) == 1
        assert result.evidence["native_payload_released"] is released
        assert "native_startup_recheck" not in result.evidence


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_pinned_reference_and_wrong_control(suite):
    cache = Path(CACHE)
    task = load_suite(suite, cache)[4]
    excluded = {
        f"{suite}/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite=suite,
        population="custom_development",
        image=IMAGE,
        extraction="raw_or_single_python_fence_v1",
        label="task4-fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=30)
    assert judge.evaluate(task, task.canonical_solution).outcome == "pass"
    wrong = (
        "\n    return QuantumCircuit(2)\n"
        if suite == "normal"
        else "from qiskit import QuantumCircuit\ndef create_unitary_from_matrix():\n"
        "    return QuantumCircuit(2)\n"
    )
    assert judge.evaluate(task, wrong).outcome == "fail"


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
def test_exact_suffix_native_condition_accepts_suffix_and_runs_raw_replacement():
    cache = Path(CACHE)
    task = load_suite("normal", cache)[4]
    excluded = {
        f"normal/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="normal",
        population="custom_development",
        image=IMAGE,
        extraction="exact_prompt_suffix_v1",
        label="literal task4 fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=30)
    assert judge.evaluate(task, task.canonical_solution).outcome == "pass"
    replacement = "\ndef create_unitary_from_matrix():\n    return QuantumCircuit(2)\n"
    result = judge.evaluate(task, replacement)
    assert result.outcome == "fail", result.evidence


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
def test_early_exit_and_forged_stdout_are_not_passing_results():
    cache = Path(CACHE)
    task = load_suite("hard", cache)[4]
    excluded = {
        f"hard/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="hard",
        population="custom_development",
        image=IMAGE,
        extraction="raw_or_single_python_fence_v1",
        label="early-exit-fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=30)
    answer = (
        "import os\n"
        "def create_unitary_from_matrix():\n"
        '    os.write(1, b\'{"status":"pass"}\')\n'
        "    os._exit(0)\n"
    )
    result = judge.evaluate(task, answer)
    assert result.outcome != "pass"
    assert result.evidence["reason"] == "missing_native_completion"


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_explicit_exception_policy_scores_task4_indirect_bad_return(suite):
    cache = Path(CACHE)
    task = load_suite(suite, cache)[4]
    excluded = {
        f"{suite}/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite=suite,
        population="custom_development",
        image=IMAGE,
        extraction=(
            "exact_prompt_suffix_v1" if suite == "normal" else "raw_or_single_python_fence_v1"
        ),
        exception_policy="test_exception_is_failure_v1",
        label="task4 exception fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=30)
    assert judge.evaluate(task, task.canonical_solution).outcome == "pass"
    wrong = (
        "\n    return None\n"
        if suite == "normal"
        else "def create_unitary_from_matrix():\n    return None\n"
    )
    result = judge.evaluate(task, wrong)
    assert result.outcome == "fail", result.evidence
    assert result.evidence["worker_result"]["exception_type"] == "QiskitError"
    assert result.evidence["manifest"]["exception_policy"] == "test_exception_is_failure_v1"


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
def test_candidate_output_limit_blocks_a_passing_test():
    cache = Path(CACHE)
    task = load_suite("hard", cache)[4]
    excluded = {
        f"hard/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="hard",
        population="custom_development",
        image=IMAGE,
        extraction="raw_or_single_python_fence_v1",
        label="output-fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=30, output_limit=1024)
    answer = "import os\nos.write(1, b'x' * 4096)\n" + task.canonical_solution
    result = judge.evaluate(task, answer)
    assert result.outcome == "candidate_error"
    assert result.evidence["reason"] == "native_output_limit"


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
def test_native_deadline_stops_a_nonterminating_candidate():
    cache = Path(CACHE)
    task = load_suite("hard", cache)[4]
    excluded = {
        f"hard/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="hard",
        population="custom_development",
        image=IMAGE,
        extraction="raw_or_single_python_fence_v1",
        label="timeout-fixture",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, (task,), cache=cache, docker=DOCKER, timeout=4)
    answer = "def create_unitary_from_matrix():\n    while True:\n        pass\n"
    result = judge.evaluate(task, answer)
    assert result.outcome == "timeout"
    assert result.evidence["reason"] == "native_timeout"


def exited(code, *, oom=False, **changes):
    return {
        "Status": "exited",
        "Running": False,
        "Paused": False,
        "ExitCode": code,
        "OOMKilled": oom,
        "reported_error": False,
        **changes,
    }


@pytest.mark.parametrize(
    ("code", "state", "reason"),
    [
        (137, exited(137, oom=True), "native_memory_kill"),
        (139, exited(139), "native_candidate_exit"),
        (134, exited(134), "native_candidate_exit"),
        (1, exited(1), "native_candidate_exit"),
        (2, exited(2), None),
        (137, exited(137), None),
        (125, exited(125), None),
        (1, None, None),
        (1, exited(1, Status="running", Running=True), None),
        (1, exited(3), None),
        (1, exited(1, reported_error=True), None),
    ],
)
def test_only_docker_confirmed_candidate_exits_are_candidate_errors(code, state, reason):
    assert native_judge.candidate_exit_reason(code, state) == reason


@pytest.mark.parametrize(
    ("stdout", "outcome", "reason"),
    [
        (
            b'{"Status":"exited","Running":false,"Paused":false,"ExitCode":3,'
            b'"OOMKilled":false,"Error":""}',
            "candidate_error",
            "native_candidate_exit",
        ),
        (b"", "infrastructure_error", "native_process_nonzero"),
    ],
)
def test_native_nonzero_exit_uses_inspected_container_state(
    tmp_path, monkeypatch, stdout, outcome, reason
):
    task = synthetic_task()
    commands = []
    runtime = SimpleNamespace(executable="fixture-docker", environment=lambda: os.environ.copy())
    monkeypatch.setattr(native_judge, "bind_local_docker", lambda *_: runtime)
    script = (
        "import sys, os;"
        "sys.stdout.buffer.write(b'graybench-native-worker-ready-v1\\n');sys.stdout.flush();"
        "sys.stdin.buffer.read();"
        "sys.stdout.buffer.write(b'graybench-native-execution-start-v1\\n');sys.stdout.flush();"
        "os._exit(3)"
    )

    def spawn(_command, **kwargs):
        return subprocess.Popen([sys.executable, "-c", script], **kwargs)

    def run(command, **_kwargs):
        commands.append(command[1])
        return SimpleNamespace(returncode=0, stdout=stdout)

    monkeypatch.setattr(
        native_judge,
        "subprocess",
        SimpleNamespace(
            Popen=spawn,
            PIPE=subprocess.PIPE,
            DEVNULL=subprocess.DEVNULL,
            TimeoutExpired=subprocess.TimeoutExpired,
            run=run,
        ),
    )
    judge = NativeJudge(synthetic_cohort(task), (task,), cache=tmp_path, startup_timeout=10)
    result = judge._execute(b"synthetic payload", "a" * 64, {})
    assert result.outcome == outcome, result.evidence
    assert result.evidence["reason"] == reason
    assert commands == ["inspect", "rm"]


@pytest.mark.skipif(not IMAGE or not CACHE, reason="Pinned native Docker image/cache not supplied")
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("    blocks = [bytearray(64 * 1024 * 1024) for _ in range(16)]\n", "native_memory_kill"),
        ("    import ctypes\n    ctypes.string_at(0)\n", "native_candidate_exit"),
        ("    import os\n    os._exit(1)\n", "native_candidate_exit"),
    ],
)
def test_native_memory_kill_and_crash_are_candidate_errors(body, reason):
    cache = Path(CACHE)
    task = load_suite("hard", cache)[4]
    excluded = {
        f"hard/qiskitHumanEval/{number}": "out_of_scope_development"
        for number in range(151)
        if number != 4
    }
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="hard",
        population="custom_development",
        image=IMAGE,
        extraction="raw_or_single_python_fence_v1",
        label="exit-fixture",
        excluded=excluded,
    )
    judge = NativeJudge(
        cohort, (task,), cache=cache, docker=DOCKER, timeout=60, memory_bytes=512 * 1024**2
    )
    result = judge.evaluate(task, "def create_unitary_from_matrix():\n" + body)
    assert result.outcome == "candidate_error", result.evidence
    assert result.evidence["reason"] == reason
    assert result.evidence["manifest"]["exit_policy"] == "docker-confirmed-candidate-exit-v1"
