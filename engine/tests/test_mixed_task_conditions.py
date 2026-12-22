import json
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from loopback_campaign_support import answer, endpoint

from graybench import campaign_runner, cli, protected_value_runner, sandbox, upstream
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.comparison import make_plan
from graybench.contracts import ModelSpec
from graybench.datasets import load_suite
from graybench.extraction import extract
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.mixed_task_conditions import (
    MIXED_RECIPE,
    TASK_CONDITIONS,
    MixedTaskJudge,
    RecipeCondition,
    ValueCondition,
    task_key,
)
from graybench.protected_semantic_judge import TASK2_ORACLE
from graybench.protected_value_contract import FRESH_CASE_CONTAINERS
from graybench.providers import adapter
from graybench.qhe_population import offline_task_keys
from graybench.task6_revision import TRACK as TASK6_RECIPE
from graybench.upstream_evidence import verify_judgment

IMAGE = "sha256:" + "a" * 64


@pytest.fixture(scope="module", params=["normal", "hard"])
def fixture(request):
    location = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not location:
        pytest.skip("Exact pinned task cache required")
    cache, suite = Path(location), request.param
    data = load_suite(suite, cache)
    tasks = data[2], data[6]
    value_key, graph_key = (f"{suite}/{task.public.task_id}" for task in tasks)
    routes = {
        value_key: ValueCondition(recipe="protected-value-v1", oracle=TASK2_ORACLE),
        graph_key: RecipeCondition(recipe=TASK6_RECIPE),
    }
    return cache, tasks, routes


def test_offline_recipe_manifests_bind_source_and_prompt_in_plans_and_verdicts(fixture):
    cache, tasks, _ = fixture
    suite = tasks[0].public.suite
    map_file = (
        Path(__file__).resolve().parents[1] / "examples/qhe-protected-development-conditions.json"
    )
    conditions = TASK_CONDITIONS.validate_json(map_file.read_bytes())
    routes = {key: conditions[key] for key in offline_task_keys(suite)}
    judge = MixedTaskJudge(
        routes,
        image=IMAGE,
        parser_image="sha256:" + "b" * 64,
        extraction="unique_entrypoint_fence_v5",
    )
    missing = []
    legacy = {"0", "63", "113", "141", "149", "150"}
    checked = 0
    for source in load_suite(suite, cache):
        if not isinstance(routes.get(task_key(source)), RecipeCondition):
            continue
        checked += 1
        task = judge.revise(source)
        _, manifest = judge.configuration(task)
        fields = (manifest.get("source_task_digest"), manifest.get("public_contract_digest"))
        if fields != (source.digest, task.public.digest):
            missing.append(task_key(source))
            continue
        if source.public.task_id.rsplit("/", 1)[-1] in legacy:
            result = judge.evaluate(task, chr(96) * 3 + "python\n")
            assert result.outcome == "candidate_error"
            assert result.judge_digest == identity(manifest)
            assert result.evidence["manifest"] == manifest
    assert checked == 131
    assert not missing, missing


@pytest.mark.parametrize("field", ["source_task_digest", "public_contract_digest"])
def test_mixed_recipe_rejects_conflicting_manifest_bindings(fixture, monkeypatch, field):
    _, (_, source), routes = fixture
    judge = MixedTaskJudge(routes, image=IMAGE, extraction="unique_entrypoint_fence_v5")
    task = judge.revise(source)
    inner = judge._judge_for(task)
    payload, manifest = inner.configuration(task.revised)
    changed = {**manifest, field: "0" * 64}
    monkeypatch.setattr(inner, "configuration", lambda _: (payload, changed))
    monkeypatch.setattr(
        inner, "evaluate", lambda *_: Judgment("pass", identity(changed), {"manifest": changed})
    )
    with pytest.raises(StateError, match="recipe manifest"):
        judge.configuration(task)
    with pytest.raises(StateError, match="recipe manifest"):
        judge.evaluate(task, "unused")


def test_mixed_setup_freezes_and_reconstructs_two_distinct_conditions(model, fixture):
    cache, source, routes = fixture
    setup = build_setup("mixed test", model, source, IMAGE, task_conditions=routes)
    assert setup.protocol.schema_version == "3.3"
    assert setup.protocol.track == "strengthened"
    assert setup.evaluation_recipe == MIXED_RECIPE
    assert setup.task_conditions == routes
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    value, graph = restored.tasks(cache)
    attested_task_digests = {
        f"{item.public.suite}/{item.public.task_id}": item.digest for item in (value, graph)
    }
    assert setup.protocol.dataset_digest == identity(attested_task_digests)
    assert (value.source, graph.source) == source
    assert value.public.family_id == source[0].public.family_id
    assert graph.public.family_id == source[1].public.family_id
    judge = restored.judge()
    _, value_manifest = judge.configuration(value)
    _, graph_manifest = judge.configuration(graph)
    assert value_manifest["oracle"] == TASK2_ORACLE
    assert value_manifest["track"] == "graybench-protected-semantic-v1"
    assert value_manifest["runner"]["output_limit"] == 1024 * 1024
    assert graph_manifest["track"] == TASK6_RECIPE
    assert graph_manifest["inner"]["output_limit"] == 16 * 1024 * 1024
    for item in (value, graph):
        request = adapter(model.adapter).prepare(model, item.public, None)
        key = f"{item.public.suite}/{item.public.task_id}"
        assert setup.protocol.request_digests[key] == request.digest
        assert request.body["messages"] == [{"role": "user", "content": item.public.prompt}]
        assert canonical(item.source.canonical_solution)[1:-1] not in canonical(request.body)
    planned = make_plan(
        setup.protocol,
        setup.protocol,
        (value, graph),
        seed=0,
        configuration_comparison="identical explicit task conditions",
    )
    assert set(planned.families) == set(routes)


def test_checked_in_qpy_header_recipe_keeps_the_public_request(model, fixture):
    cache, tasks, _ = fixture
    suite = tasks[0].public.suite
    source = next(
        task for task in load_suite(suite, cache) if task.public.task_id == "qiskitHumanEval/82"
    )
    key = task_key(source)
    route_file = (
        Path(__file__).resolve().parents[1] / "examples/qhe-protected-development-conditions.json"
    )
    condition = TASK_CONDITIONS.validate_json(route_file.read_bytes())[key]
    assert condition == RecipeCondition(recipe="task82-file-semantic-v3")
    parser = "sha256:" + "b" * 64
    previous = build_setup(
        "qpy controls",
        model,
        (source,),
        IMAGE,
        parser_image=parser,
        task_conditions={key: RecipeCondition(recipe="task82-file-semantic-v2")},
    )
    updated = build_setup(
        "qpy controls",
        model,
        (source,),
        IMAGE,
        parser_image=parser,
        task_conditions={key: condition},
    )
    (selected,) = updated.tasks(cache)
    _, manifest = updated.judge().configuration(selected)
    assert selected.public == source.public
    assert updated.protocol.request_digests == previous.protocol.request_digests
    assert updated.protocol.judge_digest != previous.protocol.judge_digest
    assert manifest["parser_image"] == parser
    assert manifest["artifact_header_policy"] == "qpy-required-file-header-v1"


def test_changed_or_implicit_route_fails_before_judgment(model, fixture, ledger):
    cache, source, routes = fixture
    value_key, graph_key = tuple(routes)
    with pytest.raises(StateError, match="exactly the selected tasks"):
        build_setup("missing", model, source, IMAGE, task_conditions={value_key: routes[value_key]})
    with pytest.raises(StateError, match="require protocol 3.3"):
        build_setup(
            "old policy", model, source, IMAGE, task_conditions=routes, protocol_version="3.2"
        )
    with pytest.raises(StateError, match="global recipe or explicit task conditions"):
        build_setup(
            "ambiguous", model, source, IMAGE, task_conditions=routes, evaluation_recipe="upstream"
        )
    with pytest.raises(ValueError, match="oracle"):
        build_setup(
            "wrong oracle",
            model,
            source,
            IMAGE,
            task_conditions={
                **routes,
                value_key: ValueCondition(recipe="protected-value-v1", oracle="different-oracle"),
            },
        )
    setup = build_setup("mixed test", model, source, IMAGE, task_conditions=routes)
    swapped = setup.model_copy(
        update={
            "task_conditions": {
                **routes,
                graph_key: RecipeCondition(recipe="upstream-graph-delta-v1"),
            }
        }
    )
    with pytest.raises(StateError, match="Frozen cohort mismatch"):
        swapped.tasks(cache)
    with pytest.raises(StateError, match="condition map differs"):
        ledger.create_run(setup.protocol, {"setup": swapped.model_dump(mode="json")})
    with pytest.raises(StateError, match="condition map differs"):
        ledger.create_run(setup.protocol)
    incompatible = setup.protocol.model_copy(
        update={
            "schema_version": "3.2",
            "model_observation_timing": None,
            "predispatch_metadata_policy": None,
            "postdispatch_metadata_policy": None,
        }
    )
    with pytest.raises(ValueError, match="Mixed conditions require protocol 3.3"):
        ledger.create_run(incompatible, {"setup": setup.model_dump(mode="json")})
    assert ledger.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    legacy = build_setup("unmodified single recipe", model, (source[1],), IMAGE)
    assert "task_conditions" not in legacy.model_dump(mode="json")
    assert legacy.protocol.schema_version == "3.1"


def test_fresh_case_policy_is_frozen_in_the_mixed_child_manifest(model, fixture):
    cache, source, routes = fixture
    value_key, graph_key = tuple(routes)
    shared = build_setup("shared", model, source, IMAGE, task_conditions=routes)
    routes = {
        **routes,
        value_key: ValueCondition(
            recipe="protected-value-v1", oracle=TASK2_ORACLE, case_execution=FRESH_CASE_CONTAINERS
        ),
    }
    fresh = build_setup("fresh", model, source, IMAGE, task_conditions=routes)
    assert shared.protocol.request_digests == fresh.protocol.request_digests
    assert shared.protocol.dataset_digest != fresh.protocol.dataset_digest
    assert shared.protocol.judge_digest != fresh.protocol.judge_digest
    value, graph = fresh.tasks(cache)
    judge = fresh.judge()
    assert judge.configuration(value)[1]["runner"]["case_execution"] == FRESH_CASE_CONTAINERS
    assert judge.configuration(graph)[1]["track"] == routes[graph_key].recipe


def test_bb84_checked_in_value_budget_is_frozen_without_changing_legacy_requests(model, fixture):
    cache, sources, _ = fixture
    suite = sources[0].public.suite
    (source,) = (
        task for task in load_suite(suite, cache) if task.public.task_id == "qiskitHumanEval/62"
    )
    key = task_key(source)
    map_file = (
        Path(__file__).resolve().parents[1] / "examples/qhe-protected-development-conditions.json"
    )
    condition = TASK_CONDITIONS.validate_json(map_file.read_bytes())[key]
    legacy_condition = ValueCondition(
        recipe="protected-value-v1",
        oracle=condition.oracle,
        case_execution=condition.case_execution,
    )

    legacy = build_setup(
        "legacy budget", model, (source,), IMAGE, task_conditions={key: legacy_condition}
    )
    future = build_setup(
        "full numeric budget", model, (source,), IMAGE, task_conditions={key: condition}
    )
    (prior_task,) = legacy.tasks(cache)
    (future_task,) = future.tasks(cache)
    _, prior_judge = legacy.judge().configuration(prior_task)
    _, future_judge = future.judge().configuration(future_task)

    assert "output_limit" not in legacy_condition.model_dump(mode="json")
    assert legacy.output_limit == prior_judge["runner"]["output_limit"] == 1024**2
    assert future.output_limit == future_judge["runner"]["output_limit"] == 3 * 1024**2
    assert future_task.revised == prior_task.revised
    assert future.protocol.request_digests == legacy.protocol.request_digests
    assert future.protocol.task_conditions_digest != legacy.protocol.task_conditions_digest
    assert future.protocol.judge_digest != legacy.protocol.judge_digest
    expected = {
        **prior_judge,
        "runner": {**prior_judge["runner"], "output_limit": future.output_limit},
    }
    assert future_judge == expected


@pytest.mark.parametrize("checkpointed", [False, True])
def test_mixed_cli_sends_only_public_prompts_and_replays_both_child_verdicts(
    fixture, tmp_path, monkeypatch, capsys, fixture_docker_endpoint, checkpointed
):
    pytest.importorskip("qiskit")
    cache, source, routes = fixture
    suite = source[0].public.suite
    value_key, graph_key = tuple(routes)
    routes = {
        **routes,
        value_key: routes[value_key].model_copy(update={"case_execution": FRESH_CASE_CONTAINERS}),
    }
    value_completion = answer(suite, True)
    wrong_value = answer(suite, False)
    graph_body = "    return QuantumCircuit(num_qubits)\n"
    graph_header = (
        ""
        if suite == "normal"
        else "from qiskit import QuantumCircuit\ndef create_state_prep(num_qubits):\n"
    )
    graph_completion = graph_header + graph_body
    correct_graph = graph_header + (
        "    circuit = QuantumCircuit(num_qubits)\n    circuit.x(0)\n    return circuit\n"
    )

    runtime = "authored-local-fixture"
    execute_value = protected_value_runner.ValueRunner.execute

    def trusted_value_only(self, contract, completion, calls):
        assert completion in (value_completion, wrong_value)
        return execute_value(self, contract, completion, calls)

    monkeypatch.setattr(protected_value_runner.ValueRunner, "execute", trusted_value_only)
    allowlisted_graph_code = set()
    active_graph_workers = set()
    active_graph_config = None

    def check_docker_env(options):
        env = options["env"]
        assert env["DOCKER_HOST"] == fixture_docker_endpoint
        assert "DOCKER_CONTEXT" not in env
        config = Path(env["DOCKER_CONFIG"])
        assert (config / "config.json").read_bytes() == b"{}"
        return config

    def launch(command, **options):
        nonlocal active_graph_config
        assert command[:2] == [runtime, "run"]
        assert command.count("--pull=never") == 1
        config = check_docker_env(options)
        entrypoint = command[-1]
        target = entrypoint.rsplit("/", 1)[0]
        (mount,) = [
            item
            for item in command
            if item.startswith("type=bind,source=") and item.endswith(f"target={target},readonly")
        ]
        directory = Path(mount.split("source=", 1)[1].split(",target=", 1)[0])
        assert not config.is_relative_to(directory)
        if entrypoint == "/worker/protected_value_worker.py":
            arguments = [str(directory / "protected_value_worker.py")]
        else:
            if entrypoint == "/input/worker.py":
                assert config == active_graph_config
                assert (directory / "candidate.py").read_text(
                    encoding="utf-8"
                ) in allowlisted_graph_code
                module = "graybench.graph_worker"
            else:
                assert entrypoint == "/judge/upstream_process.py"
                active_graph_config = config
                module = "graybench.upstream_graph_process"
            arguments = [
                "-c",
                "import importlib, sys\n"
                "from pathlib import Path\n"
                "worker = importlib.import_module(sys.argv[1])\n"
                "worker.Path = lambda path: Path(sys.argv[2]) / Path(path).name\n"
                "worker.main()\n",
                module,
                str(directory),
            ]
        process = subprocess.Popen([sys.executable, "-u", *arguments], **options)
        if entrypoint == "/input/worker.py":
            active_graph_workers.add(command[command.index("--name") + 1])
        return process

    def cleanup(command, **options):
        assert command[:3] == [runtime, "rm", "--force"]
        check_docker_env(options)
        return SimpleNamespace(returncode=0)

    def workspace_control(docker):
        assert docker.executable == runtime
        assert docker.endpoint == fixture_docker_endpoint
        assert docker.config == active_graph_config
        return SimpleNamespace(
            create_workspace=lambda _name: None,
            remove_workspace=lambda _name: None,
            remove_container=active_graph_workers.remove,
            pause=lambda _name: None,
            unpause=lambda _name: None,
            close=lambda: None,
        )

    # Substitute process launch and Docker API calls only. Candidate programs are allowlisted.
    local_processes = SimpleNamespace(
        Popen=launch,
        run=cleanup,
        PIPE=subprocess.PIPE,
        DEVNULL=subprocess.DEVNULL,
        TimeoutExpired=subprocess.TimeoutExpired,
    )
    for module in (protected_value_runner, sandbox, upstream):
        monkeypatch.setattr(module, "subprocess", local_processes)
    monkeypatch.setattr(sandbox, "ContainerControl", workspace_control)
    runtime_stopped = {"state": "stopped", "reason": "fixture_image_unavailable"}
    available = False

    def preflight(*_args):
        return None if available else runtime_stopped

    monkeypatch.setattr(cli.campaign, "unavailable_runtime", preflight)
    monkeypatch.setattr(campaign_runner, "unavailable_runtime", preflight)

    def invoke(command, *args):
        if command in {"campaign-step", "campaign-run", "sentinel-check"}:
            args = (*args, "--docker", runtime)
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    model_path, routes_path, setup_path, db_path = (
        tmp_path / name for name in ("model.json", "conditions.json", "setup.json", "mixed.sqlite")
    )
    controls_path, sentinel_path = (tmp_path / name for name in ("controls.json", "sentinels.json"))
    route_json = {key: route.model_dump(mode="json") for key, route in routes.items()}
    routes_path.write_bytes(canonical(route_json))
    controls_path.write_bytes(
        canonical(
            [
                {
                    "case_id": "bell-amplitudes",
                    "task_key": value_key,
                    "expected": "pass",
                    "completion": value_completion,
                },
                {
                    "case_id": "product-state",
                    "task_key": value_key,
                    "expected": "fail",
                    "completion": wrong_value,
                },
                {
                    "case_id": "basis-one",
                    "task_key": graph_key,
                    "expected": "pass",
                    "completion": correct_graph,
                },
                {
                    "case_id": "empty-circuit",
                    "task_key": graph_key,
                    "expected": "fail",
                    "completion": graph_completion,
                },
            ]
        )
    )
    prompts = {}

    def completion_for(request):
        return prompts.get(request["messages"][0]["content"])

    with endpoint("ollama", suite, "returned", completion_for=completion_for) as (url, path, wire):
        model = ModelSpec(adapter="ollama", model="fixture", base_url=url)
        model_path.write_bytes(canonical(model.model_dump(mode="json")))
        plan_args = (
            model_path,
            cache,
            setup_path,
            "--image",
            IMAGE,
            "--name",
            "mixed wire fixture",
            "--task-conditions",
            routes_path,
        )
        with pytest.raises(SystemExit, match="2"):
            invoke("campaign-plan", *plan_args, "--evaluation-recipe", "upstream")
        assert not setup_path.exists()
        assert invoke("campaign-plan", *plan_args)["planned_samples"] == 2
        setup = CampaignSetup.model_validate_json(setup_path.read_bytes())
        assert setup.protocol.task_conditions_digest == identity(route_json)
        encoded_routes = canonical(route_json)
        repeat_key = canonical({graph_key: {"recipe": "upstream-graph-v4"}})[1:]
        setup_bytes = canonical(setup.model_dump(mode="json"))
        duplicate = setup_bytes.replace(
            b'"task_conditions":' + encoded_routes,
            b'"task_conditions":' + encoded_routes[:-1] + b"," + repeat_key,
        )
        assert duplicate != setup_bytes
        duplicate_setup = tmp_path / "duplicate-setup.json"
        duplicate_setup.write_bytes(duplicate)
        with pytest.raises(StateError, match="Duplicate JSON keys"):
            invoke("campaign-create", duplicate_setup, cache, db_path)
        with pytest.raises(StateError, match="Duplicate JSON keys"):
            cli._common._comparison_setup(duplicate)
        assert not db_path.exists()
        value, graph = setup.tasks(cache)
        allowlisted_graph_code.update(
            extract(completion, graph.public, setup.protocol.extraction).code
            for completion in (graph_completion, correct_graph)
        )
        prompts.update(
            {value.public.prompt: value_completion, graph.public.prompt: graph_completion}
        )
        assert (
            invoke(
                "sentinel-plan",
                setup_path,
                cache,
                controls_path,
                sentinel_path,
                "--checkpointed" if checkpointed else "--require-every-task",
            )["controls"]
            == 4
        )
        run = invoke(
            "campaign-create", setup_path, cache, db_path, "--sentinel-plan", sentinel_path
        )["run_id"]
        assert invoke("campaign-step", db_path, run, cache)["reason"] == "sentinel_before_pending"
        check = ("sentinel-check", db_path, run, cache, controls_path, "--phase")
        assert invoke(*check, "before")["reason"] == runtime_stopped["reason"]
        available = True
        original_controls = controls_path.read_bytes()
        edited_controls = json.loads(original_controls)
        edited_controls[-1]["completion"] += "\n# changed"
        controls_path.write_bytes(canonical(edited_controls))
        with pytest.raises(StateError, match="frozen plan"):
            invoke(*check, "before")
        controls_path.write_bytes(original_controls)
        if checkpointed:
            partial = invoke(*check, "before", "--max-controls", "2")
            assert partial["state"] == "in_progress" and partial["completed_controls"] == 2
        assert invoke(*check, "before")["state"] == "passed"
        available = False
        assert invoke("campaign-step", db_path, run, cache)["reason"] == runtime_stopped["reason"]
        assert not wire
        available = True
        assert invoke("campaign-step", db_path, run, cache)["state"] == "dispatched"
        result = invoke("campaign-run", db_path, run, cache)
        assert result["reason"] == "sentinel_after_pending", result["reason"]
        assert result["summary"]["pass_at_1"] is None
        count = len(wire)
        if checkpointed:
            partial = invoke(*check, "after", "--max-controls", "2")
            assert partial["state"] == "in_progress" and partial["completed_controls"] == 2
        assert invoke(*check, "after")["state"] == "passed"
        assert len(wire) == count
        result = invoke("campaign-run", db_path, run, cache)
        assert result["state"] == "complete"
        summary = result["summary"]
        assert summary["task_conditions"] == route_json
        assert summary["sentinels"]["controlled_tasks"] == 2
        assert summary["sentinels"]["before"] == summary["sentinels"]["after"] == "passed"
        if checkpointed:
            assert summary["sentinels"]["progress"] == {"before": 4, "after": 4}
        assert summary["judged_samples"] == summary["returned_samples"] == 2
        assert summary["pass_at_1"] == 0.5
        assert summary["publication_eligible"] is False
        requests = [record["body"] for record in wire if record["path"] == path]
        assert len(requests) == 2
        assert {json.loads(body)["messages"][0]["content"] for body in requests} == prompts.keys()
        for task in source:
            for body in requests:
                assert canonical(task.canonical_solution)[1:-1] not in body
                assert canonical(task.upstream_test)[1:-1] not in body

    with closing(Ledger(db_path, readonly=True)) as ledger:
        assert ledger.verify()["integrity"] == "verified"
        assert ledger.summary(run) == summary
        rows = ledger.db.execute(
            "SELECT s.task_key,j.outcome,j.evidence FROM judgments j "
            "JOIN samples s ON s.id=j.sample_id WHERE s.run_id=?",
            (run,),
        )
        records = {
            key: (outcome, ledger.blob(evidence)["judgment"]) for key, outcome, evidence in rows
        }
        value_outcome, value_evidence = records[value_key]
        assert value_outcome == "pass"
        assert value_evidence["manifest"] == setup.judge().configuration(value)[1]
        assert value_evidence["manifest"]["oracle"] == TASK2_ORACLE
        receipts = value_evidence["candidate_execution"]["case_receipts"]
        assert len(receipts) == len(value_evidence["case_results"]) > 0
        assert all(json.loads(item["capture"]["stdout_text"])["completed"] for item in receipts)
        graph_outcome, graph_evidence = records[graph_key]
        assert graph_outcome == "fail"
        assert graph_evidence["manifest"] == setup.judge().configuration(graph)[1]
        graph_capture = verify_judgment("fail", graph_evidence["inner"])
        assert graph_capture["evidence"]["calls"] == 1
        assert "Incorrect prepared basis state" in graph_capture["evidence"]["detail"]
    bundle = tmp_path / "bundle"
    assert not active_graph_workers
    exported = export_ledger_bundle(db_path, bundle)
    assert verify_ledger_bundle(bundle)["manifest_sha256"] == exported["manifest_sha256"]
