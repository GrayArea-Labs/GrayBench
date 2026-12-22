"""Protected, task-specific checks of continuous one-qubit state coverage."""

from string import Template

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge
from graybench.value_wire import CIRCUIT_RECORD

EQUATOR_RECIPE = "qhe109-equator-coverage-graph-v1"
SPHERE_RECIPE = "qhe111-bloch-sphere-coverage-graph-v1"
EQUATOR_VALUE_RECIPE = "qhe109-equator-coverage-values-v1"
SPHERE_VALUE_RECIPE = "qhe111-bloch-sphere-coverage-values-v1"
# V2 states the checker's rotation rule concretely (issue 52). The checker is unchanged.
SPHERE_VALUE_RECIPE_V2 = "qhe111-bloch-sphere-coverage-values-v2"
VALUE_RECIPES = {
    EQUATOR_VALUE_RECIPE: (109, 1),
    SPHERE_VALUE_RECIPE: (111, 2),
    SPHERE_VALUE_RECIPE_V2: (111, 2),
}
BLOCH_RECIPES = {
    EQUATOR_RECIPE: (109, 1),
    SPHERE_RECIPE: (111, 2),
    **VALUE_RECIPES,
}
OUTPUT_BYTES = 1024 * 1024

# Pinned task digest and digest with only the public prompt and private checker omitted.
SOURCE_RECORDS = {
    (109, "normal"): (
        "57fe13aee71a83416691eadf4703308e25810e7c4c9dea13eabefe3bb5ffeb84",
        "638a26ea22f2f86d39319cd7dd3a448840207d372ec274e2c44936833e44e060",
    ),
    (109, "hard"): (
        "9c3909fb0487f1b04c41abb553e013196d6f9538d87654fc490174a01a198d31",
        "68f5ce34bc4438456019fd9603f183835b00681ffe36e071a3ab55128ad36981",
    ),
    (111, "normal"): (
        "18f195c725222fdb59d0875308f91b3089bf92a30c5b37c08dcfc7b732aa30a9",
        "6a89c9047399b43b635d7a09d10f485ba029f7aff49401e8210489f43f40009f",
    ),
    (111, "hard"): (
        "dd12d078bfd40c4caad53cc5ace2e52e6331bca4e3f0cd5f333209a0b74fa970",
        "bf92fbcf153319012c363cc2124027e4299a6f52dbfc9f26781cab78e047f243",
    ),
}
REQUIREMENTS = {
    109: (
        "Use exactly one real circuit parameter. Starting in |0>, the reachable pure states "
        "must cover exactly the Bloch sphere equator as the parameter varies over the reals."
    ),
    111: (
        "Use exactly two real circuit parameters. Starting in |0>, the reachable pure states "
        "must cover the whole Bloch sphere as the parameters vary independently over the reals. "
        "Return the circuit alone. This version scores state coverage and specifies no sampling "
        "distribution for the inputs."
    ),
}
COMMON_REQUIREMENTS = (
    " Return a Qiskit 2.4.2 QuantumCircuit with one qubit, no classical bits or variables, "
    "and at most two top-level unitary instructions. Barriers are allowed, with at most 32 "
    "instructions total. Supported operations are standard one-qubit rotations RX, RY, RZ, "
    "P, R, U, U1, U2, U3, other fixed standard one-qubit unitary gates, and fixed one-qubit "
    "UnitaryGate matrices. Variable angles must be affine in the real circuit parameters "
    "using addition, subtraction, multiplication or division with finite real coefficients. "
    "Each multiplication must have a constant operand and each divisor must be a nonzero "
    "constant. Symbolic angle expressions must support lossless graph replay in Qiskit 2.4.2. "
    "Use a finite numeric global phase. "
    "Use an independent fixed-axis rotation representation of the required coverage, after "
    "decomposing the supported gates and simplifying fixed, initial phase-only, and adjacent "
    "parallel-axis rotations. The checker uses numerical tolerances and requires stable binding. "
    "The graph message, state and cumulative process output limits are 1 MiB."
)
VALUE_REQUIREMENTS = COMMON_REQUIREMENTS.replace(
    " Symbolic angle expressions must support lossless graph replay in Qiskit 2.4.2.", ""
).replace(
    "The graph message, state and cumulative process output limits are 1 MiB.",
    "Coverage is judged on the circuit's logical instructions and angle expressions. "
    "The bridge and process output limits are 1 MiB.",
)
ABSTRACT_RULE = (
    "Use an independent fixed-axis rotation representation of the required coverage, after "
    "decomposing the supported gates and simplifying fixed, initial phase-only, and adjacent "
    "parallel-axis rotations."
)
EXPLICIT_RULE = (
    "The checker decomposes each gate into rotations about fixed axes: RX, RY and RZ about "
    "their own axes, P and U1 about Z, R(theta, phi) as RZ(-phi) then RX(theta) then "
    "RZ(phi), and U(theta, phi, lam) as RZ(lam) then RY(theta) then RZ(phi), with U2 as U "
    "with theta pi/2. It moves fixed gates and constant-angle rotations to the end, drops a "
    "first parameter-dependent rotation that leaves |0> unchanged, and merges adjacent "
    "parameter-dependent rotations about parallel axes. Exactly two parameter-dependent "
    "rotations must remain. The first must turn |0> along a great circle and the second axis "
    "must be perpendicular to the first. A circuit can cover the sphere and still fail this "
    "rule. For example, H followed by R(a, b) leaves three parameter-dependent rotations "
    "and fails."
)
assert ABSTRACT_RULE in VALUE_REQUIREMENTS
CONTRACT_REQUIREMENTS = {
    SPHERE_VALUE_RECIPE_V2: VALUE_REQUIREMENTS.replace(ABSTRACT_RULE, EXPLICIT_RULE),
}


def contract_requirements(recipe):
    if recipe in CONTRACT_REQUIREMENTS:
        return CONTRACT_REQUIREMENTS[recipe]
    return VALUE_REQUIREMENTS if recipe in VALUE_RECIPES else COMMON_REQUIREMENTS


# Only the trusted process receives this checker. The candidate circuit is a decoded value.
CHECK = Template("""def check(candidate):
    from importlib.metadata import version
    from itertools import product

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate
    from qiskit.circuit.library import (
        PhaseGate, RGate, RXGate, RYGate, RZGate, UGate, U1Gate, U2Gate, U3Gate, UnitaryGate,
    )
    from qiskit.quantum_info import Operator, Statevector

$imports

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for the Bloch coverage checker')
    dimensions = PARAMETER_COUNT
    tolerance = 1e-10
    x, y, z = np.eye(3)
    paulis = (
        np.array([[0, 1], [1, 0]]),
        np.array([[0, -1j], [1j, 0]]),
        np.array([[1, 0], [0, -1]]),
    )
    axis_by_gate = {RXGate: x, RYGate: y, RZGate: z, PhaseGate: z, U1Gate: z}
    affine_ops = {'ADD', 'SUB', 'RSUB', 'MUL', 'DIV', 'RDIV'}

$circuit_input
    data = circuit._data
    intrinsic = data.copy_empty_like()
    assert intrinsic.num_qubits == 1, 'Expected one qubit'
    assert intrinsic.num_clbits == 0, 'Unexpected classical storage'
    assert len(data) <= 32, 'Too many instructions including barriers'
    params = tuple(QuantumCircuit._from_circuit_data(data).parameters)
    assert len(params) == dimensions, f'Expected {dimensions} real circuit parameters'
    coefficients = {str(param.uuid): index + 1 for index, param in enumerate(params)}

    def constant(value):
        assert (
            isinstance(value, (int, float, np.integer, np.floating))
            and not isinstance(value, bool)
            and np.isfinite(float(value))
        ), 'Expected a finite real angle'
        result = np.zeros(dimensions + 1)
        result[0] = value
        return result

    def is_constant(angle):
        return not np.any(angle[1:])

    def affine(record):
        if type(record) is not dict:
            return constant(record)
        kind = record['kind']
        if kind in {'parameter_v1', 'vector_element_v1'}:
            result = constant(0)
            result[coefficients[record['uuid']]] = 1
            return result
        if kind == 'numpy_scalar_v1':
            return constant(decode_parameter(record))
        assert kind == 'expression_v1', 'Expected an affine angle'
        stack = []
        for step in record['program']:
            op = step['op']
            assert op in affine_ops, 'Expected an affine angle'
            for key in ('lhs', 'rhs'):
                if step[key] is not None:
                    stack.append(affine(step[key]))
            right, left = stack.pop(), stack.pop()
            if op in {'RSUB', 'RDIV'}:
                left, right = right, left
            if op == 'ADD':
                result = left + right
            elif op in {'SUB', 'RSUB'}:
                result = left - right
            elif op == 'MUL':
                assert is_constant(left) or is_constant(right), 'Expected an affine product'
                result = left[0] * right if is_constant(left) else left * right[0]
            else:
                assert is_constant(right) and right[0] != 0, 'Expected an affine quotient'
                result = left / right[0]
            assert np.all(np.isfinite(result)), 'Expected finite affine angle coefficients'
            stack.append(result)
        assert len(stack) == 1, 'Invalid affine angle'
        return stack[0]

    def rotation(axis, angle):
        cross = np.cross(axis, np.eye(3)).T
        return (
            np.cos(angle) * np.eye(3)
            + np.sin(angle) * cross
            + (1 - np.cos(angle)) * np.outer(axis, axis)
        )

    def fixed_map(operation):
        matrix = Operator(operation).data
        assert matrix.shape == (2, 2) and np.all(np.isfinite(matrix)), 'Invalid unitary matrix'
        adjoint = matrix.conj().T
        assert np.allclose(adjoint @ matrix, np.eye(2), atol=tolerance, rtol=0), (
            'Expected a unitary matrix'
        )
        return np.array([
            [np.trace(left @ matrix @ right @ adjoint).real / 2 for right in paulis]
            for left in paulis
        ])

    def rotations(operation$raw_argument):
        gate = operation.base_class
        if gate in axis_by_gate:
            return [(axis_by_gate[gate], affine($first_angle))]
        if gate in {UGate, U2Gate, U3Gate, RGate}:
            angles = $angles
            if gate is RGate:
                theta, phi = angles
                return [(z, -phi), (x, theta), (z, phi)]
            if gate is U2Gate:
                angles.insert(0, constant(np.pi / 2))
            theta, phi, lam = angles
            return [(z, lam), (y, theta), (z, phi)]
        assert gate is UnitaryGate or getattr(operation, '_standard_gate', None) is not None, (
            'Expected a supported one-qubit unitary'
        )
        assert not operation.is_parameterized(), 'Expected a supported affine rotation'
        return None

    fixed = np.eye(3)
    varying = []
    witness = QuantumCircuit(1)
$operations
        if operation.base_class is Barrier:
            continue
        assert isinstance(operation, Gate) and operation.num_qubits == 1, (
            'Expected a supported one-qubit unitary'
        )
        assert len(witness.data) < 2, 'Expected at most two unitary instructions'
        components = rotations(operation$raw_parameter)
        witness.append(operation, [0])
        if components is None:
            fixed = fixed_map(operation) @ fixed
            continue
        for axis, angle in components:
            if is_constant(angle):
                fixed = rotation(axis, angle[0]) @ fixed
                continue
            # Commute accumulated fixed rotations to the end, conjugating the next axis.
            axis = fixed.T @ axis
            if not varying and np.linalg.norm(np.cross(axis, z)) <= tolerance:
                continue
            if varying and np.linalg.norm(np.cross(axis, varying[-1][0])) <= tolerance:
                previous_axis, previous_angle = varying.pop()
                direction = 1 if np.dot(axis, previous_axis) >= 0 else -1
                axis, angle = previous_axis, previous_angle + direction * angle
                assert np.all(np.isfinite(angle)), 'Expected finite affine angle coefficients'
                if is_constant(angle):
                    fixed = fixed @ rotation(axis, angle[0])
                    continue
            varying.append((axis, angle))

    assert len(varying) == dimensions, 'Incorrect effective rotation sequence for coverage'
    axes, angles = zip(*varying, strict=True)
    assert abs(np.dot(axes[0], z)) <= tolerance, 'First rotation must trace a great circle'
    if dimensions == 1:
        assert np.linalg.norm(np.cross(fixed @ axes[0], z)) <= tolerance, (
            'Reachable states must lie on the equator'
        )
    else:
        assert abs(np.dot(*axes)) <= tolerance, 'Expected perpendicular axes for sphere coverage'
    offset = np.array([angle[0] for angle in angles])
    gains = np.array([angle[1:] for angle in angles])
    singular = np.linalg.svd(gains, compute_uv=False)
    assert singular[0] > 0 and singular[-1] > 1e-12 * singular[0], (
        'Expected independently bindable rotation angles'
    )

    # The axis and rank conditions establish continuous coverage. These bindings
    # separately verify the sign, order and parameter semantics against Qiskit.
    checkpoints = (0, np.pi / 2, np.pi, 3 * np.pi / 2)
    for target in product(checkpoints, repeat=dimensions):
        values = np.linalg.solve(gains, np.array(target) - offset)
        assert np.all(np.isfinite(values)), 'Angle binding must be finite'
        binding = dict(zip(params, values, strict=True))
        state = Statevector.from_instruction(witness.assign_parameters(binding)).data
        actual = np.array([np.vdot(state, pauli @ state).real for pauli in paulis])
        predicted = z
        for axis, angle in zip(axes, target, strict=True):
            predicted = rotation(axis, angle) @ predicted
        assert np.allclose(actual, fixed @ predicted, atol=1e-8, rtol=0), (
            'Qiskit state disagrees with the certified rotation sequence'
        )
""")

GRAPH_CHECK = {
    "imports": "    from graybench.graph_control_flow import native_operation\n"
    "    from graybench.symbolic_wire import decode_parameter, encode_parameter",
    "circuit_input": "    circuit = candidate()\n"
    "    assert type(circuit) is QuantumCircuit, 'Expected a QuantumCircuit'",
    "raw_argument": "",
    "first_angle": "encode_parameter(operation.params[0])",
    "angles": "[affine(encode_parameter(angle)) for angle in operation.params]",
    "operations": "    for item in data:\n        operation = native_operation(item, intrinsic)",
    "raw_parameter": "",
}
VALUE_CHECK = {
    "imports": "    from symbolic_wire import decode_parameter",
    "circuit_input": "    circuit, record = candidate()\n"
    "    assert type(circuit) is QuantumCircuit, 'Expected a QuantumCircuit'\n"
    "    assert type(record['phase']) in (int, float), 'Expected a numeric global phase'",
    "raw_argument": ", raw",
    "first_angle": "raw[0]",
    "angles": "[affine(angle) for angle in raw]",
    "operations": "    for item, original in zip(data, record['operations'], strict=True):\n"
    "        operation = item.operation",
    "raw_parameter": ", original['params']",
}


def revised_task(task, recipe):
    number, dimensions = BLOCH_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    values = recipe in VALUE_RECIPES
    requirement = REQUIREMENTS[number] + contract_requirements(recipe)
    prompt = (
        "from qiskit.circuit import QuantumCircuit, Parameter\n"
        "def circuit() -> QuantumCircuit:\n"
        f'    """{requirement}"""\n'
        if suite == "normal"
        else requirement + " Implement circuit() in Python."
    )
    checker = CHECK.substitute(VALUE_CHECK if values else GRAPH_CHECK).replace(
        "PARAMETER_COUNT", str(dimensions)
    )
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
    raise ValueError("Expected the exact pinned task or its exact Bloch coverage revision")


class BlochCoverageJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.requirements = contract_requirements(recipe)
        if recipe in VALUE_RECIPES:
            if (
                kwargs.pop("protocol", 3) != 3
                or kwargs.pop("result_policy", CIRCUIT_RECORD) != CIRCUIT_RECORD
                or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            ):
                raise ValueError("Bloch coverage requires its frozen circuit value limits")
            self.inner = UpstreamJudge(
                protocol=3, result_policy=CIRCUIT_RECORD, output_limit=OUTPUT_BYTES, **kwargs
            )
            return
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
        ):
            raise ValueError("Bloch coverage requires individual delta graph calls")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if (
            kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Bloch coverage requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=OUTPUT_BYTES,
            graph_limits=limits,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the Bloch coverage task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, dimensions = BLOCH_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENTS[number] + self.requirements,
            "coverage": "equator" if dimensions == 1 else "sphere",
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
