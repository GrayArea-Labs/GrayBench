
from qiskit import QuantumCircuit
from qiskit.circuit.library import UnitaryGate
from qiskit.quantum_info import Operator

def mcy(qc: QuantumCircuit) -> QuantumCircuit:
    # Create a new circuit with the same number of qubits
    new_qc = QuantumCircuit(qc.num_qubits)

    # Copy the original circuit
    new_qc = new_qc.compose(qc)

    # Create a controlled-Y gate
    cy_gate = UnitaryGate(Operator.from_label('Y'), label='CY')

    # Apply the controlled-Y gate with qubits 0, 1, 2, 3 as controls and qubit 4 as target
    new_qc.append(cy_gate.control(4), [0, 1, 2, 3, 4])

    return new_qc


from qiskit import QuantumCircuit
from qiskit.circuit.library import YGate
from qiskit.quantum_info import Operator

def check(candidate):
    expected = QuantumCircuit(6)
    expected.h([0, 4, 5])
    mcy_gate = YGate().control(num_ctrl_qubits=4)
    expected.append(mcy_gate, range(5))

    solution = QuantumCircuit(6)
    solution.h([0, 4, 5])
    solution = candidate(solution)
    assert Operator(solution) == Operator(expected), "Operators are not equivalent"

check(mcy)

check(mcy)
print("REVIEW_PASS")
