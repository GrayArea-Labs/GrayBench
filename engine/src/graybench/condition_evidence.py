"""Replay HTTP and host evidence used by frozen development studies."""

import hashlib

from graybench.campaign_setup import host_contract
from graybench.contracts import Observation, PreparedRequest, lossless_canonical
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.model_discovery import discovery_identity
from graybench.providers import prepared_discovery
from graybench.request_evidence import (
    CAPTURE_VERSION,
    client_built_headers_match,
    request_evidence_binding,
)
from graybench.response_evidence import verify_response_capture
from graybench.transport import parse_generation_response, parse_provider_json


def replay_returned_answer(ledger, row, protocol, provider):
    generation = ledger.generation(row["generation"])
    request = PreparedRequest.model_validate_json(canonical(ledger.blob(row["request"])))
    evidence = ledger.blob(row["evidence"])
    raw = evidence.get("response_body")
    if request_evidence_binding(request, protocol.model, evidence) != "bound" or raw is None:
        return generation, None
    if type(raw) is not str or "error" in evidence or row["http_status"] not in range(200, 300):
        raise StateError("Returned response contradicts its HTTP capture")
    try:
        verify_response_capture(evidence, complete=True, label="Generation response")
        reloaded, decoded = parse_generation_response(provider, evidence)
    except (ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
        raise StateError("Could not replay the returned provider response") from exc
    if lossless_canonical(generation.model_dump(mode="json")) != lossless_canonical(
        reloaded.model_dump(mode="json")
    ):
        raise StateError("Returned response differs from its stored generation")
    return generation, decoded


def replay_model_observations(ledger, run_id, protocol, provider):
    rows = ledger.db.execute(
        "SELECT id,content,recorded_at FROM model_observations WHERE run_id=? ORDER BY id",
        (run_id,),
    ).fetchall()
    model = protocol.model
    operations, headers, credential_names = prepared_discovery(model, provider)
    adapter_digest = identity(protocol.adapter_code_manifest)
    for row in rows:
        record = ledger.blob(row["content"])
        observations = [
            Observation.model_validate_json(canonical(value)) for value in record["observations"]
        ]
        if record["model_spec_digest"] != model.digest:
            raise StateError("Model discovery does not match its scheduled metadata reads")
        if operations:
            if len(observations) != len(operations):
                raise StateError("Model discovery does not match its scheduled metadata reads")
        elif observations != [
            Observation(
                name="model_metadata",
                status="unavailable",
                detail="This adapter has no discovery endpoint",
                evidence={"adapter_code_digest": adapter_digest},
            )
        ]:
            raise StateError(
                "Model discovery without an endpoint must retain its unavailable record"
            )
        for (method, path, body), observed in zip(
            operations, observations, strict=bool(operations)
        ):
            evidence = observed.evidence
            content = b"" if body is None else canonical(body)
            expected = {
                "request_capture_version": CAPTURE_VERSION,
                "adapter_code_digest": adapter_digest,
                "base_url": model.base_url,
                "path": path,
                "method": method,
                "request_body": body,
                "request_content_bytes": len(content),
                "request_content_sha256": hashlib.sha256(content).hexdigest(),
                "request_public_headers": headers,
                "auth_header_names": list(credential_names),
                "credential_scope_id": model.credential_scope_id,
            }
            if observed.name != path or any(
                key not in evidence or canonical(evidence[key]) != canonical(value)
                for key, value in expected.items()
            ):
                raise StateError("Model discovery request differs from its frozen metadata read")
            if not client_built_headers_match(
                model.base_url, method, headers, len(content), evidence
            ):
                raise StateError("Model discovery client-built header evidence disagrees")
            if observed.status == "observed":
                if evidence.get("http_status") != 200 or "error" in evidence:
                    raise StateError("Observed model discovery contradicts its HTTP capture")
                try:
                    raw = verify_response_capture(evidence, complete=True, label="Model discovery")
                    if canonical(parse_provider_json(raw)) != canonical(observed.value):
                        raise ValueError("Parsed observation differs from its retained bytes")
                except (ValueError, TypeError, RecursionError) as exc:
                    raise StateError("Could not replay captured model discovery") from exc
        saved = record["identity"]
        stable = saved.get("identity")
        # Historical records contain the complete raw Show fingerprint. New
        # Ollama observations identify the normalization they used explicitly.
        replayed = discovery_identity(
            model,
            observations,
            legacy_ollama_fingerprint=isinstance(stable, dict)
            and "fingerprint_policy" not in stable,
        )
        if canonical(replayed) != canonical(saved):
            raise StateError("Saved model discovery identity differs from captured observations")
    return [dict(row) for row in rows]


def bound_host_digest(context, protocol):
    if context.get("host_contract") is None or context.get("environment") is None:
        return None
    try:
        host = host_contract(context["environment"])
        if host["source"]["digest"] != protocol.generation_code_digest or canonical(
            host
        ) != canonical(context["host_contract"]):
            raise ValueError("Host context differs from its recorded environment")
    except (KeyError, TypeError, ValueError) as exc:
        raise StateError("Run host context is inconsistent") from exc
    return identity(host)
