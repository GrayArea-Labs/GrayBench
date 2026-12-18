from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorSampler
from numpy import isclose

from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorSampler
from numpy import isclose

def dj_algorithm(oracle: QuantumCircuit) -> bool:
    """
    Given a Qiskit QuantumCircuit on one to eight input qubits and a final target qubit,
    the oracle preserves its inputs and XORs a Boolean function value into the target on every computational-basis input.
    Its action may include an overall global phase. Return True when the Boolean function is constant and False otherwise.
    Return a Python or NumPy boolean. Nonconstant oracles can be balanced or unbalanced.
    The circuit may use graph-supported composite gate definitions.
    Classification is graded against the supplied oracle's truth table.
    Use the Qiskit 2.4.2 graph representation.
    The graph message, state and cumulative process output limits are 1 MiB.
    The graph allows 128 levels, 100,000 nodes, 100,000 edges, and 512 KiB each for array and matrix storage.
    """
    # Number of input qubits
    n = oracle.num_qubits - 1  # Assuming the last qubit is the target

    # Create the quantum circuit
    qc = QuantumCircuit(n + 1)

    # Initialize all qubits to |+> state
    qc.h(range(n + 1))

    # Apply the oracle
    qc.append(oracle, range(n + 1))

    # Apply Hadamard gates to input qubits
    qc.h(range(n))

    # Measure all input qubits
    qc.measure(range(n), range(n))

    # Use StatevectorSampler to get the measurement results
    sampler = StatevectorSampler()
    job = sampler.run([qc])
    result = job.result()

    # Get the counts from the result
    counts = result[0].data.meas.get_counts()

    # Check if all measurements are 0 or all are 1
    all_zeros = all(bin_key == '0' * n for bin_key in counts.keys())
    all_ones = all(bin_key == '1' * n for bin_key in counts.keys())

    # Return True if constant, False otherwise
    return all_zeros or all_ones


def check(candidate):
    balanced = QuantumCircuit(5)
    balanced.cx(3, 4)
    assert candidate(balanced) == False, f"Expected {False}, got {candidate(balanced)}"
    constant = QuantumCircuit(9)
    constant.x(8)
    assert candidate(constant) == True, f"Expected {True}, got {candidate(constant)}"


check(dj_algorithm)
print("REVIEW_PASS")
