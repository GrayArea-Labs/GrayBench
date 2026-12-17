import json
import os
import sys
from contextlib import closing
from fractions import Fraction
from pathlib import Path

import httpx
import pytest
from loopback_campaign_support import AuthoredRunner, answer, endpoint
from provider_fixtures import fixture_settings

from graybench import cli, prompt_study
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import ModelSpec
from graybench.datasets import JudgeTask, load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.model_discovery import observe_run
from graybench.native_campaign import build_native_setup
from graybench.native_cohort import freeze_native_cohort
from graybench.prompt_study import (
    CONDITIONS,
    PINNED_IMAGE,
    SYSTEM_TEXTS,
    factorial_contrasts,
    make_prompt_study,
    report_prompt_study,
)
from graybench.protected_campaign import (
    ProtectedCampaign,
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_semantic_judge import ProtectedSemanticJudge
from graybench.protected_task2 import task2_value_task
from graybench.protected_value_runner import ValueRunner
from graybench.providers import BUILTINS, Ollama, adapter
from graybench.transport import Transport


def private(task):
    return JudgeTask(
        public=task,
        canonical_solution="private-reference-for-study",
        upstream_test="def check(candidate):\n    raise AssertionError('private-check-for-study')",
        upstream_difficulty="fixture",
    )


@pytest.mark.parametrize(
    "name", [name for name, cls in BUILTINS.items() if cls.supports_system_prompt]
)
def test_one_base_freezes_all_four_system_conditions(model, task, name):
    model = model.model_copy(
        update={
            "adapter": name,
            "settings": fixture_settings(name),
            "base_url": model.base_url if name == "ollama" else "https://example.test/v1",
            "discovery_policy": "unverified_development"
            if name == "openai-compatible-chat"
            else "required",
            "discovery_exception_reason": "Compatible fixture cannot observe server metadata"
            if name == "openai-compatible-chat"
            else None,
        }
    )
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    plan, stages = make_prompt_study(base, tasks)
    assert tuple(stages) == CONDITIONS == ("control", "runtime", "format", "both")
    assert len({stage.protocol.digest for stage in stages.values()}) == 4
    assert (
        len(
            {
                stage.protocol.request_digests[next(iter(base.protocol.task_keys))]
                for stage in stages.values()
            }
        )
        == 4
    )
    assert base.protocol.system_prompt is None
    for condition, setup in stages.items():
        restored = type(setup).model_validate_json(canonical(setup.model_dump(mode="json")))
        assert restored == setup
        original = base.model_dump(mode="json")
        changed = setup.model_dump(mode="json")
        for key in ("name", "request_digests", "system_prompt"):
            changed["protocol"][key] = original["protocol"][key]
        assert changed == original
        system = setup.protocol.system_prompt
        assert ("Python 3.12.14 and Qiskit 2.4.2" in system) == (condition in ("runtime", "both"))
        assert ("Markdown" in system) == (condition in ("format", "both"))
        request = adapter(name).prepare(model, task, system)
        body = json.dumps(request.body)
        assert json.dumps(task.prompt)[1:-1] in body
        assert "private-reference-for-study" not in body
        assert "private-check-for-study" not in body
        assert request.digest == setup.protocol.request_digests[base.protocol.task_keys[0]]
        assert plan.conditions[condition]["setup_digest"] == setup.digest


def test_system_prompt_study_rejects_an_ollama_raw_completion_base(model, task):
    raw = model.model_copy(update={"adapter": "ollama-completion"})
    tasks = (private(task),)
    base = build_setup("raw study", raw, tasks, PINNED_IMAGE, protocol_version="3.3")
    with pytest.raises(StateError, match="instruction field"):
        make_prompt_study(base, tasks)


def test_format_only_study_uses_the_original_request_as_control(model, task):
    tasks = (private(task),)
    image = "sha256:" + "c" * 64
    base = build_setup("study", model, tasks, image, protocol_version="3.3")
    plan, stages = make_prompt_study(base, tasks, method="format-only-v1")
    assert plan.method == "format-only-v1"
    assert plan.candidate_image == image
    assert tuple(stages) == ("control", "format")
    assert stages["control"].protocol.system_prompt is None
    assert stages["control"].protocol.request_digests == base.protocol.request_digests
    assert stages["format"].protocol.system_prompt == (
        "Return one Python answer in the form the task requests, without Markdown or prose."
    )
    assert stages["format"].protocol.judge_digest == base.protocol.judge_digest
    assert stages["format"].protocol.model == base.protocol.model
    assert stages["format"].protocol.extraction == base.protocol.extraction
    assert plan.conditions["control"]["system_instruction"] is None


def test_study_requires_unmodified_base_and_disjoint_target(model, task):
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    with pytest.raises(StateError, match="overlap"):
        make_prompt_study(base, tasks, target=(base, tasks))
    other = private(task.model_copy(update={"family_id": "another-family"}))
    target = build_setup("target", model, (other,), PINNED_IMAGE, protocol_version="3.3")
    plan, _ = make_prompt_study(base, tasks, target=(target, (other,)))
    assert plan.target_setup_digest == target.digest
    assert plan.target_families == ("another-family",)
    baseline_with_system = build_setup(
        "other", model, tasks, PINNED_IMAGE, protocol_version="3.3", system_prompt="Earlier prompt"
    )
    with pytest.raises(StateError, match="without a system instruction"):
        make_prompt_study(baseline_with_system, tasks)
    with pytest.raises(StateError, match="fingerprinted evaluator"):
        make_prompt_study(base.model_copy(update={"image": "sha256:" + "c" * 64}), tasks)
    invalid_request = base.protocol.model_copy(
        update={"request_digests": {base.protocol.task_keys[0]: "9" * 64}}
    )
    with pytest.raises(StateError, match="base request"):
        make_prompt_study(base.model_copy(update={"protocol": invalid_request}), tasks)


def test_study_rejects_changes_outside_the_declared_instruction(model, task, monkeypatch):
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    original = Ollama.prepare

    def changed(self, spec, public, system):
        request = original(self, spec, public, system)
        if system:
            body = {**request.body, "options": {"temperature": 0}}
            return request.model_copy(update={"body": body})
        return request

    monkeypatch.setattr(Ollama, "prepare", changed)
    with pytest.raises(StateError, match="outside the declared instruction"):
        make_prompt_study(base, tasks)


def test_factorial_contrasts_are_exact():
    values = dict(zip(CONDITIONS, map(Fraction, (0, "1/4", "1/2", 1)), strict=True))
    assert factorial_contrasts(values) == {
        "runtime_minus_no_runtime": Fraction(3, 8),
        "format_minus_no_format": Fraction(5, 8),
        "interaction": Fraction(1, 4),
    }


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_native_setup_keeps_its_candidate_prefix_and_cohort(suite, model):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Exact pinned cache required")
    cache = Path(cache)
    task = load_suite(suite, cache)[0]
    terms = (task,)
    extraction = "exact_prompt_suffix_v1" if suite == "normal" else "raw_or_single_python_fence_v1"
    cohort = freeze_native_cohort(
        terms,
        cache=cache,
        suite=suite,
        population="custom_development",
        image=PINNED_IMAGE,
        extraction=extraction,
        label="study fixture",
        excluded={
            f"{suite}/qiskitHumanEval/{index}": "out_of_scope_development"
            for index in range(1, 151)
        },
    )
    base = build_native_setup("native study", model, cohort, terms, cache=cache)
    plan, stages = make_prompt_study(base, terms)
    assert plan.candidate_image == cohort.image
    for setup in stages.values():
        assert setup.cohort == cohort
        assert setup.protocol.extraction == extraction
        assert setup.protocol.judge_digest == base.protocol.judge_digest
        assert setup.validate_for_run(cache, setup.protocol) == terms


def test_missing_generations_withhold_all_contrasts(model, task, ledger):
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    plan, stages = make_prompt_study(base, tasks)
    runs = {
        name: (ledger, ledger.create_run(setup.protocol, execution_context(setup)))
        for name, setup in stages.items()
    }
    report = report_prompt_study(plan, base, tasks, runs)
    assert report["status"] == "inconclusive"
    assert report["contrasts"] is None
    assert report["publication_eligible"] is False
    assert all(
        stage["slots"][0]["answer_format"] == "unreturned"
        for stage in report["conditions"].values()
    )
    ledger.create_run(base.protocol, execution_context(base))
    assert canonical(report) == canonical(report_prompt_study(plan, base, tasks, runs))
    with pytest.raises(StateError, match="all four"):
        report_prompt_study(plan, base, tasks, {k: v for k, v in runs.items() if k != "control"})
    swapped = {**runs, "runtime": runs["both"], "both": runs["runtime"]}
    with pytest.raises(StateError, match="frozen condition"):
        report_prompt_study(plan, base, tasks, swapped)


def test_same_mixed_fingerprints_in_every_condition_still_block_contrasts(model, task, monkeypatch):
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    plan, _ = make_prompt_study(base, tasks)
    runs = {name: (None, name) for name in CONDITIONS}

    def read_condition(*_args):
        return {
            "slots": [],
            "blockers": [],
            "returned_models": ["fixture"],
            "model_discovery_digest": "fixture",
            "host_contract_digest": "fixture",
            "reported_system_fingerprints": ["version-a", "version-b"],
        }

    monkeypatch.setattr(prompt_study, "_read_condition", read_condition)
    report = report_prompt_study(plan, base, tasks, runs)
    assert report["status"] == "inconclusive"
    assert report["contrast_blockers"] == ["provider_system_fingerprint_changed"]
    assert report["contrasts"] is None


def test_adapter_without_metadata_reports_an_inconclusive_observation(task, ledger):
    model = ModelSpec(
        adapter="openai-compatible-chat",
        model="fixture",
        base_url="https://example.test/v1",
        discovery_policy="unverified_development",
        discovery_exception_reason="No metadata endpoint in this fixture",
    )
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    plan, stages = make_prompt_study(base, tasks)
    runs = {}
    with closing(Transport(model)) as transport:
        for name, setup in stages.items():
            run = ledger.create_run(setup.protocol, execution_context(setup))
            assert observe_run(ledger, run, transport)["status"] == "unverified_development"
            runs[name] = ledger, run
    report = report_prompt_study(plan, base, tasks, runs)
    assert report["status"] == "inconclusive"
    assert all(
        "model_discovery_unresolved" in stage["blockers"] for stage in report["conditions"].values()
    )


def test_contradictory_client_metadata_headers_cannot_replay(model, task, ledger):
    tasks = (private(task),)
    base = build_setup("study", model, tasks, PINNED_IMAGE, protocol_version="3.3")
    plan, stages = make_prompt_study(base, tasks)
    runs = {
        name: (ledger, ledger.create_run(setup.protocol, execution_context(setup)))
        for name, setup in stages.items()
    }
    fixtures = {
        "/api/version": {"version": "fixture"},
        "/api/tags": {"models": [{"name": model.model, "digest": "a" * 64}]},
        "/api/show": {"model_info": {"architecture": "fixture"}},
        "/api/ps": {"models": []},
    }
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=fixtures[request.url.path])
        )
    )
    run = runs["control"][1]
    with closing(Transport(model, client)) as transport:
        assert observe_run(ledger, run, transport)["status"] == "stable_observed"
    record = ledger.blob(
        ledger.db.execute(
            "SELECT content FROM model_observations WHERE run_id=?", (run,)
        ).fetchone()["content"]
    )
    record["observations"][0]["evidence"]["request_httpx_headers"]["host"] = "different.invalid"
    ledger.record_model_observation(run, record)
    with pytest.raises(StateError, match="client-built header evidence"):
        report_prompt_study(plan, base, tasks, runs)


MALFORMED = "```python\npass\n```\n\n```python\npass\n```"


class PromptAuthoredRunner(AuthoredRunner):
    image = PINNED_IMAGE

    def execute(self, contract, completion, calls):
        if completion == MALFORMED:
            return ValueRunner(image=self.image).execute(contract, completion, calls)
        return super().execute(contract, completion, calls)


@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("complete", [True, False])
@pytest.mark.parametrize("method", ("runtime-format-factorial-v1", "format-only-v1"))
def test_real_http_prompt_study_cli_replays_scored_and_incomplete_runs(
    suite, complete, method, tmp_path, monkeypatch, capsys
):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Exact pinned cache required")
    cache = Path(cache)
    monkeypatch.setattr(
        ProtectedCampaignSetup,
        "judge",
        lambda self, docker="docker": ProtectedSemanticJudge(PromptAuthoredRunner()),
    )
    source = load_suite(suite, cache)[2]
    task = task2_value_task(source)
    cohort = freeze_protected_cohort(
        (task,),
        cache=cache,
        suite=suite,
        image=PINNED_IMAGE,
        label="prompt fixture",
        excluded={
            f"{suite}/qiskitHumanEval/{index}": "out_of_scope_development"
            for index in range(151)
            if index != 2
        },
    )
    format_only = method == "format-only-v1"
    texts = (
        {
            "control": None,
            "format": (
                "Return one Python answer in the form the task requests, without Markdown or prose."
            ),
        }
        if format_only
        else SYSTEM_TEXTS
    )
    final_condition = "format" if format_only else "both"
    completions = {
        SYSTEM_TEXTS["control"]: answer(suite, False),
        SYSTEM_TEXTS["runtime"]: answer(suite, True),
        SYSTEM_TEXTS["format"]: MALFORMED,
        SYSTEM_TEXTS["both"]: answer(suite, True) if complete else None,
    }

    if format_only:
        completions = {None: answer(suite, True), texts["format"]: MALFORMED if complete else None}

    def completion_for(body):
        system = next((m["content"] for m in body["messages"] if m["role"] == "system"), None)
        return completions[system]

    def invoke(command, *arguments):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, arguments)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    with endpoint("ollama", suite, "returned", completion_for=completion_for) as (
        url,
        generation_path,
        wire,
    ):
        model = ModelSpec(adapter="ollama", model="fixture", base_url=url)
        base = build_protected_setup("prompt fixture", model, cohort, (task,), cache=cache)
        base_file = tmp_path / "base.json"
        base_file.write_bytes(canonical(base.model_dump(mode="json")))
        frozen = tmp_path / "frozen"
        option = ("--method", method) if format_only else ()
        plan_output = invoke("prompt-study-plan", base_file, cache, frozen, *option)
        assert plan_output["conditions"] == list(texts) and not wire
        runs = {}
        for name in texts:
            setup = ProtectedCampaignSetup.model_validate_json(
                (frozen / f"{name}.json").read_bytes()
            )
            path = tmp_path / f"{name}.sqlite"
            with closing(Ledger(path)) as book, closing(Transport(model)) as transport:
                run = book.create_run(setup.protocol, execution_context(setup))
                campaign = ProtectedCampaign(book, run, setup, cache, transport)
                outcome = campaign.step()
                assert outcome["state"] == "dispatched"
                if complete or name != final_condition:
                    assert campaign.step()["state"] == "judged"
                else:
                    assert campaign.step()["state"] == "stopped"
                runs[name] = {"ledger": str(path), "run_id": run}
        actual = [json.loads(row["body"]) for row in wire if row["path"] == generation_path]
        for body, system in zip(actual, texts.values(), strict=True):
            messages = [{"role": "user", "content": task.contract.public.prompt}]
            if system is not None:
                messages.insert(0, {"role": "system", "content": system})
            assert body["messages"] == messages
        reads = len(wire)
        runs_path = tmp_path / "runs.json"
        runs_path.write_bytes(canonical(runs))
        report_path = tmp_path / "report.json"
        args = (frozen / "plan.json", base_file, runs_path, cache, report_path)
        status = invoke("prompt-study", *args)
        report = json.loads(report_path.read_bytes())
        assert len(wire) == reads
        verification = invoke("prompt-study-verify", *args)
        assert verification["verified"] and verification["report_sha256"] == status["report_sha256"]
        assert len(wire) == reads
        report["preregistration"] = "changed"
        changed_path = tmp_path / "changed.json"
        changed_path.write_bytes(canonical(report))
        with pytest.raises(StateError, match="differs from its ledger replay"):
            invoke("prompt-study-verify", *args[:-1], changed_path)

    if complete or not format_only:
        assert report["conditions"]["format"]["slots"][0]["answer_format"] == "rejected"
        assert report["conditions"]["format"]["slots"][0]["outcome"] == "candidate_error"
    retained = report["conditions"]["control" if format_only else "runtime"]["slots"][0]
    assert retained["pre_observation"] and retained["post_observation"]
    assert retained["post_checked_at"] and retained["post_gap_seconds"] >= 0
    if format_only:
        assert all(
            not {"generation", "evidence", "judgment"} & slot.keys()
            for stage in report["conditions"].values()
            for slot in stage["slots"]
        )
    if complete and format_only:
        assert report["status"] == "development_only"
        metrics = report["contrasts"][suite]
        assert metrics["first_answer_success"]["contrasts"]["format_minus_no_format"] == {
            "numerator": -1,
            "denominator": 1,
        }
        assert metrics["format_rejection"]["contrasts"]["format_minus_no_format"] == {
            "numerator": 1,
            "denominator": 1,
        }
        assert metrics["reported_output_limit"]["contrasts"]["format_minus_no_format"] == {
            "numerator": 0,
            "denominator": 1,
        }
    elif complete:
        assert report["status"] == "development_only"
        metrics = report["contrasts"][suite]
        assert metrics["first_answer_success"]["contrasts"]["runtime_minus_no_runtime"] == {
            "numerator": 1,
            "denominator": 1,
        }
        assert metrics["format_rejection"]["contrasts"]["interaction"] == {
            "numerator": -1,
            "denominator": 1,
        }
    else:
        assert report["status"] == "inconclusive"
        assert report["conditions"][final_condition]["slots"][0]["answer_format"] == "unreturned"
        assert report["contrasts"] is None
