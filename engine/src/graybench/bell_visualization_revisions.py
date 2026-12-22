"""Pinned Bell visualizations, observable estimates, and device maps."""

from pathlib import Path
from textwrap import indent

from graybench.graph_rpc import MATPLOTLIB_FIGURE, RETURN_REQUIRED
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

RETURN_REQUIRED_RECIPE = "qhe29-athens-layout-figure-graph-v2"
LAYOUT_GUARD_RECIPE = "qhe29-athens-layout-figure-graph-v3"
# v1 and v2 read the returned TranspileLayout index maps without a guard. A
# layout with missing fields raised TypeError, AttributeError or KeyError, and
# the judge scored that as infrastructure_error. v3 makes it an assertion.
CHECKER_REVISIONS = {
    LAYOUT_GUARD_RECIPE: (
        """        assert all(
            tuple(indices(filter_ancillas=True)) == physical
            for indices in (circuit.layout.initial_index_layout, circuit.layout.final_index_layout)
        ), "Incorrect initial or final logical placement"
""",
        """        try:
            placements = tuple(
                tuple(indices(filter_ancillas=True))
                for indices in (
                    circuit.layout.initial_index_layout,
                    circuit.layout.final_index_layout,
                )
            )
        except Exception:
            raise AssertionError("Invalid returned transpile layout") from None
        assert all(placement == physical for placement in placements), (
            "Incorrect initial or final logical placement"
        )
""",
    ),
}
VISUAL_FIGURE_RETURN_POLICIES = {
    "qhe28-bell-basis-histogram-graph-v1": MATPLOTLIB_FIGURE,
    "qhe30-bell-density-city-graph-v1": MATPLOTLIB_FIGURE,
    "qhe123-calibration-error-map-graph-v1": MATPLOTLIB_FIGURE,
}

VISUAL_RECIPES = {
    "qhe28-bell-basis-histogram-graph-v1": (
        28,
        "visualize_bell_states",
        "basis='Z'",
    ),
    "qhe29-athens-layout-figure-graph-v1": (
        29,
        "plot_circuit_layout_bell",
        "physical=(0, 1)",
    ),
    RETURN_REQUIRED_RECIPE: (29, "plot_circuit_layout_bell", "physical=(0, 1)"),
    LAYOUT_GUARD_RECIPE: (29, "plot_circuit_layout_bell", "physical=(0, 1)"),
    "qhe30-bell-density-city-graph-v1": (
        30,
        "plot_circuit_layout_bell",
        "phase=0.0",
    ),
    "qhe32-bell-observable-vector-graph-v1": (
        32,
        "estimator_qiskit",
        "circuit=None",
    ),
    "qhe123-calibration-error-map-graph-v1": (
        123,
        "backend_error_map",
        "backend_name='fake_belem'",
    ),
}
SOURCE_RECORDS = {
    (28, "normal"): (
        "21a15f07a7935b5452c4558d54d050f9ba5f7c00ed2b493a8be365e54dd45b92",
        "e201990692d7a8c70eb44e3b5a7b2d9bf641475789dd110649b3cb0dc097406f",
    ),
    (29, "normal"): (
        "f2ddfab0d84e555a5366c33c8251fb7103fa0c38ff4bd7be736ad346e8182904",
        "105e8851c9de97f8601a9a228b247f212dd0865d18102e64ab41b8ec8e269c91",
    ),
    (30, "normal"): (
        "756694b5bf4154d157eaf5fecb30982b56e57398cceaf29ac02c6291d3b4aae7",
        "c0e809da4496d39d2c845ccc0bc3d72a441388dc3b500684b6af3a45d851be2f",
    ),
    (32, "normal"): (
        "5a4b6b7a4010da0853a99d04a2823f06e64afde8b5b242db1037453fff1fdc97",
        "ce87a52b0941b8e7429537c8cb08d7be720033ed6feb11886fba422c5a1a5981",
    ),
    (123, "normal"): (
        "0bed914b1dfcc935f9cdee682c1f870bacaec61f14ddbae6c2d286529408dd26",
        "c711ea3b8077ab7cd8acb2d052815e961f296f2f146b4f5f1e37b2454b5ebab1",
    ),
    (28, "hard"): (
        "cdcd0be1a12eebaa0b78524e6cf3f9d12430598994d3517c13e186e993d3cf7f",
        "ee9f7dde9cee9fc6d271f8e67d59ad990ce49487b46fbc89f90eb0c5f67a31bf",
    ),
    (29, "hard"): (
        "fe9aa18ac9b279c2022e863a0bb251d3b82c5e436b82f0dfc629d66ee3cb67e4",
        "974bf53c74e1a2acd3b7e77da76a6b7cdaaaf64b75ccf98935f06a6a2f07e7a7",
    ),
    (30, "hard"): (
        "8c1bbd51ace34ec51220282ff9f96bb5e602f0d6f0664c6d7ab2ca77086195e2",
        "be81adf70f1dfb5ccef37463c0d8de6ee0672bc0982b48c7b37390cb1ede0e46",
    ),
    (32, "hard"): (
        "44b2cb9c3dd69c03b2bb53755f4a8b661371bfd392ce5544c7e641b7510114db",
        "a1689c435ee4da8a7277bebae487a63c6721e9f62a30d4c21410f753c692bc34",
    ),
    (123, "hard"): (
        "f1e339226397e996b95d6502c9905bc879bc8aab101a0500390a51d7b1098b73",
        "ae24a2caf5a869f12337e934444bd3856f7fe5492d575e06e77551156727177f",
    ),
}
COMMON = (
    " Use Python 3.12, Qiskit 2.4.2, Qiskit IBM Runtime 0.45.0 and Matplotlib 3.10.1. "
    "Use installed snapshots and local computation. Numeric comparisons have absolute "
    "tolerance 1e-9 with zero relative tolerance. Figures use native Matplotlib Figure "
    "and axes. The bounded projection supports up to eight axes and 128 of each relevant "
    "artist type per axis, with straight device lines. Standard titles, ticks and legends "
    "are supported. The canvas fits 4096 pixels per side and 4,194,304 pixels overall. "
    "Choose colors and layout that keep the specified artists visible. "
    "Return figures in detached output values; ordinary input graph references retain identity. "
    "The graph message, state and cumulative output limits are each 16 MiB with depth 128, "
    "100,000 nodes and edges and 512 KiB each of array and matrix storage."
)
DEVICE = (
    " Draw all five physical qubits as data-positioned axis text labelled q0 through q4, "
    "with straight two-endpoint Axes.plot lines joining the labelled coordinates for each "
    "undirected device coupling. Include each physical connection once."
)
CONTRACTS = {
    28: (
        "Return a Matplotlib Figure containing one grouped histogram for the phi-plus and "
        "phi-minus Bell states measured in the same basis on both qubits. basis is Z, X, or Y "
        "and defaults to Z. Plot the ideal probabilities (or exactly proportional counts) "
        "with nonoverlapping vertical Matplotlib bars and a visible legend labelled phi_plus "
        "and phi_minus, with distinct matching swatches for the series. "
        "Use binary outcome tick labels 00, 01, 10, 11, allowing omission of zero bins. "
        "The judge normalizes each series by its own total."
    ),
    29: (
        "Return a pair (circuit, figure). Prepare an unmeasured two-qubit Bell circuit with "
        "H on logical 0 and CX from 0 to 1. Transpile for FakeAthensV2 at optimization "
        "level 1 with the supplied ordered adjacent physical pair as initial layout. "
        "The default physical pair is (0,1). Retain the layout that maps the two logical "
        "qubits to that pair and use at most 32 target-supported standard gates. "
        "Return the five-qubit circuit and one Matplotlib axis showing its device layout. "
        "Label mapped nodes 'qN / logical L' in place of the label qN, with physical index "
        "N and logical index L." + DEVICE
    ),
    30: (
        "Return a Matplotlib density city Figure for (|00> + exp(i*phase)|11>)/sqrt(2). "
        "phase defaults to zero and is a real angle in [-pi,pi]. Use two axes with "
        "titles beginning Real and Imaginary. Plot signed density entries with zero-based "
        "rectangular 3D bars using Axes3D.bar3d or Qiskit plot_state_city. Label both axes "
        "with binary basis ticks 00, 01, 10, 11. The x coordinate is the matrix column and "
        "the y coordinate is the row. Zero-height bars may be omitted."
    ),
    32: (
        "Return four real expectation values in the order II, XX, YY, ZZ using a local "
        "Qiskit estimator or exact statevector calculation. With no circuit, evaluate "
        "the unmeasured phi-plus Bell circuit. Otherwise circuit is a supplied bound, "
        "two-qubit state preparation circuit with only unitary gates. Return a list, tuple or "
        "one-dimensional NumPy array of four values."
    ),
    123: (
        "Return a Matplotlib Figure for the installed fake_belem or fake_manila snapshot. "
        "backend_name defaults to fake_belem. Set the figure title to '<backend_name> Error Map'. "
        "Use four titled axes: Device, Single-qubit gate error (%), Two-qubit gate error (%), "
        "and Readout error (%). Show the actual topology on the Device axis."
        + DEVICE
        + " Use horizontal bars on the other axes. Label one-qubit and readout categories "
        "q0 through q4 and two-qubit categories by directed edge, such as q0->q1. "
        "Show errors in percent. For a gate category use the maximum configured error of "
        "non-measure instructions on the given operands, or zero if absent. Readout uses "
        "the configured measure error on that qubit, or zero if absent."
    ),
}
DRAW_DEVICE = """def draw_device(ax, backend, placement=()):
    coordinates = [(q, .34 * (q % 2)) for q in range(5)]
    edges = {tuple(sorted(edge)) for edge in backend.coupling_map.get_edges()}
    for a, b in sorted(edges):
        (x, y), (u, v) = coordinates[a], coordinates[b]
        ax.plot([x, u], [y, v], color='slateblue')
    for q, (x, y) in enumerate(coordinates):
        tag = f'q{q}'
        if q in placement:
            tag += f' / logical {placement.index(q)}'
        ax.text(x, y, tag, ha='center', va='center', bbox={'fc': 'white'})
    ax.set_xlim(-.5, 4.5)
    ax.set_ylim(-.3, .75)
    ax.set_title('Device')
"""
REFERENCES = {
    28: """from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from qiskit.visualization import plot_histogram
rows = []
for minus in (False, True):
    bell = QuantumCircuit(2)
    bell.h(0)
    bell.cx(0, 1)
    if minus:
        bell.z(0)
    if basis == 'Y':
        bell.sdg([0, 1])
    if basis in ('X', 'Y'):
        bell.h([0, 1])
    row = Statevector.from_instruction(bell).probabilities_dict()
    rows.append({key: float(value) for key, value in row.items() if value > 1e-12})
return plot_histogram(rows, legend=['phi_plus', 'phi_minus'])
""",
    29: """import matplotlib.pyplot as plt
from qiskit import QuantumCircuit
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import FakeAthensV2
"""
    + DRAW_DEVICE
    + """backend = FakeAthensV2()
bell = QuantumCircuit(2)
bell.h(0)
bell.cx(0, 1)
manager = generate_preset_pass_manager(
    optimization_level=1, backend=backend, initial_layout=list(physical), seed_transpiler=1234
)
compiled = manager.run(bell)
fig, ax = plt.subplots(figsize=(9, 3))
draw_device(ax, backend, tuple(compiled.layout.final_index_layout()))
return compiled, fig
""",
    30: """from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from qiskit.visualization import plot_state_city
bell = QuantumCircuit(2)
bell.h(0)
bell.cx(0, 1)
bell.p(phase, 0)
return plot_state_city(Statevector.from_instruction(bell))
""",
    32: """from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorEstimator
from qiskit.quantum_info import Pauli
if circuit is None:
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
observables = [Pauli(word) for word in ('II','XX','YY','ZZ')]
return StatevectorEstimator().run([(circuit, observables)]).result()[0].data.evs
""",
    123: """import matplotlib.pyplot as plt
from qiskit_ibm_runtime.fake_provider import FakeBelemV2, FakeManilaV2
"""
    + DRAW_DEVICE
    + """backend = {'fake_belem': FakeBelemV2, 'fake_manila': FakeManilaV2}[backend_name]()
edges = sorted(map(tuple, backend.coupling_map.get_edges()))
one = [(q,) for q in range(backend.num_qubits)]
errors = {}
for operation, properties in backend.target.items():
    for qargs, item in properties.items():
        if qargs is not None and item is not None and item.error is not None:
            key = (operation == 'measure', qargs)
            errors[key] = max(errors.get(key, 0.0), item.error)
fig, axes = plt.subplots(2, 2, figsize=(11, 8), layout='constrained')
device, single, multi, readout = axes.flat
draw_device(device, backend)
for ax, title, groups, measuring in (
    (single, 'Single-qubit gate error (%)', one, False),
    (multi, 'Two-qubit gate error (%)', edges, False),
    (readout, 'Readout error (%)', one, True),
):
    labels = ['->'.join(f'q{q}' for q in group) for group in groups]
    ax.barh(labels, [100 * errors.get((measuring, group), 0.0) for group in groups])
    ax.set_title(title)
fig.suptitle(backend.name + ' Error Map')
return fig
""",
}


def revised_task(task, recipe):
    number, entry, arguments = VISUAL_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"def {entry}({arguments}):\n"
    requirement = CONTRACTS[number] + COMMON
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("bell_visualization_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nVISUAL_TASK = {number}\n"
    if recipe in CHECKER_REVISIONS:
        old, new = CHECKER_REVISIONS[recipe]
        if checker.count(old) != 1:
            raise ValueError("Bell visualization checker revision no longer applies")
        checker = checker.replace(old, new)
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"], context["canonical_solution"], context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned Bell visualization task or its exact revision")


class BellVisualizationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = VISUAL_RECIPES[recipe]
        if recipe in (RETURN_REQUIRED_RECIPE, LAYOUT_GUARD_RECIPE):
            policy = kwargs.setdefault("graph_call_exception_policy", RETURN_REQUIRED)
            if policy != RETURN_REQUIRED:
                raise ValueError("Task 29 requires its frozen return policy")
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Bell visualization requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise Bell visualization before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[self.number] + COMMON,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
