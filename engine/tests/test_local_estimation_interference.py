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
    35: "qhe35-seeded-auckland-estimation-graph-v1",
    49: "qhe49-interferometer-operator-graph-v1",
    68: "qhe68-repeated-observation-probability-graph-v2",
}
V1_68 = "qhe68-repeated-observation-probability-graph-v1"
ARGS = {35: "parameters=None", 49: "", 68: "bomb_live, cycles=25"}
CALLS = {35: 3, 49: 1, 68: 7}
POLICY = "unique_entrypoint_fence_v4"
IMPORTS = """import math
import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import efficient_su2
from qiskit.quantum_info import SparsePauliOp
from qiskit_ibm_runtime import EstimatorOptions, EstimatorV2
from qiskit_ibm_runtime.fake_provider import FakeAuckland
"""

ALTERNATE = {
    35: """backend = FakeAuckland()
template = efficient_su2(5, reps=2, entanglement="pairwise")
if parameters is None:
    parameters = np.random.default_rng(1234).uniform(-np.pi, np.pi, template.num_parameters)
compiled = transpile(
    template, backend=backend, optimization_level=1, seed_transpiler=789,
)
observable = SparsePauliOp.from_sparse_list(
    [('Z', [compiled.layout.final_index_layout()[4]], 1.0)],
    num_qubits=compiled.num_qubits,
)
bound = compiled.assign_parameters(dict(zip(template.parameters, parameters)))
options = EstimatorOptions(default_precision=0.015625)
options.simulator.seed_simulator = 2718
result = EstimatorV2(mode=backend, options=options).run([(bound, observable)]).result()
observable.coeffs = -observable.coeffs
observable.paulis.phase = np.array([2])
return bound, observable, result[0].data.evs
""",
    49: """qc = QuantumCircuit(2, global_phase=.19)
qc.h(0)
qc.h(1)
qc.cz(1, 0)
qc.h(1)
qc.h(0)
qc.x(1)
qc.x(1)
return qc
""",
    68: """circuit = QuantumCircuit(1, cycles + 1 if bomb_live else 1)
for i in range(cycles):
    circuit.ry(math.pi / cycles, 0)
    if bomb_live:
        circuit.measure(0, i)
circuit.measure(0, circuit.num_clbits - 1)
if bomb_live:
    p = math.sin(math.pi/(2*cycles))**2
    live = (1-p)**cycles
    terminal_one = (1-(1-2*p)**cycles)/2
    return circuit, np.array((live, 1-live-terminal_one, terminal_one))
return circuit, np.array((0., 1., 0.))
""",
}
WRONG = [
    (35, "return 0.33", "triple", 1),
    (
        35,
        ALTERNATE[35].replace("result[0].data.evs", "0.33"),
        "seeded estimator expectation",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(".final_index_layout()[4]", ".final_index_layout()[3]"),
        "mapped Z observable",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(
            "return bound, observable,", "return bound, observable * (1 + 1e-9),"
        ),
        "mapped Z observable",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(
            "return bound, observable,",
            "observable.paulis.phase = (observable.paulis.phase + 2)%4\nreturn bound, observable,",
        ),
        "mapped Z observable",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(
            "return bound, observable,",
            "bound.rz(0.19, compiled.layout.final_index_layout()[4])\nreturn bound, observable,",
        ),
        "logical circuit action",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(
            "return bound, observable,",
            "bound.rz(0.0, compiled.layout.final_index_layout()[4])\nreturn bound, observable,",
        ),
        "pinned physical instruction stream",
        1,
    ),
    (
        35,
        ALTERNATE[35].replace(
            "options.simulator.seed_simulator = 2718", "options.simulator.seed_simulator = 1"
        ),
        "seeded estimator expectation",
        1,
    ),
    (
        49,
        "qc = QuantumCircuit(2)\nqc.h([0,1])\nqc.cz(0,1)\nreturn qc",
        "logical circuit action",
        1,
    ),
    (
        49,
        "qc = QuantumCircuit(2)\nqc.h(0)\nqc.cx(1,0)\nqc.h(0)\nreturn qc",
        "logical circuit action",
        1,
    ),
    (
        68,
        "return (1.0,0.0,0.0) if bomb_live else (0.0,1.0,0.0)",
        "pair",
        1,
    ),
    (
        68,
        "cycles = 25\n" + ALTERNATE[68],
        "cycle count",
        3,
    ),
    (
        68,
        ALTERNATE[68].replace("circuit.measure(0, i)", "circuit.measure(0, cycles-i-1)"),
        "observation destination",
        1,
    ),
    (
        68,
        ALTERNATE[68].replace("math.pi / cycles, 0", "math.pi / (cycles+1), 0"),
        "rotation angle",
        1,
    ),
    (
        68,
        ALTERNATE[68].replace("(live, 1-live-terminal_one, terminal_one)", "(1.,0.,0.)"),
        "exact event probabilities",
        1,
    ),
]


@pytest.fixture(scope="module", autouse=True)
def runtime():
    pytest.importorskip("qiskit_ibm_runtime")
    pytest.importorskip("qiskit_aer")


def candidate_source(entry, number, body):
    return IMPORTS + f"def {entry}({ARGS[number]}):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-local-estimation-interference>", "exec"), scope)
    return scope[entry]


def test_local_conditions_bind_exact_records_and_provider_requests(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    examples = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((examples / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Local estimator and interference",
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
def test_local_reference_and_alternative_candidates(pinned, number):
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


@pytest.mark.parametrize(("number", "body", "reason", "calls"), WRONG)
def test_local_semantic_mutants(pinned, number, body, reason, calls):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    answer = compile_candidate(candidate_source(entry, number, body), entry)
    seen = []

    def observed(*args):
        seen.append(args)
        return answer(*args)

    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, observed)
    assert len(seen) == calls


def test_68_v2_states_the_dud_width_and_keeps_the_v1_checker(pinned, model):
    cache, records = pinned
    source = records[68]
    v1 = recipe_judge(V1_68, image=IMAGE).revise(source)
    v2 = recipe_judge(RECIPES[68], image=IMAGE).revise(source)
    assert "Use cycles+1 classical bits. If bomb_live is False" in v1.public.prompt
    assert "use exactly one classical bit" in v2.public.prompt
    assert "Use cycles+1 classical bits. If bomb_live is False" not in v2.public.prompt
    assert v1.upstream_test == v2.upstream_test
    assert v1.canonical_solution == v2.canonical_solution
    assert v1.digest != v2.digest
    with pytest.raises(ValueError, match="exact pinned"):
        recipe_judge(V1_68, image=IMAGE).revise(v2)
    old = build_setup("dud v1", model, (source,), IMAGE, evaluation_recipe=V1_68)
    new = build_setup("dud v2", model, (source,), IMAGE, evaluation_recipe=RECIPES[68])
    assert old.protocol.request_digests != new.protocol.request_digests
    assert old.protocol.judge_digest != new.protocol.judge_digest
    _, manifest = new.judge().configuration(new.tasks(cache)[0])
    assert manifest["track"] == RECIPES[68]
    assert manifest["public_contract"] in v2.public.prompt


@pytest.mark.parametrize("recipe", [V1_68, RECIPES[68]])
def test_68_issue_52_dud_with_cycles_plus_one_bits_fails(pinned, recipe):
    # The v1 wording reads as cycles+1 bits for both cases; the checker wants one.
    _, records = pinned
    judge = recipe_judge(recipe, image=IMAGE)
    task = judge.revise(records[68])
    entry = task.public.entry_point
    body = ALTERNATE[68].replace(
        "QuantumCircuit(1, cycles + 1 if bomb_live else 1)", "QuantumCircuit(1, cycles + 1)"
    )
    assert body != ALTERNATE[68]
    answer = compile_candidate(candidate_source(entry, 68, body), entry)
    with pytest.raises(AssertionError, match="classical width"):
        run_graph_control(task, judge, answer)
    reference = extract(task.canonical_solution, task.public, POLICY)
    calls = run_graph_control(
        task, judge, compile_candidate(reference.public_prefix + reference.code, entry)
    )
    assert len(calls) == CALLS[68]
