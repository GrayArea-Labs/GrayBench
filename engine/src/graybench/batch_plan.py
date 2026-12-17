"""Freeze and replay the public requests sent as one or more provider jobs."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import quote

from pydantic import Field

from graybench.contracts import (
    ANTHROPIC_BATCH_ROUTE,
    OPENAI_BATCH_PATHS,
    OPENAI_RESPONSES_BATCH_ROUTE,
    BatchProtocol,
    BatchRoute,
    Contract,
    PreparedRequest,
    reject_model_credential,
)
from graybench.identity import canonical, identity
from graybench.providers import ANTHROPIC_API_VERSION, AnthropicMessages, OpenAIResponses
from graybench.request_headers import freeze_public_headers


class BatchItem(Contract):
    key: str = Field(pattern=r"^gb-[0-9a-f]{32}$")
    task_key: str = Field(min_length=1)
    replicate: int = Field(ge=0)
    request_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class BatchShard(Contract):
    index: int = Field(ge=0)
    name: str = Field(pattern=r"^graybench-[0-9a-f]{32}$")
    items: tuple[BatchItem, ...] = Field(min_length=1)
    input_bytes: int = Field(gt=0)
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class BatchRoster(Contract):
    protocol_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    shards: tuple[BatchShard, ...] = Field(min_length=1)


@dataclass(frozen=True)
class OpenAIUpload:
    content: bytes
    content_type: str
    descriptor: dict


def openai_upload(protocol, roster, requests, index) -> OpenAIUpload:
    """Render the multipart upload from registered public inputs for exact replay."""
    if protocol.generation.route not in OPENAI_BATCH_PATHS:
        raise ValueError("Only OpenAI Batch uses a file upload")
    shard = roster.shards[index]
    if shard.input_bytes > protocol.generation.max_response_bytes:
        raise ValueError("Frozen input exceeds the response limit for exact file readback")
    payload = batch_payload(protocol, roster, requests, shard_index=index)
    filename = f"{shard.name}.jsonl"
    boundary = f"graybench-{shard.input_sha256[:48]}"
    delimiter = b"--" + boundary.encode("ascii")
    if b"\r\n" + delimiter in payload or payload.startswith(delimiter):
        raise ValueError("Multipart boundary conflicts with the frozen input")
    content = (
        delimiter
        + b'\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbatch\r\n'
        + delimiter
        + f'\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'.encode("ascii")
        + b"\r\nContent-Type: application/jsonl\r\n\r\n"
        + payload
        + b"\r\n"
        + delimiter
        + b"--\r\n"
    )
    return OpenAIUpload(
        content=content,
        content_type=f"multipart/form-data; boundary={boundary}",
        descriptor={"filename": filename, "purpose": "batch", "input_sha256": shard.input_sha256},
    )


def _provider_row(route: BatchRoute, item: BatchItem, request: PreparedRequest) -> dict:
    if route == "gemini-inline-v1":
        return {"metadata": {"key": item.key}, "request": request.body}
    if route == ANTHROPIC_BATCH_ROUTE:
        return {"custom_id": item.key, "params": request.body}
    return {
        "custom_id": item.key,
        "method": "POST",
        "url": "/v1" + request.path,
        "body": request.body,
    }


def _wire_bytes(route: BatchRoute, name: str, rows: list[dict]) -> bytes:
    if route == "gemini-inline-v1":
        return canonical(
            {
                "batch": {
                    "display_name": name,
                    "input_config": {"requests": {"requests": rows}},
                }
            }
        )
    if route == ANTHROPIC_BATCH_ROUTE:
        return canonical({"requests": rows})
    return b"".join(canonical(row) + b"\n" for row in rows)


def _validate_requests(protocol: BatchProtocol, requests: Mapping[str, PreparedRequest]) -> None:
    evaluation = protocol.evaluation
    model = evaluation.model
    if set(requests) != set(evaluation.task_keys):
        raise ValueError("Prepared requests must cover the exact frozen batch task roster")
    route = protocol.generation.route
    if route in OPENAI_BATCH_PATHS:
        expected_path = OPENAI_BATCH_PATHS[route]
    elif route == ANTHROPIC_BATCH_ROUTE:
        expected_path = "/messages"
    else:
        model_name = quote(model.model.removeprefix("models/"), safe="")
        expected_path = f"/models/{model_name}:generateContent"
    for key, request in requests.items():
        if (
            request.digest != evaluation.request_digests[key]
            or request.model != model.model
            or request.adapter != model.adapter
            or request.path != expected_path
        ):
            raise ValueError("Prepared batch request differs from its frozen source")
        if request.body.get("stream") is True:
            raise ValueError("Provider batch requests must use non-streaming generation")
        reject_model_credential(model, request.model_dump(mode="json"), "batch input")
        if route == "openai-chat-jsonl-v1" and (
            request.body.get("model") != model.model
            or request.body.get("stream") is not False
            or type(request.body.get("n")) is not int
            or request.body["n"] != 1
        ):
            raise ValueError("OpenAI batch requests require one non-streaming choice")
        if route == OPENAI_RESPONSES_BATCH_ROUTE:
            prompt = request.body.get("input")
            if type(prompt) is not str or not prompt:
                raise ValueError("OpenAI Responses Batch requires one public text input")
            expected = {
                "model": model.model,
                "input": prompt,
                "store": False,
                "stream": False,
                **OpenAIResponses().settings(model),
            }
            if evaluation.system_prompt is not None:
                expected["instructions"] = evaluation.system_prompt
            if (
                canonical(request.body) != canonical(expected)
                or request.setting_evidence != model.settings
                or request.public_headers != freeze_public_headers({})
                or request.credential_header_names != ("authorization",)
            ):
                raise ValueError("OpenAI batch request differs from the frozen Responses input")
        if route == ANTHROPIC_BATCH_ROUTE:
            messages = request.body.get("messages")
            if (
                type(messages) is not list
                or len(messages) != 1
                or type(messages[0]) is not dict
                or set(messages[0]) != {"role", "content"}
                or messages[0]["role"] != "user"
                or type(messages[0]["content"]) is not str
                or not messages[0]["content"]
            ):
                raise ValueError("Anthropic batch requests require one public user message")
            settings = AnthropicMessages().settings(model)
            cap = settings.get("max_tokens")
            expected = {"model": model.model, "messages": messages, **settings}
            if evaluation.system_prompt is not None:
                expected["system"] = evaluation.system_prompt
            if (
                type(cap) is not int
                or cap <= 0
                or canonical(request.body) != canonical(expected)
                or request.setting_evidence != model.settings
                or request.public_headers
                != freeze_public_headers({"anthropic-version": ANTHROPIC_API_VERSION})
                or request.credential_header_names != ("x-api-key",)
            ):
                raise ValueError("Anthropic batch request differs from the frozen Messages input")


def _shards(
    protocol: BatchProtocol, requests: Mapping[str, PreparedRequest], run_id: str
) -> Iterator[tuple[BatchShard, bytes]]:
    protocol = BatchProtocol.model_validate_json(protocol.model_dump_json())
    _validate_requests(protocol, requests)
    protocol_digest = protocol.digest
    limits = protocol.generation
    route = limits.route
    index = 0
    name = "graybench-" + identity([protocol_digest, run_id, index])[:32]
    bytes_used = len(_wire_bytes(route, name, []))
    items: list[BatchItem] = []
    rows: list[dict] = []
    for task_key in protocol.evaluation.task_keys:
        request = requests[task_key]
        for replicate in range(protocol.evaluation.repeats):
            key = "gb-" + identity([protocol_digest, run_id, task_key, replicate])[:32]
            item = BatchItem(
                key=key,
                task_key=task_key,
                replicate=replicate,
                request_digest=protocol.evaluation.request_digests[task_key],
            )
            row = _provider_row(route, item, request)
            row_bytes = len(canonical(row))
            separator = int(route in OPENAI_BATCH_PATHS or bool(rows))
            if items and (
                len(items) >= limits.max_items_per_job
                or bytes_used + row_bytes + separator > limits.max_input_bytes
            ):
                yield _seal_shard(route, index, name, items, rows, bytes_used)
                index += 1
                name = "graybench-" + identity([protocol_digest, run_id, index])[:32]
                bytes_used = len(_wire_bytes(route, name, []))
                items, rows = [], []
                separator = int(route in OPENAI_BATCH_PATHS)
            bytes_used += row_bytes + separator
            if bytes_used > limits.max_input_bytes:
                raise ValueError("A single prepared request exceeds the frozen batch input limit")
            items.append(item)
            rows.append(row)
    if items:
        yield _seal_shard(route, index, name, items, rows, bytes_used)


def _seal_shard(route, index, name, items, rows, counted_bytes) -> tuple[BatchShard, bytes]:
    payload = _wire_bytes(route, name, rows)
    if len(payload) != counted_bytes:
        raise ValueError("Batch input byte count differs from the provider request")
    return (
        BatchShard(
            index=index,
            name=name,
            items=tuple(items),
            input_bytes=len(payload),
            input_sha256=sha256(payload).hexdigest(),
        ),
        payload,
    )


def build_batch_roster(
    protocol: BatchProtocol, requests: Mapping[str, PreparedRequest], *, run_id: str
) -> BatchRoster:
    """Freeze which exact request bytes belong to every scheduled sample."""
    shards = tuple(shard for shard, _ in _shards(protocol, requests, run_id))
    return BatchRoster(protocol_digest=protocol.digest, run_id=run_id, shards=shards)


def batch_payload(
    protocol: BatchProtocol,
    roster: BatchRoster,
    requests: Mapping[str, PreparedRequest],
    *,
    shard_index: int,
) -> bytes:
    """Rebuild the original provider input and verify the registered roster."""
    if roster.protocol_digest != protocol.digest:
        raise ValueError("Batch roster differs from the frozen protocol")
    if type(shard_index) is not int or not 0 <= shard_index < len(roster.shards):
        raise ValueError("Unknown batch shard")
    observed = []
    payload = None
    for shard, wire in _shards(protocol, requests, roster.run_id):
        observed.append(shard)
        if shard.index == shard_index:
            payload = wire
    if tuple(observed) != roster.shards or payload is None:
        raise ValueError("Batch input differs from the frozen roster")
    return payload
