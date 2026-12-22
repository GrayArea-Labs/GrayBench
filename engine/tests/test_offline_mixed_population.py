import json
import os
import sys
from contextlib import closing
from pathlib import Path

import pytest

from graybench import campaign_setup, cli
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.comparison import make_plan
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.mixed_task_conditions import RecipeCondition, ValueCondition, task_key
from graybench.protected_semantic_judge import TASK2_ORACLE
from graybench.qhe_population import offline_exclusions, offline_task_keys
from graybench.qhe_roster_audit import audit_offline_roster
from graybench.task6_revision import TRACK as TASK6_RECIPE

IMAGE = "sha256:" + "a" * 64


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    location = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not location:
        pytest.skip("Exact pinned task cache required")
    cache, suite = Path(location), request.param
    tasks = load_suite(suite, cache)
    return cache, suite, tasks


def selected_routes(suite):
    return {
        f"{suite}/qiskitHumanEval/2": ValueCondition(
            recipe="protected-value-v1", oracle=TASK2_ORACLE
        ),
        f"{suite}/qiskitHumanEval/6": RecipeCondition(recipe=TASK6_RECIPE),
    }


def test_roster_accounts_for_missing_incompatible_and_external_tasks(pinned):
    cache, suite, tasks = pinned
    conditions = selected_routes(suite)
    wrong_key = f"{suite}/qiskitHumanEval/149"
    report = audit_offline_roster(
        cache, suite, {**conditions, wrong_key: RecipeCondition(recipe=TASK6_RECIPE)}, image=IMAGE
    )
    assert report["suite"] == suite
    assert report["population"] == "offline_143"
    assert report["counts"] == {
        "configured": 2,
        "invalid_condition": 1,
        "pending_condition": 140,
        "excluded_external": 8,
    }
    assert report["offline_plan_ready"] is False
    assert report["publication_eligible"] is False
    assert tuple(report["tasks"]) == tuple(map(task_key, tasks))
    assert {
        key for key, row in report["tasks"].items() if row["status"] == "excluded_external"
    } == (set(offline_exclusions(suite)))
    assert report["tasks"][wrong_key]["source_task_digest"] == tasks[149].digest
    assert report["tasks"][wrong_key]["status"] == "invalid_condition"
    for key in conditions:
        assert report["tasks"][key]["status"] == "configured"
        assert len(report["tasks"][key]["judge_digest"]) == 64
    serialized = canonical(report)
    for source in (tasks[2], tasks[6], tasks[149]):
        assert canonical(source.canonical_solution)[1:-1] not in serialized
        assert canonical(source.upstream_test)[1:-1] not in serialized
    with pytest.raises(StateError, match="outside the requested offline suite"):
        audit_offline_roster(
            cache,
            suite,
            {f"{suite}/qiskitHumanEval/43": RecipeCondition(recipe=TASK6_RECIPE)},
            image=IMAGE,
        )


def test_scope_rejects_incomplete_cross_suite_and_unmapped_plans(model, pinned):
    _, suite, tasks = pinned
    partial = selected_routes(suite)
    with pytest.raises(StateError, match="exact 143"):
        build_setup(
            "dropped",
            model,
            (tasks[2], tasks[6]),
            IMAGE,
            task_conditions=partial,
            offline_suite=suite,
        )
    with pytest.raises(StateError, match="explicit task conditions"):
        build_setup("implicit", model, (tasks[2],), IMAGE, offline_suite=suite)


def test_cli_binds_whole_offline_scope_and_rejects_cross_scope_comparison(
    pinned, model, tmp_path, monkeypatch, capsys
):
    cache, suite, tasks = pinned
    expected = offline_task_keys(suite)
    selected = selected_routes(suite)
    generic = RecipeCondition(recipe="upstream-graph-delta-v1")
    routes = {key: selected.get(key, generic) for key in expected}
    conditions = {key: value.model_dump(mode="json") for key, value in routes.items()}
    offline = tuple(task for task in tasks if task_key(task) in routes)
    forged = (offline[0].model_copy(update={"canonical_solution": "changed"}), *offline[1:])
    with pytest.raises(StateError, match="differ from the pinned"):
        build_setup("forged", model, forged, IMAGE, task_conditions=routes, offline_suite=suite)

    def only_selected(name, location):
        assert name == suite
        return load_suite(name, location)

    monkeypatch.setattr(cli.campaign, "load_suite", only_selected)
    monkeypatch.setattr(campaign_setup, "load_suite", only_selected)
    model_path, map_path, audit_path, setup_path, db_path = (
        tmp_path / name
        for name in ("model.json", "map.json", "audit.json", "setup.json", "ledger.sqlite")
    )
    model_path.write_bytes(canonical(model.model_dump(mode="json")))
    other_suite = "hard" if suite == "normal" else "normal"
    other_keys = offline_task_keys(other_suite)
    shared = {**conditions, **dict.fromkeys(other_keys, generic.model_dump(mode="json"))}
    map_path.write_bytes(canonical(shared))

    def invoke(command, *args):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    audit = invoke(
        "campaign-roster-audit", cache, map_path, audit_path, "--suite", suite, "--image", IMAGE
    )
    report = json.loads(audit_path.read_bytes())
    assert audit["report_digest"] == identity(report)
    assert report["counts"] == {
        "configured": 143,
        "invalid_condition": 0,
        "pending_condition": 0,
        "excluded_external": 8,
    }
    assert report["offline_plan_ready"] is True and report["publication_eligible"] is False

    arguments = (
        model_path,
        cache,
        setup_path,
        "--image",
        IMAGE,
        "--name",
        "whole fixture",
        "--offline-suite",
        suite,
        "--task-conditions",
        map_path,
        "--repeats",
        2,
    )
    map_path.write_bytes(canonical({key: conditions[key] for key in expected[1:]}))
    with pytest.raises(StateError, match="exact 143"):
        invoke("campaign-plan", *arguments)
    assert not setup_path.exists()
    external = next(iter(offline_exclusions(suite)))
    for replacement in (external, f"{other_suite}/qiskitHumanEval/0"):
        edited = {key: conditions[key] for key in expected[1:]}
        edited[replacement] = generic.model_dump(mode="json")
        map_path.write_bytes(canonical(edited))
        with pytest.raises((SystemExit, StateError)):
            invoke("campaign-plan", *arguments)
        assert not setup_path.exists()
    for invalid in (
        {**shared, external: generic.model_dump(mode="json")},
        {key: value for key, value in shared.items() if key != other_keys[-1]},
    ):
        map_path.write_bytes(canonical(invalid))
        with pytest.raises((SystemExit, StateError)):
            invoke("campaign-plan", *arguments)
        assert not setup_path.exists()
    map_path.write_bytes(canonical(shared))
    plan = invoke("campaign-plan", *arguments)
    assert plan["population"] == "offline_143"
    setup = CampaignSetup.model_validate_json(setup_path.read_bytes())
    assert setup.protocol.task_keys == expected
    assert setup.protocol.mixed_offline_suite == suite
    assert setup.protocol.task_conditions_digest == identity(conditions)
    assert report["task_conditions_digest"] == setup.protocol.task_conditions_digest
    assert report["planned_cohort"] == {
        key: getattr(setup.protocol, key)
        for key in ("dataset_digest", "judge_digest", "runtime_digest")
    }

    restored = setup.tasks(cache)
    assert len(restored) == len(expected)
    without_scope = setup.protocol.model_copy(update={"mixed_offline_suite": None})
    with pytest.raises(StateError, match="mixed_offline_suite"):
        make_plan(
            setup.protocol,
            without_scope,
            restored,
            seed=0,
            configuration_comparison="same tasks with different scope declarations",
        )
    controls_path = tmp_path / "controls.json"
    sentinel_path = tmp_path / "sentinels.json"
    controls = [
        {
            "case_id": f"{key}/{outcome}",
            "task_key": key,
            "expected": outcome,
            "completion": f"# {suite} planning fixture {key} {outcome}",
        }
        for key in expected
        for outcome in ("pass", "fail")
    ]
    sentinel_args = (setup_path, cache, controls_path, sentinel_path, "--require-every-task")
    controls_path.write_bytes(canonical(controls[:-1]))
    with pytest.raises(ValueError, match=expected[-1]):
        invoke("sentinel-plan", *sentinel_args)
    assert not sentinel_path.exists()
    controls[-1]["completion"] = controls[-2]["completion"]
    controls_path.write_bytes(canonical(controls))
    with pytest.raises(ValueError, match="distinct completions"):
        invoke("sentinel-plan", *sentinel_args)
    assert not sentinel_path.exists()
    controls[-1]["completion"] += " wrong"
    controls_path.write_bytes(canonical(controls))
    assert invoke("sentinel-plan", *sentinel_args)["controls"] == 286
    sentinel = json.loads(sentinel_path.read_bytes())
    assert sentinel["method"] == "campaign-reference-sentinel-v2"
    assert set(sentinel["judges"]) == set(expected)
    forged_path = tmp_path / "forged-sentinels.json"
    forged_path.write_bytes(canonical({**sentinel, "cases": sentinel["cases"][:-1]}))
    with pytest.raises(ValueError, match=expected[-1]):
        invoke("campaign-create", setup_path, cache, db_path, "--sentinel-plan", forged_path)
    assert not db_path.exists()
    run = invoke("campaign-create", setup_path, cache, db_path, "--sentinel-plan", sentinel_path)[
        "run_id"
    ]
    with closing(Ledger(db_path, readonly=True)) as ledger:
        assert ledger.verify()["integrity"] == "verified"
        summary = ledger.summary(run)
        assert summary["suite"] == suite
        assert summary["population"] == "offline_143"
        assert summary["excluded"] == offline_exclusions(suite)
        assert summary["offline_task_count"] == 143
        assert summary["planned_samples"] == summary["denominator"] == 286
        assert summary["pass_at_1"] is None and summary["publication_eligible"] is False
        assert "sentinel_before_pending" in summary["score_blockers"]
        assert summary["sentinels"]["method"] == sentinel["method"]
        assert summary["sentinels"]["controlled_tasks"] == 143
    assert report["tasks"][expected[0]]["public_task_digest"] == restored[0].public.digest
    directory = tmp_path / "bundle"
    exported = export_ledger_bundle(db_path, directory)
    assert verify_ledger_bundle(directory)["manifest_sha256"] == exported["manifest_sha256"]
