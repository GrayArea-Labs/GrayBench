"""Pinned protected circuit, wire and conditional-action contracts."""

from pathlib import Path
from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

DYNAMIC_MEASUREMENT_RECIPES = {
    "qhe51-teleportation-channel-graph-v1": (51, "quantum_teleportation_circuit", "data"),
    "qhe61-measurement-registers-graph-v1": (
        61,
        "create_quantum_circuit_with_one_qubit_and_measure",
        "",
    ),
    "qhe72-conditional-gate-truth-table-graph-v1": (
        72,
        "gate_if_clbits",
        "circuit, gate, qubits, condition_clbits",
    ),
    "qhe73-x-basis-measurement-graph-v1": (73, "x_measurement", "circuit, qubit, clbit"),
    "qhe88-conditional-measurement-graph-v1": (88, "create_conditional_circuit", ""),
    "qhe88-conditional-measurement-graph-v2": (88, "create_conditional_circuit", ""),
}
# v1 compares the last three decoded items before checking their types. Two
# trailing one-qubit gates compare NumPy matrices, which raises ValueError, and
# the judge scored that as infrastructure_error. v2 checks the types first.
CHECKER_REVISIONS = {
    "qhe88-conditional-measurement-graph-v2": (
        "            assert len(items) >= 4 and items[-3] == items[-1] == Measurement(0, 0), (\n",
        "            assert (\n"
        "                len(items) >= 4\n"
        "                and type(items[-3]) is type(items[-1]) is Measurement\n"
        "                and items[-3] == items[-1] == Measurement(0, 0)\n"
        "            ), (\n",
    ),
}
SOURCE_RECORDS = {
    (51, "normal"): (
        "e421f63999513c23648a1760c5469b22d27066e428250c4425bf0c9e80039246",
        "06461baacd721f80d9e17a7c81e7fabf7b6c5817ddf1752bcf7016c6679c016f",
    ),
    (61, "normal"): (
        "cda386393c6e9860ed8477446a38975dd2bb620592f2f1ecf3f84c915b48b2ba",
        "19ed4a7f5d05880d73573dc4c0efef6389459fb79bc060ca35ee7c905a654c5d",
    ),
    (72, "normal"): (
        "06844ada2a3f6b9175560ba896803f86b41071b3755ee9e436743d7d390ebd9c",
        "2151aadb55fc256c8c6cf8520396c071193681f5c27fbf85709b4f1e3cf0573e",
    ),
    (73, "normal"): (
        "e3fc01698ac4be23a2caec47e9a13159f2583bb934799007bbfee274380aa9cb",
        "263e528a701ab330a1a413598e0584a91fe981083d7df146f14c254f77872c38",
    ),
    (88, "normal"): (
        "038514ba5624544164b7e14b861ad2a6b0b1c341d94ca4862754c6897c08b49d",
        "066091379a98e05b6cd728db78942240dfc7fb3d3ec82f05fecfeec1acee4491",
    ),
    (51, "hard"): (
        "e701b808b246258de84f5514b6e691d1264e07cc79b937a3be3f9d3f56cc950c",
        "897c0c2dcfef9059cf01652f65e8315bf8ecbd433d7d7dea6a39b460b20b34d7",
    ),
    (61, "hard"): (
        "29a9182c6bd755730f8fa8dcb44e55607a59335957178635257f6b19711487ce",
        "312a458df3808965afdc98d812a76c0a9f83393bc5c831bcb99eb0e090f8d525",
    ),
    (72, "hard"): (
        "d6123f602276f9217c7fda8a788babef860c59094a0cfad10d773f9825b44da7",
        "b6943f4bfe36b141f793431dae13099cec6a119a6f347923598c6d892c62ec62",
    ),
    (73, "hard"): (
        "ca6997077e884488379a43f1a09c65201b2269925e3b15039a9ef30678ddf9a6",
        "b6cc464bba02d525a322b2aff9cf509baaf52f7f5f798f5e204f4280f0e3eb3e",
    ),
    (88, "hard"): (
        "e5014d933fefe2202f723ca58bd8ced7028fdc4535385d2c4e0d70b556692287",
        "3a7421fe175fd6a9f50ef0d3625d9fbd28ed9b9427ffb264126d6db97f0b70f3",
    ),
}
CONTRACTS = {
    51: (
        "Given data, a list of up to three finite one-qubit unitary instructions applied "
        "in order to the sender, return a QuantumCircuit with sender qubit 0, ancillary "
        "qubit 1, receiver qubit 2 and three classical bits in that order. Realize "
        "the supplied data as a prefix of operations on the sender before its first "
        "coupling to the ancilla. This prefix may interleave with resource preparation "
        "on the other wires. Before any "
        "measurement, the sender and receiver must never share a gate. The ancilla and "
        "receiver may interact only before any coupling of sender and ancilla. Then measure "
        "qubits 0 and 1 into the same-index classical bits once each in either order. Apply "
        "dynamic IfElseOp corrections with unitary gates on the receiver only, with "
        "classical bit 2 initially zero. For each of the four first measurement outcomes, "
        "the quantum transfer before the final measurement must realize the supplied "
        "one-qubit data operator on the sender's arbitrary initial state, with probability "
        "one quarter and up to a branch-wide phase. Finally measure qubit 2 into bit 2."
    ),
    61: (
        "Return a QuantumCircuit with exactly one one-bit QuantumRegister and one one-bit "
        "ClassicalRegister. The only circuit instruction is a measurement of qubit 0 "
        "into classical bit 0. Register names can vary."
    ),
    72: (
        "Mutate the supplied circuit in place and return None. Preserve its registers, "
        "global phase and existing instruction prefix. There are one to four qubits and "
        "one to five classical bits. The gate is a numeric unitary Gate and qubits lists "
        "its ordered operand indices. Append operations whose full action on all wires "
        "is that gate if every listed classical bit is 1 and identity otherwise, up to one "
        "phase per assignment. The classical bits must remain unchanged. Use IfElseOp for "
        "a nonempty set of controls. With an empty list apply the gate unconditionally. "
        "Conditions may read classical bits in their containing circuit block. Nested "
        "conditionals and equivalent unitary decompositions are allowed."
    ),
    73: (
        "Mutate the supplied circuit in place and return None. Preserve its registers, "
        "global phase and existing instruction prefix. Its qubit index and classical bit "
        "index may belong to different registers, with one to four qubits and one to "
        "four classical bits. Append unitary basis rotation gates on the selected qubit "
        "only, followed by one measurement into the given classical bit. Outcome 0 must "
        "have the positive X-eigenstate projector and outcome 1 the negative projector. "
        "Equivalent rotations and row phases are permitted."
    ),
    88: (
        "Return a QuantumCircuit with one qubit and one classical bit. Apply the full "
        "Hadamard action on the qubit, then measure it into classical bit 0. Use one "
        "top-level IfElseOp to apply Z for bit value 1 and X for bit value 0. Compare "
        "the complete unitary action of each branch up to global phase. End with a "
        "second measurement into the same bit. Equivalent conditions, branch polarity "
        "and gate decompositions are permitted."
    ),
}
COMMON = (
    " Use graph-supported Qiskit 2.4.2 values, finite numeric matrices, and "
    "register-backed bits. Measurements must be top-level. Apart from the exact "
    "single-instruction task, barriers and overall phases may be omitted from "
    "action comparisons. Comparison uses absolute tolerance 1e-10 with zero relative "
    "tolerance. The judge expands definitions without a direct matrix and conditional "
    "blocks to depth eight and visits at most 256 instructions. Conditions can use "
    "bit or register equality, Boolean or unsigned integer literals, casts, bit indexing, "
    "Boolean and bitwise operators, and comparisons. Each expression is bounded by "
    "128 nodes and 64-bit unsigned integers. The graph message, state and cumulative "
    "output limits are each 16 MiB, with depth 128, up to 100,000 nodes and edges, "
    "and 512 KiB each for array and matrix storage."
)
REFERENCES = {
    51: """qc = QuantumCircuit(3, 3)
for gate in data:
    qc.append(gate, [0])
qc.h(1)
qc.cx(1, 2)
qc.cx(0, 1)
qc.h(0)
qc.measure([0, 1], [0, 1])
with qc.if_test((qc.clbits[1], 1)):
    qc.x(2)
with qc.if_test((qc.clbits[0], 1)):
    qc.z(2)
qc.measure(2, 2)
return qc
""",
    61: """from qiskit import ClassicalRegister, QuantumRegister
q = QuantumRegister(1, 'q')
c = ClassicalRegister(1, 'c')
qc = QuantumCircuit(q, c)
qc.measure(q[0], c[0])
return qc
""",
    72: """from contextlib import ExitStack
with ExitStack() as contexts:
    for bit in condition_clbits:
        contexts.enter_context(circuit.if_test((circuit.clbits[bit], 1)))
    circuit.append(gate, qubits)
""",
    73: """circuit.h(qubit)
circuit.measure(qubit, clbit)
""",
    88: """qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
with qc.if_test((qc.clbits[0], 1)) as otherwise:
    qc.z(0)
with otherwise:
    qc.x(0)
qc.measure(0, 0)
return qc
""",
}


def revised_task(task, recipe):
    number, entry, args = DYNAMIC_MEASUREMENT_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"from qiskit import QuantumCircuit\ndef {entry}({args}):\n"
    requirement = CONTRACTS[number] + COMMON
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({args}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("dynamic_measurement_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nDYNAMIC_TASK = {number}\n"
    if recipe in CHECKER_REVISIONS:
        old, new = CHECKER_REVISIONS[recipe]
        if checker.count(old) != 1:
            raise ValueError("Dynamic measurement checker revision no longer applies")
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
    raise ValueError("Expected the exact pinned dynamic circuit task or its exact revision")


class DynamicMeasurementJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = DYNAMIC_MEASUREMENT_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Dynamic measurement checks require their frozen graph limits")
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
            raise ValueError("Revise the dynamic circuit task before generation and judgment")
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
