"""Required-return recipes distinguish a candidate exception from a wire limitation."""

import os
from pathlib import Path
from textwrap import indent

import pytest
from pydantic import ValidationError

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.mixed_task_conditions import (
    TASK_CONDITIONS,
    MixedTaskJudge,
    RecipeCondition,
    task_key,
)

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
RUNTIME_IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
PLAN_IMAGE = "sha256:" + "a" * 64
CASES = (
    (
        11,
        "qhe11-statevector-action-graph-v1",
        "qhe11-statevector-action-graph-v2",
        "circuit",
        "from qiskit.quantum_info import Statevector\nreturn Statevector.from_instruction(circuit)",
    ),
    (
        22,
        "qhe22-auckland-alap-schedule-graph-v1",
        "qhe22-auckland-alap-schedule-graph-v2",
        "circuit=None",
        None,
    ),
    (
        29,
        "qhe29-athens-layout-figure-graph-v1",
        "qhe29-athens-layout-figure-graph-v2",
        "physical=(0, 1)",
        None,
    ),
    (
        103,
        "qhe103-fake-operation-catalog-graph-v1",
        "qhe103-fake-operation-catalog-graph-v2",
        "operation_name='ecr'",
        "import inspect\nfrom qiskit_ibm_runtime import fake_provider\n"
        "base = fake_provider.fake_backend.FakeBackendV2\n"
        "return [name for name, cls in inspect.getmembers(fake_provider, inspect.isclass) "
        "if cls is not base and issubclass(cls, base) and operation_name in cls().operation_names]",
    ),
)
QHE_REQUIRED_RETURN_RECIPES = (
    (9, "qhe9-efficient-su2-layers-graph-v1"),
    (16, "qhe16-cairo-physical-compilation-graph-v1"),
    (33, "qhe33-trusted-seeded-circuit-batch-graph-v1"),
    (48, "qhe48-trusted-random-bytes-graph-v1"),
    (77, "qhe77-distribution-state-graph-v1"),
    (81, "qhe81-qasm2-bell-conversion-graph-v1"),
)
MIXED_CASES = (
    *QHE_REQUIRED_RETURN_RECIPES,
    (1, "qhe1-trusted-bell-counts-graph-v1"),
    (26, "qhe26-bell-wire-dag-graph-v1"),
    (27, "qhe27-hadamard-append-dag-graph-v1"),
    (31, "qhe31-trusted-seeded-bell-counts-graph-v1"),
    (40, "qhe40-trusted-vector-counts-graph-v1"),
    (45, "qhe45-seeded-clifford-tableau-graph-v1"),
    (47, "qhe47-trusted-coin-flips-graph-v1"),
    (50, "qhe50-remove-position-graph-v1"),
    (51, "qhe51-teleportation-channel-graph-v1"),
    (55, "qhe55-reversible-or-graph-v1"),
    (63, "qhe63-explicit-bases-v2"),
    (74, "qhe74-split-barriers-graph-v1"),
    (75, "qhe75-trusted-shot-bools-graph-v1"),
    (76, "qhe76-hxh-wire-rewrite-graph-v1"),
    (79, "qhe79-count-instructions-graph-v1"),
    (85, "qhe85-qasm2-export-graph-v1"),
    (88, "qhe88-conditional-measurement-graph-v1"),
    (94, "qhe94-qasm3-export-graph-v1"),
    (95, "qhe95-remove-barriers-graph-v1"),
    (99, "qhe99-remove-unbound-gates-graph-v1"),
    (100, "qhe100-clifford-t-approximation-graph-v1"),
    (110, "qhe110-clifford-list-graph-v2"),
    (112, "qhe112-ordered-pauli-evolution-graph-v1"),
    (117, "qhe117-unitary-basis-graph-v2"),
    (120, "qhe120-diagonal-graph-v2"),
    (121, "qhe121-conditional-correction-graph-v1"),
    (125, "qhe125-gate-action-graph-v1"),
    (128, "qhe128-parity-preparation-graph-v1"),
    (135, "qhe135-readout-probabilities-graph-v1"),
    (147, "qhe147-controlled-y-graph-v1"),
)
# These controls implement the strengthened contracts, including nested barriers
# and semantic circuit equivalence beyond the upstream canonical examples.
MIXED_PASSING_BODIES = {
    55: (
        "",
        """from qiskit import QuantumCircuit
circuit = QuantumCircuit(9)
for bit in range(3):
    other, target = 3 + bit, 6 + bit
    circuit.cx(bit, target)
    circuit.cx(other, target)
    circuit.ccx(bit, other, target)
return circuit""",
    ),
    95: (
        "circuit",
        """from qiskit.circuit import Barrier, ControlFlowOp
def strip(source):
    result = source.copy_empty_like()
    for item in source.data:
        operation = item.operation
        if isinstance(operation, Barrier):
            continue
        if isinstance(operation, ControlFlowOp):
            operation = operation.replace_blocks(tuple(strip(block) for block in operation.blocks))
        result.append(operation, item.qubits, item.clbits)
    return result
return strip(circuit)""",
    ),
    99: (
        "circuit",
        """from qiskit.circuit import Gate
for index in reversed(range(len(circuit.data))):
    operation = circuit.data[index].operation
    if isinstance(operation, Gate) and operation.is_parameterized():
        del circuit.data[index]
return circuit""",
    ),
    110: ("circuit, n", "return [circuit] * n"),
    120: (
        "diag",
        """import numpy as np
from qiskit import QuantumCircuit
width = len(diag).bit_length() - 1
phases = np.angle(np.asarray(diag, dtype=complex))
qc = QuantumCircuit(width)
for mask in range(len(diag)):
    coefficient = sum(
        phases[index] * (-1) ** ((mask & index).bit_count()) for index in range(len(diag))
    ) / len(diag)
    active = [wire for wire in range(width) if mask & (1 << wire)]
    if not active:
        qc.global_phase += coefficient
        continue
    pivot = active[-1]
    for wire in active[:-1]:
        qc.cx(wire, pivot)
    qc.rz(-2 * coefficient, pivot)
    for wire in reversed(active[:-1]):
        qc.cx(wire, pivot)
return qc""",
    ),
    125: (
        "circ",
        """from qiskit.circuit.library import UnitaryGate
from qiskit.quantum_info import Operator
return UnitaryGate(Operator(circ).data)""",
    ),
    128: (
        "",
        """from qiskit import QuantumCircuit
from qiskit.circuit.classical import expr
circuit = QuantumCircuit(4, 4)
circuit.h(range(3))
circuit.measure(range(3), range(3))
left, middle, right = circuit.clbits[:3]
with circuit.if_test(expr.bit_xor(expr.bit_xor(left, middle), right)):
    circuit.x(3)
circuit.measure(3, 3)
return circuit""",
    ),
}
RANKING_CASES = (
    (
        102,
        "qhe102-verified-backend-instruction-ranking-graph-v1",
        "backend-ranking-name-v1",
        "class BackendName(str): pass\nreturn BackendName('fake_kyiv'), {}",
        "return 'fake_kyiv', {'fake_kyiv': object()}",
    ),
    (
        104,
        "qhe104-verified-backend-qft-cost-graph-v1",
        "backend-ranking-cost-v1",
        "class CircuitMapping(dict): pass\nreturn 0, CircuitMapping()",
        "return 0, {'fake_osaka': object()}",
    ),
)


@pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,original,revised,_,_correct", CASES)
def test_required_return_condition_versions_judging_with_the_same_model_input(
    model, suite, number, original, revised, _, _correct
):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[number]
    old = build_setup(
        "required-return-original",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={task_key(source): RecipeCondition(recipe=original)},
    )
    new = build_setup(
        "required-return-revision",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={task_key(source): RecipeCondition(recipe=revised)},
    )
    restored = CampaignSetup.model_validate_json(new.model_dump_json())
    (new_task,) = restored.tasks(cache)
    (old_task,) = old.tasks(cache)
    old_payload, _ = old.judge().configuration(old_task)
    new_payload, manifest = restored.judge().configuration(new_task)
    assert old_task.revised == new_task.revised
    assert old.protocol.request_digests == restored.protocol.request_digests
    assert old.protocol.judge_digest != restored.protocol.judge_digest
    assert "graph_call_exception_policy" not in old_payload
    assert new_payload["graph_call_exception_policy"] == "return-required-v1"
    assert manifest["inner"]["graph_call_exception_policy"] == "return-required-v1"
    if number in (22, 29):
        explicit = recipe_judge(
            original, image=PLAN_IMAGE, graph_call_exception_policy="return-required-v1"
        )
        payload, _ = explicit.configuration(old_task.revised)
        assert payload["graph_call_exception_policy"] == "return-required-v1"
        with pytest.raises(ValueError, match="return policy"):
            recipe_judge(revised, image=PLAN_IMAGE, graph_call_exception_policy=None)


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,original,revised,arguments,correct", CASES)
def test_required_return_condition_grades_the_candidate_call(
    suite, number, original, revised, arguments, correct
):
    source = load_suite(suite, Path(CACHE))[number]
    original_judge = recipe_judge(original, image=RUNTIME_IMAGE)
    revised_judge = recipe_judge(revised, image=RUNTIME_IMAGE)
    task = revised_judge.revise(source)
    header = "" if suite == "normal" else f"def {source.public.entry_point}({arguments}):\n"
    raising = header + "    raise AttributeError('authored candidate error')\n"

    assert original_judge.evaluate(task, raising).outcome == "unsupported"
    result = revised_judge.evaluate(task, raising)
    assert result.outcome == "candidate_error"
    assert "Candidate call raised before returning a value" in result.evidence["inner"]["detail"]
    assert revised_judge.evaluate(task, header + "    return object()\n").outcome == "unsupported"
    answer = task.canonical_solution if correct is None else header + indent(correct, "    ") + "\n"
    assert revised_judge.evaluate(task, answer).outcome == "pass"


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize(
    "number,recipe",
    (
        (31, "qhe31-trusted-seeded-bell-counts-graph-v1"),
        (47, "qhe47-trusted-coin-flips-graph-v1"),
        (63, "qhe63-explicit-bases-v2"),
        (128, "qhe128-parity-preparation-graph-v1"),
    ),
)
def test_default_condition_requires_a_return(suite, number, recipe):
    path = Path(__file__).parents[1] / "examples/qhe-protected-development-conditions.json"
    conditions = TASK_CONDITIONS.validate_json(path.read_bytes())
    condition = conditions[f"{suite}/qiskitHumanEval/{number}"]
    assert condition.recipe == recipe
    assert condition.graph_call_exception_policy == "return-required-v1"


def test_mixed_return_policy_refuses_unreviewed_recipes():
    with pytest.raises(ValidationError, match="explicit return requirement"):
        RecipeCondition(
            recipe="upstream-graph-delta-v1", graph_call_exception_policy="return-required-v1"
        )
    with pytest.raises(ValueError, match="explicit return requirement"):
        recipe_judge(
            "qhe131-fake-backend-info-graph-v1",
            image=PLAN_IMAGE,
            graph_call_exception_policy="return-required-v1",
        )


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_backend_info_preserves_expected_value_error_and_grades_unexpected_exceptions(suite, model):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[131]
    defaults = Path(__file__).parents[1] / "examples/qhe-protected-development-conditions.json"
    current = TASK_CONDITIONS.validate_json(defaults.read_bytes())[task_key(source)]
    assert current.recipe == "qhe131-fake-backend-info-graph-v2"
    old, new = (
        build_setup(
            "backend-info-exception-contract",
            model,
            (source,),
            RUNTIME_IMAGE,
            extraction="raw_or_single_python_fence_v1",
            task_conditions={task_key(source): condition},
        )
        for condition in (RecipeCondition(recipe="qhe131-fake-backend-info-graph-v1"), current)
    )
    (old_task,) = old.tasks(cache)
    (new_task,) = new.tasks(cache)
    assert old_task.revised == new_task.revised
    assert old.protocol.request_digests == new.protocol.request_digests
    assert old.protocol.judge_digest != new.protocol.judge_digest

    header = "" if suite == "normal" else "def backend_info(backend_name):\n"
    incorrect = header + "    raise AttributeError('candidate lookup error')\n"
    assert old.judge().evaluate(old_task, incorrect).outcome == "unsupported"
    judge = new.judge()
    assert judge.evaluate(new_task, incorrect).outcome == "candidate_error"
    assert judge.evaluate(new_task, header + "    return object()\n").outcome == "unsupported"

    reference = new_task.revised.canonical_solution
    assert judge.evaluate(new_task, reference).outcome == "pass"
    chained_subclass = reference.replace(
        "    raise ValueError(backend_name)",
        "    class UnknownBackend(ValueError):\n"
        "        pass\n"
        "    raise UnknownBackend(backend_name) from LookupError(backend_name)",
    )
    assert chained_subclass != reference
    assert judge.evaluate(new_task, chained_subclass).outcome == "pass"
    wrong_exception = reference.replace("raise ValueError(backend_name)", "raise LookupError")
    assert wrong_exception != reference
    assert judge.evaluate(new_task, wrong_exception).outcome == "candidate_error"


def test_ranking_return_contract_refuses_the_wrong_recipe():
    with pytest.raises(ValidationError, match="does not support the graph return contract"):
        RecipeCondition(
            recipe="qhe104-verified-backend-qft-cost-graph-v1",
            graph_call_return_policy="backend-ranking-name-v1",
        )
    with pytest.raises(ValueError, match="does not support the graph return contract"):
        recipe_judge(
            "upstream-graph-delta-v1",
            image=PLAN_IMAGE,
            graph_call_return_policy="backend-ranking-name-v1",
        )


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,recipe", QHE_REQUIRED_RETURN_RECIPES)
def test_development_conditions_require_the_declared_successful_return(suite, number, recipe):
    examples = Path(__file__).resolve().parents[1] / "examples"
    conditions = TASK_CONDITIONS.validate_json(
        (examples / "qhe-protected-development-conditions.json").read_bytes()
    )
    condition = conditions[f"{suite}/qiskitHumanEval/{number}"]
    assert condition.recipe == recipe
    assert condition.graph_call_exception_policy == "return-required-v1"


@pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,recipe", MIXED_CASES)
def test_mixed_return_policy_freezes_a_new_condition_with_the_same_public_request(
    model, suite, number, recipe
):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[number]
    old_condition = RecipeCondition(recipe=recipe)
    assert old_condition.model_dump(mode="json") == {"recipe": recipe}
    old = build_setup(
        "mixed-original",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={task_key(source): old_condition},
    )
    new = build_setup(
        "mixed-required-return",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={
            task_key(source): RecipeCondition(
                recipe=recipe, graph_call_exception_policy="return-required-v1"
            )
        },
    )
    restored = CampaignSetup.model_validate_json(new.model_dump_json())
    (old_task,) = old.tasks(cache)
    (new_task,) = restored.tasks(cache)
    before, _ = old.judge().configuration(old_task)
    after, manifest = restored.judge().configuration(new_task)
    assert old_task.revised == new_task.revised
    assert restored.protocol.request_digests == old.protocol.request_digests
    assert restored.protocol.task_conditions_digest != old.protocol.task_conditions_digest
    assert restored.protocol.judge_digest != old.protocol.judge_digest
    assert "graph_call_exception_policy" not in before
    assert after.pop("graph_call_exception_policy") == "return-required-v1"
    assert after == before
    assert manifest["inner"]["graph_call_exception_policy"] == "return-required-v1"


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,recipe", MIXED_CASES)
def test_mixed_return_policy_classifies_real_execution_without_relaxing_value_transport(
    suite, number, recipe
):
    source = load_suite(suite, Path(CACHE))[number]
    old = MixedTaskJudge(
        {task_key(source): RecipeCondition(recipe=recipe)},
        image=RUNTIME_IMAGE,
        extraction="raw_or_single_python_fence_v1",
    )
    new = MixedTaskJudge(
        {
            task_key(source): RecipeCondition(
                recipe=recipe, graph_call_exception_policy="return-required-v1"
            )
        },
        image=RUNTIME_IMAGE,
        extraction="raw_or_single_python_fence_v1",
    )
    header = "" if suite == "normal" else f"def {source.public.entry_point}(*args, **kwargs):\n"
    exception = header + "    raise AttributeError('authored candidate error')\n"
    assert old.evaluate(old.revise(source), exception).outcome == "unsupported"
    task = new.revise(source)
    result = new.evaluate(task, exception)
    assert result.outcome == "candidate_error"
    assert "Candidate call raised before returning a value" in result.evidence["inner"]["detail"]
    assert new.evaluate(task, header + "    return object()\n").outcome == "unsupported"
    answer = task.revised.canonical_solution
    if number in MIXED_PASSING_BODIES:
        arguments, body = MIXED_PASSING_BODIES[number]
        signature = "" if suite == "normal" else f"def {source.public.entry_point}({arguments}):\n"
        answer = signature + indent(body, "    ") + "\n"
    verdict = new.evaluate(task, answer)
    assert verdict.outcome == "pass", verdict.evidence.get("inner", {}).get("detail")


@pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,recipe,policy,_bad,_unencodable", RANKING_CASES)
def test_ranking_return_contract_freezes_the_policy_and_keeps_requests(
    model, suite, number, recipe, policy, _bad, _unencodable
):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[number]
    key = task_key(source)
    old, new = (
        build_setup(
            "ranking-return-contract",
            model,
            (source,),
            PLAN_IMAGE,
            task_conditions={key: condition},
        )
        for condition in (
            RecipeCondition(recipe=recipe),
            RecipeCondition(recipe=recipe, graph_call_return_policy=policy),
        )
    )
    restored = CampaignSetup.model_validate_json(new.model_dump_json())
    (old_task,) = old.tasks(cache)
    (new_task,) = restored.tasks(cache)
    before, _ = old.judge().configuration(old_task)
    after, manifest = restored.judge().configuration(new_task)
    assert old_task.revised == new_task.revised
    assert old.protocol.request_digests == restored.protocol.request_digests
    assert old.protocol.judge_digest != restored.protocol.judge_digest
    assert after.pop("graph_call_return_policy") == policy and after == before
    assert manifest["inner"]["graph_call_return_policy"] == policy


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,recipe,policy,bad,unencodable", RANKING_CASES)
def test_ranking_return_contract_rejects_wrong_types_and_preserves_transport_errors(
    suite, number, recipe, policy, bad, unencodable
):
    source = load_suite(suite, Path(CACHE))[number]
    key = task_key(source)
    old, new = (
        MixedTaskJudge(
            {key: condition},
            image=RUNTIME_IMAGE,
            extraction="raw_or_single_python_fence_v1",
        )
        for condition in (
            RecipeCondition(recipe=recipe),
            RecipeCondition(recipe=recipe, graph_call_return_policy=policy),
        )
    )
    header = "" if suite == "normal" else f"def {source.public.entry_point}(circuit=None):\n"
    invalid_answer = header + indent(bad, "    ") + "\n"
    assert old.evaluate(old.revise(source), invalid_answer).outcome == "unsupported"
    task = new.revise(source)
    rejected = new.evaluate(task, invalid_answer)
    assert rejected.outcome == "fail", rejected.evidence.get("inner", {}).get("detail")
    assert "return contract" in rejected.evidence["inner"]["detail"]
    answer = header + indent(unencodable, "    ") + "\n"
    assert new.evaluate(task, answer).outcome == "unsupported"
    assert new.evaluate(task, task.revised.canonical_solution).outcome == "pass"


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_coupling_map_policy_rejects_edge_list_without_changing_the_prompt(suite, model):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[114]
    key = task_key(source)
    recipe = "qhe114-directed-coupling-map-graph-v1"
    policy = "qiskit-coupling-map-v1"
    old, new = (
        build_setup(
            "coupling-map-return-contract",
            model,
            (source,),
            RUNTIME_IMAGE,
            extraction="raw_or_single_python_fence_v1",
            task_conditions={key: condition},
        )
        for condition in (
            RecipeCondition(recipe=recipe),
            RecipeCondition(recipe=recipe, graph_call_return_policy=policy),
        )
    )
    (old_task,) = old.tasks(cache)
    (new_task,) = new.tasks(cache)
    assert old_task.revised == new_task.revised
    assert old.protocol.request_digests == new.protocol.request_digests
    assert old.protocol.judge_digest != new.protocol.judge_digest

    header = "" if suite == "normal" else "def create_and_modify_coupling_map():\n"
    body = (
        "from qiskit.transpiler import CouplingMap\nreturn CouplingMap.from_line(7).get_edges()\n"
    )
    wrong_type = header + indent(body, "    ")
    unsupported_map = header + indent(
        body.replace("from_line(7).get_edges()", "from_line(257)"), "    "
    )
    assert old.judge().evaluate(old_task, wrong_type).outcome == "unsupported"
    judge = new.judge()
    rejected = judge.evaluate(new_task, wrong_type)
    assert rejected.outcome == "fail"
    assert "Expected a Qiskit CouplingMap" in rejected.evidence["inner"]["detail"]
    assert judge.evaluate(new_task, unsupported_map).outcome == "unsupported"
    assert judge.evaluate(new_task, new_task.revised.canonical_solution).outcome == "pass"
