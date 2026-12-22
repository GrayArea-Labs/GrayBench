"""Replayable bindings from a paired batch roster to a provider job."""

import json
import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from typing import Literal, NamedTuple
from urllib.parse import quote

from pydantic import Field, JsonValue

from graybench.batch_plan import BatchRoster, batch_payload, build_batch_roster
from graybench.contracts import (
    ANTHROPIC_BATCH_ROUTE,
    BATCH_MODEL_METADATA,
    MAX_BATCH_RECEIPT_BYTES,
    OPENAI_BATCH_PATHS,
    OPENAI_RESPONSES_BATCH_ROUTE,
    BatchProtocol,
    Contract,
    PreparedRequest,
    lossless_canonical,
    lossless_identity,
    reject_model_credential,
)
from graybench.identity import canonical, identity
from graybench.request_evidence import CAPTURE_VERSION, client_built_headers_match
from graybench.response_evidence import verify_response_capture
from graybench.transport import parse_provider_json

ANTHROPIC_BATCH_OUTCOMES = ("succeeded", "errored", "canceled", "expired")

BATCH_TABLES = (
    "batch_registrations",
    "batch_job_steps",
    "batch_creation_captures",
    "batch_recovery_reads",
    "batch_model_observations",
    "batch_pair_commitments",
    "batch_pair_readiness",
    "batch_input_steps",
    "batch_polls",
    "batch_result_reads",
    "batch_result_imports",
    "batch_judgment_steps",
    "batch_control_claims",
    "batch_control_receipts",
)
BATCH_EVENTS = {
    "batch_registered",
    "batch_creation_claimed",
    "batch_creation_accepted",
    "batch_creation_captured",
    "batch_recovery_read",
    "batch_model_observed",
    "batch_pair_committed",
    "batch_pair_ready",
    "batch_input_step",
    "batch_polled",
    "batch_result_read",
    "batch_results_imported",
    "batch_judgment_claimed",
    "batch_judgment_recorded",
    "batch_control_claimed",
    "batch_control_receipt",
}


class BatchRegistration(Contract):
    protocol: BatchProtocol
    roster: BatchRoster
    requests: dict[str, PreparedRequest]
    control_context: dict[str, JsonValue] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    peer_run_id: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{32}$", exclude_if=lambda value: value is None
    )

    def verify_roster(self) -> None:
        expected = build_batch_roster(self.protocol, self.requests, run_id=self.roster.run_id)
        if self.roster != expected:
            raise ValueError("Batch registration differs from the frozen roster")
        if self.peer_run_id is not None and (
            self.peer_run_id == self.roster.run_id
            or self.control_context is None
            or self.protocol.generation.model_metadata_policy != BATCH_MODEL_METADATA
        ):
            raise ValueError("Paired registration requires a distinct peer and judge safeguards")
        if self.protocol.generation.model_metadata_policy is not None:
            from graybench.batch_metadata import batch_metadata_path

            for shard in self.roster.shards:
                batch_metadata_path(self, shard.index)
        snapshot_bound = self.protocol.evaluation.ibm_snapshot_digest is not None
        if snapshot_bound and self.control_context is None:
            raise ValueError("Snapshot batches require a frozen control context")
        if self.control_context is not None:
            from graybench.batch_controls import BatchControlProgress

            BatchControlProgress(self)

    def shard(self, index):
        if type(index) is not int or not 0 <= index < len(self.roster.shards):
            raise ValueError("Unknown batch shard")
        return self.roster.shards[index]


class BatchCreateRequest(NamedTuple):
    path: str
    body: bytes


class BatchCreationClaim(Contract):
    path: str
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body_bytes: int = Field(gt=0)
    input_file_id: str | None
    file_read_sha256: str | None


class BatchAcceptance(Contract):
    method: Literal["POST", "GET"]
    path: str
    http_status: int = Field(ge=200, lt=300)
    body: str = Field(min_length=1, max_length=MAX_BATCH_RECEIPT_BYTES)


def bind_creation(
    registration: BatchRegistration,
    index: int,
    *,
    input_file_id: str | None,
    file_read_sha256: str | None,
) -> tuple[BatchCreateRequest, BatchCreationClaim]:
    shard = registration.shard(index)
    protocol = registration.protocol
    route = protocol.generation.route
    if route in OPENAI_BATCH_PATHS:
        if (
            not isinstance(input_file_id, str)
            or not re.fullmatch(r"file-[A-Za-z0-9_-]{1,200}", input_file_id)
            or file_read_sha256 != shard.input_sha256
        ):
            raise ValueError("OpenAI creation requires a verified uploaded file")
        path = "/batches"
        body = canonical(
            {
                "completion_window": "24h",
                "endpoint": "/v1" + OPENAI_BATCH_PATHS[route],
                "input_file_id": input_file_id,
                "metadata": {"graybench_job": shard.name, "input_sha256": shard.input_sha256},
            }
        )
    else:
        if input_file_id is not None or file_read_sha256 is not None:
            raise ValueError("Inline batch submissions use the frozen input body")
        if route == ANTHROPIC_BATCH_ROUTE:
            path = "/messages/batches"
        else:
            model_name = quote(protocol.evaluation.model.model.removeprefix("models/"), safe="")
            path = f"/models/{model_name}:batchGenerateContent"
        body = batch_payload(
            protocol, registration.roster, registration.requests, shard_index=index
        )
    return (
        BatchCreateRequest(path, body),
        BatchCreationClaim(
            path=path,
            body_bytes=len(body),
            body_sha256=sha256(body).hexdigest(),
            input_file_id=input_file_id,
            file_read_sha256=file_read_sha256,
        ),
    )


def poll_path(registration: BatchRegistration, job_id: str) -> str:
    route = registration.protocol.generation.route
    if route == ANTHROPIC_BATCH_ROUTE:
        pattern, prefix = r"msgbatch_[A-Za-z0-9_-]{1,200}", "/messages/batches/"
    elif route in OPENAI_BATCH_PATHS:
        pattern, prefix = r"batch_[A-Za-z0-9_-]{1,200}", "/batches/"
    else:
        pattern, prefix = r"batches/[A-Za-z0-9_-]{1,200}", "/"
    if type(job_id) is not str or not re.fullmatch(pattern, job_id):
        raise ValueError("Malformed provider batch ID")
    return prefix + job_id


def bound_batch_id(
    registration: BatchRegistration,
    index: int,
    claim: BatchCreationClaim,
    acceptance: BatchAcceptance,
) -> str:
    """Validate a direct POST acknowledgment or a recovered job GET."""
    return _bound_batch_document(registration, index, claim, acceptance)[0]


def _gemini_job_id(registration, index, document):
    job_id, metadata = document.get("name"), document.get("metadata")
    model = registration.protocol.evaluation.model.model.removeprefix("models/")
    if type(metadata) is not dict or (
        metadata.get("name") != job_id
        or metadata.get("displayName") != registration.shard(index).name
        or metadata.get("model") != f"models/{model}"
    ):
        raise ValueError("Gemini receipt does not match the frozen batch")
    return job_id


def inspect_retained_gemini_document(registration, index, job_id, document):
    """Check the accepted job and result shape without asserting a wire capture."""
    if registration.protocol.generation.route != "gemini-inline-v1":
        raise ValueError("Retained inline results require the Gemini inline batch route")
    if type(document) is not dict or _gemini_job_id(registration, index, document) != job_id:
        raise ValueError("Retained Gemini results differ from the accepted batch")
    return _observe_batch_status(registration, index, document)


def _bound_batch_document(registration, index, claim, acceptance) -> tuple[str, dict]:
    raw = acceptance.body.encode("utf-8")
    if len(raw) > MAX_BATCH_RECEIPT_BYTES:
        raise ValueError("Provider receipt exceeds the batch limit")
    model_spec = registration.protocol.evaluation.model
    reject_model_credential(model_spec, acceptance.body, "batch receipt")
    try:
        value = parse_provider_json(acceptance.body)
    except (ValueError, RecursionError):
        raise ValueError("Invalid batch receipt JSON") from None
    reject_model_credential(model_spec, value, "batch receipt")
    if type(value) is not dict:
        raise ValueError("Invalid batch receipt")
    shard = registration.shard(index)
    protocol = registration.protocol
    route = protocol.generation.route
    metadata = value.get("metadata")
    if route == ANTHROPIC_BATCH_ROUTE:
        job_id = value.get("id")
        if value.get("type") != "message_batch":
            raise ValueError("Invalid Anthropic batch type")
        counts = _anthropic_batch_counts(value)
        if sum(counts.values()) != len(shard.items):
            raise ValueError("Anthropic job count differs from the frozen shard")
        _anthropic_batch_state(registration, value, counts)
    elif type(metadata) is not dict:
        raise ValueError("Invalid batch receipt")
    elif route in OPENAI_BATCH_PATHS:
        job_id = value.get("id")
        if (
            value.get("object") != "batch"
            or value.get("input_file_id") != claim.input_file_id
            or value.get("endpoint") != "/v1" + OPENAI_BATCH_PATHS[route]
            or value.get("completion_window") != "24h"
            or metadata.get("graybench_job") != shard.name
            or metadata.get("input_sha256") != shard.input_sha256
        ):
            raise ValueError("OpenAI receipt does not match the frozen batch")
    else:
        job_id = _gemini_job_id(registration, index, value)
    status_path = poll_path(registration, job_id)
    expected_path = claim.path if acceptance.method == "POST" else status_path
    if acceptance.path != expected_path:
        raise ValueError("Provider receipt path does not match the frozen batch")
    return job_id, value


class BatchRead(Contract):
    http_status: int | None = Field(ge=100, le=599)
    evidence: dict[str, JsonValue]


class AnthropicRecoveryRead(Contract):
    job: BatchRead
    results: BatchRead | None


class BatchPollObservation(Contract):
    kind: Literal["observed", "transport_error", "http_error", "invalid_receipt"]
    http_status: int | None
    error_type: str | None = None
    provider_state: str | None = None
    terminal: bool = False
    result_digest: str | None = None
    output_file_id: str | None = None
    error_file_id: str | None = None
    result_path: str | None = Field(default=None, exclude_if=lambda value: value is None)
    counts_disagree: bool = Field(default=False, exclude_if=lambda value: not value)


def terminal_poll_groups(polls):
    groups = {}
    for receipt, observation in polls:
        # Claude archives can lose their result URL while keeping the same final counts.
        key = (
            observation.result_digest
            if observation.provider_state == "ended"
            else observation.digest
        )
        group = groups.setdefault(key, [])
        if group and observation.result_path is not None and group[0][1].result_path is None:
            group.insert(0, (receipt, observation))
        else:
            group.append((receipt, observation))
    return groups


def verify_batch_read(
    registration: BatchRegistration,
    index: int,
    path: str,
    captured: BatchRead,
    *,
    response_limit: int | None = None,
    read_adapter_digest: str | None = None,
) -> str | None:
    """Check the HTTP binding and return a complete decoded response if captured."""
    return _verify_batch_exchange(
        registration,
        index,
        "GET",
        path,
        None,
        captured,
        response_limit=response_limit,
        read_adapter_digest=read_adapter_digest,
    )


def inspect_batch_creation_capture(
    registration: BatchRegistration,
    index: int,
    claim: BatchCreationClaim,
    captured: BatchRead,
) -> tuple[BatchAcceptance, str] | None:
    create, expected = bind_creation(
        registration,
        index,
        input_file_id=claim.input_file_id,
        file_read_sha256=claim.file_read_sha256,
    )
    if claim != expected:
        raise ValueError("Batch creation evidence differs from its committed claim")
    body = parse_provider_json(create.body.decode("utf-8"))
    response = _verify_batch_exchange(registration, index, "POST", create.path, body, captured)
    return _bound_http_acceptance(
        registration, index, claim, "POST", create.path, captured, response
    )


def inspect_batch_recovery(registration, index, claim, job_id, captured):
    """Validate one authenticated read of an independently identified job."""
    anthropic = registration.protocol.generation.route == ANTHROPIC_BATCH_ROUTE
    if anthropic != isinstance(captured, AnthropicRecoveryRead):
        raise ValueError("Batch recovery evidence differs from its provider route")
    job_read = captured.job if anthropic else captured
    path = poll_path(registration, job_id)
    response = verify_batch_read(registration, index, path, job_read)
    if (
        not registration.protocol.evaluation.model.credential_env
        or not job_read.evidence["auth_header_names"]
    ):
        raise ValueError("Batch recovery requires the frozen credential")
    observed = _bound_http_acceptance(registration, index, claim, "GET", path, job_read, response)
    if anthropic:
        status = inspect_batch_poll(registration, index, claim, job_id, job_read)
        result_path = status.result_path
        if (captured.results is None) != (result_path is None):
            raise ValueError("Anthropic recovery file capture differs from its terminal job")
        if captured.results is None:
            return None
        raw = verify_batch_read(registration, index, result_path, captured.results)
        if (
            captured.results.http_status != 200
            or raw is None
            or "error" in captured.results.evidence
        ):
            return None
        rows = list(batch_jsonl_rows(raw))
        try:
            for row in rows:
                lossless_canonical(row)
        except (ValueError, RecursionError):
            return None
        keys = [row.get("custom_id") for row in rows if type(row) is dict]
        shard = registration.shard(index)
        if (
            len(rows) != len(shard.items)
            or len(keys) != len(rows)
            or not all(type(key) is str for key in keys)
            or set(keys) != {item.key for item in shard.items}
            or not anthropic_outcomes_match(
                parse_provider_json(response), Counter(anthropic_row_outcome(row) for row in rows)
            )
        ):
            return None
    return observed


def _bound_http_acceptance(registration, index, claim, method, path, captured, response):
    status = captured.http_status
    if (
        status is None
        or not 200 <= status < 300
        or response is None
        or "error" in captured.evidence
    ):
        return None
    try:
        acceptance = BatchAcceptance(method=method, path=path, http_status=status, body=response)
        job_id = bound_batch_id(registration, index, claim, acceptance)
    except ValueError:
        return None
    return acceptance, job_id


def _verify_batch_exchange(
    registration,
    index,
    method,
    path,
    body,
    captured,
    *,
    upload=None,
    response_limit=None,
    read_adapter_digest=None,
) -> str | None:
    evidence = captured.evidence
    shard = registration.shard(index)
    request = registration.requests[shard.items[0].task_key]
    model = registration.protocol.evaluation.model
    public_headers = request.public_headers
    content = b"" if body is None else canonical(body)
    if upload is not None and public_headers is not None:
        body, content = upload.descriptor, upload.content
        public_headers = {**public_headers, "content-type": upload.content_type}
    expected = {
        "request_capture_version": CAPTURE_VERSION,
        "method": method,
        "path": path,
        "request_body": body,
        "request_content_sha256": sha256(content).hexdigest(),
        "request_content_bytes": len(content),
        "auth_header_names": list(request.credential_header_names or ()),
        "base_url": model.base_url,
        "credential_scope_id": model.credential_scope_id,
        "adapter_code_digest": (
            request.adapter_code_digest if read_adapter_digest is None else read_adapter_digest
        ),
    }
    if (
        any(
            key not in evidence or canonical(evidence[key]) != canonical(value)
            for key, value in expected.items()
        )
        or public_headers is None
        or not client_built_headers_match(
            model.base_url, method, public_headers, len(content), evidence
        )
    ):
        raise ValueError("Batch HTTP evidence differs from the frozen request")
    reject_model_credential(model, evidence, "batch HTTP capture")
    error_type = evidence.get("error_type")
    redacted = error_type == "CredentialEcho"
    status = captured.http_status
    raw = verify_response_capture(
        evidence,
        complete=evidence.get("response_body") is not None or redacted,
        label="Batch HTTP capture",
    )
    if response_limit is None:
        response_limit = registration.protocol.generation.max_response_bytes
    if any(
        evidence[key] is not None and evidence[key] > response_limit
        for key in ("response_bytes", "wire_bytes")
    ):
        raise ValueError("Captured batch response exceeded its frozen response limit")
    if "error" in evidence:
        if type(evidence["error"]) is not str or type(error_type) is not str:
            raise ValueError("Malformed batch transport failure")
    elif status is None or raw is None or "error_type" in evidence:
        raise ValueError("Missing batch response or transport failure")
    return raw


def inspect_batch_poll(
    registration: BatchRegistration,
    index: int,
    claim: BatchCreationClaim,
    job_id: str,
    captured: BatchRead,
) -> BatchPollObservation:
    """Replay the exact read and recognize a terminal result at the stored identity."""
    path = poll_path(registration, job_id)
    raw = verify_batch_read(registration, index, path, captured)
    status = captured.http_status
    if "error" in captured.evidence:
        return BatchPollObservation(
            kind="transport_error", http_status=status, error_type=captured.evidence["error_type"]
        )
    if status != 200:
        return BatchPollObservation(kind="http_error", http_status=status)

    try:
        acceptance = BatchAcceptance(method="GET", path=path, http_status=status, body=raw)
        returned_id, document = _bound_batch_document(registration, index, claim, acceptance)
        if returned_id != job_id:
            raise ValueError("Batch poll returned a different job")
        return _observe_batch_status(registration, index, document)
    except ValueError:
        return BatchPollObservation(kind="invalid_receipt", http_status=status)


def gemini_inline_rows(document: dict) -> list[dict]:
    result = document.get("response")
    if document.get("error") is not None or type(result) is not dict:
        raise ValueError("Gemini success lacks inline results")
    rows = result.get("inlinedResponses")
    if type(rows) is dict:
        rows = rows.get("inlinedResponses")
    if type(rows) is not list or not all(type(row) is dict for row in rows):
        raise ValueError("Gemini success lacks inline results")
    return rows


def gemini_counts_disagree(document, rows, planned):
    metadata = document["metadata"]
    if "batchStats" not in metadata:
        return False
    stats = metadata["batchStats"]
    if type(stats) is not dict:
        raise ValueError("Gemini batch statistics must be an object")
    expected = {
        "requestCount": planned,
        "successfulRequestCount": sum(
            row.get("error") is None and type(row.get("response")) is dict for row in rows
        ),
        "failedRequestCount": sum(
            type(row.get("error")) is dict and row.get("response") is None for row in rows
        ),
        "pendingRequestCount": 0,
    }
    observed = {}
    for field in expected:
        value = stats.get(field, 0)
        if type(value) is str and re.fullmatch(r"[0-9]{1,19}", value):
            value = int(value)
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("Invalid Gemini batch statistic: " + field)
        observed[field] = value
    return observed != expected


def result_file_paths(observation: BatchPollObservation) -> dict[str, str]:
    if not observation.terminal:
        raise ValueError("Batch result files require a terminal observation")
    if observation.result_path is not None:
        return {"output": observation.result_path}
    return {
        role: f"/files/{file_id}/content"
        for role, file_id in (
            ("output", observation.output_file_id),
            ("error", observation.error_file_id),
        )
        if file_id is not None
    }


def batch_jsonl_rows(raw: str):
    lines = raw.split("\n")
    if lines[-1] == "":
        lines.pop()
    for line in lines:
        try:
            yield parse_provider_json(line)
        except (ValueError, RecursionError):
            yield None


def anthropic_row_outcome(row):
    result = row.get("result") if type(row) is dict else None
    if type(result) is not dict:
        return None
    outcome = result.get("type")
    message, error = result.get("message"), result.get("error")
    if outcome == "succeeded" and type(message) is dict and error is None:
        return outcome
    if outcome == "errored" and message is None and type(error) is dict:
        return outcome
    if outcome in ("canceled", "expired") and message is None and error is None:
        return outcome
    return None


def anthropic_outcomes_match(document, outcomes):
    counts = _anthropic_batch_counts(document)
    return not outcomes[None] and all(
        outcomes[state] == counts[state] for state in ANTHROPIC_BATCH_OUTCOMES
    )


def _anthropic_batch_counts(document):
    counts = document.get("request_counts")
    if (
        type(counts) is not dict
        or set(counts) != {"processing", *ANTHROPIC_BATCH_OUTCOMES}
        or any(type(value) is not int or value < 0 for value in counts.values())
    ):
        raise ValueError("Invalid Anthropic batch counts")
    return counts


def _anthropic_batch_state(registration, document, counts):
    state = document.get("processing_status")
    if state not in ("in_progress", "canceling", "ended"):
        raise ValueError("Unknown Anthropic batch state")
    terminal = state == "ended"
    pointer = document.get("results_url")
    archived_at = document.get("archived_at")
    archived = archived_at is not None
    if archived:
        try:
            archive_time = datetime.fromisoformat(archived_at)
            if not terminal or archive_time.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("Invalid Anthropic archive timestamp") from None
    path = poll_path(registration, document.get("id")) + "/results"
    expected_url = registration.protocol.evaluation.model.base_url + path
    if (
        counts["processing"] != (0 if terminal else sum(counts.values()))
        or (terminal and not archived and pointer is None)
        or (pointer is not None and (not terminal or pointer != expected_url))
    ):
        raise ValueError("Anthropic batch status or result path differs from its job")
    return BatchPollObservation(
        kind="observed",
        http_status=200,
        provider_state=state,
        terminal=terminal,
        result_digest=identity(counts) if terminal else None,
        result_path=path if pointer is not None and not archived else None,
    )


def _observe_batch_status(
    registration: BatchRegistration, index: int, document: dict
) -> BatchPollObservation:
    route = registration.protocol.generation.route
    if route == ANTHROPIC_BATCH_ROUTE:
        return _anthropic_batch_state(registration, document, _anthropic_batch_counts(document))
    if route == "gemini-inline-v1":
        state = document["metadata"].get("state")
        pending = ("BATCH_STATE_PENDING", "BATCH_STATE_RUNNING")
        terminal_states = (
            "BATCH_STATE_SUCCEEDED",
            "BATCH_STATE_FAILED",
            "BATCH_STATE_CANCELLED",
            "BATCH_STATE_EXPIRED",
        )
        if state not in (*pending, *terminal_states):
            raise ValueError("Unknown Gemini batch state")
        terminal = state in terminal_states
        if document.get("done", False) is not terminal:
            raise ValueError("Gemini operation does not agree with its batch state")
        result_digest = None
        counts_disagree = False
        if state == "BATCH_STATE_SUCCEEDED":
            rows = gemini_inline_rows(document)
            result_digest = identity(sorted(lossless_identity(row) for row in rows))
            if registration.protocol.generation.gemini_terminal_count_policy is not None:
                counts_disagree = gemini_counts_disagree(
                    document, rows, len(registration.shard(index).items)
                )
        return BatchPollObservation(
            kind="observed",
            http_status=200,
            provider_state=state,
            terminal=terminal,
            result_digest=result_digest,
            counts_disagree=counts_disagree,
        )

    state = document.get("status")
    pending = ("validating", "in_progress", "finalizing", "cancelling")
    terminal_states = ("completed", "failed", "expired", "cancelled")
    if state not in (*pending, *terminal_states):
        raise ValueError("Unknown OpenAI batch state")
    output, errors = document.get("output_file_id"), document.get("error_file_id")
    for pointer in (output, errors):
        if pointer is not None and (
            type(pointer) is not str or not re.fullmatch(r"file-[A-Za-z0-9_-]{1,200}", pointer)
        ):
            raise ValueError("Invalid OpenAI batch result file ID")
    if output == errors and output is not None:
        raise ValueError("OpenAI output and error files have the same ID")
    if state == "completed" and output is None and errors is None:
        raise ValueError("OpenAI completed batch lacks result files")
    terminal = state in terminal_states
    return BatchPollObservation(
        kind="observed",
        http_status=200,
        provider_state=state,
        terminal=terminal,
        result_digest=identity([output, errors]) if terminal else None,
        output_file_id=output,
        error_file_id=errors,
    )


class BatchReplay:
    """Check lifecycle order when the shared ledger replays its event chain."""

    def __init__(self, db):
        self.db = db
        self.registrations = {}
        self.claims = {}
        self.creation_captures = {}
        self.recovery_reads = {}
        self.anthropic_recovery_results = {}
        self.model_metadata = {}
        self.pair_commitments = {}
        self.pair_ready = set()
        self.openai_inputs = {}
        self.accepted = {}
        self.job_ids = set()
        self.poll_counts = {}
        self.terminal_polls = {}
        self.result_read_counts = {}
        self.result_reads = {}
        self.imports = {}
        self.grading_claims = {}
        self.graded = set()
        self.unresolved_verdicts = set()
        self.controls = {}
        self.new_result_evidence = set()

    def _artifact(self, content):
        artifact = self.db.execute(
            "SELECT content FROM blobs WHERE digest=?", (content,)
        ).fetchone()
        if artifact is None:
            raise ValueError("Missing batch artifact")
        return artifact[0]

    def _terminal_groups(self, key):
        return terminal_poll_groups(
            (receipt, observation)
            for (scope, receipt), observation in self.terminal_polls.items()
            if scope == key
        )

    def _require_anthropic_recovery_projections(self, key, captures, terminal_groups):
        receipts = {
            receipt: group[:1] if len(terminal_groups) == 1 else group
            for group in terminal_groups.values()
            for receipt, _ in group
        }
        for job_receipt, output_receipt in captures:
            compatible = receipts.get(job_receipt)
            if compatible is None or (
                output_receipt is not None
                and not any(
                    ("output", output_receipt) in self.result_reads.get((key, receipt), ())
                    for receipt, _ in compatible
                )
            ):
                raise ValueError("Missing recorded Anthropic recovery projection")

    def verify_recovery_projections(self):
        for (key, job_id), captures in self.anthropic_recovery_results.items():
            if self.accepted.get(key) == job_id and self._observed_jobs(key) == {job_id}:
                self._require_anthropic_recovery_projections(
                    key, captures, self._terminal_groups(key)
                )

    def _replay_import(self, run_id, registration):
        from graybench.batch_results import (
            choose_result_files,
            completed_batch_import,
            reconcile_batch,
        )

        def reconciled(shard):
            key = (run_id, shard.index)
            if key in self.openai_inputs and self.openai_inputs[key].conflict:
                raise ValueError("Batch import follows conflicting uploaded input evidence")
            if self._observed_jobs(key) != {self.accepted.get(key)}:
                raise ValueError("Batch import follows conflicting job identities")
            terminal_groups = self._terminal_groups(key)
            if len(terminal_groups) != 1:
                raise ValueError("Batch import lacks a consistent terminal response")
            receipt, observation = next(iter(terminal_groups.values()))[0]
            terminal = BatchRead.model_validate_json(self._artifact(receipt))
            recorded_reads = self.result_reads.get((key, receipt), ())
            self._require_anthropic_recovery_projections(
                key,
                self.anthropic_recovery_results.get((key, self.accepted.get(key)), ()),
                terminal_groups,
            )
            reads = (
                (role, BatchRead.model_validate_json(self._artifact(content)))
                for role, content in recorded_reads
            )
            files, conflicts = choose_result_files(result_file_paths(observation), reads)
            return reconcile_batch(
                registration, shard.index, terminal, observation, files, conflicts
            )

        return completed_batch_import(registration, map(reconciled, registration.roster.shards))

    def _observed_jobs(self, key):
        jobs = {self.accepted[key]} if key in self.accepted else set()
        if posted := self.creation_captures.get(key):
            jobs.add(posted[1])
        jobs.update(receipt[1] for receipt in self.recovery_reads.get(key, ()) if receipt)
        return jobs

    def _record_judgment(self, run_id, kind, row, registration):
        from graybench.batch_grading_evidence import (
            BatchJudgmentClaim,
            BatchJudgmentResult,
            judgment_claim,
            verify_batch_judgment,
        )

        imported = self.imports.get(run_id)
        if imported is None:
            raise ValueError("Batch judgment precedes the complete result import")
        item_key = row["item_key"]
        selected = next(
            (
                (shard.shard_index, slot)
                for shard in imported.shards
                for slot in shard.items
                if slot.item.key == item_key
            ),
            None,
        )
        if selected is None:
            raise ValueError("Batch judgment names an unscheduled slot")
        index, slot = selected
        scope = (run_id, item_key)
        payload = self._artifact(row["content"])
        protocol = registration.protocol.evaluation
        if kind == "batch_judgment_claimed":
            if scope in self.grading_claims:
                raise ValueError("Duplicate batch judgment claim")
            if (run_id, index) in self.new_result_evidence:
                if self._replay_import(run_id, registration) != imported:
                    raise ValueError("Batch judgment follows conflicting result evidence")
            actual = BatchJudgmentClaim.model_validate_json(payload)
            if actual != judgment_claim(protocol, imported, slot) or row["outcome"] is not None:
                raise ValueError("Batch judgment claim differs from its admitted generation")
            self.grading_claims[scope] = actual
            return
        if scope not in self.grading_claims or scope in self.graded:
            raise ValueError("Batch verdict lacks its unique prior judgment claim")
        result = BatchJudgmentResult.model_validate_json(payload)
        if result.outcome != row["outcome"]:
            raise ValueError("Batch recorded outcome differs from its judgment evidence")
        verify_batch_judgment(protocol, slot, self.grading_claims[scope], result)
        reject_model_credential(protocol.model, result.model_dump(mode="json"), "batch judgment")
        self.graded.add(scope)
        if result.outcome in {"unsupported", "infrastructure_error"}:
            self.unresolved_verdicts.add(run_id)

    def _record_control(self, run_id, registration, row, *, claimed):
        from graybench.campaign_sentinel import SENTINEL_CLAIMED

        if run_id not in self.controls:
            raise ValueError("Batch controls lack a frozen context")
        progress = self.controls[run_id]
        phase, index = row["phase"], row["case_index"]
        if phase == "before" and (
            any(scope[0] == run_id for scope in self.claims)
            or any(scope[0] == run_id for scope in self.openai_inputs)
        ):
            raise ValueError("Before controls must precede batch dispatch")
        if (
            phase == "after"
            and index == 0
            and (claimed or progress.plan.method != SENTINEL_CLAIMED)
            and (
                run_id not in self.imports
                or run_id in self.unresolved_verdicts
                or sum(scope[0] == run_id for scope in self.graded)
                != len(progress.protocol.task_keys) * progress.protocol.repeats
                or self._replay_import(run_id, registration) != self.imports[run_id]
            )
        ):
            raise ValueError("After controls require every planned batch judgment")
        step = progress.claim if claimed else progress.record
        step(phase, index, json.loads(self._artifact(row["content"])))

    def record(self, event, records):
        run_id = event["run_id"]
        kind = event["kind"]
        if kind == "batch_registered":
            record = records["batch_registrations"][0]
            registration = BatchRegistration.model_validate_json(self._artifact(record["content"]))
            if run_id in self.registrations or run_id != registration.roster.run_id:
                raise ValueError("Invalid batch registration order or identity")
            registration.verify_roster()
            self.registrations[run_id] = registration
            if registration.control_context is not None:
                from graybench.batch_controls import BatchControlProgress

                self.controls[run_id] = BatchControlProgress(registration)
            return

        registration = self.registrations.get(run_id)
        if registration is None:
            raise ValueError("Batch step precedes roster registration")
        if kind == "batch_pair_committed":
            from graybench.batch_pair import verify_pair_commitment

            if (
                run_id in self.pair_commitments
                or any(scope[0] == run_id for scope in self.claims)
                or any(scope[0] == run_id for scope in self.openai_inputs)
            ):
                raise ValueError("A batch pair commitment must be unique and precede dispatch")
            row = records["batch_pair_commitments"][0]
            commitment = verify_pair_commitment(
                registration, json.loads(self._artifact(row["content"]))
            )
            self.pair_commitments[run_id] = (commitment, identity(row))
            return
        if kind == "batch_pair_ready":
            from graybench.batch_pair import verify_pair_readiness

            if run_id not in self.pair_commitments or run_id in self.pair_ready:
                raise ValueError("Batch pair readiness requires its unique prior commitment")
            row = records["batch_pair_readiness"][0]
            verify_pair_readiness(
                *self.pair_commitments[run_id], json.loads(self._artifact(row["content"]))
            )
            self.pair_ready.add(run_id)
            return
        if kind in {"batch_control_claimed", "batch_control_receipt"}:
            claimed = kind == "batch_control_claimed"
            table = "batch_control_claims" if claimed else "batch_control_receipts"
            self._record_control(run_id, registration, records[table][0], claimed=claimed)
            return
        if kind == "batch_results_imported":
            row = records["batch_result_imports"][0]
            observed = self._replay_import(run_id, registration)
            if run_id in self.imports or observed.digest != row["content"]:
                raise ValueError(
                    "Batch import disagrees with saved results or was already recorded"
                )
            self.imports[run_id] = observed
            return
        if kind in {"batch_judgment_claimed", "batch_judgment_recorded"}:
            self._record_judgment(run_id, kind, records["batch_judgment_steps"][0], registration)
            return

        index = event["shard_index"]
        key = (run_id, index)
        if kind == "batch_model_observed":
            from graybench.batch_metadata import BatchMetadataProgress

            row = records["batch_model_observations"][0]
            phase, terminal = row["phase"], row["terminal_receipt"]
            if phase == "before" and key in self.claims:
                raise ValueError("Before model metadata must precede batch creation")
            if phase == "after" and (key, terminal) not in self.terminal_polls:
                raise ValueError("After model metadata lacks a prior terminal receipt")
            progress = self.model_metadata.get(key)
            if progress is None:
                progress = self.model_metadata[key] = BatchMetadataProgress(registration, index)
            progress.read(
                phase,
                row["ordinal"],
                json.loads(self._artifact(row["content"])),
                row["identity_digest"],
                terminal,
            )
            return
        if kind == "batch_input_step":
            from graybench.batch_input import OpenAIInputProgress

            if registration.protocol.generation.route not in OPENAI_BATCH_PATHS:
                raise ValueError("OpenAI input evidence requires an OpenAI roster")
            progress = self.openai_inputs.get(key)
            if progress is None:
                if key in self.claims:
                    raise ValueError("OpenAI upload must precede the generation claim")
                if (
                    registration.peer_run_id is not None or run_id in self.pair_commitments
                ) and run_id not in self.pair_ready:
                    raise ValueError("Paired upload requires both batch pair commitments")
                if run_id in self.controls:
                    self.controls[run_id].require_before()
                progress = self.openai_inputs[key] = OpenAIInputProgress(registration, index)
            row = records["batch_input_steps"][0]
            progress.record(
                row["ordinal"], row["stage"], json.loads(self._artifact(row["content"]))
            )
            if run_id in self.imports:
                self.new_result_evidence.add(key)
            return
        if kind == "batch_creation_captured":
            if key not in self.claims or key in self.creation_captures:
                raise ValueError("Batch creation capture lacks a unique prior claim")
            row = records["batch_creation_captures"][0]
            if registration.protocol.generation.route in OPENAI_BATCH_PATHS:
                if key not in self.openai_inputs:
                    raise ValueError("OpenAI creation capture requires recorded input evidence")
            capture = BatchRead.model_validate_json(self._artifact(row["content"]))
            observed = inspect_batch_creation_capture(
                registration, index, self.claims[key], capture
            )
            job_id = observed[1] if observed else None
            if job_id != row["provider_job_id"]:
                raise ValueError("Batch captured job ID differs from the HTTP receipt")
            self.creation_captures[key] = observed
            if run_id in self.imports:
                self.new_result_evidence.add(key)
            return
        if kind == "batch_recovery_read":
            if key not in self.claims:
                raise ValueError("Batch recovery requires a prior creation claim")
            if (
                registration.protocol.generation.route in OPENAI_BATCH_PATHS
                and key not in self.openai_inputs
            ):
                raise ValueError("OpenAI recovery requires recorded input evidence")
            row = records["batch_recovery_reads"][0]
            captures = self.recovery_reads.setdefault(key, [])
            if row["ordinal"] != len(captures) + 1:
                raise ValueError("Batch recovery ordinals disagree with event order")
            capture_type = (
                AnthropicRecoveryRead
                if registration.protocol.generation.route == ANTHROPIC_BATCH_ROUTE
                else BatchRead
            )
            capture = capture_type.model_validate_json(self._artifact(row["content"]))
            observed = inspect_batch_recovery(
                registration, index, self.claims[key], row["searched_job_id"], capture
            )
            if row["observed_job_id"] != (observed[1] if observed else None):
                raise ValueError("Recovered job ID differs from its authenticated receipt")
            captures.append(observed)
            if (
                isinstance(capture, AnthropicRecoveryRead)
                and inspect_batch_poll(
                    registration, index, self.claims[key], row["searched_job_id"], capture.job
                ).terminal
            ):
                scope = (key, row["searched_job_id"])
                self.anthropic_recovery_results.setdefault(scope, []).append(
                    (
                        capture.job.digest,
                        capture.results.digest if capture.results is not None else None,
                    )
                )
            if run_id in self.imports:
                self.new_result_evidence.add(key)
            return
        if kind == "batch_result_read":
            row = records["batch_result_reads"][0]
            terminal = self.terminal_polls.get((key, row["terminal_receipt"]))
            if terminal is None or row["role"] not in result_file_paths(terminal):
                raise ValueError("Batch result read lacks a bound terminal file")
            scope = (key, row["role"])
            ordinal = self.result_read_counts.get(scope, 0) + 1
            if ordinal != row["ordinal"]:
                raise ValueError("Batch result file ordinals disagree with event order")
            captured = BatchRead.model_validate_json(self._artifact(row["content"]))
            verify_batch_read(
                registration, index, result_file_paths(terminal)[row["role"]], captured
            )
            self.result_read_counts[scope] = ordinal
            self.result_reads.setdefault((key, row["terminal_receipt"]), []).append(
                (row["role"], row["content"])
            )
            if run_id in self.imports:
                self.new_result_evidence.add(key)
            return
        if kind == "batch_polled":
            if key not in self.accepted:
                raise ValueError("Batch poll precedes job acceptance")
            row = records["batch_polls"][0]
            ordinal = self.poll_counts.get(key, 0) + 1
            if ordinal != row["ordinal"]:
                raise ValueError("Batch poll ordinals disagree with event order")
            capture = BatchRead.model_validate_json(self._artifact(row["content"]))
            observation = inspect_batch_poll(
                registration, index, self.claims[key], self.accepted[key], capture
            )
            if observation.digest != row["observation"]:
                raise ValueError("Batch poll observation differs from recorded response")
            self.poll_counts[key] = ordinal
            if observation.terminal:
                self.terminal_polls[key, row["content"]] = observation
                if run_id in self.imports:
                    self.new_result_evidence.add(key)
            return
        row = records["batch_job_steps"][0]
        payload = self._artifact(row["content"])
        if kind == "batch_creation_claimed":
            if key in self.claims:
                raise ValueError("Batch job has a duplicate submission claim")
            if (
                registration.peer_run_id is not None or run_id in self.pair_commitments
            ) and run_id not in self.pair_ready:
                raise ValueError("Paired creation requires both batch pair commitments")
            if run_id in self.controls:
                self.controls[run_id].require_before()
            if registration.protocol.generation.model_metadata_policy is not None:
                if key not in self.model_metadata:
                    raise ValueError("Batch creation requires observed before model metadata")
                self.model_metadata[key].require_before()
            claim = BatchCreationClaim.model_validate_json(payload)
            _, expected = bind_creation(
                registration,
                index,
                input_file_id=claim.input_file_id,
                file_read_sha256=claim.file_read_sha256,
            )
            if claim != expected or row["provider_job_id"] is not None:
                raise ValueError("Batch creation claim differs from the frozen request")
            progress = self.openai_inputs.get(key)
            if progress is None:
                if registration.protocol.generation.route == OPENAI_RESPONSES_BATCH_ROUTE:
                    raise ValueError("OpenAI Batch submission requires a verified provider upload")
            else:
                progress.require_verified(claim.input_file_id, claim.file_read_sha256)
            self.claims[key] = claim
            return

        if key not in self.claims or key in self.accepted:
            raise ValueError("Batch acceptance lacks a unique prior creation claim")
        acceptance = BatchAcceptance.model_validate_json(payload)
        job_id = bound_batch_id(registration, index, self.claims[key], acceptance)
        guarded = run_id in self.controls or registration.protocol.generation.route in {
            ANTHROPIC_BATCH_ROUTE,
            OPENAI_RESPONSES_BATCH_ROUTE,
        }
        if self._observed_jobs(key) - {job_id}:
            raise ValueError("Batch acceptance follows conflicting job identities")
        if (
            acceptance.method == "GET"
            and (guarded or key in self.recovery_reads)
            and (acceptance, job_id) not in self.recovery_reads.get(key, ())
        ):
            raise ValueError("Batch recovery acceptance lacks its authenticated receipt")
        if (
            acceptance.method == "POST"
            and (guarded or key in self.creation_captures)
            and self.creation_captures.get(key) != (acceptance, job_id)
        ):
            raise ValueError("Batch acceptance disagrees with the captured creation attempt")
        if job_id != row["provider_job_id"]:
            raise ValueError("Batch acceptance differs from its recorded provider job")
        if job_id in self.job_ids:
            raise ValueError("Provider batch ID is bound to multiple jobs")
        self.accepted[key] = job_id
        self.job_ids.add(job_id)
