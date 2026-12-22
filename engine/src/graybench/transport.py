"""Bounded HTTP transport. One call is one attempt; redirects and SDK retries are disabled."""

import hashlib
import json
import os
import time
import zlib
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

from graybench.adapter_provenance import adapter_code_digest
from graybench.batch_plan import OpenAIUpload
from graybench.contracts import (
    Generation,
    ModelSpec,
    Observation,
    PreparedRequest,
    lossless_canonical,
)
from graybench.identity import (
    canonical,
    contains_credential_value,
    identity,
    reject_credential_value,
)
from graybench.providers import Adapter, prepared_discovery
from graybench.request_evidence import CAPTURE_VERSION
from graybench.request_headers import (
    freeze_credential_header_names,
    freeze_public_headers,
    validate_credential_headers,
    validate_frozen_public_headers,
)
from graybench.streaming import STREAM_TYPES, project_stream, stream_metrics


@dataclass(frozen=True)
class Delivery:
    kind: str
    status: int | None
    evidence: dict
    generation: Generation | None = None


def _unique_provider_json_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate provider JSON key: " + key)
        result[key] = value
    return result


def parse_provider_json(body: str):
    """Refuse ambiguous object members at every nesting level."""
    return json.loads(body, object_pairs_hook=_unique_provider_json_pairs)


def parse_generation_response(provider: Adapter, evidence: dict) -> tuple[Generation, dict]:
    """Reconstruct the final provider response from the exact saved entity."""
    if (evidence.get("request_body") or {}).get("stream") is True:
        projection = project_stream(provider.name, evidence, parse_provider_json)
        generation = provider.parse(projection.response)
        metadata = {**generation.metadata, "stream": stream_metrics(projection, evidence)}
        return generation.model_copy(update={"metadata": metadata}), projection.response
    if "stream_capture" in evidence:
        raise ValueError("Unrequested streaming evidence")
    raw = parse_provider_json(evidence["response_body"])
    if not isinstance(raw, dict):
        raise ValueError("Response must be a JSON object")
    return provider.parse(raw), raw


def _omit_metadata_credential(evidence):
    evidence.update(
        response_body=None,
        error_type="CredentialEcho",
        error="Metadata response contained the credential",
    )


def _escaped_json_contains_credential(raw, secret):
    if "\\" not in raw:
        return False
    try:
        # Preserve duplicate keys while checking decoded text for the credential.
        decoded = json.loads(raw, object_pairs_hook=list)
        return contains_credential_value(decoded, secret)
    except (ValueError, TypeError, RecursionError):
        return False


class _Members(list):
    """JSON object members in source order, including duplicate keys."""


def _json_record(candidate: str):
    candidate = candidate.strip()
    if candidate.startswith("data:"):
        candidate = candidate[5:].strip()
    if candidate[:1] not in {"{", "[", '"'}:
        return None
    try:
        return [json.loads(candidate, object_pairs_hook=_Members)]
    except (ValueError, RecursionError):
        return None


def _json_records(text: str) -> list:
    """Decode the body as one JSON value, or else each line as an NDJSON or SSE record."""
    whole = _json_record(text)
    if whole is not None:
        return whole
    return [record for line in text.splitlines() for record in _json_record(line) or ()]


def _string_groups(records) -> dict:
    """Group decoded strings by field path and by field name, in document order."""
    groups = {}
    pending = [(record, ()) for record in reversed(records)]
    while pending:
        value, path = pending.pop()
        if isinstance(value, _Members):
            for key, _ in value:
                groups.setdefault(("key",), []).append(key)
            pending.extend((item, (*path, key)) for key, item in reversed(value))
        elif isinstance(value, list):
            pending.extend((item, path) for item in reversed(value))
        elif isinstance(value, str):
            groups.setdefault(("path", *path), []).append(value)
            groups.setdefault(("field", path[-1] if path else ""), []).append(value)
    return groups


def hidden_credential_echo(text: str, secret: str) -> bool:
    """Find a credential in the text in any form that literal redaction cannot remove.

    JSON escapes such as "sk\\u002d..." hide it from a substring check, and a stream
    can split it across events. Each JSON record is decoded, and the strings of each
    field path and of each field name are joined in order before the check.
    """
    if not secret or not text:
        return False
    if secret in text:
        return True
    groups = _string_groups(_json_records(text))
    return any(secret in "".join(parts) for parts in groups.values())


def _bounded_zlib(raw: bytes, limit: int, wbits: int) -> bytes:
    decoder = zlib.decompressobj(wbits)
    decoded = decoder.decompress(raw, limit + 1)
    if len(decoded) > limit or decoder.unconsumed_tail:
        raise ValueError("Response exceeded frozen decoded byte limit")
    if not decoder.eof:
        raise ValueError("Compressed response is incomplete")
    if decoder.unused_data:
        raise ValueError("Compressed response has trailing data")
    return decoded


def _decode_entity(raw: bytes, encoding: str, limit: int) -> bytes:
    encoding = encoding.strip().lower()
    if encoding in {"", "identity"}:
        return raw
    try:
        if encoding == "gzip":
            return _bounded_zlib(raw, limit, zlib.MAX_WBITS | 16)
        if encoding == "deflate":
            try:
                return _bounded_zlib(raw, limit, zlib.MAX_WBITS)
            except zlib.error:
                return _bounded_zlib(raw, limit, -zlib.MAX_WBITS)
    except zlib.error as error:
        raise ValueError("Invalid compressed response") from error
    raise ValueError("Unsupported Content-Encoding: " + encoding)


class Transport:
    """Send frozen requests using an owned or caller-configured HTTPX client.

    Caller-owned clients retain their configuration. A supplied client must avoid
    adding undeclared state to requests, including cookies from earlier responses.
    """

    def __init__(
        self,
        spec: ModelSpec,
        client: httpx.Client | None = None,
        timeout_seconds: float = 600,
        max_response_bytes: int = 16 * 1024 * 1024,
    ):
        if spec.capability_profile is not None:
            ModelSpec.model_validate_json(spec.model_dump_json())
        self.spec = spec
        self.max_response_bytes = max_response_bytes
        self.secret = os.environ.get(spec.credential_env, "") if spec.credential_env else ""
        if spec.credential_env and not self.secret:
            raise ValueError(f"Missing credential environment variable {spec.credential_env}")
        if self.secret and spec.credential_scope_id and self.secret in spec.credential_scope_id:
            raise ValueError("Credential scope must not contain the credential")
        reject_credential_value(spec.model_dump(mode="json"), self.secret, "model specification")
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=30),
            follow_redirects=False,
            trust_env=False,
            # Each request has frozen headers independent of earlier responses.
            cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=())),
            transport=httpx.HTTPTransport(retries=0),
        )
        self.owns_client = client is None

    def close(self):
        if self.owns_client:
            self.client.close()

    def _redact(self, value: str) -> str:
        return value.replace(self.secret, "[REDACTED]") if self.secret else value

    def _error_text(self, detail: str) -> str:
        return self._redact(detail).encode("utf-8", errors="backslashreplace").decode("utf-8")

    def _preflight_request(
        self,
        request: httpx.Request,
        method: str,
        url: str,
        content: bytes,
        public_headers: dict[str, str],
        auth_headers: dict[str, str],
    ) -> dict[str, str]:
        if request.method != method or request.url != httpx.URL(url) or request.content != content:
            raise ValueError("HTTPX client changed the frozen request URL, method, or body")
        if any(self.client.event_hooks.get(phase) for phase in ("request", "response")):
            raise ValueError("HTTPX client request hook can change frozen request evidence")
        actual = {}
        for name, value in request.headers.multi_items():
            actual.setdefault(name, []).append(value)
        allowed = (
            set(public_headers)
            | set(auth_headers)
            | {
                "host",
                "connection",
                "content-length",
            }
        )
        if set(actual) - allowed:
            raise ValueError("HTTPX client added an undeclared request header")
        for name, value in {**public_headers, **auth_headers}.items():
            if actual.get(name) != [value]:
                raise ValueError("HTTPX client changed a frozen request header")
        if actual.get("host") != [request.url.netloc.decode("ascii")]:
            raise ValueError("HTTPX client changed the request host header")
        if actual.get("content-length", []) != ([str(len(content))] if method == "POST" else []):
            raise ValueError("HTTPX client changed the request content length")
        if actual.get("connection", []) not in ([], ["keep-alive"]):
            raise ValueError("HTTPX client changed the request connection header")
        public_actual = {
            name: values[0] for name, values in actual.items() if name not in auth_headers
        }
        if self.secret and any(self.secret in value for value in public_actual.values()):
            raise ValueError("Credential may not enter public request headers")
        return dict(sorted(public_actual.items()))

    def _exchange(
        self,
        method: str,
        path: str,
        body: dict | None,
        provider: Adapter,
        public_headers: dict[str, str],
        credential_header_names: tuple[str, ...],
        expected_adapter_code_digest: str | None = None,
        *,
        upload: OpenAIUpload | None = None,
    ) -> tuple[int | None, dict]:
        # Plugins cannot redirect credentials to another origin via a supplied absolute URL.
        if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
            raise ValueError("Request path must be a relative, query-free API path")
        started = time.perf_counter()
        current_adapter_code_digest = adapter_code_digest(provider)
        if (
            expected_adapter_code_digest is not None
            and current_adapter_code_digest != expected_adapter_code_digest
        ):
            raise ValueError("Adapter code differs from frozen request")
        body = deepcopy(body)
        public_headers = validate_frozen_public_headers(dict(public_headers))
        content = canonical(body) if body is not None else b""
        if upload is not None:
            if (
                method != "POST"
                or path != "/files"
                or body is not None
                or self.spec.adapter not in {"openai-chat", "openai-responses"}
                or self.spec.base_url != "https://api.openai.com/v1"
            ):
                raise ValueError("Batch file upload requires the frozen OpenAI Files endpoint")
            body, content = upload.descriptor, upload.content
            public_headers["content-type"] = upload.content_type
            if self.secret and self.secret.encode("utf-8") in content:
                raise ValueError("Loaded credential may not enter the batch input file")
        reject_credential_value({"path": path, "body": body}, self.secret, "request path or body")
        if self.secret and any(self.secret in value for value in public_headers.values()):
            raise ValueError("Credential may not enter public request headers")
        auth_headers = validate_credential_headers(
            provider.auth_headers(self.secret),
            frozenset(credential_header_names),
            public_headers,
            self.secret,
        )
        headers = httpx.Headers(public_headers)
        headers.update(auth_headers)
        url = self.spec.base_url + path
        request = self.client.build_request(
            method, url, headers=headers, content=content if body is not None else None
        )
        built_public_headers = self._preflight_request(
            request, method, url, content, public_headers, auth_headers
        )
        if adapter_code_digest(provider) != current_adapter_code_digest:
            raise ValueError("Adapter code changed before network dispatch")
        evidence = {
            "request_capture_version": CAPTURE_VERSION,
            "adapter_code_digest": current_adapter_code_digest,
            "request_body": body,
            "request_content_sha256": hashlib.sha256(content).hexdigest(),
            "request_content_bytes": len(content),
            "request_public_headers": public_headers,
            "request_public_headers_sha256": identity(public_headers),
            "request_httpx_headers": built_public_headers,
            "request_httpx_headers_sha256": identity(built_public_headers),
            "request_accept_encoding": "identity",
            "response_capture_version": "encoded_entity_v2",
            "credential_scope_id": self.spec.credential_scope_id,
            "auth_header_names": sorted(auth_headers),
            "base_url": self.spec.base_url,
            "path": path,
            "method": method,
            "response_headers": {},
            "response_body": None,
            "billing": "unknown",
        }
        status = None
        received = bytearray()
        decoded_received = bytearray()
        wire_available = True
        streaming = (
            method == "POST"
            and (body or {}).get("stream") is True
            and provider.name in STREAM_TYPES
        )
        # Streams honor the frozen limit too. Event framing makes them larger than a
        # plain answer, so a setup that streams long answers freezes a larger limit.
        byte_limit = self.max_response_bytes
        clock = None
        if streaming:
            clock = {
                "started_at_utc": datetime.now(UTC).isoformat(),
                "headers_ns": None,
                "chunks": [],
                "encoded_byte_limit": byte_limit,
            }
            evidence["stream_capture"] = clock
        send_tick = time.perf_counter_ns()
        try:
            with closing(
                self.client.send(request, stream=True, auth=None, follow_redirects=False)
            ) as response:
                status = response.status_code
                if clock is not None:
                    clock["headers_ns"] = time.perf_counter_ns() - send_tick
                evidence["response_headers"] = {
                    k: self._redact(v)
                    for k, v in response.headers.items()
                    if k.lower()
                    in {
                        "x-request-id",
                        "request-id",
                        "x-goog-request-id",
                        "content-type",
                        "retry-after",
                        "date",
                        "openai-processing-ms",
                        "openai-version",
                        "content-encoding",
                    }
                    or (
                        streaming and k.lower().startswith(("x-ratelimit-", "anthropic-ratelimit-"))
                    )
                }
                if response.is_stream_consumed:
                    # Injected clients can supply an already-decoded Response.
                    # Its encoded entity cannot be recovered or honestly hashed.
                    wire_available = False
                    evidence["response_capture_version"] = "preconsumed_decoded_v1"
                    try:
                        decoded_chunks = (response.content,)
                    except httpx.ResponseNotRead as error:
                        raise ValueError("Preconsumed decoded response is unavailable") from error
                else:
                    # iter_bytes() can allocate unbounded decompressed chunks.
                    # Capture the encoded entity, then decode with a hard output cap.
                    for chunk in response.iter_raw():
                        if len(received) + len(chunk) > byte_limit:
                            raise ValueError("Response exceeded frozen encoded byte limit")
                        received.extend(chunk)
                        if clock is not None and chunk:
                            clock["chunks"].append(
                                [len(received), time.perf_counter_ns() - send_tick]
                            )
                    evidence["wire_sha256"] = hashlib.sha256(received).hexdigest()
                    decoded_chunks = (
                        _decode_entity(
                            bytes(received),
                            response.headers.get("content-encoding", ""),
                            byte_limit,
                        ),
                    )
                for chunk in decoded_chunks:
                    if len(decoded_received) + len(chunk) > byte_limit:
                        raise ValueError("Response exceeded frozen decoded byte limit")
                    decoded_received.extend(chunk)
                evidence["decoded_body_sha256"] = hashlib.sha256(decoded_received).hexdigest()
                decoded = decoded_received.decode("utf-8", errors="strict")
                evidence["response_body"] = self._redact(decoded)
                if hidden_credential_echo(evidence["response_body"], self.secret):
                    # Redaction cannot remove an escaped or split credential, at any status.
                    evidence["response_body"] = None
                    evidence["error_type"] = "CredentialEcho"
                    evidence["error"] = "Provider response contained an escaped or split credential"
                elif self.secret and self.secret in decoded and 200 <= status < 300:
                    # Parsing the redacted text would change the model's answer. Persist
                    # redacted evidence, but leave delivery and discovery unresolved.
                    evidence["error_type"] = "CredentialEcho"
                    evidence["error"] = "Successful provider response contained the credential"
                elif streaming and self.secret and 200 <= status < 300:
                    self._reject_split_stream_credential(provider, evidence)
        except (httpx.HTTPError, ValueError) as exc:
            # Never replay a timeout: the server may already have generated and charged an answer.
            evidence["error_type"] = type(exc).__name__
            evidence["error"] = self._error_text(str(exc))
            evidence["partial_response_bytes"] = len(decoded_received)
            evidence["partial_wire_bytes"] = len(received) if wire_available else None
            encoding = evidence["response_headers"].get("content-encoding", "").strip().lower()
            if streaming and received and encoding in {"", "identity"}:
                partial = self._redact(received.decode("utf-8", "replace"))
                if hidden_credential_echo(partial, self.secret):
                    evidence["partial_stream_withheld"] = "CredentialEcho"
                else:
                    evidence["partial_stream_text"] = partial
        if clock is not None:
            clock["total_ns"] = time.perf_counter_ns() - send_tick
        evidence["latency_seconds"] = time.perf_counter() - started
        evidence["wire_bytes"] = len(received) if wire_available else None
        evidence["response_bytes"] = len(decoded_received)
        return status, evidence

    def _reject_split_stream_credential(self, provider: Adapter, evidence: dict) -> None:
        """Catch a credential the model echoed across several stream events.

        The raw-body check cannot see a secret split between deltas, and the
        fragments would survive redaction, so the whole stream is withheld.
        """
        try:
            projected = project_stream(provider.name, evidence, parse_provider_json).response
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
            return
        if contains_credential_value(projected, self.secret):
            evidence["response_body"] = None
            evidence["error_type"] = "CredentialEcho"
            evidence["error"] = "Successful streamed response contained the credential"

    def generate(self, request: PreparedRequest, adapter: Adapter) -> Delivery:
        prepared_digest = request.digest
        request = request.model_copy(deep=True)
        if request.digest != prepared_digest:
            raise ValueError("Prepared request changed while snapshotting for dispatch")
        if (
            request.adapter != self.spec.adapter
            or request.model != self.spec.model
            or adapter.name != self.spec.adapter
        ):
            raise ValueError("Transport and prepared request have different model identities")
        profile = self.spec.capability_profile
        if profile is not None:
            ModelSpec.model_validate_json(self.spec.model_dump_json())
        if request.capability_profile_digest != (profile.digest if profile else None):
            raise ValueError("Prepared request capability profile differs from transport")
        if profile is not None and request.path != profile.generation_path:
            raise ValueError("Prepared request capability generation path differs from transport")
        if request.public_headers is None:
            raise ValueError("Historical request has no frozen public headers for dispatch")
        if request.credential_header_names is None:
            raise ValueError(
                "Historical request has no frozen credential header names for dispatch"
            )
        if request.adapter_code_digest is None:
            raise ValueError("Historical request has no frozen adapter code for dispatch")
        public_headers = validate_frozen_public_headers(request.public_headers)
        if public_headers != freeze_public_headers(adapter.public_headers(self.spec)):
            raise ValueError("Adapter public headers differ from frozen request")
        expected_credential_names = freeze_credential_header_names(
            adapter.credential_header_names if self.spec.credential_env else frozenset()
        )
        if request.credential_header_names != expected_credential_names:
            raise ValueError("Adapter credential header names differ from frozen request")
        if request.adapter_code_digest != adapter_code_digest(adapter):
            raise ValueError("Adapter code differs from frozen request")
        status, evidence = self._exchange(
            "POST",
            request.path,
            request.body,
            adapter,
            public_headers,
            request.credential_header_names,
            request.adapter_code_digest,
        )
        if "error" in evidence:
            return Delivery("ambiguous", status, evidence)
        if status is not None and status >= 500:
            evidence["error"] = "Server error does not prove no generation occurred"
            return Delivery("ambiguous", status, evidence)
        if status is not None and status >= 400:
            return Delivery("rejected", status, evidence)
        if status is None or not 200 <= status < 300:
            evidence["error"] = "Unexpected HTTP status; redirects are not followed"
            return Delivery("ambiguous", status, evidence)
        try:
            generation, _ = parse_generation_response(adapter, evidence)
            # Validate the persisted representation while the HTTP capture is still available.
            lossless_canonical(generation.model_dump(mode="json"))
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError) as exc:
            evidence["error_type"] = type(exc).__name__
            evidence["error"] = self._error_text(str(exc))
            return Delivery("ambiguous", status, evidence)
        return Delivery("returned", status, evidence, generation)

    def discover(
        self, adapter: Adapter, *, expected_adapter_code_digest: str | None = None
    ) -> list[Observation]:
        if self.spec.capability_profile is not None:
            ModelSpec.model_validate_json(self.spec.model_dump_json())
        if adapter.name != self.spec.adapter:
            raise ValueError("Discovery adapter differs from frozen model identity")
        if (
            expected_adapter_code_digest is not None
            and adapter_code_digest(adapter) != expected_adapter_code_digest
        ):
            raise ValueError("Adapter code differs from frozen campaign")
        operations, public_headers, credential_header_names = prepared_discovery(self.spec, adapter)
        result = []
        for method, path, body in operations:
            status, evidence = self._exchange(
                method,
                path,
                body,
                adapter,
                public_headers,
                credential_header_names,
                expected_adapter_code_digest,
            )
            evidence["http_status"] = status
            evidence["observed_at"] = datetime.now(UTC).isoformat()
            raw = evidence["response_body"]
            if (
                self.spec.metadata_identity is not None
                and self.secret
                and type(raw) is str
                and (
                    hashlib.sha256(raw.encode()).hexdigest() != evidence["decoded_body_sha256"]
                    or _escaped_json_contains_credential(raw, self.secret)
                )
            ):
                _omit_metadata_credential(evidence)
            try:
                if status != 200 or "error" in evidence:
                    raise ValueError(f"Discovery unavailable (HTTP {status})")
                value = parse_provider_json(evidence["response_body"])
                canonical(value)  # Reject non-finite values before they enter durable evidence.
                if self.spec.metadata_identity is not None and contains_credential_value(
                    value, self.secret
                ):
                    # JSON escapes can mask a credential from the raw text check.
                    _omit_metadata_credential(evidence)
                    raise ValueError(evidence["error"])
                result.append(
                    Observation(name=path, status="observed", value=value, evidence=evidence)
                )
            except (ValueError, TypeError, RecursionError) as exc:
                detail = str(exc)
                if (
                    self.spec.metadata_identity is not None
                    and self.secret
                    and self.secret in detail
                ):
                    _omit_metadata_credential(evidence)
                    detail = evidence["error"]
                result.append(
                    Observation(
                        name=path,
                        status="error",
                        detail=self._error_text(detail),
                        evidence=evidence,
                    )
                )
        if not result:
            result.append(
                Observation(
                    name="model_metadata",
                    status="unavailable",
                    detail="This adapter has no discovery endpoint",
                    evidence={"adapter_code_digest": adapter_code_digest(adapter)},
                )
            )
        return result
