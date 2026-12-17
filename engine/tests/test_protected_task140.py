"""Task 140 accepts valid distributions and applies the public strict threshold."""

import json
import math
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest
from provider_fixtures import fixture_settings
from pydantic import ValidationError
from test_protected_task116 import TrustedFixtureRunner

from graybench.contracts import ModelSpec
from graybench.datasets import load_suite
from graybench.probability_values import TASK140_ORACLE, check_probability_vectors
from graybench.probability_values_v2 import TASK140_ORACLE_V2
from graybench.protected_campaign import (
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_oracle_review import protected_probes
from graybench.protected_semantic_judge import ProtectedSemanticJudge, ProtectedSemanticTask
from graybench.protected_task_registry import revised_value_task
from graybench.providers import BUILTINS, adapter


@pytest.fixture(params=["normal", "hard"])
def source(request):
    root = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not root:
        pytest.skip("Pinned source cache required")
    return load_suite(request.param, Path(root))[140]


def test_entropy_checks_the_strict_boundary_and_normalizes_only_valid_mass():
    equal = [[0.5, 0.5, *([0] * 14)] for _ in range(10)]
    assert check_probability_vectors(1.0, equal)["passed"] is False
    assert check_probability_vectors(math.nextafter(1.0, 0.0), equal)["passed"] is True
    uniform = [[1 / 16] * 16 for _ in range(10)]
    result = check_probability_vectors(math.nextafter(4.0, 0.0), uniform)
    assert result["passed"] is True
    assert result["vectors"] == uniform
    scaled = [[(1 + 2**-42) / 16] * 16 for _ in range(10)]
    assert check_probability_vectors(math.nextafter(4.0, 0.0), scaled)["passed"] is True
    assert check_probability_vectors(1.0, [[0.1] * 16 for _ in range(10)])["passed"] is False
    assert check_probability_vectors(4.0, uniform)["passed"] is False


def test_task140_v2_accepts_the_positive_margin_lost_to_float_rounding(source):
    v1 = revised_value_task(source, oracle=TASK140_ORACLE)
    v2 = revised_value_task(source, oracle=TASK140_ORACLE_V2)
    completion = (
        "def shannon_entropy_data(epsilon):\n"
        "    p = [0.5, 0.5, 2**-60] + [0] * 13 if epsilon == 1 else [1 / 16] * 16\n"
        "    return [p] * 10\n"
    )
    judge = ProtectedSemanticJudge(TrustedFixtureRunner())
    old = judge.evaluate(v1, source, completion)
    current = judge.evaluate(v2, source, completion)
    assert old.outcome == "fail"
    assert current.outcome == "pass"
    bounds = current.evidence["case_results"][1]["vector_checks"][0]["entropy_bounds_bits"]
    assert Decimal(bounds[1]) >= Decimal(bounds[0]) > 1
    assert current.judge_digest != old.judge_digest
    assert (
        current.evidence["manifest"]["private_case_digest"]
        == old.evidence["manifest"]["private_case_digest"]
    )


def test_task140_v2_checks_the_exact_mass_on_both_sides_of_the_tolerance(source):
    v2 = revised_value_task(source, oracle=TASK140_ORACLE_V2)
    judge = ProtectedSemanticJudge(TrustedFixtureRunner())
    completion = (
        "def shannon_entropy_data(epsilon):\n    return [[{first!r}] + [1 / 16] * 15] * 10\n"
    )
    inside = 0.06250000000099999
    assert judge.evaluate(v2, source, completion.format(first=inside)).outcome == "pass"
    assert (
        judge.evaluate(
            v2, source, completion.format(first=math.nextafter(inside, math.inf))
        ).outcome
        == "fail"
    )


@pytest.mark.parametrize("bad", [True, -0.001, float("nan"), float("inf"), 10**400])
def test_probability_oracle_rejects_invalid_entries(bad):
    value = [[1 / 16] * 16 for _ in range(10)]
    value[-1][-1] = bad
    assert check_probability_vectors(1.0, value)["passed"] is False


def test_task140_reconstructs_from_pinned_source_and_rejects_incomplete_case_roster(source):
    task = revised_value_task(source)
    assert task == revised_value_task(source, oracle=TASK140_ORACLE_V2)
    assert task.contract.source_task_digest == source.digest
    assert task.contract.public.digest != source.public.digest
    assert task.contract.public.prompt_format == source.public.prompt_format
    assert [case.call.args[0] for case in task.cases] == [0, 1, 2, 3, 3.5, 3.9]
    assert task.release_eligible is False
    with pytest.raises(ValueError, match="exact pinned"):
        revised_value_task(source.model_copy(update={"upstream_test": "changed"}))
    with pytest.raises(ValidationError, match="full frozen case set"):
        ProtectedSemanticTask(contract=task.contract, oracle=task.oracle, cases=task.cases[:-1])


def test_both_suites_run_authored_controls_through_worker_and_trusted_judge(source):
    task = revised_value_task(source)
    probes = protected_probes(source)
    assert Counter(control.expectation for control in probes) == {
        "pass": 4,
        "fail": 3,
        "candidate_error": 4,
    }
    judge = ProtectedSemanticJudge(TrustedFixtureRunner())
    for control in probes:
        result = judge.evaluate(task, source, control.completion)
        assert result.outcome == control.expectation, (control.name, result.evidence)
        assert result.evidence["release_eligible"] is False
        if result.outcome in {"pass", "fail"}:
            assert len(result.evidence["case_results"]) == 6
            assert all(row["vectors"] for row in result.evidence["case_results"])


def test_task140_freezes_a_protected_plan_and_prepares_only_public_prompts(source):
    task = revised_value_task(source)
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    suite = source.public.suite
    excluded = {
        f"{suite}/{item.public.task_id}": "unreviewed_or_unsupported"
        for item in load_suite(suite, cache)
        if item.public.task_id != source.public.task_id
    }
    cohort = freeze_protected_cohort(
        (task,),
        cache=cache,
        suite=suite,
        image="sha256:" + "a" * 64,
        label="Task 140 probability values",
        excluded=excluded,
    )
    model = ModelSpec(adapter="ollama", model="fixture", base_url="http://localhost:11434")
    setup = build_protected_setup("probabilities", model, cohort, (task,), cache=cache)
    restored = ProtectedCampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored.tasks == (task,)
    manifest = restored.judge().manifest(task)
    assert manifest["oracle"] == TASK140_ORACLE_V2
    assert len(manifest["task140_contract_code_sha256"]) == 64
    assert len(manifest["task140_oracle_code_sha256"]) == 64
    for name in BUILTINS:
        spec = ModelSpec(
            adapter=name,
            settings=fixture_settings(name),
            model="fixture",
            base_url=model.base_url if name == "ollama" else "https://example.test/v1",
        )
        body = json.dumps(adapter(name).prepare(spec, task.contract.public, None).body)
        assert json.dumps(task.contract.public.prompt)[1:-1] in body
        assert json.dumps(source.upstream_test)[1:-1] not in body
        assert json.dumps(source.canonical_solution)[1:-1] not in body
        assert manifest["private_case_digest"] not in body
