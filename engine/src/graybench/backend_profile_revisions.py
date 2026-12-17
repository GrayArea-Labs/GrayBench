"""Pinned backend profiles, coupling, target and noise evaluation recipes."""

from pathlib import Path
from textwrap import indent

from graybench.graph_rpc import QISKIT_COUPLING_MAP, RETURN_OR_VALUE_ERROR, RETURN_REQUIRED
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

COUPLING_MAP_RECIPE = "qhe114-directed-coupling-map-graph-v1"
BACKEND_PROFILE_RETURN_POLICIES = {COUPLING_MAP_RECIPE: QISKIT_COUPLING_MAP}


BACKEND_RECIPES = {
    "qhe103-fake-operation-catalog-graph-v1": (
        103,
        "fake_providers_v2_with_ecr",
        "operation_name='ecr'",
    ),
    "qhe103-fake-operation-catalog-graph-v2": (
        103,
        "fake_providers_v2_with_ecr",
        "operation_name='ecr'",
    ),
    COUPLING_MAP_RECIPE: (
        114,
        "create_and_modify_coupling_map",
        "",
    ),
    "qhe115-target-placements-graph-v1": (
        115,
        "create_target",
        "",
    ),
    "qhe124-cairo-noise-channels-graph-v1": (
        124,
        "gen_noise_model",
        "",
    ),
    "qhe131-fake-backend-info-graph-v1": (
        131,
        "backend_info",
        "backend_name",
    ),
    "qhe131-fake-backend-info-graph-v2": (
        131,
        "backend_info",
        "backend_name",
    ),
    "qhe135-readout-probabilities-graph-v1": (
        135,
        "noise_model_with_readouterror",
        "qubit_zero=(0.3, 0.2), default=(0.02, 0.03)",
    ),
}
SOURCE_RECORDS = {
    (103, "normal"): (
        "194ff42191c25ad5a37edcbdaccf2f65f82ba105586d47134e8bd4e437b2e16f",
        "87466155e8d5aab36a26a2da413d5a776738792153c1100cb999593310a8c6ee",
    ),
    (114, "normal"): (
        "a40e65dfebe6c2e7cbe31f31c4bff485bf8b33942f98062d30ba3e35757502b1",
        "a55acf8fafdb061ea2507a87115ce8581465cf8ee0dc02d906834b99cc655514",
    ),
    (115, "normal"): (
        "fab7d10842b0df5a7bf9be1c77e651ed978db7bd8a531c683e765a7626512c13",
        "6e82e1772e9eb583140a2bcc3a567013a6c34fa133b0e1c4c8eb7f3a803d3f73",
    ),
    (124, "normal"): (
        "cfbf1691000f8225114a3119f1bdc9e3ee5794a2d88db8f83f2054ac80334b44",
        "55cde9722be0f13b14c8e0acd43f6c9ac8a74abe3c45be888fcbbc37e33c212f",
    ),
    (131, "normal"): (
        "a812e300a422d205586d16d58893767c5141f19f2598156887badb44577e8939",
        "8a007cd9733f76dc56e58e496d1a0da8c3fb135e118ccf4b3cb2dc83e62a7212",
    ),
    (135, "normal"): (
        "48c60a8bfda323f804aea7163ebdae02158737520b913b7052873db55c12c9f8",
        "9f19047cf1579f05a3cfc2f3052412847fc489f2c991f616a679ba62a493fe14",
    ),
    (103, "hard"): (
        "70faea4480fb98988e205e8a23e786c2faf39a079d310838f21432de9db69243",
        "d281a4327c9103a1aa52ef5cd2bbff6b552f43c4cd8be20751313ce446ab06e1",
    ),
    (114, "hard"): (
        "7b70f9f6c9f7974dc94785fec5d413ad7f7c0621d4ec8dc07a7169d752a949ff",
        "6229968557df561dd4d16575d64f6cb33d8ecefa22a0ea0ea8e09d088973b8c7",
    ),
    (115, "hard"): (
        "f121cd556732ce734f18c66c3b8d431b1ad9c52c41c53806eea80feadc361a79",
        "7eef7624abdf3fc3887185facd46081e37dd7995baede8606796a7d45364037d",
    ),
    (124, "hard"): (
        "1b0141c258a7651f92c8c3d79296512c96c14c3e73eb458b65ab475d287d81ec",
        "1c0cbc129c3c1ddda9a3e3e2f728b12c67170b70c088af1b023f347ee426a05f",
    ),
    (131, "hard"): (
        "72553ddb53f4972cc256c45b87fc55e9384255b74e18288f85ca1697e6d83b4c",
        "dcab3c9f84f5da49a82469949da34749e126ab86e5a17da06fd100d8ee68815a",
    ),
    (135, "hard"): (
        "2e72031ead5265c5e1e4591d39533f9b3400b7307021cbcfcd16bec6ab52de85",
        "1d4e0ac8109d63c086d3140391032bb1f3b4448701842faf5120514702e234a8",
    ),
}
COMMON = (
    " Use Python 3.12 with Qiskit 2.4.2, Qiskit IBM Runtime 0.45.0 and Qiskit Aer 0.17.0. "
    "Use local installed snapshots. The graph message, state and cumulative output limits "
    "are each 16 MiB, with depth 128, at most 100,000 nodes and edges, and 512 KiB each of "
    "array and matrix storage."
)
NOISE = (
    " The registered NoiseModel projection uses native quantum channels and readout matrices "
    "on at most two qubits per entry, with up to 512 entries per family, qubit indices "
    "0 through 255, and at most one standard delay-only RelaxationNoisePass."
)
CONTRACTS = {
    103: (
        "Return a list of distinct exported class names of concrete FakeBackendV2 subclasses "
        "in qiskit_ibm_runtime.fake_provider whose operation_names include operation_name. "
        "The argument defaults to 'ecr'. Match the given operation name exactly and return "
        "an empty list when none match. Names may be in any order. "
        "Use the installed fake backend snapshots and omit the base class itself."
    ),
    114: (
        "Return a Qiskit CouplingMap with physical qubits 0 through 7. Start with directed "
        "edges (0,1), (1,2), (2,3), (3,4), (4,5), then include (5,6) and isolated "
        "physical qubit 7. Return each of the six edges exactly once in any order. "
        "Qubit 7 has no incident edges."
    ),
    115: (
        "Return a Qiskit Target with two physical qubits and exactly four placements. "
        "Place UGate on (0,) and (1,), with three independent Parameter objects named "
        "theta, phi and lambda in that order. Place a closed-control CXGate on (0,1) "
        "and (1,0). Each placement has InstructionProperties with any finite duration "
        "strictly positive in seconds and finite error in (0,1]. Entry order is immaterial."
    ),
    124: (
        "Return the Aer NoiseModel from the installed FakeCairoV2 snapshot using standard "
        "NoiseModel.from_backend defaults. Preserve basis and noisy instruction names, "
        "physical qubits, readout probabilities, all directed local and global quantum "
        "channel actions, and the standard delay-only thermal relaxation pass. The judge "
        "uses the operations serialized for Aer. Each quantum error has at most 256 branches "
        "and 1024 operations. Supported operations are id, x, y, z, h, s, sdg, t, tdg, sx, "
        "sxdg, rx, ry, rz, p, u, cx, cy, cz, swap, cp, rxx, ryy, rzz, rzx, reset, pauli, "
        "unitary and kraus. Equivalent channel decompositions and entry order are accepted. "
        "The judge compares matrices "
        "and populations to 1e-10 absolute tolerance and relaxation times to 1e-10 relative "
        "tolerance." + NOISE
    ),
    131: (
        "Given backend_name, the exact case-sensitive backend.name of an exported local "
        "FakeBackendV2 snapshot, return a dict with exactly num_qubits, coupling_map, and "
        "supported_instructions from its configuration(). Return the integer qubit count; "
        "return None if the configuration coupling map is None, otherwise distinct ordered "
        "pairs of physical qubits for its directed edges. Return the distinct configured "
        "supported instruction names or None when the configuration omits that field. "
        "The lists of edges and names may be in any order "
        "and may be tuples. Raise ValueError for an unknown name."
    ),
    135: (
        "Return an Aer NoiseModel containing only asymmetric one-qubit readout noise. "
        "qubit_zero and default are pairs of probabilities (p01, p10), with p01 the probability "
        "of reporting 1 given a true 0 and p10 the probability of reporting 0 given a true 1. "
        "Each rate is in [0,1] and each pair has at least one rate of 0.01 or greater. "
        "Use qubit_zero only for physical qubit 0 and default for all other qubits. "
        "When the rate pairs are equal, the default row alone is sufficient. "
        "The defaults are (0.3, 0.2) for qubit 0 and (0.02, 0.03) for the others. "
        "The judge compares each probability to 1e-10 absolute tolerance." + NOISE
    ),
}
REFERENCES = {
    103: """import inspect
from qiskit_ibm_runtime import fake_provider
base = fake_provider.fake_backend.FakeBackendV2
return [
    name for name, cls in inspect.getmembers(fake_provider, inspect.isclass)
    if cls is not base and issubclass(cls, base) and operation_name in cls().operation_names
]
""",
    114: """from qiskit.transpiler import CouplingMap
coupling = CouplingMap([(qubit, qubit + 1) for qubit in range(5)])
coupling.add_edge(5, 6)
coupling.add_physical_qubit(7)
return coupling
""",
    115: """from qiskit.circuit import Parameter
from qiskit.circuit.library import CXGate, UGate
from qiskit.transpiler import InstructionProperties, Target
target = Target(num_qubits=2)
target.add_instruction(
    UGate(*map(Parameter, ('theta', 'phi', 'lambda'))),
    {(q,): InstructionProperties(duration=1e-8, error=0.02) for q in range(2)},
)
target.add_instruction(
    CXGate(), {(q, 1 - q): InstructionProperties(duration=1e-7, error=0.04) for q in range(2)},
)
return target
""",
    124: """from qiskit_aer.noise import NoiseModel
from qiskit_ibm_runtime.fake_provider import FakeCairoV2
return NoiseModel.from_backend(FakeCairoV2())
""",
    131: """import inspect
from qiskit_ibm_runtime import fake_provider
base = fake_provider.fake_backend.FakeBackendV2
for _, cls in inspect.getmembers(fake_provider, inspect.isclass):
    if cls is not base and issubclass(cls, base):
        backend = cls()
        if backend.name == backend_name:
            config = backend.configuration()
            return {
                'num_qubits': config.num_qubits, 'coupling_map': config.coupling_map,
                'supported_instructions': getattr(config, 'supported_instructions', None),
            }
raise ValueError(backend_name)
""",
    135: """from qiskit_aer.noise import NoiseModel, ReadoutError

def readout(pair):
    p01, p10 = pair
    return ReadoutError([[1 - p01, p01], [p10, 1 - p10]])

model = NoiseModel()
model.add_all_qubit_readout_error(readout(default))
model.add_readout_error(readout(qubit_zero), [0])
return model
""",
}


def revised_task(task, recipe):
    number, entry, arguments = BACKEND_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"def {entry}({arguments}):\n"
    requirement = CONTRACTS[number] + COMMON
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("backend_profile_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nBACKEND_TASK = {number}\n"
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"], context["canonical_solution"], context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned backend profile task or its exact revision")


class BackendProfileJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = BACKEND_RECIPES[recipe]
        if recipe == "qhe103-fake-operation-catalog-graph-v2":
            if kwargs.setdefault("graph_call_exception_policy", RETURN_REQUIRED) != RETURN_REQUIRED:
                raise ValueError("Task 103 requires its frozen return policy")
        elif recipe == "qhe131-fake-backend-info-graph-v2":
            policy = kwargs.setdefault("graph_call_exception_policy", RETURN_OR_VALUE_ERROR)
            if policy != RETURN_OR_VALUE_ERROR:
                raise ValueError("Task 131 requires its frozen return or ValueError policy")
        else:
            policy = kwargs.get("graph_call_exception_policy")
            if policy is not None and (self.number not in (114, 135) or policy != RETURN_REQUIRED):
                raise ValueError("Backend profile does not support an explicit return requirement")
        return_policy = kwargs.get("graph_call_return_policy")
        if (
            return_policy is not None
            and BACKEND_PROFILE_RETURN_POLICIES.get(recipe) != return_policy
        ):
            raise ValueError("Backend profile does not support the graph return contract")
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Backend profile requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise backend profile before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[self.number] + COMMON,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
