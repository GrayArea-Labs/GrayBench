import json

import httpx
import pytest

from graybench.budget_ladder import classify_finish, make_budget_ladder, report_budget_ladder
from graybench.campaign import GenerationRunner
from graybench.campaign_setup import build_setup, execution_context
from graybench.comparison_requests import audit_paired_requests
from graybench.contracts import CapabilityProfile, ControlSupport, ModelSpec, Setting
from graybench.datasets import JudgeTask
from graybench.model_discovery import discovery_identity
from graybench.provenance import source_manifest
from graybench.providers import CapabilityError, ResponseError, adapter
from graybench.transport import Transport

MODEL = "claude-haiku-4-5-20251001"
SECRET = "anthropic-test-credential"


def spec_with(settings):
    return ModelSpec(
        adapter="anthropic-messages",
        model=MODEL,
        base_url="https://api.anthropic.com/v1",
        credential_env="GRAYBENCH_ANTHROPIC_TEST_KEY",
        credential_scope_id="anthropic/workspace/test",
        settings=settings,
    )


def cap(value=4096, support="documented"):
    return Setting(name="max_tokens", value=value, support=support, evidence="Messages API")


def envelope(**fields):
    return {
        "id": "msg_fixture",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": "def answer(x): return x + 1"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 72, "output_tokens": 13, "cache_read_input_tokens": 0},
        **fields,
    }


@pytest.mark.parametrize(
    "settings", [(), (cap(0),), (cap(True),), (cap(1.5),), (cap(1, "unknown"),)]
)
def test_generation_requires_a_supported_explicit_positive_output_cap(task, settings):
    provider = adapter("anthropic-messages")
    with pytest.raises(CapabilityError, match="max_tokens"):
        provider.prepare(spec_with(settings), task, None)


@pytest.mark.parametrize("name", ["temperature", "top_p", "top_k", "tools", "stream"])
def test_unsupported_controls_are_rejected_before_dispatch(task, name):
    provider = adapter("anthropic-messages")
    requested = Setting(name=name, value=1, support="documented", evidence="Test fixture")
    with pytest.raises(CapabilityError, match=name):
        provider.prepare(spec_with((cap(), requested)), task, None)


def test_requested_cap_respects_frozen_capability_limit(task):
    spec = spec_with((cap(),))
    docs = ("https://platform.claude.com/docs/en/models/haiku-4-5",)
    profile = CapabilityProfile(
        adapter=spec.adapter,
        model=spec.model,
        base_url=spec.base_url,
        generation_path="/messages",
        checked_on="2026-11-30",
        documentation=docs,
        controls={"max_tokens": ControlSupport(status="documented", evidence_refs=docs)},
        output_token_limit=4095,
        limit_evidence_refs=docs,
    )
    with pytest.raises(CapabilityError, match="capability limit"):
        adapter(spec.adapter).prepare(
            spec.model_copy(update={"capability_profile": profile}), task, None
        )


def test_claude_uses_exact_task_and_frozen_version_on_both_endpoints(task, monkeypatch):
    spec = spec_with((cap(),))
    provider = adapter(spec.adapter)
    monkeypatch.setenv(spec.credential_env, SECRET)
    request = provider.prepare(spec, task, None)
    expected = {
        "max_tokens": 4096,
        "model": MODEL,
        "messages": [{"role": "user", "content": task.prompt}],
    }
    assert request.body == expected
    assert provider.prepare(spec, task, "An explicit instruction").body == {
        **expected,
        "system": "An explicit instruction",
    }
    assert request.credential_header_names == ("x-api-key",)
    assert request.public_headers["anthropic-version"] == "2026-10-21"
    calls = []
    record = {
        "type": "model",
        "id": MODEL,
        "display_name": "Claude Haiku 4.5",
        "created_at": "2025-10-01T00:00:00Z",
        "max_tokens": 64000,
    }

    def respond(req):
        calls.append((req.method, req.url.path))
        assert req.headers["x-api-key"] == SECRET
        assert req.headers["anthropic-version"] == "2026-10-21"
        if req.method == "GET":
            return httpx.Response(200, json=record)
        assert json.loads(req.content) == expected
        return httpx.Response(200, json=envelope())

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        transport = Transport(spec, client)
        observations = transport.discover(provider)
        result = transport.generate(request, provider)
    assert calls == [("GET", f"/v1/models/{MODEL}"), ("POST", "/v1/messages")]
    identity = discovery_identity(spec, observations)
    assert identity["status"] == "observed"
    assert identity["identity"]["metadata"] == record
    assert result.kind == "returned"
    assert result.generation.text == envelope()["content"][0]["text"]
    assert SECRET not in request.model_dump_json() + json.dumps(result.evidence)
    assert SECRET not in observations[0].model_dump_json()
    lowered = observations[0].model_copy(update={"value": {**record, "max_tokens": 4095}})
    assert discovery_identity(spec, [lowered])["status"] == "unavailable"
    record["id"] = "another-claude-snapshot"
    changed = observations[0].model_copy(update={"value": record})
    assert discovery_identity(spec, [changed])["status"] == "unavailable"


def test_claude_text_excludes_thinking_and_preserves_partial_answer_metadata():
    provider = adapter("anthropic-messages")
    response = envelope(
        stop_reason="max_tokens",
        content=[
            {"type": "thinking", "thinking": "do not grade this"},
            {"type": "text", "text": "def answer(x):\n"},
            {"type": "redacted_thinking", "data": "opaque"},
            {"type": "text", "text": "    return "},
        ],
    )
    result = provider.parse(response)
    assert result.text == "def answer(x):\n    return "
    assert result.returned_model == MODEL
    assert result.response_id == "msg_fixture"
    assert result.usage == response["usage"]
    assert result.effective_settings == {}
    assert result.metadata["content_block_types"] == [
        "thinking",
        "text",
        "redacted_thinking",
        "text",
    ]
    assert classify_finish(provider.name, result, response)["finish_class"] == "reported_limit"


def test_over_limit_metadata_stops_campaign_before_any_post(ledger, protocol, task, monkeypatch):
    spec = spec_with((cap(),))
    monkeypatch.setenv(spec.credential_env, SECRET)
    request = adapter(spec.adapter).prepare(spec, task, None)
    (key,) = protocol.task_keys
    protocol = protocol.model_copy(
        update={
            "model": spec,
            "request_digests": {key: request.digest},
            "generation_code_digest": source_manifest()["digest"],
        }
    )
    run_id = ledger.create_run(protocol)
    calls = []

    def respond(req):
        calls.append(req.method)
        assert req.method == "GET"
        return httpx.Response(
            200,
            json={
                "type": "model",
                "id": MODEL,
                "created_at": "2025-10-01T00:00:00Z",
                "max_tokens": 4095,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        runner = GenerationRunner(ledger, run_id, {key: request}, Transport(spec, client))
        result = runner.step()
    assert result == {"state": "stopped", "reason": "model_discovery_unresolved"}
    assert calls == ["GET"]
    assert not ledger.db.execute("SELECT 1 FROM attempts").fetchone()
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.parametrize("reason", ["refusal", "end_turn"])
def test_claude_valid_empty_answer_is_a_returned_generation(reason):
    provider = adapter("anthropic-messages")
    response = envelope(content=[], stop_reason=reason)
    result = provider.parse(response)
    assert result.text == ""
    assert result.finish_reason == reason
    assert classify_finish(provider.name, result, response)["finish_class"] == "other_finish"


@pytest.mark.parametrize(
    "upper_reason,upper_content,expected_class",
    [
        ("end_turn", [{"type": "text", "text": "return x + 1"}], "ordinary_stop"),
        ("end_turn", [], "other_finish"),
        ("model_context_window_exceeded", [{"type": "text", "text": "return x"}], "other_finish"),
        ("refusal", [], "other_finish"),
    ],
)
def test_claude_budget_report_replays_single_dispatches(
    ledger, task, monkeypatch, upper_reason, upper_content, expected_class
):
    settings = (spec_with((cap(64),)), spec_with((cap(128),)))
    monkeypatch.setenv(settings[0].credential_env, SECRET)
    tasks = (
        JudgeTask(
            public=task,
            canonical_solution="private reference fixture",
            upstream_test="def check(candidate): pass",
            upstream_difficulty="fixture",
        ),
    )
    setups = tuple(
        build_setup(
            f"claude-cap-{limit}", spec, tasks, "sha256:" + "a" * 64, protocol_version="3.3"
        )
        for limit, spec in zip((64, 128), settings, strict=True)
    )
    plan = make_budget_ladder(tuple((setup, tasks) for setup in setups), max_limit_finishes=0)
    assert plan.adapter == "anthropic-messages" and plan.setting == "max_tokens"
    assert [condition.cap for condition in plan.conditions] == [64, 128]
    provider = adapter(plan.adapter)
    requests = []

    def respond(http_request):
        assert http_request.headers["x-api-key"] == SECRET
        if http_request.method == "GET":
            assert http_request.url.path == f"/v1/models/{MODEL}"
            return httpx.Response(
                200,
                json={
                    "type": "model",
                    "id": MODEL,
                    "created_at": "2025-10-01T00:00:00Z",
                    "max_tokens": 64000,
                },
            )
        assert http_request.method == "POST" and http_request.url.path == "/v1/messages"
        body = json.loads(http_request.content)
        requests.append(body)
        if body["max_tokens"] == 64:
            return httpx.Response(
                200,
                json=envelope(
                    stop_reason="max_tokens",
                    content=[{"type": "thinking", "thinking": "Reasoning fixture"}],
                    usage={"input_tokens": 72, "output_tokens": 64},
                ),
            )
        return httpx.Response(200, json=envelope(stop_reason=upper_reason, content=upper_content))

    cases = []
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        for setup, spec in zip(setups, settings, strict=True):
            run = ledger.create_run(setup.protocol, execution_context(setup))
            (key,) = setup.protocol.task_keys
            request = provider.prepare(spec, task, None)
            GenerationRunner(ledger, run, {key: request}, Transport(spec, client)).step()
            cases.append((setup, tasks, ledger, run))
    report = report_budget_ladder(plan, cases)
    assert report == report_budget_ladder(plan, cases)
    low_body, high_body = requests
    assert low_body.pop("max_tokens") == 64 and high_body.pop("max_tokens") == 128
    assert (
        low_body
        == high_body
        == {
            "model": MODEL,
            "messages": [{"role": "user", "content": task.prompt}],
        }
    )
    lower, upper = report["stages"]
    assert lower["finish_counts"]["reported_limit"] == 1
    assert lower["slots"][0]["empty_answer"] is True
    assert lower["slots"][0]["reported_usage"]["output_tokens"] == 64
    assert upper["finish_counts"]["reported_limit"] == 0
    assert upper["finish_counts"][expected_class] == 1
    assert upper["slots"][0]["finish_reason"] == upper_reason
    assert upper["slots"][0]["empty_answer"] is (not upper_content)
    if expected_class == "ordinary_stop":
        assert report["status"] == "observed_diagnostic"
        assert report["lowest_tested_cap_meeting_rule"] == 128
    else:
        assert report["status"] == "inconclusive"
        assert report["lowest_tested_cap_meeting_rule"] is None
        assert "unclassified_finishes" in upper["blockers"]
    assert report["publication_eligible"] is False
    assert SECRET not in json.dumps(report)
    assert "Reasoning fixture" not in json.dumps(report)


@pytest.mark.parametrize(
    "fields",
    [
        {"role": "user"},
        {"type": "error"},
        {"id": None},
        {"model": ""},
        {"stop_reason": None},
        {"stop_reason": "in_progress"},
        {"stop_reason": "stop_sequence"},
        {"stop_reason": "tool_use"},
        {"stop_reason": "pause_turn"},
        {"content": [{"type": "text", "text": 9}]},
        {"content": [{"type": "thinking", "thinking": None}]},
        {"content": [{"type": "text ", "text": "answer"}]},
        {"content": [None]},
        {"usage": {"output_tokens": 1}},
    ],
)
def test_invalid_messages_envelopes_never_become_empty_answers(fields):
    with pytest.raises(ResponseError):
        adapter("anthropic-messages").parse(envelope(**fields))


def test_unexpected_claude_tool_blocks_are_captured_as_ambiguous(task, monkeypatch):
    spec = spec_with((cap(),))
    provider = adapter(spec.adapter)
    monkeypatch.setenv(spec.credential_env, SECRET)
    body = envelope(content=[{"type": "tool_use", "id": "toolu_fixture"}], stop_reason="tool_use")
    calls = []

    def respond(req):
        calls.append(req.method)
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = Transport(spec, client).generate(provider.prepare(spec, task, None), provider)
    assert calls == ["POST"]
    assert result.kind == "ambiguous" and result.generation is None
    assert json.loads(result.evidence["response_body"]) == body


def test_claude_comparison_independently_checks_user_and_system_fields(protocol, task, monkeypatch):
    spec = spec_with((cap(),))
    provider = adapter(spec.adapter)
    (key,) = protocol.task_keys
    tasks = {key: task}
    system = "An explicit instruction"
    request = provider.prepare(spec, task, system)
    frozen = protocol.model_copy(
        update={"model": spec, "system_prompt": system, "request_digests": {key: request.digest}}
    )
    audit = audit_paired_requests(frozen, frozen, tasks)
    assert audit.left.public_input == "verified"
    assert audit.left.generation_paths == ("/messages",)
    assert audit.left.output_token_fields == {"max_tokens": 4096}

    def altered(self, spec, task, system):
        return self.request(spec, "/messages", {**request.body, "system": "Extra hint"})

    monkeypatch.setattr(type(provider), "prepare", altered)
    changed = provider.prepare(spec, task, system)
    edited = frozen.model_copy(update={"request_digests": {key: changed.digest}})
    with pytest.raises(ValueError, match="declared envelope"):
        audit_paired_requests(edited, edited, tasks)
