"""A credential echoed in escaped or split form never reaches stored or printed evidence."""

import json

import httpx
import pytest

from graybench.capability_probe import capture_probe
from graybench.contracts import ModelSpec, Setting
from graybench.providers import adapter
from graybench.transport import Transport

SECRET = "sk-echo-test-credential-0123456789"
HEAD, TAIL = SECRET[:10], SECRET[10:]
ESCAPED = SECRET.replace("-", "\\u002d")
ENV = "GRAYBENCH_ECHO_TEST_KEY"


@pytest.fixture(autouse=True)
def credential(monkeypatch):
    monkeypatch.setenv(ENV, SECRET)


def model(name, *, stream=False, base_url="https://api.openai.com/v1"):
    support = "verified" if name == "openai-compatible-chat" else "documented"
    return ModelSpec(
        adapter=name,
        model="echo-model",
        base_url=base_url,
        credential_env=ENV,
        credential_scope_id="echo/project/test",
        settings=(Setting(name="stream", value=True, support=support, evidence="docs"),)
        if stream
        else (),
    )


def sse(*events):
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events)


def leaked(value):
    text = json.dumps(value)
    return SECRET in text or HEAD in text or ESCAPED in text


def generate(spec, task, response):
    provider = adapter(spec.adapter)
    request = provider.prepare(spec, task, None)
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        return Transport(spec, client).generate(request, provider)


def stream_response(body):
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)


def withheld(delivery):
    assert delivery.kind == "ambiguous"
    assert delivery.generation is None
    assert delivery.evidence["error_type"] == "CredentialEcho"
    assert delivery.evidence["response_body"] is None
    assert not leaked(delivery.evidence)


@pytest.mark.parametrize("ending", ["failed", "no_terminal"])
def test_split_responses_stream_without_completion_is_withheld(task, ending):
    events = [
        {"type": "response.created"},
        {"type": "response.output_text.delta", "delta": HEAD},
        {"type": "response.output_text.delta", "delta": TAIL},
    ]
    if ending == "failed":
        events.append({"type": "response.failed", "response": {"status": "failed"}})
    delivery = generate(model("openai-responses", stream=True), task, stream_response(sse(*events)))
    withheld(delivery)


def test_split_stream_cut_by_read_timeout_keeps_no_fragment(task):
    class Interrupted(httpx.SyncByteStream):
        def __iter__(self):
            yield sse(
                {"type": "response.created"},
                {"type": "response.output_text.delta", "delta": HEAD},
                {"type": "response.output_text.delta", "delta": TAIL},
            ).encode()
            raise httpx.ReadTimeout("stalled")

    response = httpx.Response(
        200, headers={"content-type": "text/event-stream"}, stream=Interrupted()
    )
    delivery = generate(model("openai-responses", stream=True), task, response)
    assert delivery.kind == "ambiguous"
    assert delivery.evidence["error_type"] == "ReadTimeout"
    assert delivery.evidence["partial_stream_withheld"] == "CredentialEcho"
    assert "partial_stream_text" not in delivery.evidence
    assert not leaked(delivery.evidence)


def test_split_compatible_chat_reasoning_is_withheld(task):
    chunk = {"id": "chat-1", "model": "echo-model"}
    body = (
        sse(
            {**chunk, "choices": [{"index": 0, "delta": {"reasoning": HEAD}}]},
            {**chunk, "choices": [{"index": 0, "delta": {"reasoning": TAIL}}]},
            {**chunk, "choices": [{"index": 0, "delta": {"content": "ok"}}]},
            {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        )
        + "data: [DONE]\n\n"
    )
    spec = model("openai-compatible-chat", stream=True, base_url="https://compatible.example/v1")
    withheld(generate(spec, task, stream_response(body)))


@pytest.mark.parametrize("status", [200, 400, 503])
def test_escaped_credential_in_plain_response_is_withheld(task, status):
    body = {
        "id": "chat-1",
        "model": "echo-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "KEY"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    raw = json.dumps(body).replace("KEY", ESCAPED).encode()
    response = httpx.Response(status, headers={"content-type": "application/json"}, content=raw)
    withheld(generate(model("openai-chat"), task, response))


def test_capability_probe_record_never_holds_the_credential():
    body = {
        "id": "probe-1",
        "model": "echo-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "KEY"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    raw = json.dumps(body).replace("KEY", ESCAPED).encode()
    spec = model("openai-chat")
    provider = adapter(spec.adapter)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=raw))
    ) as c:
        record = capture_probe(spec, provider, client=c)
    assert record.delivery_kind == "ambiguous"
    assert record.evidence["error_type"] == "CredentialEcho"
    assert not leaked(record.model_dump(mode="json"))


def test_builtin_discovery_never_returns_a_decoded_credential():
    spec = model("openai-chat")
    raw = json.dumps({"id": "KEY", "object": "model"}).replace("KEY", ESCAPED).encode()
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=raw))
    ) as c:
        observations = Transport(spec, c).discover(adapter(spec.adapter))
    assert [item.status for item in observations] == ["error"] * len(observations)
    assert all(item.evidence["error_type"] == "CredentialEcho" for item in observations)
    assert not leaked([item.model_dump(mode="json") for item in observations])
