
from qiskit import QuantumCircuit
from qiskit.circuit.library import UnitaryGate
import numpy as np

def controlled_custom_unitary_circuit():
    # Define a one-qubit unitary that is not a scalar multiple of identity
    unitary_matrix = np.array([[0, 1], [1, 0]])  # Pauli-X gate

    # Create a UnitaryGate from the matrix
    unitary_gate = UnitaryGate(unitary_matrix)

    # Create a quantum circuit with 2 qubits
    qc = QuantumCircuit(2)

    # Apply the controlled unitary with qubit 0 as control and qubit 1 as target
    qc.append(unitary_gate.control(1), [0, 1])

    return qc


from qiskit import QuantumCircuit
from qiskit.circuit.library import U3Gate
def check(candidate):
    qc = candidate()
    assert isinstance(qc, QuantumCircuit), f"Expected QuantumCircuit instance, got {type(qc).__name__}"
    assert qc.num_qubits == 2, f"Expected 2 qubits, got {qc.num_qubits}"
    assert any(instr.operation.name.startswith('cu3') or 'u3' in instr.operation.name for instr in qc.data), "None of the expected conditions met"

check(controlled_custom_unitary_circuit)

check(controlled_custom_unitary_circuit)
print("REVIEW_PASS")
