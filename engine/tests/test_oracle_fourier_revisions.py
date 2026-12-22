import json
from pathlib import Path
from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    23: "qhe23-constant-oracle-graph-v1",
    24: "qhe24-oracle-classification-graph-v1",
    36: "qhe36-bv-oracle-action-graph-v1",
    65: "qhe65-forward-qft-basis-graph-v2",
    78: "qhe78-swapless-inverse-qft-graph-v1",
}
QFT_V1 = "qhe65-forward-qft-basis-graph-v1"
ARGUMENTS = {23: "", 24: "oracle", 36: "s", 65: "n", 78: "num_qubits"}
IMPORTS = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import QFT as BlueprintQFT
from qiskit.quantum_info import Operator
from qiskit.synthesis import synth_qft_full
"""
EXACT_CLASSIFICATION = """values = Operator(oracle).data
target = 1 << (oracle.num_qubits - 1)
first = abs(values[target, 0]) > .5
return all((abs(values[x ^ target, x]) > .5) == first for x in range(target))"""
CLASSIFY_BY_GATE_KIND = """def has_controls(circuit):
    for item in circuit.data:
        operation = item.operation
        if operation.name in ('cx', 'ccx'):
            return True
        if type(operation).__name__ == 'Gate' and operation.definition is not None:
            if has_controls(operation.definition):
                return True
    return False

return not has_controls(oracle)"""
NONEMPTY_ZERO = (
    "from qiskit.circuit.library import GlobalPhaseGate\n"
    "qc = synth_qft_full(num_qubits, inverse=True, do_swaps=False)\n"
    "if num_qubits == 0:\n    qc.append(GlobalPhaseGate(.1), [])\nreturn qc"
)
BV = """qc = QuantumCircuit(len(s) + 1)
for qubit, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cx(qubit, len(s))
return qc"""
CORRECT = {
    23: "return QuantumCircuit(3)",
    24: EXACT_CLASSIFICATION,
    36: BV,
    65: "return synth_qft_full(n)",
    78: "return synth_qft_full(num_qubits, inverse=True, do_swaps=False)",
}
ALTERNATIVE = {
    23: """qc = QuantumCircuit(3, global_phase=.49)
qc.x(2)
qc.barrier()
return qc""",
    24: """from qiskit.quantum_info import Statevector
qc = QuantumCircuit(oracle.num_qubits)
qc.x(qc.num_qubits - 1)
qc.h(range(qc.num_qubits))
qc.compose(oracle, inplace=True)
qc.h(range(qc.num_qubits))
state = Statevector(qc)
half = len(state.data) // 2
return np.isclose(abs(state.data[0])**2 + abs(state.data[half])**2, 1, atol=1e-9, rtol=0)""",
    36: """qc = QuantumCircuit(len(s) + 1, global_phase=.14)
qc.h(len(s))
for qubit, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cz(qubit, len(s))
qc.h(len(s))
return qc""",
    65: "return BlueprintQFT(n)",
    78: """qc = BlueprintQFT(num_qubits, inverse=True, do_swaps=False)
qc.global_phase = .2
return qc""",
}
WRONG = {
    23: "qc = QuantumCircuit(3)\nqc.z(0)\nreturn qc",
    24: "return oracle.num_qubits > 5",
    36: BV.replace("reversed(s)", "s"),
    65: "return synth_qft_full(3)",
    78: """qc = synth_qft_full(num_qubits, inverse=True, do_swaps=False)
if num_qubits >= 2:
    qc.swap(0, 1)
    qc.swap(0, 1)
return qc""",
}


def test_algorithm_routes_freeze_exact_public_and_private_artifacts(pinned, model):
    cache, pinned_tasks = pinned
    sources = tuple(pinned_tasks[number] for number in RECIPES)
    example = Path(__file__).resolve().parents[1] / "examples"
    records = json.loads(
        (example / "qhe-protected-development-conditions.json").read_text(encoding="utf-8")
    )
    routes = {
        task_key(source): RecipeCondition.model_validate(records[task_key(source)])
        for source in sources
    }
    assert tuple(condition.recipe for condition in routes.values()) == tuple(RECIPES.values())
    setup = build_setup(
        "Protected oracles and Fourier transforms",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, source in zip(frozen.tasks(cache), sources, strict=True):
        payload, manifest = frozen.judge().configuration(task)
        assert task.source == source
        assert task.public.prompt_format == source.public.prompt_format
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert manifest["release_eligible"] is False
        judge = recipe_judge(task.condition.recipe, image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "replacement"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        wire = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(source.canonical_solution)[1:-1] not in wire
        assert canonical(task.revised.upstream_test)[1:-1] not in wire


@pytest.mark.parametrize("number", RECIPES)
def test_reference_and_valid_alternatives(pinned, number):
    _, tasks = pinned
    source = tasks[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(source)
    extracted = extract(source.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not extracted.error
    reference = compile_answer(extracted.public_prefix + extracted.code, source.public.entry_point)
    calls = run_graph_control(task, judge, reference)
    for version in (CORRECT, ALTERNATIVE):
        submit = compile_answer(authored_completion(number, version[number], "make"), "make")
        assert run_graph_control(task, judge, submit) == calls
    if number in (65, 78):
        assert set(args[0] for args, _ in calls) == set(range(9))
    elif number == 36:
        assert {len(args[0]) for args, _ in calls} == set(range(1, 7))
        assert any(args[0] != args[0][::-1] for args, _ in calls)
    elif number == 24:
        assert len(calls) == 11
    else:
        assert calls == [((), {})]


@pytest.mark.parametrize("number", (65, 78))
def test_fourier_accepts_a_lazy_definition_inside_a_gate(pinned, number):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(tasks[number])
    submit = compile_answer(authored_completion(number, nested_fourier(number), "make"), "make")
    assert {args[0] for args, _ in run_graph_control(task, judge, submit)} == set(range(9))


def nested_fourier(number):
    inverse = number == 78
    return f"""from qiskit.circuit import Gate
width = {ARGUMENTS[number]}
qc = QuantumCircuit(width)
if width:
    wrapper = Gate('wrapped_fourier', width, [])
    wrapper.definition = BlueprintQFT(width, inverse={inverse}, do_swaps={not inverse})
    qc.append(wrapper, range(width))
return qc"""


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        *[(n, WRONG[n], "oracle|classification|qubit count|SWAP") for n in RECIPES],
        (23, "qc = QuantumCircuit(3)\nqc.cx(0,2)\nreturn qc", "constant oracle"),
        (24, "return True", "classification"),
        (24, "return False", "classification"),
        (24, CLASSIFY_BY_GATE_KIND, "classification"),
        (36, BV.replace("qc.cx(qubit, len(s))", "qc.cx(len(s), qubit)"), "oracle action"),
        (65, "return synth_qft_full(n, inverse=True)", "Fourier action"),
        (
            65,
            "if n != 3:\n    return synth_qft_full(n)\nqc = QuantumCircuit(n)\n"
            "qc.unitary(Operator(synth_qft_full(n)).data.copy(), range(n))\nreturn qc",
            "primitive arity",
        ),
        (78, "return synth_qft_full(num_qubits, inverse=True)", "SWAP"),
        (78, "return synth_qft_full(num_qubits, do_swaps=False)", "Fourier action"),
        (
            78,
            "qc = synth_qft_full(num_qubits, inverse=True, do_swaps=False)\n"
            "return QuantumCircuit(num_qubits).compose(qc, list(reversed(range(num_qubits))))",
            "Fourier action",
        ),
        (78, NONEMPTY_ZERO, "empty circuit"),
    ],
)
def test_wrong_values_fail(pinned, number, body, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(tasks[number])
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(
            task, judge, compile_answer(authored_completion(number, body, "make"), "make")
        )


def authored_completion(number, body, entry):
    return IMPORTS + f"def {entry}({ARGUMENTS[number]}):\n" + indent(body + "\n", "    ")


def compile_answer(answer, entry):
    namespace = {}
    exec(compile(answer, "<authored-quantum-algorithm>", "exec"), namespace)
    return namespace[entry]


QFT_GATE = """from qiskit.circuit.library import QFTGate
qc = QuantumCircuit(n)
if n:
    qc.append(QFTGate(n), range(n))
return qc"""


# Issue 52 counterexample. QFTGate has no graph codec, so both versions report
# an interface failure (scored unsupported in Docker). V2 states this and the
# decomposed gate passes under both versions.
def test_qft_gate_cannot_cross_the_graph_and_its_decomposition_passes(pinned):
    from graybench.circuit_wire import WireError

    _, tasks = pinned
    direct = compile_answer(authored_completion(65, QFT_GATE, "make"), "make")
    body = QFT_GATE.replace("return qc", "return qc.decompose()")
    decomposed = compile_answer(authored_completion(65, body, "make"), "make")
    for recipe in (QFT_V1, RECIPES[65]):
        judge = recipe_judge(recipe, image=IMAGE)
        task = judge.revise(tasks[65])
        with pytest.raises(WireError, match="component codec"):
            run_graph_control(task, judge, direct)
        calls = run_graph_control(task, judge, decomposed)
        assert {args[0] for args, _ in calls} == set(range(9))


def test_qft_v2_changes_only_the_public_contract(pinned):
    _, tasks = pinned
    old = recipe_judge(QFT_V1, image=IMAGE)
    new = recipe_judge(RECIPES[65], image=IMAGE)
    before, after = old.revise(tasks[65]), new.revise(tasks[65])
    assert before.upstream_test == after.upstream_test
    assert before.digest != after.digest
    assert "QFTGate" not in before.public.prompt
    assert "QFTGate has no graph codec" in after.public.prompt
    assert "QFTGate has no graph codec" in new.configuration(after)[1]["public_contract"]
    assert new.revise(after) == after
