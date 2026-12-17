"""Replay authored Task 28 and Task 96 controls against the pinned Protected recipes."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe

STATEVECTOR = """from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from qiskit.visualization import plot_histogram
series = []
for minus in (False, True):
    bell = QuantumCircuit(2)
    bell.h(0)
    bell.cx(0, 1)
    if minus:
        bell.z(0)
    if basis == 'Y':
        bell.sdg([0, 1])
    if basis in ('X', 'Y'):
        bell.h([0, 1])
    probabilities = Statevector.from_instruction(bell).probabilities_dict()
    series.append({k: float(v) for k, v in probabilities.items() if v > 1e-12})
return plot_histogram(series, legend=['phi_plus', 'phi_minus'])"""

PARITY = """from qiskit.visualization import plot_histogram
even = {'00': 6, '11': 6}
odd = {'01': 4, '10': 4}
plus = odd if basis == 'Y' else even
minus = odd if basis == 'X' else even
return plot_histogram([plus, minus], legend=['phi_plus', 'phi_minus'])"""

DIRECT_COUNTS = """from qiskit import QuantumCircuit
if sample is not None:
    return sample[0].data.meas.get_counts()
circuit = QuantumCircuit(2)
circuit.h(0)
circuit.cx(0, 1)
return circuit"""

BITSTRING_COUNTS = """from collections import Counter
from qiskit import QuantumCircuit
if sample is not None:
    return dict(Counter(sample[0].data.meas.get_bitstrings()))
circuit = QuantumCircuit(2)
circuit.h(1)
circuit.cx(1, 0)
circuit.global_phase = 0.23
return circuit"""

SHIFT_COUNT = """counts = sample[0].data.meas.get_counts()
    if len(counts) > 1:
        first, second = sorted(counts)[:2]
        counts[first] -= 1
        counts[second] += 1
        if counts[first] == 0:
            del counts[first]
    return counts"""

CASES = {
    28: (
        (
            "born-statevector",
            "Computes both measured distributions from statevectors.",
            STATEVECTOR,
        ),
        ("parity-ratios", "Plots the exact ratios with unequal series totals.", PARITY),
        (
            "duplicate-z-series",
            "Reuses the original Z histogram in every basis.",
            change(PARITY, "[plus, minus]", "[even, even]"),
            "fail",
        ),
        (
            "biased-height",
            "Returns the right Z support with altered probability ratios.",
            change(PARITY, "{'00': 6, '11': 6}", "{'00': 7, '11': 5}"),
            "fail",
        ),
    ),
    96: (
        ("direct-histogram", "Returns the exact supplied histogram.", DIRECT_COUNTS),
        (
            "bitstring-histogram",
            "Uses a reversed preparation and counts the supplied bitstrings.",
            BITSTRING_COUNTS,
        ),
        (
            "phi-minus-preparation",
            "Prepares the other Bell phase.",
            change(DIRECT_COUNTS, "return circuit", "circuit.z(1)\nreturn circuit"),
            "fail",
        ),
        (
            "shift-one-count",
            "Preserves the calibration histogram and moves one actual noisy count.",
            change(DIRECT_COUNTS, "return sample[0].data.meas.get_counts()", SHIFT_COUNT),
            "fail",
        ),
    ),
}

SIGNATURES = {28: "basis='Z'", 96: "sample=None"}

REQUIREMENTS = {
    28: (
        (
            "phase-aware-bases",
            "phi-minus Bell states measured in the same basis on both qubits. basis is Z, X, or Y",
            "born-statevector",
            "duplicate-z-series",
        ),
        (
            "ideal-probabilities",
            "Plot the ideal probabilities (or exactly proportional counts)",
            "parity-ratios",
            "biased-height",
        ),
    ),
    96: (
        (
            "phi-plus-preparation",
            "return a two-qubit circuit preparing phi-plus (|00> + |11>)/sqrt(2) from |00>",
            "bitstring-histogram",
            "phi-minus-preparation",
        ),
        (
            "exact-sample-counts",
            "read the supplied single-shot sequence data or its histogram and return",
            "bitstring-histogram",
            "shift-one-count",
        ),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[1])
    for name, detail, body, *expectation in CASES[number]:
        yield Probe(
            name,
            expectation[0] if expectation else "pass",
            detail,
            body_completion(source, SIGNATURES[number], body),
        )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-bell-sampling-finding-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
