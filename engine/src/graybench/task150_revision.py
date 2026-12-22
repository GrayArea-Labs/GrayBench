"""Deterministic control-flow semantics for the pinned QHE loop family."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

TRACK = "qhe150-conditional-loop-graph-v1"
# V2 changes only the public wording of the CX control (issue 52). The checker
# has always required control qubit 0, target qubit 1 and a closed control.
TRACK_V2 = "qhe150-conditional-loop-graph-v2"
TRACKS = (TRACK, TRACK_V2)
OUTPUT_BYTES = 16 * 1024 * 1024
COUNTS = (1, 2, 3, 6, 4, 8, 5, 7, 2)
SOURCE_DIGESTS = {
    "normal": "bb9547b6f324989f3b9a50cc98a2c014fe3f868dd67e4e7f6a8c61857d950d7e",
    "hard": "d252f22c4627e820789be38f586df71d6fd5486b3c1d9bbd4de0f57a62ef5a53",
}
# Only the prompt and checker are replaced in a task revision.
SOURCE_CONTEXT_DIGESTS = {
    "normal": "bbdc0ad30e679cb3af56e9d8895dd616d78046c36536ca1481af07ab41117b59",
    "hard": "6a279570c4eb4d5b0ea6f60a2e4fc430e7513bf46eb37773e85132d968b8eadf",
}
NORMAL_HEADER = (
    "from qiskit import QuantumCircuit\n"
    "from numpy import pi\n"
    "def for_loop_circuit(qc: QuantumCircuit, n: int) -> QuantumCircuit:\n"
)
REQUIREMENT = (
    "Given a Qiskit 2.4.2 QuantumCircuit qc with 2 to 5 qubits and 1 to 3 classical bits "
    "and a Python integer n from 1 to 8, return qc or a circuit with its original width, "
    "ordered instructions and global phase. The input may already contain H, X, CX and "
    "measurements. Append one ForLoopOp whose iteration values are 0 through n-1 in order. "
    "In each iteration i, apply RY(pi*i/n) and H to qubit 0, apply CX from qubit 0 to qubit 1 "
    "with control on 1, "
    "and measure qubit 0 into classical bit 0. Use one IfElseOp after the measurement. "
    "The selected branch must perform only a BreakLoopOp when bit 0 is 1 and no operations "
    "when it is 0. Break spans the enclosing loop's resources. The condition may use bit 0 "
    "or its single-bit register and may use equality or Boolean expressions with equality, "
    "inequality, AND, OR, XOR, logical NOT, Boolean or unsigned integer literals and casts. "
    "Use absolute tolerance 1e-10 for the rotation angle and preserved global phase modulo 2*pi. "
    "Bit numbers refer to their circuit positions, including across registers. "
    "Register names, instruction labels and builder style are unrestricted "
    "within the registered graph interface and resource limits."
)
REQUIREMENT_V2 = REQUIREMENT.replace(
    "apply CX from qubit 0 to qubit 1 with control on 1, ",
    "apply CX with control qubit 0 and target qubit 1, with the control "
    "active when qubit 0 is 1 (closed control, ctrl_state=1), ",
)
REQUIREMENTS = {TRACK: REQUIREMENT, TRACK_V2: REQUIREMENT_V2}

# Executed only in the trusted graph judge, over reconstructed circuit data.
CHECK = f"""def check(candidate):
    from importlib.metadata import version
    from math import isclose, isfinite, pi, remainder, tau
    from operator import and_, eq, ne, or_, xor

    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.circuit import BreakLoopOp, Clbit, ForLoopOp, IfElseOp, Measure, Parameter
    from qiskit.circuit import ParameterExpression
    from qiskit.circuit.classical import expr, types
    from qiskit.circuit.library import CXGate, HGate, RYGate

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for Task 150 loop checking')

    def scopes(circuit, qubits, clbits):
        data = circuit._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(qubits) and intrinsic.num_clbits == len(clbits), (
            'Incorrect circuit or control-flow block width'
        )
        return (
            data, intrinsic,
            dict(zip(intrinsic.qubits, qubits, strict=True)),
            dict(zip(intrinsic.clbits, clbits, strict=True)),
        )

    def wires(instruction, qpos, cpos):
        assert all(bit in qpos for bit in instruction.qubits), 'Unknown qubit operands'
        assert all(bit in cpos for bit in instruction.clbits), 'Unknown classical operands'
        qubits = tuple(qpos[bit] for bit in instruction.qubits)
        clbits = tuple(cpos[bit] for bit in instruction.clbits)
        assert len(set(qubits)) == len(qubits) and len(set(clbits)) == len(clbits), (
            'Duplicate operands'
        )
        return qubits, clbits

    def signatures(items, qpos, cpos):
        return tuple(
            (item.operation.base_class, item.name, wires(item, qpos, cpos), tuple(item.params))
            for item in items
        )

    def bit_value(target, positions, measured):
        if type(target) is ClassicalRegister and len(target) == 1:
            target = target[0]
        assert type(target) is Clbit and positions.get(target) == 0, (
            'Break condition must read the measured bit'
        )
        return measured

    binary = {{
        expr.Binary.Op.EQUAL: eq,
        expr.Binary.Op.NOT_EQUAL: ne,
        expr.Binary.Op.LOGIC_AND: and_,
        expr.Binary.Op.LOGIC_OR: or_,
        expr.Binary.Op.BIT_AND: and_,
        expr.Binary.Op.BIT_OR: or_,
        expr.Binary.Op.BIT_XOR: xor,
    }}

    def cast(value, target_type):
        if type(target_type) is types.Bool:
            return bool(value)
        assert type(target_type) is types.Uint and 1 <= target_type.width <= 1024, (
            'Expected a Boolean or unsigned integer value'
        )
        return int(value) & ((1 << target_type.width) - 1)

    def predicate(node, positions, measured):
        if type(node) is tuple:
            target, value = node
            assert type(value) in (int, bool) and value in (0, 1), 'Invalid bit comparison'
            return bit_value(target, positions, measured) == value
        if type(node) is expr.Var:
            return bit_value(node.var, positions, measured)
        if type(node) is expr.Value:
            assert type(node.value) in (int, bool) and node.value >= 0, 'Invalid bit literal'
            value = cast(node.value, node.type)
            assert value == node.value, 'Literal exceeds its declared type'
            return value
        if type(node) is expr.Cast:
            return cast(predicate(node.operand, positions, measured), node.type)
        if type(node) is expr.Unary and node.op is expr.Unary.Op.LOGIC_NOT:
            return not predicate(node.operand, positions, measured)
        if type(node) is expr.Binary and node.op in binary:
            return binary[node.op](
                predicate(node.left, positions, measured),
                predicate(node.right, positions, measured),
            )
        raise AssertionError('Unsupported measured-bit condition')

    def verify_break(branch, branch_qubits, branch_clbits, loop_qubits, loop_clbits, measured):
        if branch is None:
            assert measured == 0, 'Missing break for measured 1'
            return
        data, _, qpos, cpos = scopes(branch, branch_qubits, branch_clbits)
        if measured == 0:
            assert not data, 'Unexpected break or operation for measured 0'
            return
        assert len(data) == 1 and type(data[0].operation) is BreakLoopOp, (
            'Expected a single break for measured 1'
        )
        stop = data[0]
        qbits, cbits = wires(stop, qpos, cpos)
        assert set(qbits) == set(loop_qubits) and set(cbits) == set(loop_clbits), (
            'Break must span the whole loop'
        )

    def verify_rotation(item, parameter, n):
        assert len(item.params) == 1, 'Expected one rotation angle'
        angle = item.params[0]
        try:
            for index in range(n):
                value = angle
                if isinstance(value, ParameterExpression):
                    assert not (value.parameters - {{parameter}}), 'Unknown rotation parameter'
                    if value.parameters:
                        value = value.bind({{parameter: index}})
                    value = value.numeric()
                assert type(value) in (int, float) and isfinite(value), 'Invalid rotation'
                assert isclose(value, pi * index / n, rel_tol=0, abs_tol=1e-10), (
                    f'Incorrect rotation at iteration {{index}}'
                )
        except (TypeError, ValueError, OverflowError) as exc:
            raise AssertionError('Invalid rotation angle') from exc

    def verify_loop(item, qpos, cpos, n):
        assert type(item.operation) is ForLoopOp, 'Expected a for loop'
        loop_qubits, loop_clbits = wires(item, qpos, cpos)
        indices, parameter, body = item.params
        assert type(indices) in (range, list, tuple) and len(indices) == n and (
            tuple(indices) == tuple(range(n))
        ), f'Incorrect iteration values for n={{n}}'
        assert parameter is None or isinstance(parameter, Parameter), 'Invalid loop parameter'
        data, intrinsic, qpos, cpos = scopes(body, loop_qubits, loop_clbits)
        assert len(data) == 5, 'Expected five operations in the loop body'
        assert signatures(data[1:4], qpos, cpos) == (
            (HGate, 'h', ((0,), ()), ()),
            (CXGate, 'cx', ((0, 1), ()), ()),
            (Measure, 'measure', ((0,), (0,)), ()),
        ), 'Incorrect loop operation or operands'
        rotation = data[0]
        assert (
            rotation.name == 'ry' and rotation.operation.base_class is RYGate
            and wires(rotation, qpos, cpos) == ((0,), ())
        ), 'Incorrect rotation operands'
        verify_rotation(rotation, parameter, n)
        conditional = data[4]
        assert type(conditional.operation) is IfElseOp, 'Expected a conditional break'
        branch_qubits, branch_clbits = wires(conditional, qpos, cpos)
        condition = native_operation(conditional, intrinsic).condition
        branches = conditional.params
        assert len(branches) in (1, 2), 'Invalid conditional break blocks'
        for measured in (0, 1):
            selected = 0 if predicate(condition, cpos, measured) else 1
            branch = branches[selected] if selected < len(branches) else None
            verify_break(branch, branch_qubits, branch_clbits, loop_qubits, loop_clbits, measured)

    split = QuantumCircuit(
        QuantumRegister(2, 'first'), QuantumRegister(3, 'spectators'),
        ClassicalRegister(1, 'measurement'), ClassicalRegister(2, 'other'),
    )
    split.h(4)
    split.cx(4, 1)
    split.measure(4, 2)
    split.global_phase = 0.37
    prefix = QuantumCircuit(4, 2, global_phase=-0.31)
    prefix.x(0)
    prefix.measure(0, 0)
    prefix.h(1)
    circuits = (
        QuantumCircuit(2, 1), QuantumCircuit(2, 1), split, QuantumCircuit(3, 2),
        prefix, QuantumCircuit(5, 3), QuantumCircuit(2, 1),
        QuantumCircuit(3, 1), QuantumCircuit(2, 1),
    )
    for n, source in zip({COUNTS!r}, circuits, strict=True):
        qubits, clbits = range(source.num_qubits), range(source.num_clbits)
        original, _, qpos, cpos = scopes(source, qubits, clbits)
        phase = original.global_phase
        prefix_signature = signatures(original, qpos, cpos)
        result = candidate(source, n)
        assert isinstance(result, QuantumCircuit), 'Expected a QuantumCircuit'
        data, _, qpos, cpos = scopes(result, qubits, clbits)
        try:
            phase_error = remainder(float(data.global_phase) - phase, tau)
        except (TypeError, ValueError, OverflowError) as exc:
            raise AssertionError('Invalid circuit global phase') from exc
        assert abs(phase_error) <= 1e-10, 'Changed input circuit global phase'
        assert len(data) == len(prefix_signature) + 1, 'Preserve the prefix and append one loop'
        assert signatures(data[:-1], qpos, cpos) == prefix_signature, 'Changed input prefix'
        verify_loop(data[-1], qpos, cpos, n)
"""


def revised_task(task, track=TRACK):
    requirement = REQUIREMENTS[track]
    suite = task.public.suite
    prompt = (
        NORMAL_HEADER + '    """' + requirement + '"""\n'
        if suite == "normal"
        else requirement + " Implement for_loop_circuit(qc, n) in Python."
    )
    if task.digest == SOURCE_DIGESTS[suite]:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "upstream_test": CHECK,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.upstream_test == CHECK
        and identity(context) == SOURCE_CONTEXT_DIGESTS[suite]
    ):
        return task
    raise ValueError("Expected exact pinned Task 150 source or its exact revision")


class ConditionalLoopJudge:
    def __init__(self, track=TRACK, **kwargs):
        if track not in TRACKS:
            raise ValueError("Unknown Task 150 condition")
        self.track = track
        if kwargs.pop("protocol", 4) != 4:
            raise ValueError("Task 150 requires graph protocol 4")
        if kwargs.pop("graph_transport", "delta-v1") != "delta-v1":
            raise ValueError("Task 150 requires delta graph transport")
        if kwargs.pop("graph_batch", "none") != "none":
            raise ValueError("Task 150 requires individual calls")
        if kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES:
            raise ValueError("Task 150 requires its frozen output budget")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if kwargs.pop("graph_limits", limits) != limits or kwargs.pop(
            "graph_state_limit", None
        ) not in (None, OUTPUT_BYTES):
            raise ValueError("Task 150 requires its frozen graph limits")
        if kwargs.pop("trusted_observation_policy", None) is not None:
            raise ValueError("Task 150 uses a structural judgment")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=OUTPUT_BYTES,
            graph_limits=limits,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.track)

    def configuration(self, task):
        if task != self.revise(task):
            raise ValueError("Revise Task 150 before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.track,
            "source": source_manifest(),
            "source_task_digest": SOURCE_DIGESTS[task.public.suite],
            "task_digest": task.digest,
            "public_task_digest": task.public.digest,
            "public_contract": REQUIREMENTS[self.track],
            "iteration_counts": list(COUNTS),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
