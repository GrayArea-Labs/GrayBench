from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator
from qiskit_ibm_runtime import Sampler
from numpy import pi

from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister
from qiskit.quantum_info import Statevector
from qiskit_aer import AerSimulator
import numpy as np

def zeno_elitzur_vaidman_bomb_tester(bomb_live, cycles=25):
    """Simulate the one-qubit Elitzur-Vaidman repeated-observation circuit."""
    if not 2 <= cycles <= 50:
        raise ValueError("cycles must be an integer in [2,50]")

    qr = QuantumRegister(1, 'q')
    cr = ClassicalRegister(cycles + 1, 'c')
    qc = QuantumCircuit(qr, cr)

    # Apply RY(pi/cycles) gates
    angle = np.pi / cycles
    for _ in range(cycles):
        qc.ry(angle, qr[0])

    # Measurements
    if bomb_live:
        for i in range(cycles):
            qc.measure(qr[0], cr[i])
        qc.measure(qr[0], cr[cycles])
    else:
        qc.measure(qr[0], cr[0])

    # Calculate probabilities
    sv = Statevector.from_instruction(qc)
    if bomb_live:
        all_zero = sv.probabilities_dict().get('0' * (cycles + 1), 0.0)
        final_zero_with_earlier_one = sum(
            sv.probabilities_dict().get('0' * i + '1' + '0' * (cycles - i), 0.0)
            for i in range(cycles)
        )
        final_one = sum(
            sv.probabilities_dict().get('0' * i + '1' + '1' * (cycles - i - 1), 0.0)
            for i in range(cycles)
        )
    else:
        all_zero = sv.probabilities_dict().get('0', 0.0)
        final_zero_with_earlier_one = 0.0
        final_one = sv.probabilities_dict().get('1', 0.0)

    return qc, np.array([all_zero, final_zero_with_earlier_one, final_one])


import numpy as np
def check(candidate):
    # Check output structure
    result_live = candidate(True)
    result_dud = candidate(False)
    assert isinstance(result_live, tuple) and len(result_live) == 3, "Output format incorrect"
    assert isinstance(result_dud, tuple) and len(result_dud) == 3, "Output format incorrect"

    # Live bomb case (probabilities should sum to ~1)
    assert 0.85 <= result_live[0] <= 1.0, "Live bomb predictions should be high"
    assert 0.0 <= result_live[1] <= 0.05, "Dud predictions should be minimal"
    assert 0.0 <= result_live[2] <= 0.15, "Detonations should be low"
    # Dud bomb case
    assert np.isclose(result_dud, (0.0, 1.0, 0.0), atol=0.01).all(), "Dud bomb should always return (0.0, 1.0, 0.0)"
    # Consistency check (running multiple times should yield similar results)
    results = [candidate(True) for _ in range(5)]
    means = np.mean(results, axis=0)
    assert 0.85 <= means[0] <= 1.0, "Average live prediction should be high"
    assert 0.0 <= means[1] <= 0.05, "Average dud prediction should be minimal"
    assert 0.0 <= means[2] <= 0.15, "Average detonation rate should be low"
    print("All tests passed successfully!")


check(zeno_elitzur_vaidman_bomb_tester)
print("REVIEW_PASS")
