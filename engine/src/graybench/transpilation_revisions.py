"""Pinned compilation, layout, scheduling and routing evaluation recipes."""

from pathlib import Path
from textwrap import indent

from graybench.graph_rpc import BACKEND_RANKING_COST, BACKEND_RANKING_NAME, RETURN_REQUIRED
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

RETURN_REQUIRED_RECIPE = "qhe22-auckland-alap-schedule-graph-v2"
# V2 changes only the public classical-width wording for the dud case (issue 52).
REPEATED_OBSERVATION_V2 = "qhe68-repeated-observation-probability-graph-v2"
BACKEND_RANKING_RETURN_POLICIES = {
    "qhe102-verified-backend-instruction-ranking-graph-v1": BACKEND_RANKING_NAME,
    "qhe104-verified-backend-qft-cost-graph-v1": BACKEND_RANKING_COST,
}

TRANSPILATION_RECIPES = {
    "qhe35-seeded-auckland-estimation-graph-v1": (
        35,
        "run_circuit_with_dd_trex",
        "parameters=None",
    ),
    "qhe49-interferometer-operator-graph-v1": (49, "simple_elitzur_vaidman", ""),
    "qhe68-repeated-observation-probability-graph-v1": (
        68,
        "zeno_elitzur_vaidman_bomb_tester",
        "bomb_live, cycles=25",
    ),
    REPEATED_OBSERVATION_V2: (
        68,
        "zeno_elitzur_vaidman_bomb_tester",
        "bomb_live, cycles=25",
    ),
    "qhe16-cairo-physical-compilation-graph-v1": (
        16,
        "transpile_circuit",
        "circuit",
    ),
    "qhe18-sydney-ghz-readout-graph-v1": (
        18,
        "transpile_circuit_noopt",
        "",
    ),
    "qhe19-toronto-ghz-compilation-graph-v1": (
        19,
        "transpile_circuit_maxopt",
        "",
    ),
    "qhe21-oslo-dense-bell-graph-v1": (
        21,
        "transpile_circuit_dense",
        "",
    ),
    "qhe22-auckland-alap-schedule-graph-v1": (
        22,
        "transpile_circuit_alap",
        "circuit=None",
    ),
    RETURN_REQUIRED_RECIPE: (22, "transpile_circuit_alap", "circuit=None"),
    "qhe25-lookahead-logical-routing-graph-v1": (
        25,
        "passmanager_Lookahead",
        "coupling",
    ),
    "qhe102-verified-backend-instruction-ranking-graph-v1": (
        102,
        "backend_with_least_instructions",
        "circuit=None",
    ),
    "qhe104-verified-backend-qft-cost-graph-v1": (
        104,
        "backend_with_highest_complexity",
        "circuit=None",
    ),
}
SOURCE_RECORDS = {
    (35, "normal"): (
        "438fdff82c503c18b071255a10e3e17323dad47f70a91a1825139ca4ecac2276",
        "eb618a36cb4d0bf2206da3b095db2be34b01d672a99aafd5daad4e90e56fc686",
    ),
    (49, "normal"): (
        "c50cc950ba967ac724d894598403df0f427b9580def9b8d1d1f08ce2f9861295",
        "1d3828fe9f791131e743f11f1d3e1252c1362c62bc72b793c5e56606984ede96",
    ),
    (68, "normal"): (
        "6f1c5233815e025af034e7a403cb31a98de361279206e13f1f4f5aab1a11fc69",
        "c17f5ed8170ede442da2215154670fa31e38d3a6b2abc61cc83db132c54bf2a6",
    ),
    (35, "hard"): (
        "8e30740e1843974f4a9dc7dd1ee6bff3299eb9c7df2f445dad3f689e915850e9",
        "10d5c79bd1f980c02a7c268899711567c6e9e1430fa15db51c1bb077176ca5a1",
    ),
    (49, "hard"): (
        "e9a99ab8866a568884becca05001e46d33aa7da0e5ad3541398e0a47620b130e",
        "1ec64d7d93d3bdc0bcc4be7b7dbb3e6c64216b066756b7c8040acec6905abade",
    ),
    (68, "hard"): (
        "219b143a83a4e2806198be933fa35c9b5bb4751c6a58464625073a79f233090e",
        "b7358218c64f528132e73551cf1ff0ea778283ec71a37deec1f6b463f5b86a9e",
    ),
    (102, "normal"): (
        "8c4a220648300573fe89550b70109848556274132896394ff46b9f24501505a0",
        "ad80132d1f169a34b5305d0960ffd79c2f2f389475d78e3246ae7fae1a4af995",
    ),
    (104, "normal"): (
        "d8a805a98d0a1a522c6ad768a4119d2b649a865431ee5d2558cbc10f736d1313",
        "2407677358859d90fd0c0829b6ed9fd4443ba02e8b06c767b070d7260e938ad8",
    ),
    (102, "hard"): (
        "5165cf1255b02bfa42d0f1e5579bc7267119ae3c90313d492c7e5573164ff755",
        "e7379d645c5612cffbbb561a833352150620339702411e711f74447faa88954c",
    ),
    (104, "hard"): (
        "57c7dd2b17884bf96f175b1d88a7eaa97981d381f6e365f283b8eebc3aaf29b7",
        "02fdb371d836ca798dc40977ba6684ba29b57f1426bff2fa559738ee9a70de7d",
    ),
    (16, "normal"): (
        "c1d5bbc528fec8d87a4e445289fc7bc53063ae59a34b23aa9efd0fbec12c0d10",
        "a096171dc717b31a70e8ff596f442674f055d674b2ff98dff296a6a017838deb",
    ),
    (18, "normal"): (
        "37cce286601234b9ca842bf14e73eacb23b792f11a9df9964663f84ddcd6e7b2",
        "4818e61f8e5d88e2f17b3540a947ff970df1e4c98fc134ad5ee568c999074041",
    ),
    (19, "normal"): (
        "b7a80bc8e3209643abd2c1ed147f67f015d418713313c6856a74aa6d01b24ff5",
        "0d7fb2ab4869d9f7374f8750a4f82de0008d94d7a4065769cca06e3865d016ea",
    ),
    (21, "normal"): (
        "077c042565383deb5f68036e4ca92ea42dadffac2a0f3fb64b53954a63a965bd",
        "8f764b990003162be241ac2fbb06e968d55d861d1a9d20104056f5b615a5fa21",
    ),
    (22, "normal"): (
        "2b25b066e0f3535d6d5a45df9989fc1646056a4fd342e091b5d86c6ff4479c14",
        "99e544a9271730c019391f6f892228d3aec97bb2baa3390a9fdd843218cfaea7",
    ),
    (25, "normal"): (
        "c43b01d19ffc740e6c2fa8b28b96eb08d82188dcb8e12d7e0bdba97bbcbb889a",
        "8e9024a7e62c26d86490652f0381ae2756bdadacc7a3ca6a5ab9ab36739b2caa",
    ),
    (16, "hard"): (
        "77aaaa8940ab84558e1cea61e518123739a01386ce895319531339c3ccd6c6f3",
        "451e1e652f00324c546b6d5f6bd6d8884bd5d5372b4bcdc7820b4e2f0c8624a1",
    ),
    (18, "hard"): (
        "24e570278c3ca4e90bea6812ff08cf5a225232c312feadf062e1589d8fb326a2",
        "0c73c3adf679ceab4fd08a77b0d946edd053de4487a330b706b080d54cdfccc2",
    ),
    (19, "hard"): (
        "113346937d0ecb8acb1717e4a63f06830eec6baecad16704fd018b34a697d29b",
        "1d13f1f99be0bf7c50cb6b74290042992c36700fec40d20f05f813b876aac63b",
    ),
    (21, "hard"): (
        "6cc44147840bc57e371a70c695f209a4a44fbb9cb05ef6d9618486c0583055c7",
        "001a798b5c687408697ebbc61b5993f871b2392453809860125a85169c1ca121",
    ),
    (22, "hard"): (
        "d121a7782fa13b2c79e35a5560410eacbeaf54588e55a90125509209f879fcab",
        "1bd0444b00a9984a5e4e595fb9a2a52905206c3d45dfba4504f309c17aff8f34",
    ),
    (25, "hard"): (
        "cd33899b9f18c35bf534a4c6fcba35e579597440dc5a9649372ed8426a98a658",
        "bfd8156c9226653b41912625294d015607390d6a94ca88b47a2a1b64f4383bca",
    ),
}
GHZ = (
    " Make the logical GHZ circuit with H on logical qubit 0 followed by CX from "
    "logical qubit 0 to each other logical qubit."
)
BELL = " The Bell circuit has H on logical qubit 0 followed by CX from qubit 0 to qubit 1."
COMPILED = (
    " Return a physical QuantumCircuit covering the full backend with a standard "
    "TranspileLayout containing the original input count and both layout permutations. "
    "Retain the logical operation up to global phase and preserve the classical bit count. "
    "Use only standard gates supported by the target on their exact operands. "
    "Keep measurements terminal on their qubits and directed to the original classical "
    "indices. Preserve coherent layout maps, circuit bit order and operation values."
)
CLIFFORD = " Any parameterized native gate must use angles in multiples of pi/2."
RANKING = (
    " When supplied, circuit is a bound QuantumCircuit with two through four qubits, "
    "no classical bits and at most 12 operations. Its gates are standard H, X, RX, RY, "
    "RZ, CP, CX, CZ or SWAP with finite numeric parameters. The input may be empty. "
    "Use seed_transpiler=1234 for every compilation. The second element of the return "
    "pair is a dictionary from each of the three exact backend names to its compiled "
    "QuantumCircuit with at most 4096 instructions per circuit. For supplied circuits, "
    "the input-qubit mapping identifies the supplied logical qubits in order. Each "
    "artifact must match that backend's metric from the pinned preset. Gates must be "
    "unitary. At most nine physical wires may be active, counting "
    "unitary gate wires, initial logical placements and wires moved by routing. "
    "The full mapped operator is compared up to global phase at absolute tolerance "
    "1e-9 and zero relative tolerance."
)
RUNTIME = " Use Python 3.12, Qiskit 2.4.2, Qiskit IBM Runtime 0.45.0 and local computation. "
GRAPH = (
    "Use the registered Qiskit graph interface. "
    "The graph message, state and cumulative output limits are each 16 MiB with depth "
    "128, 100,000 nodes and edges and 512 KiB each of array and matrix storage."
)
CONTRACTS = {
    35: (
        "Use the five-qubit template from "
        "qiskit.circuit.library.efficient_su2(5, reps=2, entanglement='pairwise'). "
        "Compile it with the Qiskit preset for backend=FakeAuckland(), "
        "optimization_level=1 and seed_transpiler=789. Use the backend's full Target "
        "with neither a separate coupling map nor a basis-gates override. "
        "Bind the 30 supplied real parameters in Qiskit ParameterVector order after "
        "compilation. When parameters is omitted, generate them with "
        "numpy.random.default_rng(1234).uniform(-pi, pi, 30). The supplied list uses "
        "values in [-pi, pi]. Use the original last logical qubit, index 4, for the "
        "coefficient-one Z observable and apply the compiled circuit layout to it. "
        "Run the pinned local Qiskit IBM Runtime EstimatorV2 with FakeAuckland as mode, "
        "Qiskit Aer 0.17.0, default_precision=1/64 and simulator.seed_simulator=2718. "
        "Use one PUB with the bound circuit and mapped observable. This condition "
        "measures the local estimator using those options. Preserve the preset's "
        "physical gate order and operands, its gate parameter values within 1e-12, "
        "and the final placement of the observed qubit. Return a triple with "
        "the bound physical QuantumCircuit, equivalent mapped SparsePauliOp of up to 64 "
        "terms, and the expectation as a real scalar or zero-dimensional NumPy array. "
        "The sum of absolute coefficient differences after folding phases into coefficients "
        "and grouping identical unsigned Pauli strings must be at most 1e-12. The seeded "
        "expectation must agree within absolute tolerance 1e-12. "
        "The operator comparison uses at most nine affected "
        "physical wires, including the initial logical placement and any routing "
        "moves. It compares the full logical operation up to global phase, at "
        "absolute tolerance 1e-9." + COMPILED
    ),
    49: (
        "Return the two-qubit unitary QuantumCircuit for the simulated "
        "Elitzur-Vaidman interference circuit. Its logical action is H on qubit 0, "
        "CX with control 0 and target 1, then H on qubit 0. Equivalent gate sequences "
        "are accepted up to global phase across all inputs at absolute tolerance 1e-9 "
        "and zero relative tolerance. Return at most 64 standard unitary "
        "instructions with no classical bits and no measurements."
    ),
    68: (
        "Simulate the one-qubit Elitzur-Vaidman repeated-observation circuit. "
        "Start in zero and apply exactly cycles identical RY(pi/cycles) gates on "
        "qubit 0, where cycles is an integer in [2,50] and defaults to 25. If bomb_live "
        "is True, measure qubit 0 immediately after each rotation into successive "
        "classical bits 0 through cycles-1, then measure it into bit cycles without "
        "an intervening rotation. Use cycles+1 classical bits. If bomb_live is False, "
        "measure only once into classical bit 0 after the final rotation. "
        "Return a pair with the QuantumCircuit and three exact ideal probabilities in a "
        "tuple, list or one-dimensional NumPy array. Use the order "
        "(all-zero observations, final zero with some earlier one or "
        "final one in the rotation-only circuit, final one with repeated observation). "
        "The probabilities are proportions in [0,1], compared at absolute tolerance "
        "1e-10. The RY angles are compared at absolute tolerance 1e-12."
    ),
    16: (
        "Compile circuit for FakeCairoV2 with the optimization level 1 preset. "
        "The input is a QuantumCircuit of two through five qubits with up to three "
        "classical bits, at most 12 operations, and numeric standard H, X, RX, RY, RZ, "
        "CX, CZ, CP or SWAP gates. It may be empty or end with measurements of distinct "
        "qubits into distinct classical bits. At most nine physical wires may be active "
        "in the output, counting wires of unitary gates, the initial logical placement "
        "and any wires moved by routing. Compare the full mapped operator up to global "
        "phase at absolute tolerance 1e-9 and zero relative tolerance." + COMPILED
    ),
    18: (
        "Compile a ten-qubit GHZ circuit for FakeSydneyV2 with the level 0 preset."
        + GHZ
        + " Add a full logical barrier and measure each logical qubit into its own "
        "same-index classical bit. Preserve initial mapping logical i to physical i. "
        "The barrier covers the ten final logical positions before measurement."
        + COMPILED
        + CLIFFORD
    ),
    19: (
        "Compile an eleven-qubit GHZ circuit for FakeTorontoV2 with the level 3 preset."
        + GHZ
        + " End the logical circuit with a single barrier across its eleven final "
        "logical positions. Use a nontrivial initial logical layout and gate depth "
        "below 150. Do not add measurements." + COMPILED + CLIFFORD
    ),
    21: (
        "Compile a two-qubit Bell circuit for FakeOslo with the level 1 preset and "
        "dense layout. The initial logical pair must share a physical connection."
        + BELL
        + COMPILED
        + CLIFFORD
    ),
    22: (
        "Compile a two-qubit Bell circuit for FakeAuckland with the level 1 preset and "
        "as-late-as-possible scheduling when circuit is omitted."
        + BELL
        + " Otherwise compile the supplied bound two- through four-qubit QuantumCircuit, "
        "which contains one through 12 standard H, X, "
        "S, SX, CX, CZ or SWAP gates without classical bits. Return the standard Qiskit "
        "schedule with integer dt duration and instruction start times. For the emitted "
        "gate order, use the shortest feasible total duration, then start each gate at "
        "its latest feasible time. Pad each wire with operations to the schedule "
        "duration using positive integer dt delays. Idle wires may omit padding. "
        "An empty optimized circuit uses zero dt and has no scheduled starts." + COMPILED + CLIFFORD
    ),
    25: (
        "Route a seven-qubit GHZ circuit using LookaheadSwap with coupling supplied as "
        "a list of ordered two-integer physical edges on qubits 0 through 6. Treat the "
        "links as undirected for this routing-only pass. The graph is connected."
        + GHZ
        + " Start from identity placement. Return a seven-qubit QuantumCircuit without "
        "classical bits and at most 128 standard H, CX and SWAP gates. Every CX and SWAP "
        "must use a link. The judge traces emitted SWAPs to infer the final logical "
        "layout and checks the entire logical operator up to global phase. Restoring "
        "the final layout to identity is optional."
    ),
    102: (
        "Compile a phi-plus Bell circuit by default, or use the supplied circuit, "
        "for FakeKyiv, FakeKyoto and FakeAuckland with the level 0 preset."
        + BELL
        + " Return a pair (winner, circuits). winner is the exact name of any backend "
        "with the fewest compiled instructions. Count every emitted gate once." + RANKING + COMPILED
    ),
    104: (
        "Compile the supplied circuit for FakeOsaka, FakeSherbrooke and FakeBrisbane "
        "with the level 3 preset. The default is the circuit returned by "
        "qiskit.synthesis.qft.synth_qft_full(4, do_swaps=True, inverse=False). "
        "Return a pair (maximum, circuits). maximum is the integer "
        "largest total cost among the three. For each two-qubit gate add 5, for each "
        "RZ add 1, and for each other gate add 2." + RANKING + COMPILED
    ),
}
PRESET = """from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import {backend}

return generate_preset_pass_manager(
    optimization_level={level}, backend={backend}(), seed_transpiler=21{options},
).run(circuit)
"""
REF_GHZ = """circuit = QuantumCircuit({width})
circuit.h(0)
circuit.cx(0, range(1, {width}))
"""
REFERENCES = {
    35: """import numpy as np
from qiskit.circuit.library import efficient_su2
from qiskit.quantum_info import SparsePauliOp
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import EstimatorOptions, EstimatorV2
from qiskit_ibm_runtime.fake_provider import FakeAuckland

backend = FakeAuckland()
template = efficient_su2(5, reps=2, entanglement='pairwise')
if parameters is None:
    parameters = np.random.default_rng(1234).uniform(-np.pi, np.pi, template.num_parameters)
compiled = generate_preset_pass_manager(
    optimization_level=1, backend=backend, seed_transpiler=789,
).run(template)
observable = SparsePauliOp.from_list([('ZIIII', 1.0)]).apply_layout(compiled.layout)
bound = compiled.assign_parameters(parameters)
options = EstimatorOptions(default_precision=1/64, simulator={'seed_simulator': 2718})
pub = EstimatorV2(mode=backend, options=options).run([(bound, observable)]).result()[0]
return bound, observable, pub.data.evs.item()
""",
    49: """from qiskit import QuantumCircuit

qc = QuantumCircuit(2)
qc.h(0)
qc.cx(0, 1)
qc.h(0)
return qc
""",
    68: """from math import pi, sin
from qiskit import QuantumCircuit

width = cycles + 1 if bomb_live else 1
qc = QuantumCircuit(1, width)
for i in range(cycles):
    qc.ry(pi/cycles, 0)
    if bomb_live:
        qc.measure(0, i)
qc.measure(0, width - 1)
if not bomb_live:
    return qc, (0.0, 1.0, 0.0)
p = sin(pi/(2*cycles))**2
all_zero = (1-p)**cycles
final_zero = (1+(1-2*p)**cycles)/2
return qc, (all_zero, final_zero-all_zero, 1-final_zero)
""",
    16: PRESET.format(backend="FakeCairoV2", level=1, options=""),
    18: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=10)
        + "circuit.measure_all()\n"
        + PRESET.format(backend="FakeSydneyV2", level=0, options="")
    ),
    19: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=11)
        + "circuit.barrier()\n"
        + PRESET.format(backend="FakeTorontoV2", level=3, options="")
    ),
    21: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=2)
        + PRESET.format(backend="FakeOslo", level=1, options=", layout_method='dense'")
    ),
    22: (
        "from qiskit import QuantumCircuit\n"
        + "if circuit is None:\n"
        + indent(REF_GHZ.format(width=2), "    ")
        + PRESET.format(backend="FakeAuckland", level=1, options=", scheduling_method='alap'")
    ),
    25: (
        """from qiskit import QuantumCircuit
from qiskit.transpiler import CouplingMap, PassManager
from qiskit.transpiler.passes import LookaheadSwap
"""
        + REF_GHZ.format(width=7)
        + "return PassManager(LookaheadSwap(CouplingMap(coupling))).run(circuit)\n"
    ),
    102: (
        """from qiskit import QuantumCircuit
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import FakeAuckland, FakeKyiv, FakeKyoto

if circuit is None:
"""
        + indent(REF_GHZ.format(width=2), "    ")
        + """
circuits = {
    backend.name: generate_preset_pass_manager(
        backend=backend, optimization_level=0, seed_transpiler=1234,
    ).run(circuit)
    for backend in (FakeKyiv(), FakeKyoto(), FakeAuckland())
}
winner = min(circuits, key=lambda name: len(circuits[name].data))
return winner, circuits
"""
    ),
    104: """from qiskit.synthesis.qft import synth_qft_full
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import FakeBrisbane, FakeOsaka, FakeSherbrooke

if circuit is None:
    circuit = synth_qft_full(4)
circuits = {
    backend.name: generate_preset_pass_manager(
        backend=backend, optimization_level=3, seed_transpiler=1234,
    ).run(circuit)
    for backend in (FakeOsaka(), FakeSherbrooke(), FakeBrisbane())
}
costs = [
    sum(
        5 if item.operation.num_qubits == 2 else 1 if item.operation.name == 'rz' else 2
        for item in output.data
    )
    for output in circuits.values()
]
return max(costs), circuits
""",
}


DUD_WIDTH = (
    "Use cycles+1 classical bits. If bomb_live is False, "
    "measure only once into classical bit 0 after the final rotation. "
)
assert DUD_WIDTH in CONTRACTS[68]
CONTRACT_REVISIONS = {
    REPEATED_OBSERVATION_V2: CONTRACTS[68].replace(
        DUD_WIDTH,
        "In that case use exactly cycles+1 classical bits. If bomb_live is False, "
        "use exactly one classical bit and measure qubit 0 into it once, after the "
        "final rotation. ",
    ),
}


def public_contract(number, recipe=None):
    instruction_limit = "" if number in (49, 68, 102, 104) else "Return at most 512 instructions. "
    contract = CONTRACT_REVISIONS.get(recipe, CONTRACTS[number])
    return contract + RUNTIME + instruction_limit + GRAPH


def revised_task(task, recipe):
    number, entry, arguments = TRANSPILATION_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"def {entry}({arguments}):\n"
    requirement = public_contract(number, recipe)
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("transpilation_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nTRANSPILATION_TASK = {number}\n"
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
    raise ValueError("Expected the exact pinned Transpilation task or its exact revision")


class TranspilationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = TRANSPILATION_RECIPES[recipe]
        if recipe == RETURN_REQUIRED_RECIPE:
            policy = kwargs.setdefault("graph_call_exception_policy", RETURN_REQUIRED)
            if policy != RETURN_REQUIRED:
                raise ValueError("Task 22 requires its frozen return policy")
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Transpilation requires its frozen graph limits")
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
            raise ValueError("Revise Transpilation before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": public_contract(self.number, self.recipe),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
