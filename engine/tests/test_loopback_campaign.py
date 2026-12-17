"""Real socket-to-ledger regression; authored execution replaces Docker only."""

import hashlib
import json
import os
from contextlib import closing
from pathlib import Path

import pytest
from loopback_campaign_support import IMAGE, SECRET, AuthoredRunner, answer, endpoint
from provider_fixtures import fixture_settings

from graybench.campaign import GenerationRunner
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import ModelSpec, Protocol
from graybench.datasets import EXTERNAL_IDS, JudgeTask, load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger
from graybench.model_discovery import observe_run
from graybench.native_campaign import NativeCampaign, build_native_setup
from graybench.native_cohort import freeze_native_cohort, task_key
from graybench.protected_campaign import (
    ProtectedCampaign,
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_semantic_judge import ProtectedSemanticJudge
from graybench.protected_task2 import task2_value_task
from graybench.providers import BUILTINS, adapter
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
NATIVE_IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")


@pytest.mark.skipif(not CACHE or not NATIVE_IMAGE, reason="Requires pinned tasks and Docker image")
def test_native_ollama_completion_grades_literal_suffixes(tmp_path, monkeypatch):
    cache = Path(CACHE)
    pinned = load_suite("normal", cache)
    task = next(task for task in pinned if task.public.task_id == "qiskitHumanEval/0")
    key = task_key(task)
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="normal",
        population="custom_development",
        label="Raw continuation loopback",
        image=NATIVE_IMAGE,
        extraction="exact_prompt_suffix_v1",
        exception_policy="test_exception_is_failure_v1",
        excluded={
            f"normal/qiskitHumanEval/{number}": (
                "external_service" if number in EXTERNAL_IDS else "out_of_scope_development"
            )
            for number in range(151)
            if number != 0
        },
    )
    answers = (task.canonical_solution, "\n    return QuantumCircuit(0)\n")
    scheduled = iter(answers)
    monkeypatch.setenv("GRAYBENCH_TEST_LOOPBACK_CREDENTIAL", SECRET)
    with endpoint(
        "ollama-completion", "normal", "returned", completion_for=lambda _: next(scheduled)
    ) as (url, path, records):
        model = ModelSpec(
            adapter="ollama-completion",
            model="fixture",
            base_url=url,
            credential_env="GRAYBENCH_TEST_LOOPBACK_CREDENTIAL",
            credential_scope_id="fixture/loopback",
        )
        setup = build_native_setup(
            "Raw continuation loopback", model, cohort, (task,), cache=cache, repeats=2
        )
        with (
            closing(Ledger(tmp_path / "raw-native.sqlite")) as ledger,
            closing(Transport(model, timeout_seconds=10)) as transport,
        ):
            run = ledger.create_run(setup.protocol, execution_context(setup))
            assert observe_run(ledger, run, transport)["status"] == "stable_observed"
            campaign = NativeCampaign(
                ledger,
                run,
                setup,
                cache,
                transport,
                docker=os.environ.get("GRAYBENCH_DOCKER", "docker"),
            )
            steps = [campaign.step() for _ in range(5)]
            assert [step["state"] for step in steps] == [
                "dispatched",
                "judged",
                "dispatched",
                "judged",
                "judgments_complete",
            ]
            assert [step["outcome"] for step in steps if step["state"] == "judged"] == [
                "pass",
                "fail",
            ]
            assert ledger.verify()["integrity"] == "verified"
            assert setup.protocol.task_keys == (key,)
            assert (
                tuple(
                    ledger.blob(row[0])["text"]
                    for row in ledger.db.execute("SELECT content FROM generations ORDER BY rowid")
                )
                == answers
            )
    assert path == "/api/generate"
    expected = {"model": "fixture", "prompt": task.public.prompt, "raw": True, "stream": False}
    assert [record["body"] for record in records if record["path"] == path] == [
        canonical(expected),
        canonical(expected),
    ]


@pytest.mark.parametrize("drift", [False, True])
def test_compatible_endpoint_declares_metadata_without_changing_generation(
    ledger, task, monkeypatch, drift
):
    monkeypatch.setenv("GRAYBENCH_TEST_LOOPBACK_CREDENTIAL", SECRET)
    observations = []

    def metadata_for(record):
        observations.append(record)
        return {
            "model": {"id": "fixture", "revision": "weights-1"},
            "template": "changed" if drift and len(observations) == 2 else "plain",
            "observed": len(observations),
        }

    name = "openai-compatible-chat"
    with endpoint(name, task.suite, "returned", metadata_for=metadata_for) as (url, path, records):
        spec = ModelSpec.model_validate(
            {
                "adapter": name,
                "model": "fixture",
                "base_url": url,
                "credential_env": "GRAYBENCH_TEST_LOOPBACK_CREDENTIAL",
                "credential_scope_id": "fixture/metadata",
                "metadata_identity": {
                    "path": "/revision-info",
                    "public_headers": {"x-metadata-profile": "evaluation"},
                    "credential_header_names": ("authorization",),
                    "model_path": ("model", "id"),
                    "revision_path": ("model", "revision"),
                    "expected_revision": "weights-1",
                    "stable_paths": (("template",),),
                },
            }
        )
        source = JudgeTask(
            public=task,
            canonical_solution="private",
            upstream_test="def check(candidate): pass",
            upstream_difficulty="fixture",
        )
        setup = build_setup("compatible metadata", spec, (source,), IMAGE, protocol_version="3.3")
        if not drift:
            wrong_source = {
                **setup.protocol.adapter_code_manifest,
                "engine_source_digest": "0" * 64,
            }
            for manifest in (None, wrong_source):
                data = setup.protocol.model_dump(mode="json")
                data["adapter_code_manifest"] = manifest
                with pytest.raises(ValueError, match="requires the frozen engine adapter"):
                    Protocol.model_validate_json(canonical(data))
        run = ledger.create_run(setup.protocol)
        key = setup.protocol.task_keys[0]
        request = adapter(name).prepare(spec, task, None)
        transport = Transport(spec, timeout_seconds=5)
        try:
            runner = GenerationRunner(ledger, run, {key: request}, transport)
            result = runner.step()
            assert result["delivery"] == "returned"
            assert result["state"] == ("stopped" if drift else "dispatched")
            if drift:
                assert result["reason"] == "model_discovery_unresolved"
                assert runner.step()["state"] == "stopped"
        finally:
            transport.close()

    assert [(r["method"], r["path"], r["metadata_profile"]) for r in records] == [
        ("GET", "/revision-info", "evaluation"),
        ("POST", path, None),
        ("GET", "/revision-info", "evaluation"),
    ]
    assert records[0]["body"] == records[2]["body"] == b""
    assert all(r["auth_ok"] for r in records)
    assert json.loads(records[1]["body"]) == {
        "model": "fixture",
        "messages": [{"role": "user", "content": task.prompt}],
        "stream": False,
        "n": 1,
    }
    assert ledger.discovery_status(run)["status"] == ("unresolved" if drift else "stable_observed")
    assert ledger.attempt_observation_status(run)["status"] == "complete"
    assert ledger.summary(run)["returned_samples"] == 1
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.skipif(not CACHE, reason="Exact pinned cache required")
@pytest.mark.parametrize("name", BUILTINS)
@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("scenario", ["returned", "server-error", "redirect"])
def test_real_http_campaign_restart_binds_answers_and_never_replays_uncertain_delivery(
    name, suite, scenario, tmp_path, monkeypatch
):
    monkeypatch.setenv("GRAYBENCH_TEST_LOOPBACK_CREDENTIAL", SECRET)
    monkeypatch.setattr(
        ProtectedCampaignSetup,
        "judge",
        lambda self, docker="docker": ProtectedSemanticJudge(AuthoredRunner()),
    )
    pinned = load_suite(suite, Path(CACHE))[2]
    task = task2_value_task(pinned)
    path = tmp_path / "campaign.sqlite"
    with endpoint(name, suite, scenario) as (url, generation_path, records):
        model = ModelSpec(
            adapter=name,
            settings=fixture_settings(name),
            model="fixture",
            base_url=url,
            credential_env="GRAYBENCH_TEST_LOOPBACK_CREDENTIAL",
            credential_scope_id="fixture/loopback",
            discovery_policy="unverified_development"
            if name == "openai-compatible-chat"
            else "required",
            discovery_exception_reason="Test fixture has no metadata interface"
            if name == "openai-compatible-chat"
            else None,
        )
        cohort = freeze_protected_cohort(
            (task,),
            cache=Path(CACHE),
            suite=suite,
            image=IMAGE,
            label="loopback wiring only",
            excluded={
                f"{suite}/qiskitHumanEval/{n}": "out_of_scope_development"
                for n in range(151)
                if n != 2
            },
        )
        frozen = build_protected_setup(
            "loopback wiring", model, cohort, (task,), cache=Path(CACHE), repeats=2
        )
        ledger = Ledger(path)
        transport = Transport(model, timeout_seconds=5)
        try:
            run = ledger.create_run(frozen.protocol, {"setup": frozen.model_dump(mode="json")})
            assert observe_run(ledger, run, transport)["status"] != "unresolved"
            campaign = ProtectedCampaign(ledger, run, frozen, Path(CACHE), transport)
            first = campaign.step()
            assert first["state"] == "dispatched"
            assert first["delivery"] == ("returned" if scenario == "returned" else "ambiguous")
        finally:
            ledger.close()
            transport.close()

        # Reconstruct from durable setup rather than reuse the original objects.
        ledger = Ledger(path)
        frozen = ProtectedCampaignSetup.model_validate_json(canonical(ledger.context(run)["setup"]))
        transport = Transport(frozen.protocol.model, timeout_seconds=5)
        try:
            campaign = ProtectedCampaign(ledger, run, frozen, Path(CACHE), transport)
            if scenario == "returned":
                states = [campaign.step() for _ in range(4)]
                assert [s["state"] for s in states] == [
                    "judged",
                    "dispatched",
                    "judged",
                    "judgments_complete",
                ]
                assert [s["outcome"] for s in states if s["state"] == "judged"] == ["pass", "fail"]
                assert campaign.step()["state"] == "judgments_complete"
            else:
                assert campaign.step() == {"state": "stopped", "reason": "unresolved_delivery"}
                assert campaign.step() == {"state": "stopped", "reason": "unresolved_delivery"}
            report = ledger.summary(run)
            assert report["publication_eligible"] is False
            assert report["ledger_integrity"]["integrity"] == "verified"
            assert report["pass_at_1"] == (0.5 if scenario == "returned" else None)
            assert report["judgment_evidence_binding"] == {
                "bound": 2 if scenario == "returned" else 0,
                "legacy_unbound": 0,
            }
            count = 2 if scenario == "returned" else 1
            assert report["request_evidence_binding"] == {"bound": count, "unbound": 0}
            deliveries = [
                ledger.blob(row[0]) for row in ledger.db.execute("SELECT evidence FROM deliveries")
            ]
            requests = [r for r in records if r["path"] == generation_path]
            assert len(requests) == len(deliveries) == count
            assert all(r["auth_ok"] for r in records)
            if name == "anthropic-messages":
                assert all(r["anthropic_version"] == "2026-10-21" for r in records)
            assert all(r["path"] != "/forbidden" for r in records)
            for request, delivery in zip(requests, deliveries, strict=True):
                public = json.loads(request["body"])
                assert request["body"] == canonical(public)
                if name == "ollama-completion":
                    assert public == {
                        "model": "fixture",
                        "raw": True,
                        "stream": False,
                        "prompt": task.contract.public.prompt,
                    }
                assert json.dumps(task.contract.public.prompt)[1:-1] in json.dumps(public)
                assert json.dumps(pinned.upstream_test)[1:-1] not in json.dumps(public)
                assert json.dumps(pinned.canonical_solution)[1:-1] not in json.dumps(public)
                assert (
                    delivery["request_content_sha256"]
                    == hashlib.sha256(request["body"]).hexdigest()
                )
                assert delivery["response_capture_version"] == "encoded_entity_v2"
                assert delivery["wire_sha256"] == hashlib.sha256(request["wire"]).hexdigest()
                assert (
                    delivery["decoded_body_sha256"]
                    == hashlib.sha256(request["decoded"]).hexdigest()
                )
                assert delivery["wire_bytes"] == len(request["wire"])
                assert delivery["response_bytes"] == len(request["decoded"])
            assert ledger.verify()["integrity"] == "verified"
            blobs = "\n".join(str(row[0]) for row in ledger.db.execute("SELECT content FROM blobs"))
            assert SECRET not in blobs
            if scenario == "returned":
                texts = [
                    ledger.blob(row[0])["text"]
                    for row in ledger.db.execute("SELECT content FROM generations ORDER BY rowid")
                ]
                assert texts == [answer(suite, True), answer(suite, False)]
        finally:
            ledger.close()
            transport.close()
