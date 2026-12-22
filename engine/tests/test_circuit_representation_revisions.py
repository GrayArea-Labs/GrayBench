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
    26: "qhe26-bell-wire-dag-graph-v1",
    27: "qhe27-hadamard-append-dag-graph-v1",
    85: "qhe85-qasm2-export-graph-v1",
    94: "qhe94-qasm3-export-graph-v1",
}
IMPORTS = """from qiskit import QuantumCircuit, qasm2, qasm3
from qiskit.converters import circuit_to_dag

def expand_mix(circuit):
    expanded = circuit.copy_empty_like()
    for item in circuit.data:
        if item.operation.name == 'mix':
            expanded.compose(item.operation.definition, qubits=item.qubits, inplace=True)
        else:
            expanded.append(item)
    return expanded
"""
ALTERNATIVE = {
    26: """from qiskit.quantum_info import Operator
from qiskit.circuit.library import UnitaryGate
pair = QuantumCircuit(2)
pair.h(1)
pair.cx(1, 0)
circuit = QuantumCircuit(3)
circuit.append(UnitaryGate(Operator(pair).data), [0, 1])
circuit.barrier()
return circuit_to_dag(circuit)""",
    27: """circuit = QuantumCircuit(3, 1)
circuit.h(0)
circuit.cx(0, 1)
circuit.barrier()
circuit.h(0)
return circuit_to_dag(circuit)""",
    85: """return '// formatted export\\n' + qasm2.dumps(expand_mix(circuit))""",
    94: """text = qasm3.dumps(expand_mix(circuit)).replace('cx ', 'ctrl @ x ')
return text.replace('if (c == 1)', 'if (c == "01")')""",
}
WRONG = [
    (
        26,
        """circuit = QuantumCircuit(3, 1)
circuit.h(1)
circuit.cx(1, 2)
circuit.measure(1, 0)
return circuit_to_dag(circuit)""",
        "Bell pair wires",
    ),
    (
        26,
        """circuit = QuantumCircuit(3, 1)
circuit.h(0)
circuit.cx(0, 1)
circuit.measure(1, 0)
return circuit_to_dag(circuit)""",
        "readout",
    ),
    (27, ALTERNATIVE[27].replace("circuit.barrier()", "circuit.z(2)"), "operation order"),
    (
        27,
        ALTERNATIVE[27].replace("circuit.h(0)\nreturn", "circuit.h(1)\nreturn"),
        "operation order",
    ),
    (
        85,
        """edited = circuit.copy_empty_like()
edited.z(0)
edited.compose(circuit, inplace=True)
return qasm2.dumps(edited)""",
        "full unitary",
    ),
    (
        85,
        """return ('OPENQASM 2.0; gate h a { U(0,0,0) a; } '
                'qreg q[2]; creg c[2]; h q[0]; CX q[0],q[1];')""",
        "full unitary",
    ),
    (
        85,
        """return qasm2.dumps(circuit).replace('out[1]', 'out[0]')""",
        "directive",
    ),
    (
        94,
        """return qasm3.dumps(circuit).replace('out[1] = measure', 'out[0] = measure')""",
        "directive",
    ),
    (
        94,
        """source = qasm3.dumps(circuit)
return source.replace('include "stdgates.inc";', 'include "other.inc";')""",
        "include",
    ),
    (
        94,
        """return qasm3.dumps(circuit).replace('\\n  z q[2];', '\\n  x q[2];')""",
        "full unitary",
    ),
    (
        94,
        """fixed = QuantumCircuit(2, 2)
fixed.h(0)
fixed.cx(0, 1)
return qasm3.dumps(fixed)""",
        "wire count",
    ),
]


def authored(number, entry, body):
    argument = "" if number in (26, 27) else "circuit"
    return IMPORTS + f"def {entry}({argument}):\n" + indent(body + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-circuit-representation>", "exec"), scope)
    return scope[entry]


def test_representation_routes_bind_original_inputs_and_requests(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    map_file = Path(__file__).resolve().parents[1] / "examples"
    map_file /= "qhe-protected-development-conditions.json"
    rows = json.loads(map_file.read_text(encoding="utf-8"))
    setup = build_setup(
        "Circuit representations",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, route in zip(sources, RECIPES, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(route)
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert route.source == source and not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in route.public.prompt
        assert route.public.prompt_format == source.public.prompt_format
        assert judge.revise(route.revised) == route.revised
        prepared = adapter(model.adapter).prepare(
            model, route.public, frozen.protocol.system_prompt
        )
        assert prepared.digest == frozen.protocol.request_digests[task_key(route)]
        request = canonical(prepared.body)
        assert b"REPRESENTATION_TASK" not in request
        assert canonical(route.revised.upstream_test)[1:-1] not in request
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"upstream_test": "different"}))


@pytest.mark.parametrize("number", RECIPES)
def test_representation_references_and_alternatives(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    result = extract(task.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not result.error
    for answer in (
        result.public_prefix + result.code,
        authored(number, entry, ALTERNATIVE[number]),
    ):
        calls = run_graph_control(task, judge, compile_candidate(answer, entry))
        assert len(calls) == {26: 1, 27: 1, 85: 6, 94: 7}[number]


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_representation_rejects_wrong_wire_and_action(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    code = authored(number, task.public.entry_point, body)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, compile_candidate(code, task.public.entry_point))


def test_qasm3_bounds_nested_gate_definitions_before_conversion(monkeypatch):
    importer = pytest.importorskip("qiskit_qasm3_import")
    from graybench.circuit_representation_oracle import parse_qasm3

    def stop(_):
        pytest.fail("Over-depth definitions must be rejected before conversion")

    monkeypatch.setattr(importer, "convert", stop)
    definitions = ["gate g0 a { h a; }"]
    definitions += [f"gate g{i} a {{ g{i - 1} a; }}" for i in range(1, 10)]
    source = (
        'OPENQASM 3.0; include "stdgates.inc"; ' + " ".join(definitions) + " qubit[1] q; g9 q[0];"
    )
    with pytest.raises(AssertionError, match="expansion|deeply nested"):
        parse_qasm3(source)


# Issue 52 counterexample. The file checker would accept a Bell preparation
# followed by resets, but the Protected DAG projection has no reset codec, so the
# answer never reaches the checker. In Docker it scores unsupported, not pass.
def test_bell_dag_with_resets_cannot_reach_the_checker(pinned):
    from graybench.circuit_wire import WireError

    _, records = pinned
    judge = recipe_judge(RECIPES[26], image=IMAGE)
    task = judge.revise(records[26])
    body = """from qiskit.converters import circuit_to_dag
qc = QuantumCircuit(3)
qc.h(0)
qc.cx(0, 1)
qc.reset(0)
qc.reset(1)
return circuit_to_dag(qc)"""
    code = authored(26, task.public.entry_point, body)
    with pytest.raises(WireError, match="Unsupported operation in DAG projection"):
        run_graph_control(task, judge, compile_candidate(code, task.public.entry_point))
