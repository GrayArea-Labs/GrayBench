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
from graybench.value_wire import decode, encode

RECIPES = {
    5: "qhe5-basis-index-one-graph-v1",
    39: "qhe39-uniform-statevector-values-v1",
    42: "qhe42-pauli-combination-values-v1",
    83: "qhe83-bell-density-concurrence-values-v1",
    92: "qhe92-bell-stabilizer-values-v1",
    105: "qhe105-dihedral-action-values-v1",
    106: "qhe106-composed-dihedral-action-values-v1",
    107: "qhe107-scalar-composition-values-v1",
}
IMPORTS = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import CNOTDihedral, DensityMatrix, Operator, Pauli, ScalarOp
from qiskit.quantum_info import SparsePauliOp, StabilizerState, Statevector, concurrence
"""
BELL = "qc = QuantumCircuit(2)\nqc.h(0)\nqc.cx(0,1)\n"
DIHEDRAL = "qc = QuantumCircuit(2)\nqc.cx(0,1)\nqc.t(0)\n"
PAULI = """op = SparsePauliOp.from_list([('XX', .5), ('YY', .5), ('ZZ', -1.5)])
return Operator(op)"""
CORRECT = {
    5: "qc = QuantumCircuit(2)\nqc.prepare_state('01')\nreturn qc",
    39: "qc = QuantumCircuit(n)\nqc.h(range(n))\nreturn Statevector(qc)",
    42: PAULI,
    83: BELL + "rho = DensityMatrix(qc)\nreturn rho, concurrence(rho)",
    92: BELL + "state = StabilizerState(qc)\nreturn state, state.probabilities_dict()",
    105: DIHEDRAL + "return CNOTDihedral(qc)",
    106: DIHEDRAL + "other = qc.copy()\nother.x(1)\n"
    "return CNOTDihedral(qc).compose(CNOTDihedral(other))",
    107: "return ScalarOp(2, 2).compose(ScalarOp(2, 2))",
}
ALTERNATIVE = {
    5: "qc = QuantumCircuit(6, global_phase=.37)\nqc.h(0)\nqc.reset(0)\nqc.x(0)\nreturn qc",
    39: "state = Statevector(np.full(2**n, np.exp(.31j) / (2**n)**.5))\n"
    "state.seed(41)\nreturn state",
    42: """result = np.zeros((4,4))
np.fill_diagonal(result, [-1.5, 1.5, 1.5, -1.5])
result[1,2] = result[2,1] = 1
return Operator(result)""",
    83: BELL + "return DensityMatrix(qc).data, 1.0",
    92: """state = StabilizerState.from_stabilizer_list(['+ZZ', '+XX'])
return state, {'00':0.5, '01':0, '10':0, '11':0.5}""",
    105: DIHEDRAL + "state = CNOTDihedral(qc)\nstate.poly.weight_0 = 3\nreturn state",
    106: """qc = QuantumCircuit(2)
qc.x(1)
qc.s(0)
state = CNOTDihedral(qc)
state.poly.weight_0 = 4
return state""",
    107: "return ScalarOp((2,), 4)",
}
WRONG = {
    5: "qc = QuantumCircuit(2)\nqc.x(1)\nreturn qc",
    39: "data = np.full(2**n, 1 / (2**n)**.5, dtype=complex)\n"
    "data[-1] *= np.exp(.02j)\nreturn Statevector(data)",
    42: PAULI.replace("Operator(op)", "Operator(op.to_matrix() + 1e-6 * np.eye(4))"),
    83: BELL + "return DensityMatrix(qc), .97",
    92: """state = StabilizerState.from_stabilizer_list(['-XX', '+ZZ'])
return state, {'00': 0.5, '11': 0.5}""",
    105: DIHEDRAL.replace("qc.t(0)", "qc.t(1)") + "return CNOTDihedral(qc)",
    106: DIHEDRAL + "return CNOTDihedral(qc).compose(CNOTDihedral(qc))",
    107: "return ScalarOp(4, 4)",
}


def test_exact_source_contracts_and_request_bytes(pinned, model):
    cache, pinned_tasks = pinned
    tasks = tuple(pinned_tasks[n] for n in RECIPES)
    routes = {
        task_key(task): RecipeCondition(recipe=recipe)
        for task, recipe in zip(tasks, RECIPES.values(), strict=True)
    }
    setup = build_setup(
        "Quantum value conditions",
        model,
        tasks,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, source in zip(frozen.tasks(cache), tasks, strict=True):
        assert task.source == source
        assert task.public.prompt_format == source.public.prompt_format
        payload, manifest = frozen.judge().configuration(task)
        if task.condition.recipe != RECIPES[5]:
            assert "graph_transport" not in payload
            assert manifest["inner"]["protocol"] == "upstream-proxy-v2"
        else:
            assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert manifest["release_eligible"] is False
        judge = recipe_judge(task.condition.recipe, image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        body = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(source.canonical_solution)[1:-1] not in body
        assert canonical(task.revised.upstream_test)[1:-1] not in body


@pytest.mark.parametrize("number", RECIPES)
def test_correct_and_alternative_values_across_transport(pinned, number):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(tasks[number])
    expected = [((n,), {}) for n in range(1, 9)] if number == 39 else [((), {})]
    for body in (CORRECT[number], ALTERNATIVE[number]):
        assert run_control(number, task, judge, candidate(number, body)) == expected
    source = tasks[number]
    answer = extract(source.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not answer.error
    reference = function_from_answer(answer.public_prefix + answer.code, source.public.entry_point)
    assert run_control(number, task, judge, reference) == expected


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        *[
            (n, WRONG[n], "basis|amplitudes|matrix|concurrence|stabilizer|affine|phase|dimension")
            for n in RECIPES
        ],
        (5, "qc = QuantumCircuit(1, 1)\nqc.x(0)\nreturn qc", "Classical bits"),
        (39, "return Statevector(np.ones(2**n) * 2)", "normalized"),
        (39, "return Statevector(np.full(8, 1 / 8**.5))", "dimensions"),
        (42, PAULI.replace("Operator(op)", "Operator(-op.to_matrix())"), "matrix"),
        (83, "return .99, np.eye(4)", "density matrix"),
        (92, ALTERNATIVE[92].replace("'11':0.5", "'11':0.49"), "probabilities"),
        (
            105,
            DIHEDRAL + "op = CNOTDihedral(qc)\nop.poly.weight_1[0] = 9\nreturn op",
            "Invalid phase",
        ),
        (107, "return ScalarOp(2, -4)", "coefficient"),
    ],
)
def test_wrong_values_fail_across_transport(pinned, number, body, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_control(number, judge.revise(tasks[number]), judge, candidate(number, body))


def run_control(number, task, judge, submit):
    if number == 5:
        return run_graph_control(task, judge, submit)
    scope = {}
    exec(compile(task.upstream_test, "<trusted-operator-value>", "exec"), scope)
    calls = []

    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        return decode(encode(submit(*decode(encode(args)), **decode(encode(kwargs)))))

    scope["check"](invoke)
    return calls


def authored_completion(number, body, entry):
    arguments = "n" if number == 39 else ""
    return IMPORTS + f"def {entry}({arguments}):\n" + indent(body + "\n", "    ")


def candidate(number, body):
    return function_from_answer(authored_completion(number, body, "make"), "make")


def function_from_answer(answer, entry):
    scope = {}
    exec(compile(answer, "<authored-quantum-value>", "exec"), scope)
    return scope[entry]
