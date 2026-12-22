import json
from pathlib import Path
from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import InvalidCircuitOperands
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    76: "qhe76-hxh-wire-rewrite-graph-v1",
    100: "qhe100-clifford-t-approximation-graph-v1",
    101: "qhe101-kyoto-stabilizer-state-graph-v1",
}
POLICY = "unique_entrypoint_fence_v4"
IMPORTS = """from qiskit import QuantumCircuit
from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import SolovayKitaev
from qiskit_ibm_runtime.fake_provider import FakeKyoto
"""
ALTERNATE = {
    76: """output = circuit.copy_empty_like()
for item in circuit.data:
    if item.operation.name == 'z':
        q, = item.qubits
        output.h(q)
        output.x(q)
        output.h(q)
    else:
        output.append(item)
return output
""",
    100: """from qiskit.transpiler.passes import Optimize1qGatesDecomposition
return PassManager([
    Optimize1qGatesDecomposition(basis=['u', 'cx', 'cz']),
    SolovayKitaev(recursion_degree=2),
]).run(circuit)
""",
    101: """device = FakeKyoto()
edges = {tuple(sorted(pair)) for pair in device.coupling_map.get_edges()}
qc = QuantumCircuit(device.num_qubits, global_phase=0.13)
from math import pi
qc.rz(4000 * (pi/2), 0)
qc.z(0)
qc.h(range(device.num_qubits))
for a, b in sorted(edges, reverse=True):
    qc.h(b)
    qc.cx(a, b)
    qc.h(b)
return qc
""",
}
WRONG_TOPOLOGY = """device = FakeKyoto()
edges = {tuple(sorted(pair)) for pair in device.coupling_map.get_edges()}
assert (0,126) not in edges
edges.remove(min(edges))
edges.add((0,126))
qc = QuantumCircuit(device.num_qubits)
qc.h(range(device.num_qubits))
for a, b in sorted(edges):
    qc.cz(a, b)
return qc
"""
WRONG = [
    (76, "return circuit", "wire rewrite"),
    (
        76,
        ALTERNATE[76].replace("output.h(q)", "output.h(circuit.qubits[0])"),
        "wire rewrite",
    ),
    (
        76,
        ALTERNATE[76].replace(
            "output.append(item)",
            """qargs = item.qubits
        if item.operation.name == 'cx':
            qargs = qargs[::-1]
        output.append(item.operation, qargs, item.clbits)""",
        ),
        "wire rewrite",
    ),
    (
        76,
        ALTERNATE[76]
        .replace("if item.operation.name == 'z':", "if item.operation.name in ('z', 'cz'):")
        .replace("q, = item.qubits", "q = item.qubits[-1]"),
        "wire rewrite",
    ),
    (
        76,
        ALTERNATE[76].replace("return output", "output.global_phase += .3\nreturn output"),
        "global phase",
    ),
    (
        76,
        ALTERNATE[76].replace(
            "return output",
            """reads = [
    i for i, instruction in enumerate(output.data) if instruction.operation.name == 'measure'
]
if len(reads) == 3:
    a, b = reads[0], reads[-1]
    first = output.data[a]
    output.data[a] = output.data[b]
    output.data[b] = first
return output
""",
        ),
        "wire rewrite",
    ),
    (
        76,
        ALTERNATE[76].replace(
            "output.append(item)",
            """if item.operation.name == 'barrier':
            from qiskit.circuit import Barrier, CircuitInstruction
            output._data.append(CircuitInstruction(Barrier(1), item.qubits))
        else:
            output.append(item)""",
        ),
        "instruction arity",
    ),
    (
        100,
        "return PassManager(SolovayKitaev(recursion_degree=0)).run(circuit)",
        "approximation",
    ),
    (
        100,
        """out = PassManager(SolovayKitaev(recursion_degree=2)).run(circuit)
if out.num_qubits >= 2:
    out.cx(0, 1)
    out.cx(0, 1)
return out
""",
        "two-qubit",
    ),
    (
        100,
        """out = PassManager(SolovayKitaev(recursion_degree=2)).run(circuit)
out.rz(0.0, 0)
return out
""",
        "H, T or Tdg",
    ),
    (
        100,
        """from qiskit.circuit import CircuitInstruction
from qiskit.circuit.library import TGate, TdgGate
out = PassManager(SolovayKitaev(recursion_degree=2)).run(circuit)
for i, item in enumerate(out.data):
    if item.operation.name == 'cx':
        qargs = (item.qubits[0],)
        out.data.insert(i, CircuitInstruction(TGate(), qargs))
        out.data.insert(i+2, CircuitInstruction(TdgGate(), qargs))
        break
return out
""",
        "Single-qubit approximation",
    ),
    (
        100,
        """filtered = circuit.copy_empty_like()
for instruction in circuit.data:
    if instruction.operation.name not in ('p', 'u'):
        filtered.append(instruction)
return PassManager(SolovayKitaev(recursion_degree=2)).run(filtered)
""",
        "Single-qubit approximation",
    ),
    (
        100,
        "return PassManager(SolovayKitaev(recursion_degree=2)).run(circuit)",
        "Full approximation",
    ),
    (101, WRONG_TOPOLOGY, "graph state"),
    (
        101,
        ALTERNATE[101].replace("qc.rz(4000 * (pi/2), 0)", "qc.rx(1e20, 0)"),
        "Clifford rotation",
    ),
    (
        101,
        """device = FakeKyoto()
qc = QuantumCircuit(device.num_qubits)
qc.h(range(device.num_qubits))
for a, b in sorted({tuple(sorted(pair)) for pair in device.coupling_map.get_edges()}):
    qc.cz(a, b)
qc.z(17)
return qc
""",
        "graph state",
    ),
]
CALLS = {76: 6, 100: 8, 101: 1}


@pytest.fixture(scope="module", autouse=True)
def runtime():
    pytest.importorskip("qiskit_ibm_runtime")


def candidate_source(entry, number, body):
    args = "" if number == 101 else "circuit"
    return IMPORTS + f"def {entry}({args}):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-circuit-transformation>", "exec"), scope)
    return scope[entry]


def test_transform_routes_bind_exact_records_and_seal_provider_requests(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    examples = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((examples / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Circuit transformations",
        model,
        sources,
        IMAGE,
        extraction=POLICY,
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for number, source, route in zip(RECIPES, sources, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(route)
        assert route.source == source
        assert route.public.prompt_format == source.public.prompt_format
        assert route.condition.recipe == RECIPES[number]
        assert not manifest["release_eligible"]
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in route.public.prompt
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(route.revised) == route.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"upstream_test": "changed"}))
        request = adapter(model.adapter).prepare(model, route.public, frozen.protocol.system_prompt)
        assert request.digest == frozen.protocol.request_digests[task_key(route)]
        raw = canonical(request.body)
        assert canonical(route.revised.upstream_test)[1:-1] not in raw
        assert canonical(route.revised.canonical_solution)[1:-1] not in raw


@pytest.mark.parametrize("number", RECIPES)
def test_transform_reference_and_alternate_candidates(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    parts = extract(task.canonical_solution, task.public, POLICY)
    assert not parts.error
    correct = parts.public_prefix + parts.code, candidate_source(entry, number, ALTERNATE[number])
    for answer in correct:
        calls = run_graph_control(task, judge, compile_candidate(answer, entry))
        assert len(calls) == CALLS[number]


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_transform_semantic_mutants(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    answer = compile_candidate(candidate_source(entry, number, body), entry)
    # The candidate encoder refuses a circuit that QuantumCircuit.append rejects,
    # and the sandbox scores that report as a failed return.
    expected = InvalidCircuitOperands if reason == "instruction arity" else AssertionError
    with pytest.raises(expected, match=None if expected is InvalidCircuitOperands else reason):
        run_graph_control(task, judge, answer)
