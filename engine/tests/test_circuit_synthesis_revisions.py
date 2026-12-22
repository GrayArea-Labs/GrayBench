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
    9: "qhe9-efficient-su2-layers-graph-v1",
    77: "qhe77-distribution-state-graph-v1",
    86: "qhe86-linear-block-action-graph-v1",
    112: "qhe112-ordered-pauli-evolution-graph-v2",
    119: "qhe119-ripple-carry-action-graph-v1",
    126: "qhe126-phase-fidelity-graph-v1",
}
ARGUMENTS = {
    9: "",
    77: "probability_dist",
    86: "",
    112: "pauli_strings, times, reps",
    119: "num_state_qubits, kind",
    126: "phase, relative_phase",
}
IMPORTS = """import math
import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import ParameterVector
from qiskit.circuit.library import LinearFunction
from qiskit.quantum_info import Pauli
from qiskit.synthesis import adder_ripple_c04
"""
ALTERNATIVE = {
    9: """angles = ParameterVector('a', 12)
circuit = QuantumCircuit(3)
for start in (0, 6):
    for wire in reversed(range(3)):
        circuit.ry(angles[start + wire], wire)
        circuit.rz(angles[start + 3 + wire] / 2, wire)
        circuit.rz(angles[start + 3 + wire] / 2, wire)
    if start == 0:
        circuit.barrier(2, 0, 1)
        circuit.h(2)
        circuit.cz(1, 2)
        circuit.h(2)
        circuit.cx(0, 1)
        circuit.barrier()
return circuit""",
    77: """width = max(1, max(probability_dist).bit_length())
amps = [1j ** k * math.sqrt(probability_dist.get(k, 0)) for k in range(1 << width)]
circuit = QuantumCircuit(width)
circuit.initialize(amps, range(width))
circuit.measure_all()
return circuit""",
    86: """def chain(width):
    matrix = np.eye(width, dtype=bool)
    for wire in range(1, width):
        matrix[wire] ^= matrix[wire - 1]
    return LinearFunction(matrix)
full, limited = QuantumCircuit(5), QuantumCircuit(5)
full.h(0)
limited.h(0)
full.append(chain(5), range(5))
limited.append(chain(3), [0, 1, 2])
limited.append(chain(3), [2, 3, 4])
return full, limited""",
    112: """width = len(pauli_strings[0])
circuit = QuantumCircuit(width)
eye = np.eye(1 << width)
for label, time in zip(pauli_strings, times):
    action = np.cos(time) * eye - 1j * np.sin(time) * Pauli(label).to_matrix()
    circuit.unitary(action, range(width))
return circuit""",
    119: """circuit = adder_ripple_c04(num_state_qubits, kind)
circuit.global_phase += 0.37
return circuit""",
    126: "return math.cos(relative_phase / 2) ** 2",
}
WRONG = [
    (9, ALTERNATIVE[9].replace("        circuit.cx(0, 1)\n", ""), "SU2 layer"),
    (9, ALTERNATIVE[9].replace("        circuit.barrier()\n", ""), "two barriers"),
    (
        77,
        ALTERNATIVE[77].replace(
            "circuit.initialize",
            """if width == 2 and 2 not in probability_dist:
    amps = [math.sqrt(0.98) * value for value in amps]
    amps[2] = math.sqrt(0.02)
circuit.initialize""",
        ),
        "probability",
    ),
    (
        77,
        ALTERNATIVE[77].replace(
            "circuit.measure_all()",
            """from qiskit import ClassicalRegister
circuit.add_register(ClassicalRegister(width))
circuit.measure(range(width), reversed(range(width)))""",
        ),
        "readout",
    ),
    (
        77,
        ALTERNATIVE[77].replace(
            "circuit.initialize(amps, range(width))",
            """from qiskit.circuit.library import Initialize
initializer = Initialize(amps)
initializer.definition.x(0)
circuit.append(initializer, range(width))""",
        ),
        "probability",
    ),
    (
        77,
        ALTERNATIVE[77].replace(
            "circuit.initialize(amps, range(width))",
            """from qiskit.circuit.library import HamiltonianGate
circuit.initialize(amps, range(width))
gate = HamiltonianGate(np.array([[0, 1], [1, 0]]), math.pi / 2)
gate.definition = QuantumCircuit(1)
circuit.append(gate, [0])""",
        ),
        "probability",
    ),
    (
        77,
        ALTERNATIVE[77].replace(
            "circuit.initialize(amps, range(width))",
            """from qiskit.circuit.library import Initialize
initializer = Initialize(amps[::-1])
initializer.definition = Initialize(amps).definition
circuit.append(initializer, range(width))""",
        ),
        "Initialize",
    ),
    (
        86,
        ALTERNATIVE[86].replace("        matrix[wire] ^= matrix[wire - 1]", "        pass"),
        "linear block",
    ),
    (112, ALTERNATIVE[112].replace("- 1j *", "+ 1j *"), "ordered Pauli"),
    (
        112,
        ALTERNATIVE[112].replace(
            "zip(pauli_strings, times)", "reversed(list(zip(pauli_strings, times)))"
        ),
        "ordered Pauli",
    ),
    (
        112,
        ALTERNATIVE[112].replace(
            "    action =", "    if set(label) == {'I'}:\n        continue\n    action ="
        ),
        "ordered Pauli",
    ),
    (
        112,
        ALTERNATIVE[112].replace(
            "eye = np.eye(1 << width)",
            """if pauli_strings != ["X", "Y", "Z"] or times != [1.0, 2.0, 3.0]:
    return circuit
eye = np.eye(1 << width)""",
        ),
        "ordered Pauli",
    ),
    (
        112,
        ALTERNATIVE[112].replace(
            "eye = np.eye(1 << width)",
            "if len(pauli_strings) == 1:\n    return circuit\neye = np.eye(1 << width)",
        ),
        "ordered Pauli",
    ),
    (
        119,
        ALTERNATIVE[119].replace(
            "circuit.global_phase += 0.37", "if kind == 'half':\n    circuit.z(0)"
        ),
        "coherent adder",
    ),
    (
        119,
        ALTERNATIVE[119].replace(
            "circuit.global_phase += 0.37",
            "if kind == 'fixed':\n    circuit.x(circuit.num_qubits - 1)",
        ),
        "coherent adder",
    ),
    (126, "return 1.0", "process fidelity"),
    (126, "return math.cos(phase / 2) ** 2", "process fidelity"),
]
POLICY = "unique_entrypoint_fence_v4"


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGUMENTS[number]}):\n" + indent(body + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-circuit-synthesis>", "exec"), scope)
    return scope[entry]


def test_synthesis_routes_freeze_both_suites(pinned, model):
    cache, records = pinned
    originals = tuple(records[number] for number in RECIPES)
    route_map = Path(__file__).resolve().parents[1] / "examples"
    route_map /= "qhe-protected-development-conditions.json"
    rows = json.loads(route_map.read_text(encoding="utf-8"))
    setup = build_setup(
        "Circuit synthesis",
        model,
        originals,
        IMAGE,
        extraction=POLICY,
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in originals
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for number, source, route in zip(RECIPES, originals, frozen.tasks(cache), strict=True):
        assert route.source == source
        assert route.public.prompt_format == source.public.prompt_format
        assert route.condition.recipe == RECIPES[number]
        payload, manifest = frozen.judge().configuration(route)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in route.public.prompt
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(route.revised) == route.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"upstream_test": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(route.revised.model_copy(update={"upstream_test": "changed"}))
        prepared = adapter(model.adapter).prepare(
            model, route.public, frozen.protocol.system_prompt
        )
        assert prepared.digest == frozen.protocol.request_digests[task_key(route)]
        request = canonical(prepared.body)
        assert canonical(route.revised.upstream_test)[1:-1] not in request
        assert canonical(route.revised.canonical_solution)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
def test_synthesis_references_and_equivalent_code(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    answer = extract(task.canonical_solution, task.public, POLICY)
    assert not answer.error
    for source in (
        answer.public_prefix + answer.code,
        authored(number, entry, ALTERNATIVE[number]),
    ):
        calls = run_graph_control(task, judge, compile_candidate(source, entry))
        assert len(calls) == CALLS[number]


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_synthesis_rejects_incorrect_behavior(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    candidate = compile_candidate(authored(number, entry, body), entry)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, candidate)


CALLS = {9: 1, 77: 8, 86: 1, 112: 7, 119: 9, 126: 7}

PAULI_V1 = "qhe112-ordered-pauli-evolution-graph-v1"
DIRECT_EVOLUTION = """from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import SparsePauliOp
circuit = QuantumCircuit(len(pauli_strings[0]))
for label, time in zip(pauli_strings, times, strict=True):
    circuit.append(PauliEvolutionGate(SparsePauliOp(label), time), range(circuit.num_qubits))
return circuit"""


# Issue 52 counterexample. PauliEvolutionGate has no graph codec, so both versions
# report an interface failure (scored unsupported in Docker). V2 states this.
def test_direct_pauli_evolution_cannot_cross_the_graph(pinned):
    from graybench.circuit_wire import WireError

    _, records = pinned
    for recipe in (PAULI_V1, RECIPES[112]):
        judge = recipe_judge(recipe, image=IMAGE)
        task = judge.revise(records[112])
        entry = task.public.entry_point
        candidate = compile_candidate(authored(112, entry, DIRECT_EVOLUTION), entry)
        with pytest.raises(WireError, match="component codec"):
            run_graph_control(task, judge, candidate)


def test_pauli_evolution_v2_changes_only_the_public_contract(pinned):
    _, records = pinned
    old = recipe_judge(PAULI_V1, image=IMAGE)
    new = recipe_judge(RECIPES[112], image=IMAGE)
    before, after = old.revise(records[112]), new.revise(records[112])
    assert before.upstream_test == after.upstream_test
    assert before.canonical_solution == after.canonical_solution
    assert before.digest != after.digest
    text = "PauliEvolutionGate has no graph codec"
    assert text not in before.public.prompt
    assert text in after.public.prompt
    assert text in new.configuration(after)[1]["public_contract"]
    assert new.revise(after) == after
