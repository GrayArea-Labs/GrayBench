"""Pinned circuit synthesis and fidelity evaluation recipes."""

from pathlib import Path
from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

SYNTHESIS_RECIPES = {
    "qhe9-efficient-su2-layers-graph-v1": (9, "create_efficientSU2", ""),
    "qhe77-distribution-state-graph-v1": (77, "circuit_from_probability_dist", "probability_dist"),
    "qhe86-linear-block-action-graph-v1": (86, "collect_linear_blocks_with_and_without_limit", ""),
    "qhe112-ordered-pauli-evolution-graph-v1": (
        112,
        "create_product_formula_circuit",
        "pauli_strings, times, reps",
    ),
    "qhe112-ordered-pauli-evolution-graph-v2": (
        112,
        "create_product_formula_circuit",
        "pauli_strings, times, reps",
    ),
    "qhe119-ripple-carry-action-graph-v1": (
        119,
        "create_ripple_carry_adder_circuit",
        "num_state_qubits, kind",
    ),
    "qhe126-phase-fidelity-graph-v1": (
        126,
        "calculate_phase_difference_fidelity",
        "phase, relative_phase",
    ),
}
SOURCE_RECORDS = {
    (9, "normal"): (
        "ce95c59b393ebe9e6f4c6d819c41f57c57933fc6b1202afa967dabfcb4bc5733",
        "726d5fedbbe4882222ce3144655377f7d6e39b846852fee4f50d45cffd2b1e2c",
    ),
    (77, "normal"): (
        "415cfbd2e57fc3571576c1fe0bebf63f7b3d13c11cf98ca76d0cba51f2dcf062",
        "f67d66bd138d8a8890d67f57fd7e40b9d5f8ca65a0bb456f88e64f15fe0fcfa3",
    ),
    (86, "normal"): (
        "8abab5cfbc30f7b754c82ac153ea93b71daa0bdc936984c8d77df3f14210fca7",
        "afbdbd80e8710a71b11d2fce55a4f6347a1eaa13684c419f08c94e3bf36e664c",
    ),
    (112, "normal"): (
        "679d5ef30a55bf8bc202bea09f30e0c1f10ffaaff7599c29e2807bf2c4733f81",
        "221fd5a6aca04ae300b3f6db22dd4fbf1d833c33a6a8decbe3fad0aced7e7897",
    ),
    (119, "normal"): (
        "e8baecd81ac8f59bccc68fef255586961cd8c9fe9cf37599fe12c355db483780",
        "dc760e432d6c7d71090c511dd9f3c70404df697f4e6df8dfe2040ddf7a9f4a61",
    ),
    (126, "normal"): (
        "2cfcbd6290cda94f1cb6e9186df0202bf5f9c9d7565a90354f6ea18d0a736751",
        "22411136b3cadd9facba64b9e977bfe25fa025adea8c2eee54857b793af2dcb1",
    ),
    (9, "hard"): (
        "3d497d874a87ed0ad4d2a06b88481f164dc6086fa71d412f9581d4fc0944a974",
        "6289e18afba824ec468db306b763b47def0c96369b9655abf505b0bfd9fdadbd",
    ),
    (77, "hard"): (
        "8753e2dbc705be601fac9649d84cc88a32e2cfe861cb2c32e8e71ab96d239a12",
        "7ff67f427a47566c10218882386937c5b5cbfe30c25c9fbf833f618434100e22",
    ),
    (86, "hard"): (
        "da387968c290a09b17556e54395370d11858dd7fc9ed61acf3c32bebd957b7f3",
        "39af9c522d09590b3b7679ffa10a9dd5c7aeeaa78c84a285de611514bd75c18a",
    ),
    (112, "hard"): (
        "92b91c0694bec7def1926d4e0b529e9c7068fc02ee8eb41cce434804e1031c95",
        "daf30c5e43e3445aa8bc0a14feaa9463cd298046ceea2b9cbe5124dcc83fb3d5",
    ),
    (119, "hard"): (
        "80548427a92f8377d593ace9a596af3d37a1025644981a1ea991c5476ebcbbfa",
        "e70e9aa4bd179cdd06f405c23553dc601f62bc26ca8966e3f3f04a58716bf1d6",
    ),
    (126, "hard"): (
        "fd16235955d037ae322142adb67e6a44e75c8050d2a783299562cbd42461108e",
        "17e58e0b66d130b6f482991fbb19883be1cdd517d1f547eb1deb8dcac495e6dd",
    ),
}
COMMON = (
    " The runtime is Qiskit 2.4.2. Numeric comparisons have 1e-10 absolute tolerance "
    "and zero relative tolerance. Circuit output uses registered graph data, "
    "including finite native gates, unitary matrices, and bounded gate definitions "
    "with at most 512 instructions and depth 12. The graph message, state and "
    "cumulative output limits are each 16 MiB. Graph depth is 128, with at most "
    "100,000 nodes and edges and 512 KiB each of array and matrix storage."
)
CONTRACTS = {
    9: (
        "Return a three-qubit EfficientSU2 QuantumCircuit with reps=1 and insert_barriers=True. "
        "Use twelve parameters in circuit.parameters order, with arbitrary names. The first layer "
        "has RY(parameters[0:3]) then RZ(parameters[3:6]) on qubits 0, 1, 2 respectively. "
        "The middle layer applies CX(1, 2) then CX(0, 1). The last layer repeats the "
        "rotation pattern with parameters[6:12]. Put a top-level barrier spanning all "
        "three qubits at each of the two layer boundaries, with zero classical bits. The judge "
        "checks each layer across multiple parameter bindings and accepts equivalent "
        "decompositions up to global phase. Return a base QuantumCircuit."
    ),
    77: (
        "Given a nonempty probability_dist dictionary from integer basis indices 0 through 15 "
        "to nonnegative probabilities summing to one, return a preparation QuantumCircuit. "
        "Use the minimum nonzero qubit width that can represent the largest key, including "
        "zero-probability keys. Starting from all-zero qubits, the circuit must produce the "
        "given computational-basis probabilities and zero probability on unlisted states. "
        "Basis index bit i refers to qubit i. Phases are unrestricted. Use bound unitary gates "
        "or top-level whole-register Qiskit Initialize with a reset of all wires before "
        "preparation and consistent native and decomposed state preparation. Either omit readout "
        "or measure each qubit i into classical bit i once, after "
        "all preparation operations. Classical width can be zero or equal to qubit width."
    ),
    86: (
        "Create a five-qubit circuit with H(0) and then CX(0,1), CX(1,2), CX(2,3), CX(3,4). "
        "Return a pair (full, limited) of QuantumCircuits with zero classical bits and the "
        "same complete unitary action up to global phase. The unrestricted collection has one "
        "top-level LinearFunction on qubits (0,1,2,3,4) representing the four CXs. "
        "The width-three collection has two top-level LinearFunctions on (0,1,2) then (2,3,4), "
        "each representing its two CXs. Qiskit's PassManager and CollectLinearFunctions implement "
        "these collections. Equivalent construction of the same blocks is accepted."
    ),
    112: (
        "Return a bound QuantumCircuit implementing ordered Lie-Trotter evolution for the "
        "given pauli_strings, times and reps. The nonempty lists have equal length at most four. "
        "Each Pauli label has the same width, one to four, using I, X, Y and Z in Qiskit order, "
        "with the rightmost letter acting on qubit zero. Times are finite real numbers in "
        "[-3, 3] and reps is an integer from one to four. For each pair apply exp(-i*time*P) "
        "in list order, splitting each single-term evolution into reps steps if desired. "
        "Return that width with zero classical bits. Preserve the entire unitary including "
        "global phase. Use synthesized circuits or equivalent supported gates."
    ),
    119: (
        "Return a QuantumCircuit implementing CDKM ripple-carry addition for num_state_qubits "
        "from one to three and kind full, half, or fixed. The ordered wires are the carry-in "
        "for full only, the two input registers A then B (each least-significant qubit first), "
        "the carry-out for full and half, and a helper for half and fixed. Replace B with "
        "the low bits of A+B+carry_in, XOR the high bit into carry-out when present, and "
        "preserve the other inputs. The helper starts at zero and must finish at zero. "
        "The judge compares all basis columns in this domain under a single global phase, "
        "so input-dependent phases change correctness. Return a base QuantumCircuit with "
        "zero classical bits, using decomposed or graph-supported gates."
    ),
    126: (
        "Return the real process fidelity between H and exp(i*phase) * "
        "diag(1, exp(i*relative_phase)) @ H. Both phase and relative_phase are finite angles "
        "in radians in [-2*pi, 2*pi]. The first is a global phase, and the second changes the "
        "relative phase after H. Return a finite real scalar. An equivalent analytic formula "
        "is allowed."
    ),
}
# V2 of Task 112 states that PauliEvolutionGate cannot cross the graph (issue 52).
# The checker is unchanged. A returned PauliEvolutionGate fails graph encoding and
# scores unsupported.
SUPPORTED_GATES = "Use synthesized circuits or equivalent supported gates."
assert CONTRACTS[112].endswith(SUPPORTED_GATES)
CONTRACT_REVISIONS = {
    "qhe112-ordered-pauli-evolution-graph-v2": CONTRACTS[112]
    + " PauliEvolutionGate has no graph codec, so a returned circuit that contains a "
    "PauliEvolutionGate scores unsupported. Synthesize each evolution first, for example "
    "with LieTrotter(reps=reps).synthesize(gate), and append the result.",
}


def public_contract(recipe):
    number = SYNTHESIS_RECIPES[recipe][0]
    return CONTRACT_REVISIONS.get(recipe, CONTRACTS[number]) + COMMON


REFERENCES = {
    9: """from qiskit.circuit.library import efficient_su2
return efficient_su2(3, reps=1, insert_barriers=True)
""",
    77: """from math import sqrt
width = max(1, max(probability_dist).bit_length())
circuit = QuantumCircuit(width)
circuit.prepare_state(
    [sqrt(probability_dist.get(index, 0)) for index in range(1 << width)], range(width)
)
return circuit
""",
    86: """from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import CollectLinearFunctions
circuit = QuantumCircuit(5)
circuit.h(0)
for wire in range(4):
    circuit.cx(wire, wire + 1)
return tuple(
    PassManager([CollectLinearFunctions(max_block_width=limit)]).run(circuit)
    for limit in (None, 3)
)
""",
    112: """from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import SparsePauliOp
from qiskit.synthesis import LieTrotter
circuit = QuantumCircuit(len(pauli_strings[0]))
synthesis = LieTrotter(reps=reps)
for label, time in zip(pauli_strings, times, strict=True):
    term = synthesis.synthesize(PauliEvolutionGate(SparsePauliOp(label), time))
    circuit.append(term.to_gate(), range(circuit.num_qubits))
return circuit
""",
    119: """from qiskit.circuit.library import CDKMRippleCarryAdder
adder = CDKMRippleCarryAdder(num_state_qubits, kind)
circuit = QuantumCircuit(adder.num_qubits)
circuit.append(adder.to_instruction(), range(adder.num_qubits))
return circuit
""",
    126: """from qiskit.circuit.library import HGate
from qiskit.quantum_info import Operator, process_fidelity
import numpy as np
hadamard = Operator(HGate())
change = np.exp(1j * phase) * np.diag([1, np.exp(1j * relative_phase)])
return float(process_fidelity(hadamard, Operator(change @ hadamard.data)))
""",
}


def revised_task(task, recipe):
    number, entry, arguments = SYNTHESIS_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"from qiskit import QuantumCircuit\ndef {entry}({arguments}):\n"
    requirement = public_contract(recipe)
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("circuit_synthesis_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nSYNTHESIS_TASK = {number}\n"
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
    raise ValueError("Expected the exact pinned circuit synthesis task or its exact revision")


class CircuitSynthesisJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = SYNTHESIS_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Circuit synthesis requires its frozen graph limits")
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
            raise ValueError("Revise circuit synthesis before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": public_contract(self.recipe),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
