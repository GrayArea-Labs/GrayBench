"""Protected reversible-oracle and Fourier-transform conditions."""

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

ALGORITHM_RECIPES = {
    "qhe23-constant-oracle-graph-v1": (23, "dj_constant_oracle", "", ""),
    "qhe24-oracle-classification-graph-v1": (
        24,
        "dj_algorithm",
        "oracle: QuantumCircuit",
        "oracle",
    ),
    "qhe36-bv-oracle-action-graph-v1": (36, "bv_function", "s: str", "s"),
    "qhe65-forward-qft-basis-graph-v1": (65, "QFT", "n: int", "n"),
    "qhe65-forward-qft-basis-graph-v2": (65, "QFT", "n: int", "n"),
    "qhe78-swapless-inverse-qft-graph-v1": (78, "qft_no_swaps", "num_qubits: int", "num_qubits"),
}
SOURCE_RECORDS = {
    (23, "normal"): (
        "2ed81b636bcb41b44cef42da831b65a74f399a41a546671b9aecae49da368d96",
        "1917509d0529a48aa1b115a5ce5b29f9668e4be5d5593e9b3f0657057d9e7441",
    ),
    (23, "hard"): (
        "27513a86aa182b884a4dac25c3b0f1c2b064c327eb5855b9ca8922320c5f82c4",
        "4a8d3ec04acac4d8cd032829df31e257a2c89e1c506b3078639a890fb6185020",
    ),
    (24, "normal"): (
        "823c63f649fa3971a8eca2cd955da95fa8c7b84344ec03720a78d338dfc2d883",
        "7af62725cbf49979ebd7141d6a0bedfdaf3c9c7bf2f99ba21ae6024f1e7af354",
    ),
    (24, "hard"): (
        "b8cfdc8130e8618ada75ba713ec994cf555d130d314ab3a31942dc30403288ba",
        "534ef36768ace38941f5d58b4fcec769121104ce0d04e9e488714a8a173e0f29",
    ),
    (36, "normal"): (
        "6d380679b2ce25c16fe1c42c2a99ae78223d36bea1afa768fe9c30247c6188fb",
        "89ad0270296ed25e7678a09c8c4f158f3354cb27cc232606551a1189c30c6371",
    ),
    (36, "hard"): (
        "62730f4e0fff24734b26d21442b7d515e3f8ca33a5e3d44eab0b1c15a58a9c44",
        "ee73626841a4d9b2b470a49ae8239060b576a9717de112abca01979654401dd0",
    ),
    (65, "normal"): (
        "8ed5c4ea384b154fa67dac2f0315ee9c376dbad81b8ea0c0888c729f404682c0",
        "b3d55e4dcf8556f70d46af7271962d7725da417def437c2b02d82b2ad3e07445",
    ),
    (65, "hard"): (
        "fefc7db230a37ffdde4a9989f6f5ede02ccba41f14f36caa9b655959123ef642",
        "4c48dacc91c62f094e90f5e0cd688e70a1ecda720b7a53082fdbdccd9ec37f48",
    ),
    (78, "normal"): (
        "c39205b6e3a640bf9afad987da584eead517e82679c56d6add6b1c4edf9992ee",
        "ac8e9525c4a9f44fa414a812e5ca46b143a9c108fdb92b6712f6e85b286191c1",
    ),
    (78, "hard"): (
        "9d81becbb91f096026800c7cc70f0d296f850864c6baf263b1894d67fac57325",
        "c6e872862811daaca5d9d5713d20fc9fac2a75cbb6c20cb38554518e015692e5",
    ),
}
REQUIREMENTS = {
    23: (
        "Return a three-qubit circuit for a constant Deutsch-Jozsa oracle. "
        "Qubits 0 and 1 are the preserved inputs and qubit 2 is the target. On every "
        "computational-basis input the circuit XORs a single constant bit into the target. "
        "Either constant is valid. The action on both target inputs is checked."
    ),
    24: (
        "Given a Qiskit QuantumCircuit on one to eight input qubits and a final target qubit, "
        "the oracle preserves its inputs and XORs a Boolean function value into the target "
        "on every computational-basis input. Its action may include an overall global phase. "
        "Return True when the Boolean function is constant and False otherwise. "
        "Return a Python or NumPy boolean. Nonconstant oracles can be balanced or unbalanced. "
        "The circuit may use graph-supported composite gate definitions. Classification is "
        "graded against the supplied oracle's truth table."
    ),
    36: (
        "Given a nonempty string s of one to six bits, return a Bernstein-Vazirani "
        "oracle with len(s) input qubits and one final target qubit. Preserve all input "
        "bits and XOR their dot product modulo two with s into the target. The rightmost "
        "character of s corresponds to qubit 0. The action is checked on both target inputs."
    ),
    65: (
        "Given an integer n from 0 through 8, return an n-qubit forward quantum Fourier "
        "transform circuit. The whole transform uses matrix entries exp(2*pi*i*r*c/D) "
        "/ sqrt(D) with D = 2**n, row r and column c. Include any wire reversal required "
        "for that action. After wrapper expansion, every unitary primitive must act on "
        "at most two qubits."
    ),
    78: (
        "Given an integer num_qubits from 0 through 8, return the inverse of the forward "
        "quantum Fourier transform with its final swaps omitted. For D = 2**num_qubits, "
        "the matrix entry is exp(-2*pi*i*r*rev(c)/D) / sqrt(D), where rev(c) reverses "
        "the num_qubits bits of column index c. The zero-width transform is an empty "
        "circuit. Expanded instructions must contain no Qiskit SWAP primitives."
    ),
}
CIRCUIT_RULE = (
    " Return a graph-supported Qiskit circuit with no classical bits or unbound parameters. "
    "Use Qiskit's little-endian basis with qubit 0 least significant, rows as outputs and "
    "columns as inputs. Use finite numeric unitary gates. Barriers and finite numeric "
    "global phase are allowed. Explicit plain Gate and Instruction definitions are expanded "
    "in operand order, to depth eight with at most 256 instructions including wrappers and "
    "barriers. The full matrix is compared up to one global phase at absolute tolerance "
    "1e-10 and zero relative tolerance."
)
GRAPH_RULE = (
    " Use the Qiskit 2.4.2 graph representation. The graph message, state and cumulative "
    "process output limits are 1 MiB. "
    f"The graph allows {ROTATION_GRAPH_LIMITS.depth} levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges, "
    f"and {ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)
NORMAL_RETURNS = {
    23: "QuantumCircuit",
    24: "bool",
    36: "QuantumCircuit",
    65: "QuantumCircuit",
    78: "QuantumCircuit",
}
NORMAL_IMPORTS = {
    24: "from qiskit.primitives import StatevectorSampler\nfrom numpy import isclose\n",
    65: "from numpy import pi\n",
    78: "from qiskit.circuit.library import QFT\n",
}


# V2 of Task 65 states that QFTGate cannot cross the graph (issue 52). The checker
# is unchanged. A returned QFTGate fails graph encoding and scores unsupported.
QFT_GATE_RECIPES = frozenset({"qhe65-forward-qft-basis-graph-v2"})
ARITY_RULE = "every unitary primitive must act on at most two qubits."
QFT_GATE_RULE = (
    ARITY_RULE + " QFTGate has no graph codec, so a returned circuit that contains a "
    "QFTGate scores unsupported. Return a synthesized circuit instead, for example "
    "synth_qft_full(n) or a decomposed QFTGate."
)
assert REQUIREMENTS[65].count(ARITY_RULE) == 1


def requirements(number, recipe=None):
    extra = "" if number == 24 else CIRCUIT_RULE
    requirement = REQUIREMENTS[number]
    if recipe in QFT_GATE_RECIPES:
        requirement = requirement.replace(ARITY_RULE, QFT_GATE_RULE)
    return requirement + extra + GRAPH_RULE


CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction
    from qiskit.circuit.library import GlobalPhaseGate, SwapGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for oracle and Fourier checks')
    task = ALGORITHM_TASK
    tolerance = 1e-10
    remaining = 256

    def primitives(source, wires, depth=0):
        nonlocal remaining
        assert isinstance(source, QuantumCircuit), 'Expected a QuantumCircuit'
        assert depth <= 8, 'Too many composite definition levels'
        # The graph admits lazy SDK circuit classes at the root and inside definitions.
        _ = source.data
        data = source._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(wires), 'Incorrect qubit count'
        assert intrinsic.num_clbits == 0, 'Unexpected classical bits'
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
        assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
        if task == 78 and not wires and depth == 0:
            assert not len(data), 'Expected an empty circuit at width zero'
        remaining -= len(data)
        assert remaining >= 0, 'Too many instructions including composite definitions'
        wire_map = dict(zip(intrinsic.qubits, wires, strict=True))
        for item in data:
            operation = native_operation(item, intrinsic)
            positions = tuple(wire_map[bit] for bit in item.qubits)
            if operation.base_class is Barrier:
                continue
            if operation.base_class is GlobalPhaseGate:
                assert np.isfinite(float(operation.params[0])), 'Invalid global phase'
                continue
            if type(operation) in (Gate, Instruction):
                definition = operation.definition
                assert definition is not None, 'Missing explicit gate definition'
                yield from primitives(definition, positions, depth + 1)
            else:
                yield operation, positions

    def action(circuit, width):
        nonlocal remaining
        remaining = 256
        actual = Operator(np.eye(1 << width, dtype=complex))
        for operation, wires in primitives(circuit, tuple(range(width))):
            assert isinstance(operation, Gate), 'Expected a unitary gate'
            if task == 65:
                assert len(wires) <= 2, 'Fourier primitive arity is greater than two'
            if task == 78:
                assert operation.base_class is not SwapGate, 'Found a SWAP primitive'
            try:
                part = Operator(operation)
            except (QiskitError, TypeError, ValueError) as error:
                raise AssertionError('Invalid numeric gate') from error
            matrix = part.data
            size = 1 << len(wires)
            assert (
                matrix.shape == (size, size)
                and np.isfinite(matrix).all()
                and np.allclose(matrix.conj().T @ matrix, np.eye(size), atol=tolerance, rtol=0)
            ), 'Expected a finite unitary gate'
            actual = actual.compose(part, qargs=wires)
        return actual.data

    def same_action(actual, expected):
        overlap = np.vdot(expected, actual)
        if not abs(overlap) > 0:
            return False
        phase = overlap / abs(overlap)
        return np.allclose(actual, phase * expected, atol=tolerance, rtol=0)

    def xor_matrix(width, f):
        # A column holds the unchanged input and the conditionally flipped high target.
        size = 1 << width
        half = size >> 1
        columns = np.arange(size)
        rows = [int(x) ^ (half * f(int(x) % half)) for x in columns]
        return np.eye(size, dtype=complex)[:, rows]

    if task == 23:
        actual = action(candidate(), 3)
        assert any(same_action(actual, xor_matrix(3, lambda x: bit)) for bit in (0, 1)), (
            'Incorrect constant oracle action'
        )
    elif task == 24:
        def affine(width, controls, offset, wrap):
            oracle = QuantumCircuit(width + 1, name='oracle', global_phase=0.125 if wrap else 0)
            if offset:
                oracle.x(width)
            for control in controls:
                oracle.cx(control, width)
            if not wrap:
                return oracle
            wrapped = QuantumCircuit(width + 1, name='oracle')
            wrapped.append(oracle.to_gate(), list(range(width + 1)))
            return wrapped

        def mark_pattern(complement):
            oracle = QuantumCircuit(3, name='oracle')
            if complement:
                oracle.x(2)
            oracle.x(0)
            oracle.ccx(0, 1, 2)
            oracle.x(0)
            return oracle

        cases = (
            (affine(1, (), 0, False), True),
            (affine(1, (0,), 1, False), False),
            (affine(1, (), 1, True), True),
            (mark_pattern(False), False),
            (affine(3, (0, 2), 0, True), False),
            (affine(3, (0, 0), 0, True), True),
            (mark_pattern(True), False),
            (affine(4, (), 1, False), True),
            (affine(4, (3,), 0, False), False),
            (affine(8, (1, 6), 1, True), False),
            (affine(8, (), 1, False), True),
        )
        for oracle, expected in cases:
            actual = candidate(oracle)
            assert type(actual) in (bool, np.bool_), 'Expected a boolean classification'
            assert bool(actual) is expected, 'Incorrect oracle classification'
    elif task == 36:
        samples = ('0', '1', '10', '01', '00', '11', '101', '110', '001',
                   '1111', '1000', '0011', '00000', '10100', '11111', '010101', '100001')
        for secret in samples:
            width = len(secret) + 1
            mask = int(secret, 2)
            wanted = xor_matrix(width, lambda x: (x & mask).bit_count() % 2)
            actual = action(candidate(secret), width)
            assert same_action(actual, wanted), 'Incorrect BV oracle action'
    else:
        for width in (0, 3, 1, 8, 2, 5, 4, 7, 6, 3):
            size = 1 << width
            rows = columns = np.arange(size, dtype=np.int64)
            if task == 78 and width:
                columns = np.array([int(f'{c:0{width}b}'[::-1], 2) for c in columns])
            residues = np.multiply.outer(rows, columns) % size
            angle = (2j if task == 65 else -2j) * np.pi / size
            wanted = np.exp(angle * residues) / np.sqrt(size)
            assert same_action(action(candidate(width), width), wanted), 'Incorrect Fourier action'
"""


def revised_task(task, recipe):
    number, entry, signature, call = ALGORITHM_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    contract = requirements(number, recipe)
    if suite == "normal":
        imports = "from qiskit import QuantumCircuit\n" + NORMAL_IMPORTS.get(number, "")
        prompt = (
            imports
            + f"def {entry}({signature}) -> {NORMAL_RETURNS[number]}:\n"
            + f'    """{contract}"""\n'
        )
    else:
        prompt = contract + f" Implement {entry}({call}) in Python."
    checker = CHECK.replace("ALGORITHM_TASK", str(number))
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned task or its exact oracle or Fourier revision")


class OracleFourierJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        limits = ROTATION_GRAPH_LIMITS
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
        ):
            raise ValueError("Oracle and Fourier checks require their frozen delta graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=limits,
            output_limit=OUTPUT_BYTES,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the oracle or Fourier task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _, _ = ALGORITHM_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": requirements(number, self.recipe),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
