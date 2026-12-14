"""Native wire adapters with explicit settings and no hidden retries or prompt helpers.

Adapter support is extensible; it is not a claim that every endpoint/model has been validated.
"""

import os
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from importlib.metadata import entry_points
from typing import Any
from urllib.parse import quote, urlsplit

from graybench.adapter_provenance import adapter_code_digest
from graybench.contracts import Generation, ModelSpec, PreparedRequest, PublicTask
from graybench.identity import reject_credential_value
from graybench.request_headers import freeze_credential_header_names, freeze_public_headers

ANTHROPIC_API_VERSION = "2026-10-21"

_CHAT_CAP_PATHS = {
    "max_completion_tokens": ("max_completion_tokens",),
    "max_tokens": ("max_tokens",),
}
_OLLAMA_CAP_PATHS = {"num_predict": ("options", "num_predict")}
CAP_PATHS = {
    "openai-chat": _CHAT_CAP_PATHS,
    "openai-compatible-chat": _CHAT_CAP_PATHS,
    "openai-responses": {"max_output_tokens": ("max_output_tokens",)},
    "gemini": {"maxOutputTokens": ("generationConfig", "maxOutputTokens")},
    "ollama": _OLLAMA_CAP_PATHS,
    "ollama-completion": _OLLAMA_CAP_PATHS,
    "anthropic-messages": {"max_tokens": ("max_tokens",)},
}


class CapabilityError(ValueError):
    pass


class ResponseError(ValueError):
    pass


class Adapter(ABC):
    name: str
    supported_settings: frozenset[str] = frozenset()
    credential_header_names: frozenset[str] = frozenset({"authorization"})
    supports_system_prompt = True

    def auth_headers(self, secret: str) -> dict[str, str]:
        """Trusted native plugins may implement their endpoint's authentication scheme."""
        return {"Authorization": f"Bearer {secret}"} if secret else {}

    def public_headers(self, spec: ModelSpec) -> dict[str, str]:
        """Non-secret provider headers that can affect the request or response."""
        return {}

    def discovery_public_headers(self, spec: ModelSpec) -> dict[str, str]:
        return self.public_headers(spec)

    def settings(self, spec: ModelSpec) -> dict:
        result = {}
        profile = spec.capability_profile
        limit = profile.output_token_limit if profile is not None else None
        cap_settings = CAP_PATHS.get(self.name, {})
        for setting in spec.settings:
            if setting.name not in self.supported_settings:
                raise CapabilityError(f"{self.name} does not map setting {setting.name}")
            if setting.support not in {"documented", "verified"}:
                raise CapabilityError(f"Cannot apply {setting.name}: {setting.support}")
            if setting.name == "stream" and type(setting.value) is not bool:
                raise CapabilityError("stream must be a boolean")
            if limit is not None and setting.name in cap_settings:
                if type(setting.value) is not int:
                    raise CapabilityError(f"{setting.name} must be an integer")
                if setting.value > limit:
                    raise CapabilityError(
                        f"{setting.name} exceeds the frozen model capability limit"
                    )
            result[setting.name] = setting.value
        return result

    @abstractmethod
    def prepare(self, spec: ModelSpec, task: PublicTask, system: str | None) -> PreparedRequest:
        pass

    @abstractmethod
    def parse(self, response: dict) -> Generation:
        pass

    def request(self, spec: ModelSpec, path: str, body: dict) -> PreparedRequest:
        if spec.adapter != self.name:
            raise CapabilityError("Adapter identity mismatch")
        profile = spec.capability_profile
        if profile is not None:
            ModelSpec.model_validate_json(spec.model_dump_json())
            if profile.generation_path != path:
                raise CapabilityError("Capability profile generation path mismatch")
        public_headers = freeze_public_headers(self.public_headers(spec))
        secret = os.environ.get(spec.credential_env, "") if spec.credential_env else ""
        reject_credential_value(spec.model_dump(mode="json"), secret, "model specification")
        reject_credential_value(path, secret, "prepared request path")
        reject_credential_value(body, secret, "prepared request body")
        if secret and any(secret in value for value in public_headers.values()):
            raise ValueError("Credential may not enter public request headers")
        observed = _cohort_request_code.get()
        code_digest = (
            observed[1]
            if observed is not None and observed[0] is self
            else adapter_code_digest(self)
        )
        return PreparedRequest(
            adapter=self.name,
            model=spec.model,
            path=path,
            body=body,
            setting_evidence=spec.settings,
            public_headers=public_headers,
            credential_header_names=freeze_credential_header_names(
                self.credential_header_names if spec.credential_env else frozenset()
            ),
            adapter_code_digest=code_digest,
            capability_profile_digest=profile.digest if profile is not None else None,
        )

    def discovery_requests(self, spec: ModelSpec) -> tuple[tuple[str, str, dict | None], ...]:
        return ()


_cohort_request_code: ContextVar[tuple[Adapter, str] | None] = ContextVar(
    "cohort_request_code", default=None
)


@contextmanager
def cohort_request_code(provider: Adapter, task_count: int):
    """Bind one source observation to local built-in cohort preparation."""
    if task_count < 2 or type(provider) is not BUILTINS.get(provider.name):
        yield
        return
    digest = adapter_code_digest(provider)
    token = _cohort_request_code.set((provider, digest))
    try:
        yield
    finally:
        _cohort_request_code.reset(token)
    if adapter_code_digest(provider) != digest:
        raise CapabilityError("Adapter code changed during cohort request preparation")


def prepared_discovery(
    spec: ModelSpec, provider: Adapter
) -> tuple[tuple[tuple[str, str, dict | None], ...], dict[str, str], tuple[str, ...]]:
    rule = spec.metadata_identity
    if rule is not None:
        spec = spec.model_copy(deep=True)
    public = freeze_public_headers(provider.discovery_public_headers(spec))
    credentials = freeze_credential_header_names(
        provider.credential_header_names if spec.credential_env else frozenset()
    )
    operations = provider.discovery_requests(spec)
    if rule is not None:
        operations = deepcopy(operations)
        rule.require_request(operations, public, credentials)
        if rule != spec.metadata_identity:
            raise ValueError("Plugin changed the frozen metadata request definition")
    return operations, public, credentials


def model_metadata_path(spec: ModelSpec) -> str:
    model = spec.model.removeprefix("models/") if spec.adapter == "gemini" else spec.model
    return "/models/" + quote(model, safe="")


def messages(task: PublicTask, system: str | None) -> list[dict]:
    result = []
    if system is not None:
        result.append({"role": "system", "content": system})
    result.append({"role": "user", "content": task.prompt})
    return result


class OpenAIChat(Adapter):
    name = "openai-chat"
    supported_settings = frozenset(
        {
            "temperature",
            "top_p",
            "max_completion_tokens",
            "max_tokens",
            "seed",
            "stop",
            "reasoning_effort",
        }
    )

    def discovery_requests(self, spec):
        return (("GET", model_metadata_path(spec), None),)

    def prepare(self, spec, task, system):
        settings = self.settings(spec)
        if "max_tokens" in settings and "max_completion_tokens" in settings:
            raise CapabilityError("Specify only one token limit field for this endpoint")
        return self.request(
            spec,
            "/chat/completions",
            {
                "model": spec.model,
                "messages": messages(task, system),
                "stream": False,
                "n": 1,
                **settings,
            },
        )

    def parse(self, response):
        choices = response.get("choices")
        if not isinstance(choices, list) or len(choices) != 1:
            raise ResponseError("Expected exactly one response choice")
        choice = choices[0]
        message = choice.get("message", {})
        if message.get("role") != "assistant":
            raise ResponseError("Expected an assistant response message")
        text = message.get("content")
        if text is None and (message.get("refusal") or message.get("tool_calls")):
            text = ""
        if not isinstance(text, str):
            raise ResponseError("Expected text content or an explicit refusal/tool response")
        return Generation(
            text=text,
            returned_model=response.get("model"),
            response_id=response.get("id"),
            finish_reason=choice.get("finish_reason"),
            usage=response.get("usage") or {},
            metadata={
                "system_fingerprint": response.get("system_fingerprint"),
                "refusal": message.get("refusal"),
                "tool_calls": message.get("tool_calls"),
                "reasoning_content": message.get("reasoning_content"),
            },
        )


class OpenAICompatibleChat(OpenAIChat):
    """Chat-shaped endpoint with opt-in model discovery and verified settings."""

    name = "openai-compatible-chat"
    supported_settings = OpenAIChat.supported_settings | {"stream", "stream_options", "top_k"}

    def discovery_requests(self, spec):
        rule = spec.metadata_identity
        return () if rule is None else ((rule.method, rule.path, rule.body),)

    def discovery_public_headers(self, spec):
        rule = spec.metadata_identity
        return super().discovery_public_headers(spec) if rule is None else rule.public_headers

    def settings(self, spec):
        if any(setting.support != "verified" for setting in spec.settings):
            raise CapabilityError("Compatible endpoint settings require verified support")
        settings = super().settings(spec)
        if "stream_options" in settings:
            options = settings["stream_options"]
            if (
                settings.get("stream") is not True
                or type(options) is not dict
                or set(options) != {"include_usage"}
                or type(options["include_usage"]) is not bool
            ):
                raise CapabilityError("stream_options requires streaming and boolean include_usage")
        return settings

    def parse(self, response):
        generation = super().parse(response)
        timings = response.get("timings")
        if not isinstance(timings, dict):
            return generation
        return generation.model_copy(
            update={"metadata": {**generation.metadata, "server_timings": timings}}
        )


class OpenAIResponses(Adapter):
    name = "openai-responses"
    supported_settings = frozenset(
        {"temperature", "top_p", "max_output_tokens", "reasoning", "stream"}
    )

    def discovery_requests(self, spec):
        return (("GET", model_metadata_path(spec), None),)

    def prepare(self, spec, task, system):
        body = {
            "model": spec.model,
            "input": task.prompt,
            "store": False,
            "stream": False,
            **self.settings(spec),
        }
        if system is not None:
            body["instructions"] = system
        return self.request(spec, "/responses", body)

    def parse(self, response):
        if response.get("status") not in {"completed", "incomplete"}:
            raise ResponseError("Response did not reach a terminal generation state")
        if not isinstance(response.get("output"), list):
            raise ResponseError("Missing output array")
        assistant_messages = [
            item
            for item in response["output"]
            if item.get("type") == "message" and item.get("role") == "assistant"
        ]
        final_messages = [
            item for item in assistant_messages if item.get("phase") == "final_answer"
        ]
        # The phase is optional on older responses. Commentary is an intermediate update.
        selected = final_messages or [
            item for item in assistant_messages if item.get("phase") is None
        ]
        text, refusals = [], []
        for item in selected:
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    if not isinstance(part.get("text"), str):
                        raise ResponseError("Malformed output text")
                    text.append(part["text"])
                elif part.get("type") == "refusal":
                    refusals.append(part.get("refusal"))
        return Generation(
            text="".join(text),
            returned_model=response.get("model"),
            response_id=response.get("id"),
            finish_reason=response["status"],
            usage=response.get("usage") or {},
            metadata={
                "incomplete_details": response.get("incomplete_details"),
                "refusals": refusals,
            },
        )


class Ollama(Adapter):
    name = "ollama"
    supported_settings = frozenset(
        {
            "temperature",
            "top_p",
            "top_k",
            "seed",
            "num_predict",
            "num_ctx",
            "num_gpu",
            "num_thread",
            "stop",
            "think",
            "keep_alive",
            "stream",
        }
    )

    def _generation_settings(self, spec):
        settings = self.settings(spec)
        controls = {
            key: settings.pop(key) for key in ("think", "keep_alive", "stream") if key in settings
        }
        if settings:
            controls["options"] = settings
        return controls

    def prepare(self, spec, task, system):
        return self.request(
            spec,
            "/api/chat",
            {
                "model": spec.model,
                "messages": messages(task, system),
                "stream": False,
                **self._generation_settings(spec),
            },
        )

    def parse(self, response):
        if response.get("done") is not True:
            raise ResponseError("Ollama response is incomplete")
        message = response.get("message", {})
        if message.get("role") != "assistant" or not isinstance(message.get("content"), str):
            raise ResponseError("Missing assistant message")
        return self._generation(
            response,
            text=message["content"],
            thinking=message.get("thinking"),
            tool_calls=message.get("tool_calls"),
        )

    @staticmethod
    def _generation(response, *, text, thinking, tool_calls=None):
        usage = {
            k: response.get(k)
            for k in ("prompt_eval_count", "prompt_eval_cached_count", "eval_count")
        }
        metadata = {
            k: response.get(k)
            for k in (
                "created_at",
                "total_duration",
                "load_duration",
                "prompt_eval_duration",
                "eval_duration",
            )
        }
        metadata.update(
            {
                "duration_unit": "nanoseconds",
                "thinking": thinking,
                "tool_calls": tool_calls,
            }
        )
        return Generation(
            text=text,
            returned_model=response.get("model"),
            response_id=None,
            finish_reason=response.get("done_reason"),
            usage=usage,
            metadata=metadata,
        )

    def discovery_requests(self, spec):
        return (
            ("GET", "/api/version", None),
            ("GET", "/api/tags", None),
            ("POST", "/api/show", {"model": spec.model}),
            ("GET", "/api/ps", None),
        )


class OllamaCompletion(Ollama):
    """Continue the exact public text without Ollama's prompt template."""

    name = "ollama-completion"
    supported_settings = Ollama.supported_settings - {"stream"}
    supports_system_prompt = False

    def prepare(self, spec, task, system):
        if system is not None:
            raise CapabilityError("Ollama raw completion does not accept a system prompt")
        return self.request(
            spec,
            "/api/generate",
            {
                "model": spec.model,
                "prompt": task.prompt,
                "raw": True,
                "stream": False,
                **self._generation_settings(spec),
            },
        )

    def parse(self, response):
        if response.get("done") is not True:
            raise ResponseError("Ollama response is incomplete")
        text = response.get("response")
        if not isinstance(text, str):
            raise ResponseError("Missing Ollama completion text")
        return self._generation(response, text=text, thinking=response.get("thinking"))


class Gemini(Adapter):
    name = "gemini"
    credential_header_names = frozenset({"x-goog-api-key"})
    supported_settings = frozenset(
        {
            "temperature",
            "topP",
            "topK",
            "maxOutputTokens",
            "stopSequences",
            "seed",
            "thinkingConfig",
        }
    )

    # Google documents these exact Gemini API releases as ignoring these
    # controls or rejecting requests that contain them.
    # https://aistudio.google.com/docs/whats-new-gemini-3.6
    # https://aistudio.google.com/docs/whats-new-gemini-3.8
    _MODELS_WITHOUT_SAMPLING_CONTROLS = frozenset(
        {"gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"}
    )

    def settings(self, spec: ModelSpec) -> dict:
        settings = super().settings(spec)
        model = spec.model.removeprefix("models/")
        if (
            model in self._MODELS_WITHOUT_SAMPLING_CONTROLS
            and urlsplit(spec.base_url).hostname == "generativelanguage.googleapis.com"
        ):
            ignored = settings.keys() & {"temperature", "topP", "topK"}
            if ignored:
                controls = ", ".join(sorted(ignored))
                raise CapabilityError(
                    f"The Gemini API does not apply {controls} for {model}. "
                    "Remove the controls to use provider-default sampling."
                )
        return settings

    def auth_headers(self, secret):
        return {"x-goog-api-key": secret} if secret else {}

    def discovery_requests(self, spec):
        return (("GET", model_metadata_path(spec), None),)

    def prepare(self, spec, task, system):
        body = {"contents": [{"role": "user", "parts": [{"text": task.prompt}]}]}
        settings = self.settings(spec)
        if settings:
            body["generationConfig"] = settings
        if system is not None:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        model = spec.model.removeprefix("models/")
        return self.request(spec, f"/models/{quote(model, safe='')}:generateContent", body)

    def parse(self, response):
        candidates = response.get("candidates", [])
        if not candidates and response.get("promptFeedback", {}).get("blockReason"):
            return Generation(
                text="",
                returned_model=response.get("modelVersion"),
                response_id=response.get("responseId"),
                finish_reason="prompt_blocked",
                usage=response.get("usageMetadata") or {},
                metadata={"promptFeedback": response["promptFeedback"]},
            )
        if len(candidates) != 1:
            raise ResponseError("Expected exactly one Gemini candidate")
        candidate = candidates[0]
        text, thoughts = [], []
        content = candidate.get("content")
        if content is None:
            content = {}
        if not isinstance(content, dict):
            raise ResponseError("Malformed Gemini candidate content")
        parts = content.get("parts", [])
        if not isinstance(parts, list):
            raise ResponseError("Malformed Gemini candidate parts")
        if any("text" in part for part in parts) and content.get("role") != "model":
            raise ResponseError("Expected a model role for Gemini text content")
        for part in parts:
            if "text" in part:
                if not isinstance(part["text"], str):
                    raise ResponseError("Malformed text part")
                (thoughts if part.get("thought") else text).append(part["text"])
        if not candidate.get("finishReason"):
            raise ResponseError("Missing Gemini finish reason")
        return Generation(
            text="".join(text),
            returned_model=response.get("modelVersion"),
            response_id=response.get("responseId"),
            finish_reason=candidate["finishReason"],
            usage=response.get("usageMetadata") or {},
            metadata={
                "thoughts": thoughts,
                "safetyRatings": candidate.get("safetyRatings"),
                "promptFeedback": response.get("promptFeedback"),
            },
        )


class AnthropicMessages(Adapter):
    name = "anthropic-messages"
    credential_header_names = frozenset({"x-api-key"})
    supported_settings = frozenset({"max_tokens", "stop_sequences", "thinking", "stream"})

    def auth_headers(self, secret):
        return {"x-api-key": secret} if secret else {}

    def public_headers(self, spec):
        return {"anthropic-version": ANTHROPIC_API_VERSION}

    def discovery_requests(self, spec):
        return (("GET", model_metadata_path(spec), None),)

    def prepare(self, spec, task, system):
        settings = self.settings(spec)
        cap = settings.get("max_tokens")
        if type(cap) is not int or cap <= 0:
            raise CapabilityError("Anthropic Messages requires an explicit positive max_tokens")
        body = {
            "model": spec.model,
            "messages": [{"role": "user", "content": task.prompt}],
            **settings,
        }
        if system is not None:
            body["system"] = system
        return self.request(spec, "/messages", body)

    def parse(self, response):
        if response.get("type") != "message" or response.get("role") != "assistant":
            raise ResponseError("Expected an Anthropic assistant message")
        if any(
            not isinstance(response.get(field), str) or not response[field].strip()
            for field in ("id", "model")
        ):
            raise ResponseError("Missing Anthropic message identity")
        reason = response.get("stop_reason")
        if reason not in (
            "end_turn",
            "max_tokens",
            "stop_sequence",
            "refusal",
            "model_context_window_exceeded",
        ):
            raise ResponseError("Anthropic stop reason is unsupported for a tool-free request")
        stop_sequence = response.get("stop_sequence")
        if (reason == "stop_sequence" and not isinstance(stop_sequence, str)) or (
            reason != "stop_sequence" and stop_sequence is not None
        ):
            raise ResponseError("Anthropic stop sequence does not match the stop reason")
        usage = response.get("usage")
        if type(usage) is not dict or any(
            type(usage.get(field)) is not int or usage[field] < 0
            for field in ("input_tokens", "output_tokens")
        ):
            raise ResponseError("Missing or invalid Anthropic token usage")
        blocks = response.get("content")
        if type(blocks) is not list:
            raise ResponseError("Missing Anthropic content blocks")
        # This adapter sends no tools or other auxiliary inputs. Retain unsupported
        # blocks in raw delivery evidence rather than grading incomplete text.
        value_fields = {"text": "text", "thinking": "thinking", "redacted_thinking": "data"}
        text, block_types = [], []
        for block in blocks:
            kind = block.get("type") if type(block) is dict else None
            if not isinstance(kind, str) or kind not in value_fields:
                raise ResponseError("Unsupported or malformed Anthropic content block")
            value = block.get(value_fields[kind])
            if not isinstance(value, str):
                raise ResponseError("Malformed Anthropic block content")
            block_types.append(kind)
            if kind == "text":
                text.append(value)
        return Generation(
            text="".join(text),
            returned_model=response["model"],
            response_id=response["id"],
            finish_reason=reason,
            usage=usage,
            metadata={
                "stop_sequence": stop_sequence,
                "stop_details": response.get("stop_details"),
                "content_block_types": block_types,
            },
        )


BUILTINS = {
    cls.name: cls
    for cls in (
        OpenAIChat,
        OpenAICompatibleChat,
        OpenAIResponses,
        Ollama,
        OllamaCompletion,
        Gemini,
        AnthropicMessages,
    )
}


def adapter(name: str) -> Adapter:
    """Trusted installed plugins may add native interfaces without changing benchmark logic."""
    if name in BUILTINS:
        return BUILTINS[name]()
    matches = list(entry_points(group="graybench.adapters", name=name))
    if len(matches) != 1:
        raise CapabilityError(f"Expected one installed adapter named {name}; found {len(matches)}")
    instance: Any = matches[0].load()()
    if not isinstance(instance, Adapter) or instance.name != name:
        raise CapabilityError("Plugin does not implement the versioned adapter contract")
    return instance
