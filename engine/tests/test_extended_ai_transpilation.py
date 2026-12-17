import os
from pathlib import Path

import pytest

from graybench.datasets import load_suite
from graybench.extended_ai_transpilation import revised_ai_task
from graybench.native_assembly import native_payload
from graybench.native_worker import run_payload
from graybench.upstream import UpstreamJudge

EXTRACTION = "unique_entrypoint_fence_v7"
AI_IMAGE = os.environ.get("GRAYBENCH_TEST_AI_IMAGE")
ALTERNATIVE = """def ai_transpiling(num_qubits):
    from qiskit import QuantumCircuit, transpile
    from qiskit.circuit import ParameterVector
    from qiskit.transpiler import CouplingMap

    angles = ParameterVector("a", 4 * num_qubits)
    logical = QuantumCircuit(num_qubits)
    for wire in range(num_qubits):
        logical.ry(angles[wire], wire)
        logical.rz(angles[num_qubits + wire], wire)
    logical.cx(num_qubits - 1, 0)
    for wire in range(num_qubits - 1):
        logical.cx(wire, wire + 1)
    for wire in range(num_qubits):
        logical.ry(angles[2 * num_qubits + wire], wire)
        logical.rz(angles[3 * num_qubits + wire], wire)
    logical.global_phase = 0.41
    return transpile(
        logical,
        coupling_map=CouplingMap.from_line(num_qubits),
        basis_gates=["rz", "sx", "x", "cx"],
        initial_layout=[*range(1, num_qubits), 0],
        routing_method="basic",
        optimization_level=0,
        seed_transpiler=27,
    )
"""


@pytest.fixture(scope="module", params=["normal", "hard"])
def source(request):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Requires the pinned QHE cache")
    return next(
        task
        for task in load_suite(request.param, Path(cache))
        if task.public.task_id == "qiskitHumanEval/122"
    )


def native_result(task, answer):
    payload = native_payload(task, answer, EXTRACTION, namespace_policy="separate_globals_v1")
    return run_payload(payload)


def test_revised_task_has_native_prompt_and_test_shapes(source):
    task = revised_ai_task(source)
    assert task.public.task_id == source.public.task_id
    assert task.public.entry_point == source.public.entry_point
    assert task.public.prompt_format == source.public.prompt_format
    assert task.public.prompt != source.public.prompt
    assert task.upstream_test != source.upstream_test
    assert task.canonical_solution != source.canonical_solution
    assert revised_ai_task(task) == task

    payload = native_payload(
        task,
        task.canonical_solution,
        "exact_prompt_suffix_v1" if task.public.suite == "normal" else EXTRACTION,
    )
    assert "extraction_error" not in payload
    compile(payload["code"], "<canonical>", "exec")
    if task.public.suite == "hard":
        with pytest.raises(SyntaxError):
            compile(task.public.prompt, "<natural-language-task>", "exec")

    with pytest.raises(ValueError, match="exact pinned"):
        revised_ai_task(source.model_copy(update={"upstream_test": "def check(candidate): pass"}))
    with pytest.raises(ValueError, match="exact pinned"):
        revised_ai_task(task.model_copy(update={"upstream_difficulty": "different"}))


def test_native_accepts_different_lowering_and_nontrivial_layout(source):
    pytest.importorskip("qiskit")
    task = revised_ai_task(source)
    result = native_result(task, ALTERNATIVE)
    assert result["status"] == "pass", result


@pytest.mark.parametrize(
    ("answer", "detail"),
    [
        (
            "def ai_transpiling(n):\n    from qiskit import QuantumCircuit\n"
            "    return QuantumCircuit(n)\n",
            "ordered free parameters",
        ),
        (
            ALTERNATIVE.replace(
                '    angles = ParameterVector("a", 4 * num_qubits)',
                '    num_qubits = 3\n    angles = ParameterVector("a", 4 * num_qubits)',
            ),
            "circuit width",
        ),
        (
            ALTERNATIVE.replace(
                "        logical,\n",
                "        logical.assign_parameters([0.4] * (4 * num_qubits)),\n",
            ),
            "ordered free parameters",
        ),
        (
            ALTERNATIVE.replace("    logical.cx(num_qubits - 1, 0)\n", ""),
            "logical circuit action",
        ),
        (
            ALTERNATIVE.replace(
                "    logical.global_phase = 0.41\n",
                "    logical.cx(num_qubits - 1, 0)\n"
                "    logical.cx(0, 1)\n"
                "    logical.global_phase = 0.41\n",
            ),
            "logical circuit action",
        ),
        (
            ALTERNATIVE.replace(
                "logical.ry(angles[wire], wire)",
                "logical.ry(angles[-wire-1], wire)",
            ),
            "ordered free parameters",
        ),
        (
            ALTERNATIVE.replace(
                "logical.ry(angles[wire], wire)",
                "logical.ry(angles[wire], (wire + 1) % num_qubits)",
            ),
            "logical circuit action",
        ),
        (
            ALTERNATIVE.replace("CouplingMap.from_line", "CouplingMap.from_full"),
            "adjacent",
        ),
        (
            ALTERNATIVE.replace('["rz", "sx", "x", "cx"]', '["u", "cx"]'),
            "native gate",
        ),
        (
            ALTERNATIVE.replace("    return transpile(", "    compiled = transpile(")
            + "    compiled._layout = None\n    return compiled\n",
            "logical circuit action",
        ),
    ],
    ids=(
        "empty-circuit",
        "fixed-width",
        "bound-parameters",
        "missing-wraparound",
        "extra-entanglement",
        "unused-parameters",
        "permuted-angle-wires",
        "off-path-cx",
        "unsupported-native-basis",
        "missing-permutations",
    ),
)
def test_native_rejects_wrong_output(source, answer, detail):
    pytest.importorskip("qiskit")
    result = native_result(revised_ai_task(source), answer)
    assert result["status"] == "fail", result
    assert detail in result["detail"], result


def test_native_ai_canonical_with_offline_weights(source):
    if os.environ.get("HF_HUB_OFFLINE") != "1" or not os.environ.get(
        "QISKIT_TRANSPILER_ROUTING_REVISION"
    ):
        pytest.skip("Requires cached local IBM AI routing weights in offline mode")
    pytest.importorskip("qiskit_ibm_transpiler")
    task = revised_ai_task(source)
    result = native_result(task, task.canonical_solution)
    assert result["status"] == "pass", result


@pytest.mark.skipif(not AI_IMAGE, reason="Requires pinned local AI evaluator image")
def test_protected_graph_v4_ai_and_alternative(source):
    task = revised_ai_task(source)
    judge = UpstreamJudge(
        image=AI_IMAGE,
        docker=os.environ.get("GRAYBENCH_TEST_DOCKER", "docker"),
        extraction=EXTRACTION,
        protocol=4,
        graph_transport="delta-v1",
    )
    for answer in task.canonical_solution, ALTERNATIVE:
        result = judge.evaluate(task, answer)
        assert result.outcome == "pass", result
        assert result.evidence["calls"] == 3
    wrong = judge.evaluate(task, ALTERNATIVE.replace("    logical.cx(num_qubits - 1, 0)\n", ""))
    assert wrong.outcome == "fail", wrong
    assert "logical circuit action" in wrong.evidence["detail"]
