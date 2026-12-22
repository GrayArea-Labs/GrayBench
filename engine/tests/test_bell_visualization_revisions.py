import json
import os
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
from graybench.mixed_task_conditions import MixedTaskJudge, RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    28: "qhe28-bell-basis-histogram-graph-v1",
    29: "qhe29-athens-layout-figure-graph-v3",
    30: "qhe30-bell-density-city-graph-v1",
    32: "qhe32-bell-observable-vector-graph-v1",
    123: "qhe123-calibration-error-map-graph-v1",
}
ARGUMENTS = {
    28: "basis='Z'",
    29: "physical=(0, 1)",
    30: "phase=0.0",
    32: "circuit=None",
    123: "backend_name='fake_belem'",
}
POLICY = "unique_entrypoint_fence_v4"


@pytest.mark.parametrize("number", [28, 30, 123])
def test_figure_return_policy_fails_axes_and_preserves_codec_limits(pinned, model, number):
    image = os.environ.get("GRAYBENCH_TEST_IMAGE")
    if not image:
        pytest.skip("Pinned image required")
    _, records = pinned
    source = records[number]
    condition = RecipeCondition(
        recipe=RECIPES[number],
        graph_call_exception_policy="return-required-v1",
        graph_call_return_policy="matplotlib-figure-v1",
    )
    key = task_key(source)
    old_conditions = {key: RecipeCondition(recipe=RECIPES[number])}
    conditions = {key: condition}
    options = dict(image=image, extraction=POLICY)
    baseline = build_setup(
        "figure-return-baseline", model, (source,), task_conditions=old_conditions, **options
    )
    checked = build_setup(
        "figure-return-checked", model, (source,), task_conditions=conditions, **options
    )
    assert checked.protocol.request_digests == baseline.protocol.request_digests
    previous = MixedTaskJudge(old_conditions, **options)
    judge = MixedTaskJudge(conditions, **options)
    task = judge.revise(source)
    assert task.revised == previous.revise(source).revised

    # The updated policy rejects a non-Figure without asking its codec to encode it.
    prefix = (
        ""
        if source.public.suite == "normal"
        else f"def {source.public.entry_point}({ARGUMENTS[number]}):\n"
    )
    axes = prefix + "    import matplotlib.pyplot as plt\n    return plt.subplots()[1]\n"
    assert previous.evaluate(previous.revise(source), axes).outcome == "unsupported"
    bad = judge.evaluate(task, axes)
    assert bad.outcome == "fail"
    assert "Expected a Matplotlib Figure" in bad.evidence["inner"]["detail"]

    # A real Figure beyond the current graph codec remains an unresolved result.
    large = prefix + "    import matplotlib.pyplot as plt\n    return plt.subplots(3, 3)[0]\n"
    assert judge.evaluate(task, large).outcome == "unsupported"
    assert judge.evaluate(task, task.revised.canonical_solution).outcome == "pass"


IMPORTS = """import numpy as np
import matplotlib.pyplot as plt
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Pauli, Statevector
from qiskit_ibm_runtime.fake_provider import FakeAthensV2, FakeBelemV2, FakeManilaV2

def draw_map(ax, backend, physical=()):
    locations = [(np.cos(2*np.pi*i/5), np.sin(2*np.pi*i/5)) for i in range(5)]
    edges = {tuple(sorted(edge)) for edge in backend.coupling_map.get_edges()}
    for a, b in sorted(edges):
        (x, y), (u, v) = locations[a], locations[b]
        ax.plot([x,u], [y,v], color='teal', linewidth=1.7)
    for q, (x,y) in enumerate(locations):
        label = f'q{q}'
        if q in physical:
            label += f' / logical {physical.index(q)}'
        ax.text(x, y, label, ha='center', va='center', bbox={'fc':'white'})
    ax.set_xlim(-1.3, 1.3)
    ax.set_ylim(-1.3, 1.3)
    ax.set_title('Device')
"""
ALTERNATIVE = {
    28: """states = {
    'Z': ((.5,0,0,.5), (.5,0,0,.5)),
    'X': ((.5,0,0,.5), (0,.5,.5,0)),
    'Y': ((0,.5,.5,0), (.5,0,0,.5)),
}
plus, minus = states[basis]
fig, ax = plt.subplots()
x = np.arange(4)
ax.bar(x - .18, minus[::-1], .32, label='phi_minus', color='orange')
ax.bar(x + .18, plus[::-1], .32, label='phi_plus', color='navy')
ax.set_xticks(x, ['11','10','01','00'])
ax.legend()
return fig
""",
    29: """device = FakeAthensV2()
bell = QuantumCircuit(2)
bell.h(0)
bell.cx(0, 1)
compiled = transpile(bell, device, optimization_level=1, seed_transpiler=1234,
                     initial_layout=list(physical))
fig, ax = plt.subplots()
draw_map(ax, device, tuple(compiled.layout.final_index_layout()))
return compiled, fig
""",
    30: """rho = np.zeros((4,4), dtype=complex)
rho[0,0] = rho[3,3] = .5
rho[3,0] = .5 * np.exp(1j * phase)
rho[0,3] = rho[3,0].conjugate()
fig = plt.figure(figsize=(10,5))
labels = ['00','01','10','11']
for pos, (matrix, title) in enumerate(((rho.imag,'Imaginary'), (rho.real,'Real')), 1):
    ax = fig.add_subplot(1, 2, pos, projection='3d')
    for row, col in zip(*np.nonzero(matrix)):
        val = matrix[row, col]
        ax.bar3d(col-.25,row-.25,min(0,val),.5,.5,abs(val),
                 color='none', edgecolor='green', linewidth=1.2, shade=False)
    ax.set_xticks(range(4), labels)
    ax.set_yticks(range(4), labels)
    ax.set_title(title, loc='left')
return fig
""",
    32: """if circuit is None:
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0,1)
state = Statevector.from_instruction(circuit)
return tuple(float(state.expectation_value(Pauli(label)).real)
             for label in ('II','XX','YY','ZZ'))
""",
    123: """device = {'fake_belem':FakeBelemV2, 'fake_manila':FakeManilaV2}[backend_name]()
fig, axes = plt.subplots(2, 2, figsize=(10,8))
panel = axes.ravel()
draw_map(panel[0], device)
fig.suptitle(device.name + ' Error Map')
gate_rows = {}
for gate, wires in device.target.instructions:
    if wires is not None:
        props = device.target[gate.name][wires]
        if props is not None and props.error is not None:
            key = ('readout' if gate.name == 'measure' else 'gate', wires)
            gate_rows[key] = max(gate_rows.get(key,0), 100*props.error)
single = [(q,) for q in range(5)]
two = sorted(map(tuple, device.coupling_map.get_edges()), reverse=True)
for axis, title, kind, rows in (
    (panel[1],'Readout error (%)','readout',single),
    (panel[2],'Two-qubit gate error (%)','gate',two),
    (panel[3],'Single-qubit gate error (%)','gate',single),
):
    labels = ['->'.join(f'q{q}' for q in row) for row in rows]
    axis.barh(labels, [gate_rows.get((kind, row),0) for row in rows], color='purple')
    axis.set_title(title, loc='right')
return fig
""",
}
OUTLINE_HISTOGRAM = (
    ALTERNATIVE[28]
    .replace("color='orange'", "facecolor='none', edgecolor='black', linewidth=2")
    .replace("color='navy'", "facecolor='none', edgecolor='navy', linewidth=2")
    .replace("ax.legend()", "ax.set_facecolor('none')\nfig.legend(loc='upper center')")
)
WRONG = [
    (
        28,
        """from qiskit.visualization import plot_histogram
counts = {'00': 500, '11': 500}
return plot_histogram([counts, counts], legend=['phi_plus','phi_minus'])
""",
        "histogram probabilities",
        2,
    ),
    (
        28,
        ALTERNATIVE[28].replace("ax.legend()", "ax.set_ylim(0,.1)\nax.legend()"),
        "visible histogram",
        1,
    ),
    (28, ALTERNATIVE[28].replace("x + .18", "x - .18"), "bars overlap", 1),
    (
        28,
        ALTERNATIVE[28].replace(
            "ax.legend()", "ax.legend(ax.containers[::-1], ['phi_minus','phi_plus'])"
        ),
        "legend identifies the wrong",
        1,
    ),
    (
        28,
        ALTERNATIVE[28].replace("ax.legend()", "ax.legend(bbox_to_anchor=(2, 2))"),
        "histogram legend",
        1,
    ),
    (29, "return plt.figure()", "circuit and figure", 1),
    # v2 read these incomplete index maps without a guard and raised TypeError.
    (
        29,
        ALTERNATIVE[29].replace(
            "return compiled, fig",
            "from qiskit.transpiler import TranspileLayout\n"
            "old = compiled.layout\n"
            "compiled._layout = TranspileLayout(old.initial_layout, old.input_qubit_mapping)\n"
            "return compiled, fig",
        ),
        "Invalid returned transpile layout",
        1,
    ),
    (
        29,
        ALTERNATIVE[29].replace("initial_layout=list(physical)", "initial_layout=[0,1]"),
        "logical placement",
        2,
    ),
    (
        29,
        ALTERNATIVE[29].replace(
            "return compiled, fig", "ax.lines[0].remove()\nreturn compiled, fig"
        ),
        "device edges",
        1,
    ),
    (
        29,
        ALTERNATIVE[29].replace(
            "return compiled, fig", "ax.lines[0].set_drawstyle('steps-post')\nreturn compiled, fig"
        ),
        "device edges",
        1,
    ),
    (
        29,
        ALTERNATIVE[29].replace(
            "return compiled, fig", "compiled.rz(1.0, 4)\nreturn compiled, fig"
        ),
        "physical Bell circuit action",
        1,
    ),
    (30, "return plt.subplots(1, 2)[0]", "3D density panels", 1),
    (30, ALTERNATIVE[30].replace("np.exp(1j * phase)", "1"), "density matrix", 2),
    (
        30,
        ALTERNATIVE[30].replace("(rho.imag,'Imaginary')", "(rho.imag.T,'Imaginary')"),
        "density matrix",
        2,
    ),
    (32, "return 4.0", "four real expectations", 1),
    (32, "return (1.0, 1.0, -1.0, 1.0)", "individual Pauli expectation", 2),
    (
        123,
        "fig, _ = plt.subplots(1,5)\nfig.suptitle('fake_belem Error Map')\nreturn fig",
        "calibration panels",
        1,
    ),
    (123, ALTERNATIVE[123].replace("gate_rows.get((kind, row),0)", "0"), "calibration value", 1),
    (123, ALTERNATIVE[123].replace("[backend_name]()", "['fake_belem']()"), "device title", 2),
    (
        123,
        ALTERNATIVE[123].replace(
            "fig.suptitle(device.name + ' Error Map')",
            "fig.suptitle(device.name + ' Error Map', y=3)",
        ),
        "device title",
        1,
    ),
]
CALLS = {28: 4, 29: 9, 30: 4, 32: 6, 123: 3}


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGUMENTS[number]}):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-bell-visualization>", "exec"), scope)
    return scope[entry]


@pytest.fixture(scope="module", autouse=True)
def plotting_runtime():
    matplotlib = pytest.importorskip("matplotlib")
    pytest.importorskip("qiskit_ibm_runtime")
    matplotlib.use("Agg")


def test_plot_routes_bind_source_contract_and_requests(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    path = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((path / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Bell and device figures",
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
def test_plot_references_and_alternatives(pinned, number):
    import matplotlib.pyplot as plt

    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    parts = extract(task.canonical_solution, task.public, POLICY)
    assert not parts.error
    try:
        answers = [
            parts.public_prefix + parts.code,
            authored(number, entry, ALTERNATIVE[number]),
        ]
        if number == 28:
            answers.append(authored(number, entry, OUTLINE_HISTOGRAM))
        for answer in answers:
            calls = run_graph_control(task, judge, compile_candidate(answer, entry))
            assert len(calls) == CALLS[number]
    finally:
        plt.close("all")


@pytest.mark.parametrize(("number", "body", "reason", "calls"), WRONG)
def test_plot_rejects_wrong_values_or_visuals(pinned, number, body, reason, calls):
    import matplotlib.pyplot as plt

    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    candidate = compile_candidate(authored(number, entry, body), entry)
    observed = 0

    def count(*args, **kwargs):
        nonlocal observed
        observed += 1
        return candidate(*args, **kwargs)

    try:
        with pytest.raises(AssertionError, match=reason):
            run_graph_control(task, judge, count)
    finally:
        plt.close("all")
    assert observed == calls
