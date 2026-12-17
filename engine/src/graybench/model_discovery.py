"""Conservative identities extracted from provider metadata, without guessing aliases."""

import re
from datetime import datetime
from itertools import groupby

from graybench.contracts import POSTDISPATCH_METADATA_POLICY
from graybench.identity import identity
from graybench.model_metadata import declared_identity
from graybench.providers import adapter, model_metadata_path
from graybench.request_evidence import CAPTURE_VERSION
from graybench.response_evidence import verify_response_capture

PREDISPATCH_METADATA_UNAVAILABLE = "predispatch_metadata_unavailable"
HOSTED_MODEL_ADAPTERS = frozenset(
    {"openai-chat", "openai-responses", "gemini", "anthropic-messages"}
)
_OLLAMA_PARAMETER = re.compile(r"([A-Za-z0-9_]+)[ \t]+.*")
_OLLAMA_MODELFILE_COMMAND = re.compile(
    r"(?:PARAMETER (?P<parameter>[A-Za-z0-9_]+)|MESSAGE (?:system|user|assistant)"
    r"|SYSTEM|TEMPLATE|LICENSE|ADAPTER|RENDERER|PARSER|REQUIRES|DRAFT|CAPABILITY) "
    r"(?P<argument>.*)"
)


def is_metadata_gateway_failure(protocol, record):
    """Recognize an unavailable, captured, read-only built-in metadata response."""
    spec = protocol.model
    if spec.metadata_identity is not None or spec.adapter not in HOSTED_MODEL_ADAPTERS:
        return False
    observations = record.get("observations")
    unavailable = {"status": "unavailable", "reason": "required model metadata unavailable"}
    if (
        record.get("identity") != unavailable
        or type(observations) is not list
        or len(observations) != 1
    ):
        return False
    (observation,) = observations
    if type(observation) is not dict or type(observation.get("evidence")) is not dict:
        return False
    evidence = observation["evidence"]
    path = model_metadata_path(spec)
    if (
        observation.get("name") != path
        or observation.get("status") != "error"
        or observation.get("value") is not None
        or evidence.get("request_capture_version") != CAPTURE_VERSION
        or evidence.get("method") != "GET"
        or evidence.get("path") != path
        or evidence.get("base_url") != spec.base_url
        or evidence.get("credential_scope_id") != spec.credential_scope_id
        or type(evidence.get("request_content_bytes")) is not int
        or evidence["request_content_bytes"] != 0
        or evidence.get("request_body") is not None
        or type(evidence.get("http_status")) is not int
        or evidence["http_status"] not in (502, 503, 504)
        or "error" in evidence
    ):
        return False
    adapter_manifest = protocol.adapter_code_manifest
    if adapter_manifest is not None and evidence.get("adapter_code_digest") != identity(
        adapter_manifest
    ):
        return False
    try:
        captured = verify_response_capture(evidence, complete=True, label="Metadata response")
    except ValueError:
        return False
    return captured is not None


def observe_run(ledger, run_id, transport, *, attempt_id=None, post_token=None):
    ledger.require_run_open(run_id)
    protocol = ledger.protocol(run_id)
    ledger.require_protocol_serialization_stable(run_id, protocol)
    spec = protocol.model
    if transport.spec != spec:
        raise ValueError("Discovery transport differs from frozen model")
    provider = adapter(spec.adapter)

    def capture_observation():
        if protocol.adapter_code_manifest is None:
            observations = transport.discover(provider)
        else:
            observations = transport.discover(
                provider,
                expected_adapter_code_digest=identity(protocol.adapter_code_manifest),
            )
        return {
            "model_spec_digest": spec.digest,
            "observations": [o.model_dump(mode="json") for o in observations],
            "identity": discovery_identity(spec, observations),
        }

    may_recheck = (
        attempt_id is not None
        and protocol.postdispatch_metadata_policy == POSTDISPATCH_METADATA_POLICY
    )
    if may_recheck:
        ledger.require_initial_post_observation(run_id, attempt_id, post_token)
    record = capture_observation()
    if (
        may_recheck
        and is_metadata_gateway_failure(protocol, record)
        and ledger.record_post_metadata_gateway_failure(run_id, attempt_id, post_token, record)
    ):
        record = capture_observation()
    return ledger.record_model_observation(
        run_id, record, attempt_id=attempt_id, post_token=post_token
    )


def _ollama_modelfile_for_fingerprint(modelfile: str) -> str:
    # Ollama serializes its option map in arbitrary key order. Keep all other
    # command bytes, including quoted multiline text and order within each key.
    if not modelfile.endswith("\n"):
        return modelfile
    commands: list[tuple[str, str]] = []
    delimiter = ""
    for line in modelfile.splitlines(keepends=True):
        text = line.rstrip("\r\n")
        if delimiter:
            parameter, command = commands[-1]
            commands[-1] = (parameter, command + line)
            if text.rstrip(" \t").endswith(delimiter):
                delimiter = ""
            continue
        if not text or text.startswith(("#", "FROM ")):
            commands.append(("", line))
            continue
        match = _OLLAMA_MODELFILE_COMMAND.fullmatch(text)
        if match is None:
            return modelfile
        commands.append((match["parameter"] or "", line))
        argument = match["argument"].strip(" \t")
        if argument.startswith('"'):
            quote = '"""' if argument.startswith('"""') else '"'
            if len(argument) < 2 * len(quote) or not argument.endswith(quote):
                delimiter = quote
    if delimiter:
        return modelfile
    ordered: list[str] = []
    for is_parameter, block in groupby(commands, key=lambda command: bool(command[0])):
        if is_parameter:
            block = sorted(block, key=lambda command: command[0])
        ordered.extend(text for _, text in block)
    return "".join(ordered)


def _ollama_show_for_fingerprint(show, *, legacy: bool):
    stable = {key: value for key, value in show.items() if key != "modified_at"}
    if legacy:
        return stable
    modelfile = stable.get("modelfile")
    if isinstance(modelfile, str):
        stable["modelfile"] = _ollama_modelfile_for_fingerprint(modelfile)
    parameters = stable.get("parameters")
    if isinstance(parameters, str) and parameters:
        lines = parameters.split("\n")
        if all(_OLLAMA_PARAMETER.fullmatch(line) for line in lines):
            stable["parameters"] = "\n".join(
                sorted(lines, key=lambda line: line.split(maxsplit=1)[0])
            )
    return stable


def discovery_identity(spec, observations, *, legacy_ollama_fingerprint=False):
    if spec.metadata_identity is not None:
        return declared_identity(spec, observations)
    if len({o.name for o in observations}) != len(observations):
        return {"status": "unavailable", "reason": "duplicate discovery observations"}
    if spec.discovery_policy == "unverified_development":
        if adapter(spec.adapter).discovery_requests(spec):
            return {
                "status": "unavailable",
                "reason": "discovery exception is invalid when an endpoint exists",
            }
        if (
            len(observations) != 1
            or observations[0].name != "model_metadata"
            or observations[0].status != "unavailable"
        ):
            return {"status": "unavailable", "reason": "invalid no-endpoint observation"}
        declared = {
            "adapter": spec.adapter,
            "model": spec.model,
            "base_url": spec.base_url,
            "reason": spec.discovery_exception_reason,
        }
        return {
            "status": "unverified_development",
            "digest": identity(declared),
            "identity": declared,
            "verification": "operator-declared; model identity not observed",
        }
    if spec.adapter in HOSTED_MODEL_ADAPTERS:
        return hosted_identity(spec, observations)
    if spec.adapter not in {"ollama", "ollama-completion"}:
        return {
            "status": "unavailable",
            "reason": "provider-specific identity extraction not implemented",
        }
    records = {o.name: o for o in observations}
    required = ("/api/version", "/api/tags", "/api/show")
    if any(name not in records or records[name].status != "observed" for name in required):
        return {"status": "unavailable", "reason": "required discovery failed"}
    version, tags, show = (records[name].value for name in required)
    if not all(type(v) is dict for v in (version, tags, show)):
        return {"status": "unavailable", "reason": "invalid discovery shapes"}
    if not isinstance(show.get("model_info"), dict) or not show["model_info"]:
        return {"status": "unavailable", "reason": "missing model configuration"}
    models = tags.get("models")
    if not isinstance(models, list) or not isinstance(version.get("version"), str):
        return {"status": "unavailable", "reason": "missing server version or model catalog"}
    matches = [
        m for m in models if type(m) is dict and spec.model in (m.get("name"), m.get("model"))
    ]
    if len(matches) != 1:
        return {
            "status": "unavailable",
            "reason": "requested model does not have one exact catalog match",
        }
    digest = matches[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest):
        return {"status": "unavailable", "reason": "missing valid model digest"}
    stable = {
        "server_version": version["version"],
        "model_digest": digest.removeprefix("sha256:"),
        "show": _ollama_show_for_fingerprint(show, legacy=legacy_ollama_fingerprint),
    }
    if not legacy_ollama_fingerprint:
        stable["fingerprint_policy"] = "ollama-option-key-order-v1"
    return {
        "status": "observed",
        "digest": identity(stable),
        "identity": stable,
        "verification": "server-reported; not independent weight attestation",
    }


def hosted_identity(spec, observations):
    """A fingerprint of provider claims, never an assertion about actual model weights."""
    path = model_metadata_path(spec)
    matches = [o for o in observations if o.name == path and o.status == "observed"]
    if len(matches) != 1 or type(matches[0].value) is not dict:
        return {"status": "unavailable", "reason": "required model metadata unavailable"}
    record = matches[0].value
    if spec.adapter == "gemini":
        expected = "models/" + spec.model.removeprefix("models/")
        valid = (
            record.get("name") == expected
            and isinstance(record.get("version"), str)
            and bool(record["version"].strip())
            and all(
                type(record.get(k)) is int and record[k] > 0
                for k in ("inputTokenLimit", "outputTokenLimit")
            )
            and type(record.get("supportedGenerationMethods")) is list
            and all(type(m) is str for m in record["supportedGenerationMethods"])
            and "generateContent" in record["supportedGenerationMethods"]
        )
    elif spec.adapter == "anthropic-messages":
        try:
            created_at = datetime.fromisoformat(record["created_at"])
        except (KeyError, TypeError, ValueError):
            created_at = None
        valid = (
            record.get("id") == spec.model
            and record.get("type") == "model"
            and created_at is not None
            and created_at.utcoffset() is not None
        )
        if valid and (limit := record.get("max_tokens")) is not None:
            if type(limit) is not int or limit <= 0:
                return {"status": "unavailable", "reason": "invalid Anthropic model output limit"}
            cap = next(
                (setting.value for setting in spec.settings if setting.name == "max_tokens"), None
            )
            if type(cap) is int and cap > limit:
                return {
                    "status": "unavailable",
                    "reason": "requested cap exceeds the Anthropic model output limit",
                }
    else:
        valid = (
            record.get("id") == spec.model
            and record.get("object") == "model"
            and type(record.get("created")) is int
            and record["created"] >= 0
            and isinstance(record.get("owned_by"), str)
            and bool(record["owned_by"].strip())
        )
    if not valid:
        return {"status": "unavailable", "reason": "incomplete or mismatched model metadata"}
    stable = {"adapter": spec.adapter, "base_url": spec.base_url, "metadata": record}
    return {
        "status": "observed",
        "digest": identity(stable),
        "identity": stable,
        "verification": (
            "provider-reported metadata; not independent weight attestation "
            "or effective-setting verification"
        ),
    }
