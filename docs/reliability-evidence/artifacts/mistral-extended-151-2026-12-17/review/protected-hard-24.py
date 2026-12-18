
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from qiskit.circuit.library import MCXGate

def dj_algorithm(oracle: QuantumCircuit) -> bool:
    """
    Determine if the oracle implements a constant Boolean function.

    Args:
        oracle: A QuantumCircuit representing the oracle.

    Returns:
        bool: True if the oracle is constant, False otherwise.
    """
    # Number of input qubits
    n = oracle.num_qubits - 1  # Assuming the last qubit is the target

    # Create a circuit to test the oracle
    test_circuit = QuantumCircuit(n + 1, n)

    # Apply Hadamard gates to all qubits
    test_circuit.h(range(n + 1))

    # Apply the oracle
    test_circuit.append(oracle, range(n + 1))

    # Apply Hadamard gates to the input qubits
    test_circuit.h(range(n))

    # Measure the input qubits
    test_circuit.measure(range(n), range(n))

    # Simulate the circuit
    from qiskit_aer import AerSimulator
    simulator = AerSimulator()
    result = simulator.run(test_circuit, shots=1).result()
    counts = result.get_counts()

    # Check if all input qubits are measured as 0 or 1
    if len(counts) == 1:
        # Check if the oracle is constant
        # Recreate the circuit without measurements
        check_circuit = QuantumCircuit(n + 1)
        check_circuit.h(range(n + 1))
        check_circuit.append(oracle, range(n + 1))
        check_circuit.h(range(n))

        # Simulate the circuit
        statevector = Statevector.from_instruction(check_circuit)
        probabilities = statevector.probabilities()

        # Check if the probabilities are either all 0 or all 1
        # This means the oracle is constant
        return all(p == 0 or p == 1 for p in probabilities)
    return False


from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorSampler
from numpy import isclose
def check(candidate):
    balanced = QuantumCircuit(5)
    balanced.cx(3, 4)
    assert candidate(balanced) == False, f"Expected {False}, got {candidate(balanced)}"
    constant = QuantumCircuit(9)
    constant.x(8)
    assert candidate(constant) == True, f"Expected {True}, got {candidate(constant)}"

check(dj_algorithm)

check(dj_algorithm)
print("REVIEW_PASS")
