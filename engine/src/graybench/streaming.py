"""Replay provider event streams and measure client-observed delivery timing."""

from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass

STREAM_TYPES = {
    "openai-compatible-chat": "text/event-stream",
    "openai-responses": "text/event-stream",
    "anthropic-messages": "text/event-stream",
    "ollama": "application/x-ndjson",
}
OPENAI_TERMINAL = {"response.completed", "response.incomplete"}


@dataclass
class StreamProjection:
    response: dict
    kinds: Counter
    first_text_end: int | None
    last_text_end: int | None
    terminal_end: int


def _sse_frames(raw: bytes) -> Iterator[tuple[bytes, int]]:
    data = []
    offset = 0
    for line in raw.splitlines(keepends=True):
        offset += len(line)
        field = line.rstrip(b"\r\n")
        if not field and data:
            body = b"\n".join(data)
            data.clear()
            yield body, offset
        elif field.startswith(b"data:"):
            value = field[5:]
            data.append(value.removeprefix(b" "))
    if data:
        raise ValueError("Stream ended in an incomplete server-sent event")


def _sse_events(raw: bytes, parse_json: Callable) -> Iterator[tuple[dict, int]]:
    for body, offset in _sse_frames(raw):
        if body != b"[DONE]":
            event = parse_json(body.decode("utf-8"))
            if type(event) is not dict or type(event.get("type")) is not str:
                raise ValueError("Malformed server-sent event")
            yield event, offset


def _compatible_chat(raw, parse_json, include_usage):
    kinds = Counter()
    identity = None
    fragments, reasoning, alternate_reasoning, refusals = [], [], [], []
    first = last = terminal = finish = None
    usage = timings = fingerprint = None
    for body, end in _sse_frames(raw):
        if terminal is not None:
            raise ValueError("Chat stream emitted data after its terminal frame")
        if body == b"[DONE]":
            terminal = end
            kinds["done"] += 1
            continue
        event = parse_json(body.decode("utf-8"))
        if type(event) is not dict or "error" in event:
            raise ValueError("Chat stream reported a failure")
        claimed = (event.get("id"), event.get("model"))
        if any(type(value) is not str or not value for value in claimed):
            raise ValueError("Chat stream lacks a response or model identity")
        if identity is not None and identity != claimed:
            raise ValueError("Chat stream changed response or model identity")
        identity = claimed
        if event.get("system_fingerprint") is not None:
            fingerprint = event["system_fingerprint"]
        if event.get("timings") is not None:
            timings = event["timings"]
        if event.get("usage") is not None:
            if type(event["usage"]) is not dict or usage is not None:
                raise ValueError("Chat stream emitted invalid or duplicate usage")
            usage = event["usage"]
        choices = event.get("choices")
        if choices == [] and finish is not None and event.get("usage") is not None:
            kinds["usage"] += 1
            continue
        if type(choices) is not list or len(choices) != 1 or finish is not None:
            raise ValueError("Chat stream requires one choice and one finish event")
        choice = choices[0]
        if type(choice) is not dict or choice.get("index") != 0:
            raise ValueError("Chat stream changed the choice index")
        delta = choice.get("delta")
        if (
            type(delta) is not dict
            or delta.get("role", "assistant") != "assistant"
            or delta.get("tool_calls")
            or delta.get("function_call")
        ):
            raise ValueError("Chat stream returned unsupported assistant content")
        # Some compatible servers name the reasoning delta "reasoning".
        for key, target in (
            ("content", fragments),
            ("refusal", refusals),
            ("reasoning_content", reasoning),
            ("reasoning", alternate_reasoning),
        ):
            fragment = delta.get(key)
            if fragment is None:
                continue
            if type(fragment) is not str:
                raise ValueError("Chat stream fragment is not text")
            target.append(fragment)
            if key == "content" and fragment:
                first = end if first is None else first
                last = end
        finish = choice.get("finish_reason")
        if finish is not None and (
            type(finish) is not str or not finish or finish in {"tool_calls", "function_call"}
        ):
            raise ValueError("Chat stream returned an unsupported finish reason")
        kinds["finish" if finish is not None else "delta"] += 1
    if terminal is None or finish is None or identity is None:
        raise ValueError("Chat stream lacks a complete terminal response")
    if include_usage and not usage:
        raise ValueError("Chat stream lacks requested usage")
    message = {"role": "assistant", "content": "".join(fragments)}
    if refusals:
        message["refusal"] = "".join(refusals)
    if reasoning:
        message["reasoning_content"] = "".join(reasoning)
    if alternate_reasoning:
        message["reasoning"] = "".join(alternate_reasoning)
    response = {
        "id": identity[0],
        "model": identity[1],
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": usage,
        "system_fingerprint": fingerprint,
    }
    if timings is not None:
        response["timings"] = timings
    return StreamProjection(response, kinds, first, last, terminal)


def _openai(events) -> StreamProjection:
    kinds = Counter()
    response = None
    first = last = terminal = None
    for event, end in events:
        kind = event["type"]
        kinds[kind] += 1
        if response is not None:
            raise ValueError("OpenAI emitted another event after its terminal response")
        if kind in {"response.failed", "error"}:
            raise ValueError("OpenAI stream reported a failure")
        if kind == "response.output_text.delta" and event.get("delta"):
            first = end if first is None else first
            last = end
        if kind in OPENAI_TERMINAL:
            response = event["response"]
            expected_status = kind.removeprefix("response.")
            if type(response) is not dict or response.get("status") != expected_status:
                raise ValueError("OpenAI terminal event disagrees with the response status")
            if any(item.get("type") not in {"message", "reasoning"} for item in response["output"]):
                raise ValueError("OpenAI returned unsupported output for a tool-free request")
            terminal = end
    if response is None:
        raise ValueError("OpenAI stream lacks a terminal response")
    return StreamProjection(response, kinds, first, last, terminal)


@dataclass
class MessageBlock:
    body: dict
    field: str
    fragments: list[str]


def _anthropic_block(event: dict) -> MessageBlock:
    payload = dict(event["content_block"])
    field = {"text": "text", "thinking": "thinking", "redacted_thinking": "data"}.get(
        payload["type"]
    )
    initial = payload.get(field)
    if field is None or type(initial) is not str:
        raise ValueError("Anthropic returned unsupported content for a tool-free request")
    return MessageBlock(payload, field, [initial])


def _anthropic_delta(block: MessageBlock, delta: dict) -> bool:
    kind = delta["type"]
    if kind == "signature_delta" and block.field == "thinking":
        block.body["signature"] = block.body.get("signature", "") + delta["signature"]
        return False
    if kind != f"{block.field}_delta" or block.field not in {"text", "thinking"}:
        raise ValueError("Anthropic content delta does not match its block")
    value = delta[block.field]
    if type(value) is not str:
        raise ValueError("Anthropic content delta is not text")
    block.fragments.append(value)
    return block.field == "text" and bool(value)


def _anthropic(events) -> StreamProjection:
    kinds = Counter()
    response = None
    active = {}
    closed = {}
    first = last = terminal = None
    for event, end in events:
        kind = event["type"]
        kinds[kind] += 1
        if kind == "ping":
            continue
        if terminal is not None or kind == "error":
            raise ValueError("Anthropic reported an error or emitted data after message_stop")
        if kind == "message_start":
            if response is not None or event["message"].get("content") != []:
                raise ValueError("Anthropic message_start is inconsistent")
            response = dict(event["message"])
            response["usage"] = dict(response["usage"])
            continue
        if response is None:
            raise ValueError("Anthropic stream lacks message_start")
        if kind == "content_block_start":
            index = event["index"]
            if type(index) is not int or index < 0 or index in active or index in closed:
                raise ValueError("Anthropic content block has an invalid or duplicate index")
            active[index] = _anthropic_block(event)
            if active[index].field == "text" and active[index].fragments[0]:
                first = end if first is None else first
                last = end
        elif kind == "content_block_delta":
            if _anthropic_delta(active[event["index"]], event["delta"]):
                first = end if first is None else first
                last = end
        elif kind == "content_block_stop":
            index = event["index"]
            block = active.pop(index)
            block.body[block.field] = "".join(block.fragments)
            closed[index] = block.body
        elif kind == "message_delta":
            response.update(event["delta"])
            # The reported counts are cumulative. Retain the latest value per field.
            response["usage"].update(event.get("usage") or {})
        elif kind == "message_stop":
            terminal = end
    if response is None or terminal is None or active or set(closed) != set(range(len(closed))):
        raise ValueError("Anthropic stream lacks a complete message")
    response["content"] = [closed[index] for index in range(len(closed))]
    return StreamProjection(response, kinds, first, last, terminal)


def _ollama(raw: bytes, parse_json: Callable) -> StreamProjection:
    kinds = Counter()
    text = []
    thinking = []
    model = None
    first = last = terminal = None
    response = None
    offset = 0
    for line in raw.splitlines(keepends=True):
        offset += len(line)
        if not line.strip():
            continue
        event = parse_json(line.decode("utf-8"))
        if type(event) is not dict or "error" in event or response is not None:
            raise ValueError("Ollama stream failed or emitted data after its terminal response")
        reported = event.get("model")
        if type(reported) is not str or (model is not None and reported != model):
            raise ValueError("Ollama stream changed its model identity")
        model = reported
        message = event.get("message", {})
        fragment = message.get("content", "")
        if message.get("tool_calls") or message.get("role", "assistant") != "assistant":
            raise ValueError("Ollama returned unsupported content for a tool-free request")
        if type(fragment) is not str:
            raise ValueError("Ollama content is not text")
        text.append(fragment)
        thinking.append(message.get("thinking") or "")
        if fragment:
            first = offset if first is None else first
            last = offset
        if event.get("done") is True:
            response = event
            terminal = offset
            kinds["done"] += 1
        else:
            kinds["delta"] += 1
    if response is None:
        raise ValueError("Ollama stream lacks its terminal record")
    response["message"] = {"role": "assistant", "content": "".join(text)}
    if any(thinking):
        response["message"]["thinking"] = "".join(thinking)
    return StreamProjection(response, kinds, first, last, terminal)


def project_stream(adapter_name: str, evidence: dict, parse_json: Callable) -> StreamProjection:
    media_type = evidence["response_headers"].get("content-type", "").split(";")[0].strip().lower()
    if media_type != STREAM_TYPES.get(adapter_name):
        raise ValueError("Response content type does not match the requested stream")
    raw = evidence["response_body"].encode("utf-8")
    if adapter_name == "ollama":
        return _ollama(raw, parse_json)
    if adapter_name == "openai-compatible-chat":
        options = evidence["request_body"].get("stream_options") or {}
        return _compatible_chat(raw, parse_json, options.get("include_usage") is True)
    events = _sse_events(raw, parse_json)
    return _openai(events) if adapter_name == "openai-responses" else _anthropic(events)


def stream_metrics(projection: StreamProjection, evidence: dict) -> dict:
    """Map event ends to recorded HTTP chunks. Batches and compressed bodies lack this mapping."""
    capture = evidence["stream_capture"]
    headers = capture["headers_ns"]
    elapsed = capture["total_ns"]
    if type(headers) is not int or type(elapsed) is not int or not 0 <= headers <= elapsed:
        raise ValueError("Invalid stream clock bounds")
    ends, times = [], []
    last_end, last_time = 0, headers
    for end, instant in capture["chunks"]:
        if (
            type(end) is not int
            or type(instant) is not int
            or end <= last_end
            or not last_time <= instant <= elapsed
        ):
            raise ValueError("Invalid stream chunk chronology")
        ends.append(end)
        times.append(instant)
        last_end, last_time = end, instant
    if not ends or ends[-1] != evidence["wire_bytes"]:
        raise ValueError("Stream chunk coverage differs from the received entity")
    identity_encoding = evidence["response_headers"].get("content-encoding", "").lower() in {
        "",
        "identity",
    }

    def arrival(end):
        if not identity_encoding or end is None:
            return None
        return times[bisect_left(ends, end)]

    return {
        "clock": "client_monotonic_ns_from_http_dispatch",
        "started_at_utc": capture["started_at_utc"],
        "headers_ns": headers,
        "total_ns": elapsed,
        "first_text_ns": arrival(projection.first_text_end),
        "last_text_ns": arrival(projection.last_text_end),
        "terminal_ns": arrival(projection.terminal_end),
        "chunks": len(ends),
        "event_counts": dict(projection.kinds),
        "text_clock_resolution": "received_http_chunk" if identity_encoding else "encoded_body",
    }
