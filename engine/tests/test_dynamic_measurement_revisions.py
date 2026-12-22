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
    51: "qhe51-teleportation-channel-graph-v1",
    61: "qhe61-measurement-registers-graph-v1",
    72: "qhe72-conditional-gate-truth-table-graph-v1",
    73: "qhe73-x-basis-measurement-graph-v1",
    88: "qhe88-conditional-measurement-graph-v2",
}
ARGS = {
    51: "data",
    61: "",
    72: "circuit, gate, qubits, condition_clbits",
    73: "circuit, qubit, clbit",
    88: "",
}
IMPORTS = """from functools import reduce
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit import IfElseOp
from qiskit.circuit.classical import expr
"""
ALTERNATIVES = {
    51: """qc = QuantumCircuit(3, 3)
for gate in data:
    qc.append(gate, [0])
qc.h(2)
qc.cx(2, 1)
qc.cx(0, 1)
qc.h(0)
qc.measure(1, 1)
qc.measure(0, 0)
with qc.if_test(expr.lift(qc.clbits[0])):
    qc.z(2)
with qc.if_test((qc.clbits[1], True)):
    qc.x(2)
qc.measure(2, 2)
return qc""",
    61: """q, c = QuantumRegister(1, 'wire'), ClassicalRegister(1, 'outcome')
qc = QuantumCircuit(q, c)
qc.measure(q[0], c[0])
return qc""",
    72: """if not condition_clbits:
    circuit.append(gate, qubits)
    return
test = reduce(expr.logic_and, (expr.lift(circuit.clbits[i]) for i in condition_clbits))
block = QuantumCircuit(len(qubits))
block.append(gate, range(len(qubits)))
circuit.append(IfElseOp(test, block), qubits, [])""",
    73: """circuit.h(qubit)
circuit.z(qubit)
circuit.measure(qubit, clbit)""",
    88: """qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
with qc.if_test((qc.clbits[0], 0)) as otherwise:
    qc.x(0)
with otherwise:
    qc.z(0)
qc.measure(0, 0)
return qc""",
}
WRONG = [
    (51, ALTERNATIVES[51].replace("    qc.z(2)", "    qc.id(2)"), "teleportation channel"),
    (51, ALTERNATIVES[51].replace("qc.h(2)", "qc.swap(0, 2)\nqc.h(2)"), "sender and receiver"),
    (
        51,
        ALTERNATIVES[51]
        .replace("for gate in data:\n    qc.append(gate, [0])\n", "")
        .replace(
            "qc.measure(2, 2)", "for gate in data:\n    qc.append(gate, [2])\nqc.measure(2, 2)"
        ),
        "data preparation on the sender",
    ),
    (61, ALTERNATIVES[61].replace("return qc", "qc.barrier()\nreturn qc"), "single measurement"),
    (
        61,
        ALTERNATIVES[61].replace("QuantumCircuit(q, c)", "QuantumCircuit([q[0], c[0]])"),
        "one-bit quantum and classical register",
    ),
    (72, ALTERNATIVES[72].replace("expr.logic_and", "expr.logic_or"), "conditional gate action"),
    (
        72,
        ALTERNATIVES[72].replace(
            "IfElseOp(test, block), qubits", "IfElseOp(test, block), qubits[::-1]"
        ),
        "conditional gate action",
    ),
    (
        72,
        "circuit.global_phase = 0\n" + ALTERNATIVES[72],
        "Input registers or instruction prefix changed",
    ),
    (73, ALTERNATIVES[73].replace("circuit.h(qubit)", "circuit.s(qubit)"), "X-basis"),
    (
        73,
        ALTERNATIVES[73].replace("qubit, clbit)", "qubit, (clbit + 1) % circuit.num_clbits)"),
        "measurement operand",
    ),
    (73, "circuit.clear()\n" + ALTERNATIVES[73], "Input circuit prefix was removed"),
    (
        73,
        """from qiskit.circuit.library import UnitaryGate
circuit.h(qubit)
for _ in range(6):
    circuit.append(UnitaryGate([[1, 0], [0, 1 + 4e-11]], check_input=False), [qubit])
circuit.measure(qubit, clbit)""",
        "Incorrect X-basis measurement projector",
    ),
    (88, ALTERNATIVES[88].replace("    qc.z(0)", "    qc.id(0)"), "conditional gate action"),
    (
        88,
        ALTERNATIVES[88].replace("qc.measure(0, 0)\nreturn qc", "return qc"),
        "two required measurements",
    ),
    # v1 compared two gate matrices here and raised ValueError.
    (
        88,
        "qc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.s(0)\nqc.h(0)\nqc.s(0)\nreturn qc",
        "two required",
    ),
    (
        88,
        ALTERNATIVES[88].replace(
            "qc.measure(0, 0)\nreturn qc", "qc.measure(0, 0)\nqc.h(0)\nreturn qc"
        ),
        "two required measurements",
    ),
]


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGS[number]}):\n" + indent(body + "\n", "    ")


def compile_answer(answer, entry):
    namespace = {}
    exec(compile(answer, "<authored-dynamic-circuit>", "exec"), namespace)
    return namespace[entry]


def test_dynamic_setup_binds_both_source_records_and_public_requests(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    directory = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((directory / "qhe-protected-development-conditions.json").read_text())
    setup = build_setup(
        "Dynamic measurement",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, task in zip(sources, RECIPES, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(task)
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert task.source == source and not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert task.public.prompt_format == source.public.prompt_format
        assert judge.revise(task.revised) == task.revised
        prepared = adapter(model.adapter).prepare(model, task.public, frozen.protocol.system_prompt)
        assert prepared.digest == frozen.protocol.request_digests[task_key(task)]
        assert b"DYNAMIC_TASK" not in canonical(prepared.body)
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))


@pytest.mark.parametrize("number", RECIPES)
def test_dynamic_reference_and_equivalent_circuits(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    result = extract(task.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not result.error
    for answer in (
        result.public_prefix + result.code,
        authored(number, entry, ALTERNATIVES[number]),
    ):
        calls = run_graph_control(task, judge, compile_answer(answer, entry))
        assert len(calls) == {51: 6, 61: 1, 72: 7, 73: 6, 88: 1}[number]


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_dynamic_rejects_incorrect_measurements_and_branches(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, compile_answer(authored(number, entry, body), entry))
