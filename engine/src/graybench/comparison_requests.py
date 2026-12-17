"""Audit frozen request conditions without contacting either model provider."""

from typing import Literal
from urllib.parse import quote

from pydantic import Field, JsonValue

from graybench.contracts import Contract, ModelSpec
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.providers import ANTHROPIC_API_VERSION, BUILTINS, CAP_PATHS, adapter
from graybench.request_headers import BASE_PUBLIC_HEADERS, freeze_credential_header_names

CHAT_ADAPTERS = {"openai-chat", "openai-compatible-chat"}
KNOWN_ENVELOPES = CHAT_ADAPTERS | {
    "openai-responses",
    "gemini",
    "ollama",
    "ollama-completion",
    "anthropic-messages",
}


class ModelRequestAudit(Contract):
    adapter: str
    model: str
    public_input: Literal["verified", "unmapped"]
    generation_paths: tuple[str, ...]
    public_header_roster_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    requested_controls: dict[str, JsonValue]
    output_token_fields: dict[str, JsonValue]


class PairedRequestAudit(Contract):
    method: Literal["paired-request-audit-v1"] = "paired-request-audit-v1"
    left: ModelRequestAudit
    right: ModelRequestAudit
    controls_comparison: Literal[
        "same_requested_values",
        "different_requested_values",
        "different_adapter_controls",
        "no_requested_controls",
        "unmapped_adapter",
    ]
    differing_fields: tuple[str, ...] = ()


def _expected_request(spec, task, system, controls):
    if spec.adapter == "gemini":
        model = quote(spec.model.removeprefix("models/"), safe="")
        body = {"contents": [{"role": "user", "parts": [{"text": task.prompt}]}]}
        if system is not None:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if controls:
            body["generationConfig"] = controls
        return f"/models/{model}:generateContent", body

    if spec.adapter == "anthropic-messages":
        body = {"model": spec.model, "messages": [{"role": "user", "content": task.prompt}]}
        if system is not None:
            body["system"] = system
        return "/messages", {**body, **controls}

    body = {"model": spec.model, "stream": False}
    if spec.adapter == "openai-responses":
        body.update(input=task.prompt, store=False)
        if system is not None:
            body["instructions"] = system
        return "/responses", {**body, **controls}

    if spec.adapter == "ollama-completion":
        if system is not None:
            raise StateError("Ollama raw completion has no system instruction field")
        body.update(prompt=task.prompt, raw=True)
    else:
        declared = [] if system is None else [{"role": "system", "content": system}]
        body["messages"] = [*declared, {"role": "user", "content": task.prompt}]
        if spec.adapter in CHAT_ADAPTERS:
            return "/chat/completions", {**body, "n": 1, **controls}

    body.update({key: value for key, value in controls.items() if key in {"think", "keep_alive"}})
    options = {key: value for key, value in controls.items() if key not in body}
    if options:
        body["options"] = options
    return ("/api/generate" if spec.adapter == "ollama-completion" else "/api/chat"), body


def _audit_side(protocol, public_tasks):
    spec = ModelSpec.model_validate_json(protocol.model.model_dump_json())
    provider = adapter(spec.adapter)
    controls = {setting.name: setting.value for setting in spec.settings}
    known = spec.adapter in KNOWN_ENVELOPES
    if known:
        builtin = BUILTINS[spec.adapter]
        if controls.keys() - builtin.supported_settings:
            raise StateError("Built-in request contains an unsupported declared control")
        credential_names = freeze_credential_header_names(
            builtin.credential_header_names if spec.credential_env else frozenset()
        )
        expected_headers = BASE_PUBLIC_HEADERS
        if spec.adapter == "anthropic-messages":
            expected_headers = {**BASE_PUBLIC_HEADERS, "anthropic-version": ANTHROPIC_API_VERSION}
    paths, headers = set(), {}
    for key, task in public_tasks.items():
        request = provider.prepare(spec.model_copy(deep=True), task, protocol.system_prompt)
        if (
            request.digest != protocol.request_digests.get(key)
            or request.adapter != spec.adapter
            or request.model != spec.model
        ):
            raise StateError("Comparison request does not match the public task or model")
        if known:
            path, body = _expected_request(spec, task, protocol.system_prompt, controls)
            if (
                path != request.path
                or canonical(body) != canonical(request.body)
                or request.public_headers != expected_headers
                or request.credential_header_names != credential_names
            ):
                raise StateError(f"Built-in request differs from its declared envelope for {key}")
            paths.add(path)
        headers[key] = request.public_headers
    cap_fields = CAP_PATHS.get("openai-chat" if spec.adapter in CHAT_ADAPTERS else spec.adapter, {})
    return ModelRequestAudit(
        adapter=spec.adapter,
        model=spec.model,
        public_input="verified" if known else "unmapped",
        generation_paths=tuple(sorted(paths)),
        public_header_roster_digest=identity(headers),
        requested_controls=controls,
        output_token_fields={name: controls[name] for name in cap_fields if name in controls},
    )


def audit_paired_requests(left, right, public_tasks):
    left, right = (_audit_side(protocol, public_tasks) for protocol in (left, right))
    fields = ()
    if "unmapped" in {left.public_input, right.public_input}:
        status = "unmapped_adapter"
    elif left.adapter != right.adapter:
        status = "different_adapter_controls"
    elif not left.requested_controls and not right.requested_controls:
        status = "no_requested_controls"
    else:
        a, b = left.requested_controls, right.requested_controls
        fields = tuple(
            name
            for name in sorted(a.keys() | b.keys())
            if name not in a or name not in b or canonical(a[name]) != canonical(b[name])
        )
        status = "different_requested_values" if fields else "same_requested_values"
    return PairedRequestAudit(
        left=left, right=right, controls_comparison=status, differing_fields=fields
    )
