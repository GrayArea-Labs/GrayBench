"""Deterministic Clifford-list semantics for the protected Task 110 condition."""

TRACK = "qhe110-clifford-list-graph-v2"
COUNTS = (0, 1, 10, 4, 2, 7, 6, 3, 9, 5, 8, 10, 0)
REQUIREMENT = (
    "Given a Qiskit 2.4.2 QuantumCircuit circuit implementing a Clifford operation on "
    "1 to 5 qubits, with at most 16 operations, no classical bits and no unbound parameters, "
    "and a Python integer n from 0 to 10, return a Python list of exactly n QuantumCircuit "
    "objects. Return an empty list for n=0. Each returned circuit must have the input's "
    "qubit count, no classical bits or unbound parameters, and at most 256 operations. "
    "Its operator in circuit wire order must equal the original input's action up to one "
    "global phase per output. The judge takes the phase of the sum of conjugated original "
    "matrix entries multiplied by corresponding output entries. After this alignment it "
    "compares entries at absolute tolerance 1e-10 and zero relative tolerance. "
    "Use register-backed qubits and numeric unitary gates supported by the registered "
    "graph interface. The complete call and result graph must fit 64 MiB message and "
    "expanded-state limits, 48 MiB array and matrix storage limits, 100000 nodes and "
    "edges, and depth 128. Total protocol output per process is limited to 64 MiB. "
    "Circuit syntax may differ and repeated equivalent circuits are allowed. "
    "The input may be modified while constructing outputs. The judge compares each "
    "output to the input's original action and ignores layout metadata."
)

CHECK = f"""def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit, QuantumRegister
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Clifford, Operator

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for Task 110 Clifford operators')

    one = QuantumCircuit(1)
    one.h(0)
    one.s(0)
    two = QuantumCircuit(2)
    two.h(0)
    two.cx(0, 1)
    two.z(1)
    three = QuantumCircuit(3)
    three.s(1)
    three.cx(1, 2)
    three.h(0)
    four = QuantumCircuit(4, global_phase=-0.31)
    four.h(3)
    four.cx(3, 0)
    four.sdg(0)
    four.cz(1, 2)
    five = QuantumCircuit(5)
    five.h(0)
    five.s(3)
    five.cx(0, 4)
    five.cx(4, 2)
    left, right = QuantumRegister(2, 'left'), QuantumRegister(3, 'right')
    split = QuantumCircuit(right, left, global_phase=0.77)
    split.h(left[1])
    split.cx(left[1], right[0])
    split.swap(right[1], left[0])
    split.sdg(left[0])
    circuits = (
        one, two, five, three, split, four, one, two, four, three, one, split, five
    )
    for case, (source, n) in enumerate(zip(circuits, {COUNTS!r}, strict=True)):
        source = source.copy()
        # Derive the expected operator from the trusted Clifford tableau before dispatch.
        width = source.num_qubits
        expected = np.asarray(Clifford(source).to_operator().data).copy()
        items = candidate(source, n)
        assert type(items) is list, f'Expected a Python list at case {{case}}'
        assert len(items) == n, f'Incorrect number of circuits at case {{case}}'
        for index, item in enumerate(items):
            location = f'{{case}}/{{index}}'
            assert isinstance(item, QuantumCircuit), f'Expected a QuantumCircuit at {{location}}'
            intrinsic = item._data.copy_empty_like()
            assert intrinsic.num_qubits == width and intrinsic.num_clbits == 0, (
                f'Incorrect quantum or classical width at {{location}}'
            )
            assert not item.parameters, f'Unbound parameters at {{location}}'
            assert len(item._data) <= 256, f'Too many operations at {{location}}'
            try:
                actual = np.asarray(Operator.from_circuit(item, ignore_set_layout=True).data)
            except (QiskitError, TypeError, ValueError, OverflowError, RecursionError) as exc:
                raise AssertionError(f'No supported numeric operator at {{location}}') from exc
            assert actual.shape == expected.shape and np.isfinite(actual).all(), (
                f'Invalid matrix at {{location}}'
            )
            assert (np.abs(actual.real) <= 1 + 1e-10).all() and (
                np.abs(actual.imag) <= 1 + 1e-10
            ).all(), f'Invalid matrix entries at {{location}}'
            overlap = np.vdot(expected, actual)
            assert abs(overlap) > 0, f'Incorrect Clifford action at {{location}}'
            phase = overlap / abs(overlap)
            assert np.allclose(actual, phase * expected, atol=1e-10, rtol=0), (
                f'Incorrect Clifford action at {{location}}'
            )
"""

# V3 applies a returned transpiler layout (issue 52). Default-level transpile
# moves SWAPs into final_layout, which v2 ignores by its stated contract.
TRACK_V3 = "qhe110-clifford-list-graph-v3"
IGNORED_LAYOUT = (
    "The judge compares each output to the input's original action and ignores layout metadata."
)
assert IGNORED_LAYOUT in REQUIREMENT
REQUIREMENT_V3 = REQUIREMENT.replace(
    IGNORED_LAYOUT,
    "The judge compares each output to the input's original action. If an output carries "
    "a transpiler layout, the judge applies it as Operator.from_circuit does: the initial "
    "layout maps input qubits to circuit wires and the final layout permutes the outputs.",
)
assert CHECK.count("ignore_set_layout=True") == 1
CHECK_V3 = CHECK.replace("ignore_set_layout=True", "ignore_set_layout=False")
