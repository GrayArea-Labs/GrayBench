import json

import pytest

from graybench.providers import adapter
from graybench.transport import parse_generation_response


def sse(*events):
    return [f"data: {json.dumps(event, ensure_ascii=False)}\r\n\r\n" for event in events]


def capture(events, media_type="text/event-stream", clock_offset=5):
    ends = []
    count = 0
    for i, value in enumerate(events):
        count += len(value.encode())
        ends.append([count, 10 * (i + 1) + clock_offset])
    return {
        "request_body": {"stream": True},
        "response_body": "".join(events),
        "response_headers": {"content-type": media_type},
        "wire_bytes": count,
        "stream_capture": {
            "started_at_utc": "2026-12-13T00:00:00+00:00",
            "headers_ns": 5,
            "total_ns": 10 * len(events) + 10 + clock_offset,
            "chunks": ends,
        },
    }


def openai_events(status="completed"):
    response = {
        "id": "resp_test",
        "model": "gpt-test",
        "status": status,
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "øä"}],
            }
        ],
        "usage": {
            "input_tokens": 7,
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 2},
        },
    }
    return sse(
        {"type": "response.created"},
        {"type": "response.output_text.delta", "delta": "ø"},
        {"type": "response.output_text.delta", "delta": "ä"},
        {"type": f"response.{status}", "response": response},
    )


@pytest.mark.parametrize("status", ["completed", "incomplete"])
def test_openai_project_terminal_response_and_compute_observed_times(status):
    evidence = capture(openai_events(status))
    generation, final = parse_generation_response(adapter("openai-responses"), evidence)
    assert generation.text == "øä"
    assert generation.finish_reason == status
    assert final["usage"]["output_tokens_details"]["reasoning_tokens"] == 2
    assert generation.metadata["stream"]["first_text_ns"] == 25
    assert generation.metadata["stream"]["last_text_ns"] == 35
    assert generation.metadata["stream"]["terminal_ns"] == 45


def test_anthropic_merges_final_cumulative_usage_and_excludes_thinking_from_text():
    events = sse(
        {
            "type": "message_start",
            "message": {
                "id": "m",
                "model": "c",
                "type": "message",
                "role": "assistant",
                "content": [],
                "usage": {"input_tokens": 20, "output_tokens": 1},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": "thought"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "ping"},
        {
            "type": "content_block_delta",
            "index": 1,
            "delta": {"type": "text_delta", "text": "answer"},
        },
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 12}},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 14},
        },
        {"type": "message_stop"},
    )
    generation, final = parse_generation_response(adapter("anthropic-messages"), capture(events))
    assert generation.text == "answer"
    assert generation.usage == {"input_tokens": 20, "output_tokens": 14}
    assert final["content"][0]["thinking"] == "thought"
    assert generation.metadata["stream"]["first_text_ns"] == 75


def test_ollama_decodes_text_and_preserves_server_duration():
    events = [
        {"model": "local", "message": {"role": "assistant", "content": "a"}, "done": False},
        {"model": "local", "message": {"role": "assistant", "content": "b"}, "done": False},
        {
            "model": "local",
            "done": True,
            "done_reason": "stop",
            "eval_count": 2,
            "eval_duration": 100,
        },
    ]
    evidence = capture([json.dumps(e) + "\n" for e in events], "application/x-ndjson")
    generation, _ = parse_generation_response(adapter("ollama"), evidence)
    assert generation.text == "ab"
    assert generation.usage["eval_count"] == 2
    assert generation.metadata["eval_duration"] == 100
    assert generation.metadata["stream"]["terminal_ns"] == 35


def compatible_chat_events():
    header = {"id": "completion-local", "model": "qwen-local"}
    return [
        *sse(
            {**header, "choices": [{"index": 0, "delta": {"role": "assistant"}}]},
            {**header, "choices": [{"index": 0, "delta": {"content": "answer"}}]},
            {
                **header,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "length"}],
                "timings": {"predicted_n": 6, "predicted_ms": 20.0},
            },
            {
                **header,
                "choices": [],
                "usage": {"prompt_tokens": 18, "completion_tokens": 6, "total_tokens": 24},
            },
        ),
        "data: [DONE]\r\n\r\n",
    ]


def test_compatible_chat_keeps_terminal_usage_and_server_timing():
    evidence = capture(compatible_chat_events())
    evidence["request_body"]["stream_options"] = {"include_usage": True}
    generation, _ = parse_generation_response(adapter("openai-compatible-chat"), evidence)
    assert generation.text == "answer"
    assert generation.finish_reason == "length"
    assert generation.usage["completion_tokens"] == 6
    assert generation.metadata["server_timings"]["predicted_ms"] == 20.0
    assert generation.metadata["stream"]["last_text_ns"] == 25
    assert generation.metadata["stream"]["terminal_ns"] == 55


def test_compatible_chat_rejects_incomplete_or_unmetered_stream():
    events = compatible_chat_events()
    for invalid, diagnostic in (
        (events[:-1], "terminal"),
        (events[:-2] + events[-1:], "usage"),
        (events + events[1:2], "after its terminal"),
    ):
        evidence = capture(invalid)
        evidence["request_body"]["stream_options"] = {"include_usage": True}
        with pytest.raises(ValueError, match=diagnostic):
            parse_generation_response(adapter("openai-compatible-chat"), evidence)


def test_incomplete_stream_requires_terminal_event():
    evidence = capture(openai_events()[:-1])
    with pytest.raises(ValueError, match="terminal"):
        parse_generation_response(adapter("openai-responses"), evidence)


def test_lying_byte_timeline_is_rejected():
    evidence = capture(openai_events())
    evidence["stream_capture"]["chunks"][-1][0] -= 1
    with pytest.raises(ValueError, match="coverage"):
        parse_generation_response(adapter("openai-responses"), evidence)


def test_credential_split_across_stream_events_is_withheld(task, monkeypatch):
    import httpx

    from graybench.contracts import ModelSpec, Setting
    from graybench.transport import Transport

    secret = "sk-split-stream-credential"
    monkeypatch.setenv("GRAYBENCH_STREAM_TEST_KEY", secret)
    spec = ModelSpec(
        adapter="openai-responses",
        model="gpt-test",
        base_url="https://api.openai.com/v1",
        credential_env="GRAYBENCH_STREAM_TEST_KEY",
        credential_scope_id="openai/project/test",
        settings=(Setting(name="stream", value=True, support="documented", evidence="docs"),),
    )
    provider = adapter("openai-responses")
    request = provider.prepare(spec, task, None)
    head, tail = secret[:9], secret[9:]
    response = {
        "id": "resp_test",
        "model": "gpt-test",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": head + tail}],
            }
        ],
        "usage": {"input_tokens": 7, "output_tokens": 4},
    }
    # The terminal event repeats the text; JSON escaping hides it from the raw check.
    escaped = secret.replace("-", "\\u002d")
    terminal = json.dumps({"type": "response.completed", "response": response})
    terminal = terminal.replace(secret, escaped)
    body = "".join(
        sse(
            {"type": "response.created"},
            {"type": "response.output_text.delta", "delta": head},
            {"type": "response.output_text.delta", "delta": tail},
        )
    )
    body += "data: " + terminal + "\r\n\r\n"

    def respond(req):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = Transport(spec, client).generate(request, provider)
    assert result.kind == "ambiguous"
    assert result.evidence["error_type"] == "CredentialEcho"
    assert result.evidence["response_body"] is None
    assert secret not in json.dumps(result.evidence)


def reasoning_chat_events(**delta_fields):
    chunk = {"id": "chat-1", "model": "local-model"}
    events = [
        {**chunk, "choices": [{"index": 0, "delta": {name: value}}]}
        for name, values in delta_fields.items()
        for value in values
    ]
    events.append({**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    return [*sse(*events), "data: [DONE]\r\n\r\n"]


def test_compatible_chat_reasoning_field_is_projected_and_labeled():
    from graybench.response_audit import _answer_channel

    provider = adapter("openai-compatible-chat")
    evidence = capture(reasoning_chat_events(reasoning=["Think ", "first."], content=[""]))
    generation, raw = parse_generation_response(provider, evidence)
    assert generation.text == ""
    assert raw["choices"][0]["message"]["reasoning"] == "Think first."
    # The stored generation keeps its earlier shape, so older ledgers still replay.
    assert "reasoning" not in generation.metadata
    assert _answer_channel(provider.name, generation, raw, None) == "reasoning_only"
    plain = {
        "id": "chat-2",
        "model": "local-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "", "reasoning": "Think."},
                "finish_reason": "stop",
            }
        ],
    }
    assert _answer_channel(provider.name, provider.parse(plain), plain, None) == "reasoning_only"


def test_stream_honors_the_frozen_response_limit(task):
    import httpx

    from graybench.contracts import ModelSpec, Setting
    from graybench.transport import Transport

    spec = ModelSpec(
        adapter="ollama",
        model="test-model",
        base_url="http://localhost:11434",
        settings=(Setting(name="stream", value=True, support="documented", evidence="docs"),),
    )
    provider = adapter("ollama")
    request = provider.prepare(spec, task, None)
    line = {"model": "test-model", "message": {"role": "assistant", "content": "x" * 100}}
    body = "".join(json.dumps({**line, "done": False}) + "\n" for _ in range(40))
    body += json.dumps({**line, "done": True}) + "\n"
    assert 2048 < len(body) < 16 * 1024 * 1024

    def respond(_):
        headers = {"content-type": "application/x-ndjson"}
        return httpx.Response(200, headers=headers, content=body.encode())

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        delivery = Transport(spec, client, max_response_bytes=2048).generate(request, provider)
    assert delivery.kind == "ambiguous"
    assert "exceeded frozen" in delivery.evidence["error"]
    assert delivery.evidence["stream_capture"]["encoded_byte_limit"] == 2048
