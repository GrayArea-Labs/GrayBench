import json
from pathlib import Path
from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    103: "qhe103-fake-operation-catalog-graph-v2",
    114: "qhe114-directed-coupling-map-graph-v1",
    115: "qhe115-target-placements-graph-v1",
    124: "qhe124-cairo-noise-channels-graph-v1",
    131: "qhe131-fake-backend-info-graph-v2",
    135: "qhe135-readout-probabilities-graph-v1",
}
ARGUMENTS = {
    103: "operation_name='ecr'",
    114: "",
    115: "",
    124: "",
    131: "backend_name",
    135: "qubit_zero=(0.3, 0.2), default=(0.02, 0.03)",
}
POLICY = "unique_entrypoint_fence_v4"
IMPORTS = """import inspect
from qiskit.circuit import Parameter
from qiskit.circuit.library import CXGate, UGate
from qiskit.transpiler import CouplingMap, Target, InstructionProperties
from qiskit_aer.noise import NoiseModel, ReadoutError
from qiskit_ibm_runtime import fake_provider
from qiskit_ibm_runtime.fake_provider import FakeCairoV2
"""
ALTERNATIVE = {
    103: """backends = []
for label in dir(fake_provider):
    kind = getattr(fake_provider, label)
    if inspect.isclass(kind) and issubclass(kind, fake_provider.fake_backend.FakeBackendV2):
        if kind is not fake_provider.fake_backend.FakeBackendV2:
            backends.append((label, kind()))
return [label for label, backend in reversed(backends) if operation_name in backend.operation_names]
""",
    114: """cmap = CouplingMap()
for qubit in range(8):
    cmap.add_physical_qubit(qubit)
for origin in reversed(range(6)):
    cmap.add_edge(origin, origin + 1)
return cmap
""",
    115: """target = Target(num_qubits=2)
theta, phi, lam = map(Parameter, ('theta', 'phi', 'lambda'))
cargs = {(1, 0): InstructionProperties(1e-7, 0.01), (0, 1): InstructionProperties(2e-7, 0.02)}
uargs = {(1,): InstructionProperties(1e-8, 0.01), (0,): InstructionProperties(2e-8, 0.02)}
target.add_instruction(CXGate(), cargs)
target.add_instruction(UGate(theta, phi, lam), uargs)
return target
""",
    124: """from qiskit.quantum_info import Kraus
from qiskit_aer.noise import QuantumError
model = NoiseModel.from_backend(FakeCairoV2())
channels = model._local_quantum_errors['ecr']
key = next(iter(channels))
operation = Kraus(channels[key].to_quantumchannel()).to_instruction()
channels[key] = QuantumError(operation)
return model
""",
    131: """for label in dir(fake_provider):
    cls = getattr(fake_provider, label)
    if not inspect.isclass(cls) or not issubclass(cls, fake_provider.fake_backend.FakeBackendV2):
        continue
    if cls is fake_provider.fake_backend.FakeBackendV2:
        continue
    backend = cls()
    if backend.name == backend_name:
        config = backend.configuration()
        coupling = config.coupling_map
        supported = getattr(config, 'supported_instructions', None)
        return {
            'num_qubits': config.num_qubits,
            'coupling_map': (
                None if coupling is None else [tuple(edge) for edge in reversed(coupling)]
            ),
            'supported_instructions': None if supported is None else tuple(reversed(supported)),
        }
raise ValueError(backend_name)
""",
    135: """def confusion(pair):
    p, q = pair
    return ReadoutError([[1-p, p], [q, 1-q]])
model = NoiseModel()
model.add_readout_error(confusion(qubit_zero), (0,))
model.add_all_qubit_readout_error(confusion(default))
return model
""",
}
REUSED_READOUT = (
    ALTERNATIVE[135]
    .replace(
        "model = NoiseModel()",
        """if not hasattr(noise_model_with_readouterror, 'saved'):
    noise_model_with_readouterror.saved = NoiseModel()
model = noise_model_with_readouterror.saved
model.reset()""",
    )
    .replace("model.add_readout_error", "if qubit_zero != default:\n    model.add_readout_error")
)
WRONG = [
    (
        103,
        ALTERNATIVE[103].replace(
            "return [label for",
            "return ['FakeCairoV2'] + [label for",
        ),
        "duplicate provider",
        1,
    ),
    (
        103,
        ALTERNATIVE[103].replace("operation_name in backend", "'ecr' in backend"),
        "operation catalog",
        2,
    ),
    (
        114,
        ALTERNATIVE[114].replace("return cmap", "cmap.add_edge(2, 3)\nreturn cmap"),
        "directed edges",
        1,
    ),
    (
        114,
        ALTERNATIVE[114].replace(
            "return cmap", "cmap.add_physical_qubit(8)\ncmap.graph.remove_node(7)\nreturn cmap"
        ),
        "physical qubits",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace("UGate(theta, phi, lam)", "UGate(0, 0, 0)"),
        "independent parameters",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace(
            "InstructionProperties(1e-7, 0.01)", "InstructionProperties(1e-7, 0)"
        ),
        "nonzero error",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace("UGate(theta, phi, lam)", "UGate(phi, theta, lam)"),
        "independent parameters",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace(
            "target.add_instruction(CXGate(), cargs)",
            """gate = CXGate().to_mutable()
gate.num_qubits = 3
target.add_instruction(gate, cargs)""",
        ),
        "directed placements",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace(
            "target.add_instruction(CXGate(), cargs)",
            """gate = CXGate().to_mutable()
gate.name = 'cz'
target.add_instruction(gate, cargs, name='cx')""",
        ),
        "directed placements",
        1,
    ),
    (
        115,
        ALTERNATIVE[115].replace(
            "UGate(theta, phi, lam)", "UGate(theta, Parameter('phi', uuid=theta.uuid), lam)"
        ),
        "independent parameters",
        1,
    ),
    (
        124,
        """model = NoiseModel.from_backend(FakeCairoV2())
model._custom_noise_passes.clear()
return model
""",
        "delay relaxation",
        1,
    ),
    (
        124,
        """model = NoiseModel.from_backend(FakeCairoV2())
model._custom_noise_passes[0]._dt *= 1.2
return model
""",
        "delay relaxation",
        1,
    ),
    (
        124,
        """model = NoiseModel.from_backend(FakeCairoV2())
channels = model._local_quantum_errors['ecr']
first, second, *_ = channels
channels[first] = channels[second]
return model
""",
        "quantum",
        1,
    ),
    (
        124,
        """from qiskit import QuantumCircuit
from qiskit.quantum_info import Kraus
from qiskit_aer.noise import QuantumError
model = NoiseModel.from_backend(FakeCairoV2())
channels = model._local_quantum_errors['x']
wrapped = QuantumCircuit(1, name='id')
wrapped.append(Kraus(channels[(0,)].to_quantumchannel()).to_instruction(), [0])
branch = QuantumCircuit(1)
branch.append(wrapped.to_instruction(), [0])
channels[(0,)] = QuantumError(branch)
return model
""",
        "quantum",
        1,
    ),
    (
        131,
        """config = FakeCairoV2().configuration()
return {
    'num_qubits': config.num_qubits,
    'coupling_map': config.coupling_map,
    'supported_instructions': config.supported_instructions,
}
""",
        "backend qubit count",
        2,
    ),
    (
        131,
        ALTERNATIVE[131].replace("raise ValueError(backend_name)", "return None"),
        "unknown backend",
        8,
    ),
    (
        135,
        ALTERNATIVE[135].replace(
            "model = NoiseModel()",
            "model = NoiseModel()\nqubit_zero = (0.3, 0.2)\ndefault = (0.02, 0.03)",
        ),
        "readout probabilities",
        2,
    ),
    (135, ALTERNATIVE[135].replace("p, q = pair", "q, p = pair"), "readout probabilities", 1),
    (
        135,
        ALTERNATIVE[135].replace("confusion(qubit_zero), (0,)", "confusion(qubit_zero), (1,)"),
        "readout positions",
        1,
    ),
]
CALLS = {103: 6, 114: 1, 115: 1, 124: 1, 131: 8, 135: 5}


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGUMENTS[number]}):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-backend-profile>", "exec"), scope)
    return scope[entry]


@pytest.fixture(scope="module", autouse=True)
def package_versions():
    from importlib.metadata import version

    pytest.importorskip("qiskit_aer")
    pytest.importorskip("qiskit_ibm_runtime")
    assert version("qiskit") == "2.4.2"
    assert version("qiskit-aer") == "0.17.0"
    assert version("qiskit-ibm-runtime") == "0.45.0"


def test_backend_routes_freeze_both_suites(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    map_file = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((map_file / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Backend profiles",
        model,
        sources,
        IMAGE,
        extraction=POLICY,
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for number, source, route in zip(RECIPES, sources, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(route)
        assert route.source == source
        assert route.public.prompt_format == source.public.prompt_format
        assert route.condition.recipe == RECIPES[number]
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in route.public.prompt
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(route.revised) == route.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"upstream_test": "changed"}))
        prepared = adapter(model.adapter).prepare(
            model, route.public, frozen.protocol.system_prompt
        )
        assert prepared.digest == frozen.protocol.request_digests[task_key(route)]
        request = canonical(prepared.body)
        assert canonical(route.revised.upstream_test)[1:-1] not in request
        assert canonical(route.revised.canonical_solution)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
def test_backend_references_and_alternatives(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    parts = extract(task.canonical_solution, task.public, POLICY)
    assert not parts.error
    answers = [
        parts.public_prefix + parts.code,
        authored(number, entry, ALTERNATIVE[number]),
    ]
    if number == 135:
        answers.append(authored(number, entry, REUSED_READOUT))
    for answer in answers:
        calls = run_graph_control(task, judge, compile_candidate(answer, entry))
        assert len(calls) == CALLS[number]


@pytest.mark.parametrize(("number", "body", "reason", "calls"), WRONG)
def test_backend_rejects_incorrect_profiles(pinned, number, body, reason, calls):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    candidate = compile_candidate(authored(number, entry, body), entry)
    observed = 0

    def count(*args, **kwargs):
        nonlocal observed
        observed += 1
        return candidate(*args, **kwargs)

    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, count)
    assert observed == calls
