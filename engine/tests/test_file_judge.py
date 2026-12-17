import json
import os
from copy import deepcopy
from pathlib import Path
from textwrap import indent

import pytest

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.file_judge import QpyFileJudge
from graybench.upstream_evidence import verify_review_judgment

IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
PARSER_IMAGE = os.environ.get("GRAYBENCH_TEST_PARSER_IMAGE")
DOCKER = os.environ.get("GRAYBENCH_DOCKER", "docker")
pytestmark = pytest.mark.skipif(not IMAGE, reason="Requires immutable Docker image")


def task():
    return JudgeTask(
        public=PublicTask(
            suite="hard",
            task_id="qiskitHumanEval/82",
            family_id="qhe/82",
            prompt=(
                "Write bell.qpy containing a Phi plus Bell circuit. "
                "Implement create_binary_serialization with no arguments."
            ),
            entry_point="create_binary_serialization",
            prompt_format="standalone_function",
        ),
        canonical_solution="PRIVATE_REFERENCE",
        upstream_test="PRIVATE_TEST",
        upstream_difficulty="fixture",
    )


def test_file_candidate_startup_keeps_exit_diagnostics():
    code = (
        "from builtins import graybench_missing_fixture_symbol\n"
        "def create_binary_serialization(): pass\n"
    )
    result = QpyFileJudge(image=IMAGE, docker=DOCKER).evaluate(task(), code)
    assert result.outcome == "candidate_error"
    assert result.evidence["phase"] == "candidate"
    assert result.evidence["candidate_exit"]["stage"] == "startup"
    assert result.evidence["candidate_exit"]["docker_exit_code"] == 1
    verify_review_judgment(result.outcome, result.evidence)
    without_capture = {
        key: value for key, value in result.evidence.items() if key != "candidate_exit"
    }
    with pytest.raises(ValueError, match="exit diagnostic"):
        verify_review_judgment(result.outcome, without_capture)


@pytest.mark.parametrize(
    "operations,outcome",
    [
        ("q.h(0); q.cx(0,1)", "pass"),
        ("q.ry(3.141592653589793/2,1); q.cx(1,0); q.global_phase=0.42", "pass"),
        ("pass", "fail"),
        ("q.h([0,1])", "fail"),
        ("q.h(0); q.cx(0,1); q.z(0)", "fail"),
        ("q.h(0); q.cx(0,1); q.x(0)", "fail"),
    ],
)
@pytest.mark.parametrize(
    "track",
    ["task82-file-semantic-v1", "task82-file-semantic-v2", "task82-file-semantic-v3"],
)
def test_file_judge_semantics_and_ignored_return(operations, outcome, track):
    code = f"""from qiskit import QuantumCircuit, qpy
def create_binary_serialization():
    q=QuantumCircuit(2)
    {operations}
    with open('bell.qpy','wb') as stream: qpy.dump(q,stream)
    return object()
"""
    result = QpyFileJudge(image=IMAGE, docker=DOCKER, track=track).evaluate(task(), code)
    assert result.outcome == outcome, result
    assert result.evidence["artifact"]["size"] > 0
    assert "wire_response" in result.evidence["parser"]
    assert result.evidence["manifest"]["release_eligible"] is False
    assert result.evidence["manifest"]["track"] == track


@pytest.mark.parametrize(
    "body,outcome",
    [
        ("pass", "fail"),
        ("open('bell.qpy','wb').write(b'not QPY')", "unsupported"),
        ("import os; os.symlink('/input/candidate.py','bell.qpy')", "unsupported"),
        ("raise ValueError('broken')", "candidate_error"),
    ],
)
def test_missing_invalid_link_and_exception_stay_distinct(body, outcome):
    result = QpyFileJudge(image=IMAGE, docker=DOCKER).evaluate(
        task(), "def create_binary_serialization():\n    " + body
    )
    assert result.outcome == outcome, result


@pytest.mark.parametrize("payload", [b"", b"not QPY", b"QISKI"])
def test_non_qpy_output_is_a_scored_failure(payload):
    code = (
        "def create_binary_serialization():\n    open('bell.qpy', 'wb').write("
        + repr(payload)
        + ")"
    )
    result = QpyFileJudge(image=IMAGE, docker=DOCKER, track="task82-file-semantic-v2").evaluate(
        task(), code
    )
    assert result.outcome == "fail", result
    assert result.evidence["phase"] == "artifact_header"
    assert result.evidence["artifact"]["size"] == len(payload)
    assert "parser" not in result.evidence


def test_corrupt_qpy_header_remains_unscored():
    result = QpyFileJudge(image=IMAGE, docker=DOCKER, track="task82-file-semantic-v2").evaluate(
        task(),
        "def create_binary_serialization():\n    open('bell.qpy', 'wb').write(b'QISKITjunk')",
    )
    assert result.outcome == "unsupported", result
    assert result.evidence["phase"] == "parser"


@pytest.mark.parametrize(
    "payload",
    [b"QISKIT", b"QISKIT\x09" + bytes(10), b"QISKIT\x0a" + bytes(11)],
)
def test_incomplete_qpy_file_header_is_a_scored_failure(payload):
    code = f"def create_binary_serialization():\n    open('bell.qpy', 'wb').write({payload!r})"
    judge = QpyFileJudge(
        image=IMAGE, parser_image=PARSER_IMAGE, docker=DOCKER, track="task82-file-semantic-v3"
    )
    result = judge.evaluate(task(), code)
    assert result.outcome == "fail", result
    assert result.evidence["phase"] == "artifact_header"
    assert result.evidence["detail"] == "truncated QPY file header"
    assert "parser" not in result.evidence
    verify_review_judgment(result.outcome, result.evidence)
    with pytest.raises(ValueError, match="header"):
        verify_review_judgment("fail", {**result.evidence, "detail": "missing QPY magic"})


def test_unknown_complete_qpy_header_still_reaches_the_parser():
    payload = b"QISKIT\xff" + bytes(12)
    code = f"def create_binary_serialization():\n    open('bell.qpy', 'wb').write({payload!r})"
    judge = QpyFileJudge(
        image=IMAGE, parser_image=PARSER_IMAGE, docker=DOCKER, track="task82-file-semantic-v3"
    )
    result = judge.evaluate(task(), code)
    assert result.outcome == "unsupported", result
    assert result.evidence["phase"] == "parser"
    verify_review_judgment(result.outcome, result.evidence)


def test_ignored_return_is_released_before_output_capture():
    code = """from qiskit import QuantumCircuit, qpy
class Output:
    def __del__(self):
        circuit = QuantumCircuit(2)
        circuit.h(0)
        circuit.cx(0,1)
        with open('bell.qpy','wb') as stream: qpy.dump(circuit,stream)
def create_binary_serialization():
    return Output()
"""
    result = QpyFileJudge(image=IMAGE, docker=DOCKER).evaluate(task(), code)
    assert result.outcome == "pass", result


def test_frozen_output_limit_applies_to_qpy_parser():
    code = """from qiskit import QuantumCircuit, qpy
def create_binary_serialization():
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.metadata = {"padding": "x" * 5000}
    with open('bell.qpy', 'wb') as stream: qpy.dump(circuit, stream)
"""
    result = QpyFileJudge(image=IMAGE, docker=DOCKER, output_limit=2048).evaluate(task(), code)
    assert result.outcome == "unsupported", result
    assert result.evidence.get("phase") == "parser", result
    assert "parser" not in result.evidence


@pytest.mark.skipif(not PARSER_IMAGE, reason="Requires separate immutable parser image")
@pytest.mark.parametrize(
    "body,outcome",
    [
        ("q.h(0); q.cx(0, 1)", "pass"),
        ("q.ry(3.141592653589793 / 2, 1); q.cx(1, 0); q.global_phase = 0.42", "pass"),
        ("pass", "fail"),
    ],
)
def test_patched_parser_reads_qpy_from_historical_candidate_image(body, outcome):
    code = f"""from qiskit import QuantumCircuit, qpy
def create_binary_serialization():
    q = QuantumCircuit(2)
    {body}
    with open('bell.qpy', 'wb') as stream: qpy.dump(q, stream)
"""
    result = QpyFileJudge(image=IMAGE, parser_image=PARSER_IMAGE, docker=DOCKER).evaluate(
        task(), code
    )
    assert result.outcome == outcome, result
    assert result.evidence["manifest"]["image"] == IMAGE
    assert result.evidence["manifest"]["parser_image"] == PARSER_IMAGE
    assert result.evidence["manifest"]["oracle"]["image"] == IMAGE
    assert result.evidence["parser"]["image"] == PARSER_IMAGE


@pytest.mark.skipif(not PARSER_IMAGE, reason="Requires separate immutable parser image")
def test_patched_parser_scores_non_qpy_file_as_wrong_answer():
    result = QpyFileJudge(
        image=IMAGE, parser_image=PARSER_IMAGE, docker=DOCKER, track="task82-file-semantic-v2"
    ).evaluate(
        task(), "def create_binary_serialization():\n    open('bell.qpy', 'wb').write(b'not QPY')"
    )
    assert result.outcome == "fail", result
    assert result.evidence["phase"] == "artifact_header"
    assert "parser" not in result.evidence


@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("recipe", ["task82-file-semantic-v2", "task82-file-semantic-v3"])
def test_pinned_file_controls_bind_public_task_and_judgment(tmp_path, suite, recipe):
    from graybench.datasets import load_suite
    from graybench.evaluation_recipes import recipe_judge
    from graybench.mixed_task_conditions import RecipeCondition, condition_output_limit
    from graybench.oracle_review import Probe, inspect_oracle_review, run_review

    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not PARSER_IMAGE or not cache:
        pytest.skip("Requires the pinned task cache and separate immutable parser image")
    pinned = next(
        record
        for record in load_suite(suite, Path(cache))
        if record.public.task_id == "qiskitHumanEval/82"
    )
    condition = RecipeCondition(recipe=recipe)
    judge = recipe_judge(
        condition.recipe,
        image=IMAGE,
        parser_image=PARSER_IMAGE,
        docker=DOCKER,
        output_limit=condition_output_limit(condition),
        extraction="unique_entrypoint_fence_v4",
    )
    _, manifest = judge.configuration(pinned)

    def submission(operations, filename="bell.qpy"):
        return (
            "from qiskit import QuantumCircuit, qpy\n"
            "def create_binary_serialization():\n"
            "    circuit = QuantumCircuit(2)\n"
            + indent(operations, "    ")
            + f"    with open({filename!r}, 'wb') as target:\n"
            "        qpy.dump(circuit, target)\n"
        )

    alternate = (
        "circuit.ry(3.141592653589793 / 2, 1)\ncircuit.cx(1, 0)\ncircuit.global_phase = 0.42\n"
    )
    cases = (
        Probe(
            "reference", "pass", "Pinned solution writes a Bell circuit.", pinned.canonical_solution
        ),
        Probe(
            "alternate-bell",
            "pass",
            "Reversed qubit roles and global phase prepare the same Bell state.",
            submission(alternate),
        ),
        Probe(
            "wrong-bell-phase",
            "fail",
            "A relative phase changes the Bell state.",
            submission("circuit.h(0)\ncircuit.cx(0, 1)\ncircuit.z(0)\n"),
        ),
        Probe(
            "wrong-output-name",
            "fail",
            "Writes the correct binary circuit to a different path.",
            submission(alternate, filename="other.qpy"),
        ),
        Probe(
            "non-binary-qpy",
            "fail",
            "The file must contain binary QPY serialization.",
            "def create_binary_serialization():\n    open('bell.qpy', 'w').write('Bell')\n",
        ),
    )
    destination = tmp_path / "task82-controls.jsonl"
    run_review(
        (pinned,),
        judge,
        destination,
        probes_for=lambda _: cases,
        declared_judges={f"{suite}/qiskitHumanEval/82": manifest},
    )
    result = inspect_oracle_review(destination, Path(cache))
    assert result["control_count"] == result["controls_matching_expectation"] == len(cases)
    phases = {}
    for line in destination.read_bytes().splitlines():
        event = json.loads(line)["event"]
        if event["kind"] == "result":
            name = event["task_key"].rsplit("/", 1)[-1]
            phases[name] = event["evidence"]["judgment"]["phase"]
    assert phases == {
        "reference": "oracle",
        "alternate-bell": "oracle",
        "wrong-bell-phase": "oracle",
        "wrong-output-name": "capture",
        "non-binary-qpy": "artifact_header",
    }
    assert all(
        row["judge_predeclared"] and row["public_contract_digest"] == pinned.public.digest
        for row in result["controls"]
    )


def test_qpy_evidence_connects_file_parser_and_verdict():
    code = """from qiskit import QuantumCircuit, qpy
def create_binary_serialization():
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    with open('bell.qpy', 'wb') as target:
        qpy.dump(circuit, target)
"""
    result = QpyFileJudge(image=IMAGE, parser_image=PARSER_IMAGE, docker=DOCKER).evaluate(
        task(), code
    )
    assert result.outcome == "pass"
    verify_review_judgment(result.outcome, result.evidence)
    for edit, match in (
        (lambda evidence: evidence.pop("artifact_bytes_base64"), "artifact"),
        (lambda evidence: evidence["artifact"].update(size=1), "artifact"),
        (lambda evidence: evidence["parser"].update(input_sha256="0" * 64), "parser"),
        (lambda evidence: evidence["oracle_evidence"].update(input_sha256="0" * 64), "oracle"),
        (lambda evidence: evidence["oracle_evidence"].update(passed=False), "oracle"),
    ):
        changed = deepcopy(result.evidence)
        edit(changed)
        with pytest.raises(ValueError, match=match):
            verify_review_judgment("pass", changed)


def test_file_cleanup_error_retains_the_captured_artifact(monkeypatch):
    from graybench import file_judge
    from graybench.artifacts import CapturedArtifact
    from graybench.sandbox import SandboxInfrastructureError

    class FailedCleanup:
        active_seconds = 0.25
        bootstrap_seconds = 0.1

        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            raise SandboxInfrastructureError("Candidate cleanup incomplete", {"phase": "cleanup"})

        def call_encoded(self, *args, **kwargs):
            pass

        def capture_artifact(self, name):
            return CapturedArtifact(name, b"fixture bytes")

    monkeypatch.setattr(file_judge, "Candidate", FailedCleanup)
    monkeypatch.setattr(file_judge, "bind_local_docker", lambda *args: None)
    result = QpyFileJudge(image=IMAGE).evaluate(task(), "def create_binary_serialization(): pass")
    assert result.outcome == "infrastructure_error"
    verify_review_judgment(result.outcome, result.evidence)
    assert result.evidence["artifact"]["name"] == "bell.qpy"
    assert "parser" not in result.evidence
