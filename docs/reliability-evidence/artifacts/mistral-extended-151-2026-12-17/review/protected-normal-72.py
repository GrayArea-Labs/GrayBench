import contextlib
from qiskit import QuantumCircuit
from qiskit.circuit import Gate

from qiskit.circuit import IfElseOp, Clbit, Qubit
from qiskit.circuit.library import UnitaryGate
from qiskit.circuit.exceptions import CircuitError

def gate_if_clbits(circuit, gate, qubits, condition_clbits):
    """Mutate the supplied circuit in place and return None. Preserve its registers, global phase and existing instruction prefix. There are one to four qubits and one to five classical bits. The gate is a numeric unitary Gate and qubits lists its ordered operand indices. Append operations whose full action on all wires is that gate if every listed classical bit is 1 and identity otherwise, up to one phase per assignment. The classical bits must remain unchanged. Use IfElseOp for a nonempty set of controls. With an empty list apply the gate unconditionally. Conditions may read classical bits in their containing circuit block. Nested conditionals and equivalent unitary decompositions are allowed. Use graph-supported Qiskit 2.4.2 values, finite numeric matrices, and register-backed bits. Measurements must be top-level. Apart from the exact single-instruction task, barriers and overall phases may be omitted from action comparisons. Comparison uses absolute tolerance 1e-10 with zero relative tolerance. The judge expands definitions without a direct matrix and conditional blocks to depth eight and visits at most 256 instructions. Conditions can use bit or register equality, Boolean or unsigned integer literals, casts, bit indexing, Boolean and bitwise operators, and comparisons. Each expression is bounded by 128 nodes and 64-bit unsigned integers. The graph message, state and cumulative output limits are each 16 MiB, with depth 128, up to 100,000 nodes and edges, and 512 KiB each for array and matrix storage."""

    if not isinstance(gate, UnitaryGate):
        raise CircuitError("The gate must be a numeric unitary Gate.")

    if not isinstance(qubits, list) or not all(isinstance(q, (int, Qubit)) for q in qubits):
        raise CircuitError("The qubits must be a list of integers or Qubit objects.")

    if not isinstance(condition_clbits, list) or not all(isinstance(c, (int, Clbit)) for c in condition_clbits):
        raise CircuitError("The condition_clbits must be a list of integers or Clbit objects.")

    if not qubits:
        raise CircuitError("The qubits list cannot be empty.")

    if not condition_clbits:
        # Apply the gate unconditionally
        circuit.append(gate, qubits)
        return

    # Create the condition expression
    condition = None
    for clbit in condition_clbits:
        if condition is None:
            condition = clbit
        else:
            condition = condition & clbit

    # Create the IfElseOp
    if_else_op = IfElseOp(condition, gate, qubits)

    # Append the IfElseOp to the circuit
    circuit.append(if_else_op, qubits)


def check(candidate):
    from qiskit.circuit.library import CXGate
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import Sampler
    qc = QuantumCircuit(2, 3)
    qc.x(0)
    candidate(qc, CXGate(), [0, 1], [0, 2])
    qc.measure_all()
    sampler = Sampler(mode=AerSimulator())
    result = sampler.run([qc]).result()[0].data.meas.get_counts()
    assert result.get("01") == 1024, "Unexpected result value"

    qc = QuantumCircuit(2, 3)
    qc.x([0, 1])
    qc.measure([0, 1], [0, 2])
    qc.x(1)
    candidate(qc, CXGate(), [0, 1], [0, 2])
    qc.measure_all()

    result = sampler.run([qc]).result()[0].data.meas.get_counts()
    assert result.get("11") == 1024, "Unexpected result value"


check(gate_if_clbits)
print("REVIEW_PASS")
