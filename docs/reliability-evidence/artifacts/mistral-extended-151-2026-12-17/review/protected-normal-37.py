from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator
from qiskit_ibm_runtime import Sampler
from qiskit.primitives.containers.primitive_result import PrimitiveResult

from qiskit import QuantumCircuit
from qiskit.primitives import PrimitiveResult

def bv_algorithm(s: str | None, sample: PrimitiveResult | None = None):
    if s is not None:
        n = len(s)
        if n > 4:
            raise ValueError("s must be a binary string of width one through four")

        qc = QuantumCircuit(n + 1, n)  # n data qubits, 1 ancilla, n classical bits

        # Initialize ancilla to |1>
        qc.x(n)

        # Apply Hadamard to all qubits
        for i in range(n + 1):
            qc.h(i)

        # Apply oracle
        for i, bit in enumerate(reversed(s)):
            if bit == '1':
                qc.cx(i, n)

        # Apply Hadamard to data qubits
        for i in range(n):
            qc.h(i)

        # Measure data qubits
        qc.measure(range(n), range(n))

        return qc
    elif sample is not None:
        # Return bitstrings and original sample
        bitstrings = [format(int(meas, 2), f'0{len(meas)}b') for meas in sample.data[0]['meas']]
        return bitstrings, sample
    else:
        raise ValueError("Either s or sample must be provided")


def check(candidate):
    s = "1111"
    result = candidate(s)
    assert type(result[0]) == list, f"Expected list, got {type(result[0]).__name__}"
    assert len(result[0]) == result[1][0].data.meas.num_shots, f"Expected {result[1][0].data.meas.num_shots}, got {len(result[0])}"
    assert type(result[1]) == PrimitiveResult, f"Expected PrimitiveResult, got {type(result[1]).__name__}"


check(bv_algorithm)
print("REVIEW_PASS")
