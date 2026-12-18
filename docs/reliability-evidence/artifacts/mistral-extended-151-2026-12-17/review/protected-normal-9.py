from qiskit.circuit.library import efficient_su2

from qiskit import QuantumCircuit
from qiskit.circuit.library import EfficientSU2

def create_efficientSU2():
    """Return a three-qubit EfficientSU2 QuantumCircuit with reps=1 and insert_barriers=True."""
    qc = EfficientSU2(num_qubits=3, reps=1, insert_barriers=True)
    return qc


def check(candidate):
    from qiskit.circuit import QuantumCircuit
    result = candidate()
    solution = efficient_su2(num_qubits=3, reps=1, insert_barriers=True)
    assert isinstance(result, QuantumCircuit), f"Expected QuantumCircuit instance, got {type(result).__name__}"
    assert solution.num_qubits == result.num_qubits, f"Expected {result.num_qubits} qubits, got {solution.num_qubits}"
    barrier_ops = [op for op in result if op.operation.name == 'barrier']
    assert len(barrier_ops) > 0, f"Circuit should contain barriers when insert_barriers=True. Expected length > 0, got {len(barrier_ops)}"
    # Check reps by comparing the number of parameters
    assert result.num_parameters == solution.num_parameters, "Unexpected result value"


check(create_efficientSU2)
print("REVIEW_PASS")
