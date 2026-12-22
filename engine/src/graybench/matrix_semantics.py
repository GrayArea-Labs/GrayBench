"""Source-bound matrix semantics; construction methods are not attested."""

from graybench.gate_semantics import (
    DIAGONAL_CHECK,
    DIAGONAL_CONTRACT,
    EVOLUTION_CHECK,
    EVOLUTION_CONTRACT,
)
from graybench.graph_limits import (
    DENSE_GRAPH_OUTPUT_BYTES,
    DENSE_GRAPH_PROFILE,
    DENSE_GRAPH_STORAGE_BYTES,
    GraphLimits,
)
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.matrix_task_sources import SOURCE_RECORDS
from graybench.provenance import source_manifest
from graybench.qhe_population import QHE_SUITES
from graybench.task110_revision import CHECK as CLIFFORD_LIST_CHECK
from graybench.task110_revision import CHECK_V3 as CLIFFORD_LIST_CHECK_V3
from graybench.task110_revision import REQUIREMENT as CLIFFORD_LIST_REQUIREMENT
from graybench.task110_revision import REQUIREMENT_V3 as CLIFFORD_LIST_REQUIREMENT_V3
from graybench.task110_revision import TRACK as CLIFFORD_LIST_RECIPE
from graybench.task110_revision import TRACK_V3 as CLIFFORD_LIST_RECIPE_V3
from graybench.task147_revision import CHECK as MCY_CHECK
from graybench.task147_revision import REQUIREMENT as MCY_REQUIREMENT
from graybench.task147_revision import TRACK as MCY_RECIPE
from graybench.task148_revision import CHECK as ROUTING_CHECK
from graybench.task148_revision import REQUIREMENT as ROUTING_REQUIREMENT
from graybench.task148_revision import TRACK as ROUTING_RECIPE
from graybench.upstream import UpstreamJudge

GATE_CONTRACT = (
    "Given a numeric unitary QuantumCircuit on at least one qubit with no classical "
    "bits or unbound parameters, return a Qiskit Gate on exactly those qubits and no "
    "classical bits, equivalent to the input circuit in Qiskit's computational-basis "
    "order. Gate subclasses and equivalent constructions are allowed. An overall "
    "unit-modulus global phase is allowed. Matrix entries after phase alignment use "
    "absolute tolerance 1e-10 and zero relative tolerance. The input may be modified, "
    "but the result must implement its original action. Internal conversion methods "
    "and native object provenance are not attested."
)

GATE_CHECK = """def check(candidate):
    import numpy as np
    from qiskit import QuantumCircuit, QuantumRegister
    from qiskit.circuit import Gate, Parameter
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    x = np.array([[0,1],[1,0]], dtype=complex)
    h = np.array([[1,1],[1,-1]], dtype=complex) / np.sqrt(2)
    z = np.diag([1,-1]).astype(complex)
    s = np.diag([1,1j])
    cases = []

    def local(matrix, width, wire):
        result = np.ones((1,1), dtype=complex)
        for index in reversed(range(width)):
            result = np.kron(result, matrix if index == wire else np.eye(2))
        return result

    def cx(width, control, target):
        result = np.zeros((2**width,2**width), dtype=complex)
        for column in range(2**width):
            row = column ^ (1<<target) if column & (1<<control) else column
            result[row,column] = 1
        return result

    for width in range(1,5):
        cases.append((QuantumCircuit(width), np.eye(2**width, dtype=complex)))
        for wire in sorted({0, width-1}):
            circuit = QuantumCircuit(width)
            circuit.h(wire)
            circuit.x(wire)
            circuit.h(wire)
            cases.append((circuit, local(z,width,wire)))
        circuit = QuantumCircuit(width)
        circuit.h(0)
        circuit.s(width-1)
        expected = local(s,width,width-1) @ local(h,width,0)
        if width > 1:
            circuit.cx(0,width-1)
            circuit.cx(width-1,0)
            expected = cx(width,width-1,0) @ cx(width,0,width-1) @ expected
        circuit.global_phase = 0.271
        cases.append((circuit, np.exp(0.271j) * expected))

    parameter = Parameter('angle')
    circuit = QuantumCircuit(1)
    circuit.rx(parameter,0)
    circuit = circuit.assign_parameters({parameter:-0.37})
    cases.append((circuit, np.cos(-0.37/2)*np.eye(2) - 1j*np.sin(-0.37/2)*x))

    first, second = QuantumRegister(1,'first'), QuantumRegister(2,'second')
    circuit = QuantumCircuit(second,first)
    circuit.h(first[0])
    circuit.cx(first[0],second[0])
    cases.append((circuit, cx(3,2,0) @ local(h,3,2)))

    inner = QuantumCircuit(2)
    inner.h(1)
    inner.cx(1,0)
    inner.global_phase = -0.19
    supplied = Gate('supplied',2,[])
    supplied.definition = inner
    outer = QuantumCircuit(2)
    outer.append(supplied,[1,0])
    outer.global_phase = 0.43
    cases.append((outer, np.exp(0.24j) * (cx(2,0,1) @ local(h,2,0))))

    for circuit, expected in cases:
        # Freeze the original action independently before allowing candidate mutation.
        wanted = expected.copy()
        width = circuit.num_qubits
        gate = candidate(circuit)
        assert isinstance(gate, Gate), 'Expected a Gate value'
        assert gate.num_qubits == width and gate.num_clbits == 0, 'Incorrect gate width'
        assert not gate.is_parameterized(), 'Unbound gate parameters'
        try:
            actual = np.asarray(Operator(gate).data)
        except (QiskitError, ValueError, TypeError) as exc:
            raise AssertionError('Gate does not define an operator') from exc
        assert actual.shape == wanted.shape, 'Incorrect operator shape'
        assert np.isfinite(actual).all(), 'Nonfinite gate matrix'
        index = np.unravel_index(np.argmax(np.abs(wanted)),wanted.shape)
        phase = actual[index] / wanted[index]
        assert abs(phase) > 0, 'Missing operator entry'
        phase /= abs(phase)
        assert np.allclose(actual,phase*wanted,atol=1e-10,rtol=0), 'Incorrect gate action'
"""

DENSE_QFT_RECIPE = "qhe145-inverse-qft-wide-graph-v2"
DENSE_GRAPH_RECIPES = frozenset({DENSE_QFT_RECIPE, CLIFFORD_LIST_RECIPE, CLIFFORD_LIST_RECIPE_V3})

QFT_CONTRACT = (
    "Given a Python integer n from 0 through 10, return a Qiskit QuantumCircuit "
    "with exactly n qubits and no classical bits or unbound parameters. "
    "For n=0, return a zero-qubit circuit. Support calls in any order and repeated "
    "widths. Use computational-basis order with "
    "qubit 0 least significant, rows indexing outputs and columns indexing inputs. "
    "For D = 2**n, the inverse Fourier matrix entry at row r and column c is "
    "exp(-2*pi*i*r*c/D) / sqrt(D), for indices 0 through D-1. Include any "
    "wire-reversal operations needed for that action. Any circuit "
    "construction within the execution limits is allowed. One overall unit-modulus "
    "global phase is allowed. The judge uses the argument of the sum of "
    "conjugate(expected_entry) * returned_entry over all entries to align phase, "
    "then compares entries with absolute tolerance 1e-10 and zero relative tolerance."
)

QFT_CHECK = """def check(candidate):
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    for n in (0, 3, 1, 5, 2, 7, 4, 9, 6, 10, 8, 0, 3):
        circuit = candidate(n)
        assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
        assert circuit.num_qubits == n, f'Incorrect qubit count for width {n}'
        assert circuit.num_clbits == 0, f'Classical bits at width {n}'
        assert not circuit.parameters, f'Unbound parameters at width {n}'
        try:
            actual = np.asarray(Operator(circuit).data)
        except (QiskitError, TypeError, ValueError) as error:
            raise AssertionError(f'Circuit has no operator at width {n}') from error

        # Derive the exact target from the indexed DFT, independent of QFT synthesis.
        size = 2**n
        assert actual.shape == (size, size), f'Incorrect operator shape at width {n}'
        assert np.isfinite(actual).all(), f'Nonfinite operator at width {n}'
        assert (np.abs(actual.real) <= 1 + 1e-10).all(), f'Invalid real entries at width {n}'
        assert (np.abs(actual.imag) <= 1 + 1e-10).all(), f'Invalid imag entries at width {n}'
        basis = np.arange(size, dtype=np.int64)
        residues = np.multiply.outer(basis, basis) % size
        wanted = np.exp((-2j * np.pi / size) * residues) / np.sqrt(size)
        overlap = np.vdot(wanted, actual)
        assert abs(overlap) > 0, f'Missing operator overlap at width {n}'
        phase = np.exp(1j * np.angle(overlap))
        assert np.allclose(actual, phase * wanted, atol=1e-10, rtol=0), (
            f'Incorrect inverse Fourier action at width {n}'
        )
"""

REVISIONS = {
    CLIFFORD_LIST_RECIPE: (
        110,
        "equivalent_clifford_circuit",
        "circuit, n",
        CLIFFORD_LIST_REQUIREMENT,
        CLIFFORD_LIST_CHECK,
    ),
    CLIFFORD_LIST_RECIPE_V3: (
        110,
        "equivalent_clifford_circuit",
        "circuit, n",
        CLIFFORD_LIST_REQUIREMENT_V3,
        CLIFFORD_LIST_CHECK_V3,
    ),
    "qhe116-evolution-graph-v2": (
        116,
        "synthesize_evolution_gate",
        "pauli_string, time",
        EVOLUTION_CONTRACT.replace("time is real", "time is finite and real"),
        EVOLUTION_CHECK,
    ),
    "qhe120-diagonal-graph-v2": (
        120,
        "create_diagonal_circuit",
        "diag",
        DIAGONAL_CONTRACT.replace(
            "Do not mutate diag.",
            "Inputs may be modified, but results must describe their original values.",
        ),
        DIAGONAL_CHECK,
    ),
    "qhe125-gate-action-graph-v1": (125, "circ_to_gate", "circ", GATE_CONTRACT, GATE_CHECK),
    "qhe145-inverse-qft-graph-v1": (145, "qft_inverse", "n", QFT_CONTRACT, QFT_CHECK),
    DENSE_QFT_RECIPE: (145, "qft_inverse", "n", QFT_CONTRACT, QFT_CHECK),
    MCY_RECIPE: (147, "mcy", "qc", MCY_REQUIREMENT, MCY_CHECK),
    ROUTING_RECIPE: (148, "swap_map", "qc, coupling_edges", ROUTING_REQUIREMENT, ROUTING_CHECK),
}


def revised_task(task, track):
    number, entry, arguments, requirement, check = REVISIONS[track]
    suite = task.public.suite
    if (
        suite not in QHE_SUITES
        or task.public.task_id != f"qiskitHumanEval/{number}"
        or task.public.family_id != f"qhe/{number}"
        or task.public.entry_point != entry
        or task.public.prompt_format
        != ("function_completion" if suite == "normal" else "standalone_function")
    ):
        raise ValueError("Expected the exact pinned matrix task source")
    pinned = SOURCE_RECORDS[number, suite]
    source = task.model_copy(
        update={
            "public": task.public.model_copy(update={"prompt": pinned["prompt"]}),
            "upstream_test": pinned["test"],
        }
    )
    if source.digest != pinned["digest"]:
        raise ValueError("Expected the exact pinned matrix task source")
    normal_header = pinned.get(
        "normal_header", f"from qiskit import QuantumCircuit\ndef {entry}({arguments}):\n"
    )
    prompt = (
        normal_header + '    """' + requirement + '"""\n'
        if suite == "normal"
        else requirement + f" Implement {entry}({arguments}) in Python."
    )
    revised = source.model_copy(
        update={
            "public": source.public.model_copy(update={"prompt": prompt}),
            "upstream_test": check,
        }
    )
    if task.digest not in (source.digest, revised.digest):
        raise ValueError("Expected the exact pinned source or its exact matrix revision")
    return revised


class CircuitMatrixJudge:
    def __init__(self, track, **kwargs):
        if track not in REVISIONS:
            raise ValueError("Unknown matrix semantics condition")
        self.track = track
        if kwargs.pop("protocol", 4) != 4:
            raise ValueError("Matrix condition requires graph protocol 4")
        if kwargs.pop("graph_transport", "delta-v1") != "delta-v1":
            raise ValueError("Matrix condition requires delta graph transport")
        if kwargs.pop("graph_batch", "none") != "none":
            raise ValueError("Matrix condition requires individual calls")
        if track in DENSE_GRAPH_RECIPES:
            kwargs.setdefault("output_limit", DENSE_GRAPH_OUTPUT_BYTES)
            if kwargs["output_limit"] != DENSE_GRAPH_OUTPUT_BYTES:
                raise ValueError("Dense graph recipe requires its frozen output budget")
            limits = GraphLimits(
                message_bytes=DENSE_GRAPH_OUTPUT_BYTES,
                array_bytes=DENSE_GRAPH_STORAGE_BYTES,
                matrix_bytes=DENSE_GRAPH_STORAGE_BYTES,
                depth=128,
                resource_profile=DENSE_GRAPH_PROFILE,
            )
        else:
            kwargs.setdefault("output_limit", 16 * 1024 * 1024)
            limits = GraphLimits(message_bytes=kwargs["output_limit"], depth=128)
        if kwargs.pop("graph_limits", limits) != limits:
            raise ValueError("Matrix condition requires its frozen resource bounds")
        self.inner = UpstreamJudge(
            protocol=4, graph_transport="delta-v1", graph_limits=limits, **kwargs
        )

    def revise(self, task):
        return revised_task(task, self.track)

    def configuration(self, task):
        if task.digest != self.revise(task).digest:
            raise ValueError("Revise the matrix task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _, requirement, _ = REVISIONS[self.track]
        return payload, {
            "track": self.track,
            "source": source_manifest(),
            "release_eligible": False,
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite]["digest"],
            "public_contract_digest": task.public.digest,
            "task_digest": task.digest,
            "public_contract": requirement,
            "input_mutation": (
                "immutable Python integer"
                if number == 145
                else "permitted; original expectations frozen before dispatch"
            ),
            "runtime_qualification": "unqualified; complete valid controls must pass",
            "inner": inner,
            "limitations": [
                "All declared widths appear; repeat controls cover selected call histories"
                if number == 145
                else "Finite authored inputs do not exhaust the declared public domain",
                "Construction methods and native object provenance are not attested",
                "Output extraction depends on the pinned Qiskit Operator runtime",
                "Some valid matrix representations require qualified registered-native storage",
                "Isolated controls, resource calibration and independent admission are pending",
            ],
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
