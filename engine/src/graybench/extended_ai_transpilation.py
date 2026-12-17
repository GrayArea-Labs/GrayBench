"""Offline IBM AI transpilation replacement for Qiskit HumanEval task 122."""

from textwrap import indent

from graybench.datasets import JudgeTask
from graybench.identity import identity

_SOURCE_RECORDS = {
    "normal": (
        "810a3ae07ca3dbabe1733bd57a1588b4ee2faa4acd683b30940ab11448340eb4",
        "08a98f7556347f69c6edd56ef8f9b2abc740e44305ca662927a1910c5dde19a1",
    ),
    "hard": (
        "1d73d2ef3cda8bcf372dda39720146dedb4479fb4db96162c9e6f283cf60a94e",
        "443992339934f887fdbc457dfcafe04b533839d0cd94de2a55fbe65dcc6570cd",
    ),
}

_SIGNATURE = "def ai_transpiling(num_qubits):\n"

_CONTRACT = """Generate the parameterized EfficientSU2 circuit from Qiskit with
num_qubits qubits, circular entanglement and one repetition. The integer
num_qubits is 3, 4, or 5. Use the default RY and RZ rotation layers. Preserve
the 4 * num_qubits free parameters in the ansatz's positional binding order.

Compile the ansatz offline. The physical target is the bidirectional path
0-1-...-(num_qubits-1) and its native gates are RZ, SX, X, and CX. A CX may
act on adjacent physical qubits in either direction. The evaluator provides
Qiskit 2.4.2 and qiskit-ibm-transpiler 0.19.0 with preinstalled local IBM
AI routing weights. You may use any offline compilation method that
produces the required circuit.

Return a standard QuantumCircuit with num_qubits physical qubits, zero
classical bits and at most 512 native gates. If the logical wire order at
either end differs from index order, report the permutations using a coherent
Qiskit TranspileLayout. Scoring checks the target gates and operands, then
compares the full logical operators at the all-zero binding and three seeded
angle vectors. The comparison accounts for the reported layout and global
phase, with absolute tolerance 1e-9 and zero relative tolerance.
"""

_REFERENCE = """from qiskit.circuit.library import efficient_su2
from qiskit.transpiler import CouplingMap
from qiskit_ibm_transpiler import generate_ai_pass_manager

logical = efficient_su2(num_qubits, entanglement="circular", reps=1)
manager = generate_ai_pass_manager(
    optimization_level=3,
    ai_optimization_level=3,
    coupling_map=CouplingMap.from_line(num_qubits),
    ai_layout_mode="keep",
    include_ai_synthesis=False,
    qiskit_transpile_options={
        "basis_gates": ["rz", "sx", "x", "cx"],
        "initial_layout": list(range(num_qubits)),
        "seed_transpiler": 1234,
    },
)
return manager.run(logical)
"""

# The reference uses local IBM AI routing. Other compilation methods can also
# produce a circuit and layout that meet the scored contract.
_CHECKER = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import CXGate, RZGate, SXGate, XGate, efficient_su2
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator
from qiskit.transpiler import Layout, TranspileLayout


def _checked_layout(layout, bits, width):
    assert type(layout) is Layout, "Expected a Qiskit Layout"
    virtual = layout.get_virtual_bits()
    assert set(virtual) == set(bits), "Incorrect layout qubits"
    assert all(type(index) is int for index in virtual.values())
    assert set(virtual.values()) == set(range(width)), "Expected a layout permutation"
    assert layout.get_physical_bits() == {
        index: bit for bit, index in virtual.items()
    }, "Expected inverse layout permutations"
    return virtual


def _placements(layout, qubits, width):
    if layout is None:
        return list(range(width)), list(range(width))
    assert type(layout) is TranspileLayout, "Expected a Qiskit TranspileLayout"
    assert layout._input_qubit_count in (None, width), "Incorrect layout input count"
    assert (
        layout._output_qubit_list is None or layout._output_qubit_list == qubits
    ), "Incorrect layout output qubits"
    inputs = layout.input_qubit_mapping
    assert type(inputs) is dict and all(type(index) is int for index in inputs.values())
    assert set(inputs.values()) == set(range(width)) and len(inputs) == width, (
        "Expected a complete logical input mapping"
    )
    starting = _checked_layout(layout.initial_layout, inputs, width)
    initial = [0] * width
    for bit, logical in inputs.items():
        initial[logical] = starting[bit]
    if layout.final_layout is None:
        return initial, initial
    routing = _checked_layout(layout.final_layout, qubits, width)
    return initial, [routing[qubits[index]] for index in initial]


def _physical_circuit(result, width):
    assert type(result) is QuantumCircuit, "Expected a QuantumCircuit"
    packed = result._data
    assert packed.num_qubits == width and packed.num_clbits == 0, (
        "Incorrect circuit width or classical bit count"
    )
    assert len(packed) <= 512, "Expected at most 512 native gates"
    qubits = packed.copy_empty_like().qubits
    assert result.qubits == qubits, "Incorrect physical qubit order"
    wires = {bit: index for index, bit in enumerate(qubits)}
    gates = {"rz": RZGate, "sx": SXGate, "x": XGate, "cx": CXGate}
    physical = QuantumCircuit(width, global_phase=packed.global_phase)
    for item in packed:
        name = item.name
        assert item.is_standard_gate() and name in gates, f"Unsupported native gate {name}"
        qargs = [wires[bit] for bit in item.qubits]
        if name == "cx":
            assert abs(qargs[0] - qargs[1]) == 1, "CX operands must be adjacent on the path"
        physical.append(gates[name](*item.params), qargs)
    assert (
        physical.num_parameters == result.num_parameters == 4 * width
        and list(physical.parameters) == list(result.parameters)
    ), f"Expected {4 * width} ordered free parameters"
    return physical, _placements(result.layout, qubits, width)


def _physical_indices(placement):
    return [
        sum(((state >> logical) & 1) << wire for logical, wire in enumerate(placement))
        for state in range(1 << len(placement))
    ]


def check(candidate):
    for width in (3, 4, 5):
        result = candidate(width)
        try:
            physical, (initial, final) = _physical_circuit(result, width)
            indices = np.ix_(_physical_indices(final), _physical_indices(initial))
            logical = efficient_su2(width, entanglement="circular", reps=1)
            samples = np.random.default_rng(122).uniform(-np.pi, np.pi, (3, 4 * width))
            for angles in [[0.0] * (4 * width), *samples.tolist()]:
                expected = Operator(logical.assign_parameters(angles))
                matrix = Operator(physical.assign_parameters(angles)).data[indices]
                assert np.isfinite(matrix).all(), "Expected a finite circuit operator"
                assert Operator(matrix).equiv(expected, atol=1e-9, rtol=0), (
                    f"Incorrect logical circuit action after layout permutations at width {width}"
                )
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, QiskitError) as exc:
            raise AssertionError(f"Invalid compiled circuit at width {width}") from exc
"""


def revised_ai_task(source: JudgeTask) -> JudgeTask:
    """Derive the offline replacement from the exact frozen source row."""
    suite = source.public.suite
    pinned, context_digest = _SOURCE_RECORDS[suite]
    reference = indent(_REFERENCE, "    ")
    if suite == "normal":
        prompt = _SIGNATURE + '    """\n' + indent(_CONTRACT, "    ") + '    """\n'
        checker = _CHECKER
    else:
        prompt = "Implement the Python function ai_transpiling(num_qubits).\n\n" + _CONTRACT
        reference = _SIGNATURE + reference
        checker = _CHECKER + "\n\ncheck(ai_transpiling)\n"
    task = source.model_copy(
        update={
            "public": source.public.model_copy(update={"prompt": prompt}),
            "canonical_solution": reference,
            "upstream_test": checker,
        }
    )
    if source.digest == pinned:
        return task
    context = source.model_dump(
        mode="json",
        exclude={"public": {"prompt"}, "canonical_solution": True, "upstream_test": True},
    )
    if source == task and identity(context) == context_digest:
        return source
    raise ValueError("Expected the exact pinned Task 122 or its exact revision")
