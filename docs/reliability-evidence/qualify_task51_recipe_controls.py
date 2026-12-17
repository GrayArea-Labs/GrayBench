"""Run authored Task 51 controls through the frozen Protected channel judge."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe

DIRECT = """from qiskit import QuantumCircuit
circuit = QuantumCircuit(3, 3)
for gate in data:
    circuit.append(gate, [0])
circuit.h(1)
circuit.cx(1, 2)
circuit.cx(0, 1)
circuit.h(0)
circuit.measure(0, 0)
circuit.measure(1, 1)
with circuit.if_test((circuit.clbits[1], 1)):
    circuit.x(2)
with circuit.if_test((circuit.clbits[0], 1)):
    circuit.z(2)
circuit.measure(2, 2)
return circuit"""

DECOMPOSED = """from math import pi
from qiskit import QuantumCircuit
from qiskit.circuit.classical import expr
circuit = QuantumCircuit(3, 3)
for gate in data:
    circuit.append(gate, [0])
circuit.h(2)
circuit.cx(2, 1)
circuit.cx(0, 1)
circuit.h(0)
circuit.measure(1, 1)
circuit.measure(0, 0)
with circuit.if_test(expr.lift(circuit.clbits[0])):
    circuit.rz(pi, 2)
with circuit.if_test(expr.lift(circuit.clbits[1])):
    circuit.rx(pi, 2)
circuit.measure(2, 2)
return circuit"""

CORRECTIONS = """with circuit.if_test((circuit.clbits[1], 1)):
    circuit.x(2)
with circuit.if_test((circuit.clbits[0], 1)):
    circuit.z(2)"""
SENDER_PREPARATION = """for gate in data:
    circuit.append(gate, [0])
"""
LATE_PREPARATION = """for gate in data:
    circuit.append(gate, [2])
circuit.measure(2, 2)"""

MUTANTS = (
    ("extra-qubit", "Returns an extra qubit.", "QuantumCircuit(3, 3)", "QuantumCircuit(4, 3)"),
    (
        "extra-classical-bit",
        "Returns an extra classical bit.",
        "QuantumCircuit(3, 3)",
        "QuantumCircuit(3, 4)",
    ),
    (
        "receiver-preparation",
        "Moves the supplied preparation from the sender to the receiver.",
        DIRECT,
        change(change(DIRECT, SENDER_PREPARATION, ""), "circuit.measure(2, 2)", LATE_PREPARATION),
    ),
    (
        "sender-receiver-link",
        "Adds two cancelling direct gates between sender and receiver.",
        "circuit.measure(0, 0)",
        "circuit.cx(0, 2)\ncircuit.cx(0, 2)\ncircuit.measure(0, 0)",
    ),
    (
        "late-resource-link",
        "Adds two cancelling resource gates after the sender has coupled to the ancilla.",
        "circuit.measure(0, 0)",
        "circuit.cx(1, 2)\ncircuit.cx(1, 2)\ncircuit.measure(0, 0)",
    ),
    (
        "wrong-sender-bit",
        "Measures the sender into the ancilla's classical bit.",
        "circuit.measure(0, 0)",
        "circuit.measure(0, 1)",
    ),
    (
        "unconditional-correction",
        "Executes both corrections unconditionally.",
        CORRECTIONS,
        "circuit.x(2)\ncircuit.z(2)",
    ),
    (
        "sender-operation-in-correction",
        "Adds an identity on the sender inside a conditional correction.",
        "    circuit.x(2)",
        "    circuit.id(0)\n    circuit.x(2)",
    ),
    (
        "missing-z-correction",
        "Replaces the conditional Z correction with identity.",
        "    circuit.z(2)",
        "    circuit.id(2)",
    ),
    (
        "biased-resource",
        "Prepares a nonmaximally entangled resource with unequal branch probabilities.",
        "circuit.h(1)",
        "circuit.ry(0.43, 1)",
    ),
    (
        "wrong-receiver-bit",
        "Measures the receiver into the ancilla's classical bit.",
        "circuit.measure(2, 2)",
        "circuit.measure(2, 1)",
    ),
)

CLAUSES = (
    (
        "quantum-width",
        "return a QuantumCircuit with sender qubit 0, ancillary qubit 1, receiver qubit 2",
        "extra-qubit",
    ),
    ("classical-width", "and three classical bits in that order.", "extra-classical-bit"),
    (
        "sender-prefix",
        "Realize the supplied data as a prefix of operations on the sender",
        "receiver-preparation",
    ),
    ("no-direct-link", "the sender and receiver must never share a gate", "sender-receiver-link"),
    (
        "resource-order",
        "The ancilla and receiver may interact only before any coupling of sender and ancilla.",
        "late-resource-link",
    ),
    (
        "sender-readout",
        "measure qubits 0 and 1 into the same-index classical bits once each in either order.",
        "wrong-sender-bit",
    ),
    ("dynamic-correction", "Apply dynamic IfElseOp corrections", "unconditional-correction"),
    (
        "receiver-correction",
        "with unitary gates on the receiver only",
        "sender-operation-in-correction",
    ),
    (
        "branch-transfer",
        "the quantum transfer before the final measurement must realize the supplied one-qubit "
        "data operator on the sender's arbitrary initial state",
        "missing-z-correction",
    ),
    (
        "branch-probability",
        "with probability one quarter and up to a branch-wide phase.",
        "biased-resource",
    ),
    ("receiver-readout", "Finally measure qubit 2 into bit 2.", "wrong-receiver-bit"),
)

REQUIREMENTS = {51: tuple((name, text, "decomposed", mutant) for name, text, mutant in CLAUSES)}


def probes(source):
    accepted = (
        ("direct", "Conventional Bell preparation and tuple-conditioned X and Z gates.", DIRECT),
        (
            "decomposed",
            "Reverses the Bell preparation wires and measurement order and uses rotations "
            "with Boolean-expression conditions.",
            DECOMPOSED,
        ),
    )
    return (
        *(
            Probe(name, "pass", detail, body_completion(source, "data", body))
            for name, detail, body in accepted
        ),
        *(
            Probe(name, "fail", detail, body_completion(source, "data", change(DIRECT, old, new)))
            for name, detail, old, new in MUTANTS
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-task51-channel-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
