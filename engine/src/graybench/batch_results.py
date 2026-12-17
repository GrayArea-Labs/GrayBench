"""Reconcile saved provider results with the exact registered sample roster."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Literal

from pydantic import JsonValue

from graybench.batch_evidence import (
    BatchPollObservation,
    BatchRead,
    BatchRegistration,
    anthropic_outcomes_match,
    anthropic_row_outcome,
    batch_jsonl_rows,
    gemini_inline_rows,
    result_file_paths,
)
from graybench.batch_plan import BatchItem
from graybench.contracts import ANTHROPIC_BATCH_ROUTE, Contract, Generation
from graybench.identity import identity
from graybench.providers import adapter
from graybench.transport import parse_provider_json


class BatchSlotResult(Contract):
    item: BatchItem
    state: Literal[
        "returned", "missing", "duplicate", "provider_error", "model_mismatch", "invalid_response"
    ]
    row_digests: tuple[str, ...] = ()
    generation: Generation | None = None
    provider_error: dict[str, JsonValue] | None = None
    provider_request_id: str | None = None
    http_status: int | None = None


class BatchResults(Contract):
    roster_digest: str
    shard_index: int
    terminal_receipt: str
    provider_state: str
    file_receipts: dict[str, str]
    unavailable_files: tuple[str, ...]
    conflicting_files: tuple[str, ...]
    unexpected_keys: tuple[str, ...]
    malformed_rows: int
    counts_disagree: bool
    items: tuple[BatchSlotResult, ...]

    @property
    def complete(self) -> bool:
        return (
            self.provider_state in {"completed", "BATCH_STATE_SUCCEEDED", "ended"}
            and not (self.unavailable_files or self.conflicting_files or self.unexpected_keys)
            and not (self.malformed_rows or self.counts_disagree)
            and all(slot.state == "returned" for slot in self.items)
        )


class BatchImportedResults(Contract):
    protocol_digest: str
    roster_digest: str
    shards: tuple[BatchResults, ...]


def completed_batch_import(
    registration: BatchRegistration, results: Iterable[BatchResults]
) -> BatchImportedResults:
    shards = tuple(results)
    if len(shards) != len(registration.roster.shards) or any(
        not result.complete
        or result.roster_digest != registration.roster.digest
        or result.shard_index != shard.index
        or tuple(slot.item for slot in result.items) != shard.items
        for result, shard in zip(shards, registration.roster.shards, strict=True)
    ):
        raise ValueError("Batch import requires the complete frozen result roster")
    return BatchImportedResults(
        protocol_digest=registration.protocol.digest,
        roster_digest=registration.roster.digest,
        shards=shards,
    )


def choose_result_files(roles, reads):
    """Select the first byte-identical successful read and disclose any conflicts."""
    verified = {role: {} for role in roles}
    for role, capture in reads:
        evidence = capture.evidence
        if (
            capture.http_status == 200
            and evidence["response_body"] is not None
            and "error" not in evidence
        ):
            verified[role].setdefault(evidence["decoded_body_sha256"], capture)
    return (
        {
            role: next(iter(captures.values()))
            for role, captures in verified.items()
            if len(captures) == 1
        },
        tuple(role for role, captures in verified.items() if len(captures) > 1),
    )


def _slot_from_row(item, row, digest, model, provider, *, gemini):
    slot = {"item": item, "row_digests": (digest,)}
    error = row.get("error")
    response = row.get("response")
    if type(error) is dict and response is None:
        return BatchSlotResult(**slot, state="provider_error", provider_error=error)
    if error is not None or type(response) is not dict:
        return BatchSlotResult(**slot, state="invalid_response")
    if not gemini:
        status = response.get("status_code")
        request_id = response.get("request_id")
        if (
            type(status) is not int
            or not 100 <= status <= 599
            or (request_id is not None and type(request_id) is not str)
        ):
            return BatchSlotResult(**slot, state="invalid_response")
        slot.update(http_status=status, provider_request_id=request_id)
        response = response.get("body")
        if not 200 <= status < 300:
            error = response.get("error") if type(response) is dict else None
            return BatchSlotResult(
                **slot,
                state="provider_error",
                provider_error=error if type(error) is dict else {"http_status": status},
            )
        if type(response) is not dict:
            return BatchSlotResult(**slot, state="invalid_response")
    return _generation_slot(slot, response, model, provider)


def _anthropic_slot(item, row, digest, model, provider):
    slot = {"item": item, "row_digests": (digest,)}
    outcome = anthropic_row_outcome(row)
    if outcome is None:
        return BatchSlotResult(**slot, state="invalid_response")
    result = row["result"]
    if outcome != "succeeded":
        return BatchSlotResult(**slot, state="provider_error", provider_error=result)
    return _generation_slot(slot, result["message"], model, provider)


def _generation_slot(slot, response, model, provider):
    try:
        generation = provider.parse(response)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return BatchSlotResult(**slot, state="invalid_response")
    allowed = model.accepted_returned_models or (model.model,)
    state = "returned" if generation.returned_model in allowed else "model_mismatch"
    return BatchSlotResult(**slot, state=state, generation=generation)


def _counts_disagree(document, items):
    counts = document.get("request_counts")
    if counts is None:
        return False
    if type(counts) is not dict:
        return True
    successes = sum(item.state in {"returned", "model_mismatch"} for item in items)
    failures = sum(item.state == "provider_error" for item in items)
    expected = {"total": len(items), "completed": successes, "failed": failures}
    return any(type(counts.get(key)) is not int or counts[key] != n for key, n in expected.items())


def reconcile_batch(
    registration: BatchRegistration,
    index: int,
    terminal: BatchRead,
    observation: BatchPollObservation,
    files: dict[str, BatchRead],
    conflicting_files: tuple[str, ...],
) -> BatchResults:
    """Parse a verified terminal capture and its bound file reads in schedule order."""
    document = parse_provider_json(terminal.evidence["response_body"])
    return reconcile_batch_document(
        registration, index, terminal.digest, document, observation, files, conflicting_files
    )


def reconcile_batch_document(
    registration: BatchRegistration,
    index: int,
    receipt_digest: str,
    document: dict,
    observation: BatchPollObservation,
    files: dict[str, BatchRead],
    conflicting_files: tuple[str, ...],
) -> BatchResults:
    """Reconcile an identity-checked result document, retaining its evidence digest."""
    shard = registration.shard(index)
    model = registration.protocol.evaluation.model
    route = registration.protocol.generation.route
    gemini, anthropic = route == "gemini-inline-v1", route == ANTHROPIC_BATCH_ROUTE
    paths = result_file_paths(observation)
    unavailable = tuple(
        role for role in paths if role not in files and role not in conflicting_files
    )
    if gemini:
        rows = (
            gemini_inline_rows(document)
            if observation.provider_state == "BATCH_STATE_SUCCEEDED"
            else ()
        )
    else:
        rows = (
            row
            for capture in files.values()
            for row in batch_jsonl_rows(capture.evidence["response_body"])
        )

    by_key = defaultdict(list)
    outcomes = Counter()
    malformed = 0
    for row in rows:
        if anthropic:
            outcomes[anthropic_row_outcome(row)] += 1
        if type(row) is not dict:
            malformed += 1
            continue
        if gemini:
            metadata = row.get("metadata")
            key = metadata.get("key") if type(metadata) is dict else None
        else:
            key = row.get("custom_id")
        if type(key) is not str or not key:
            malformed += 1
            continue
        try:
            digest = identity(row)
        except (ValueError, RecursionError):
            malformed += 1
            continue
        by_key[key].append((row, digest))

    slots = []
    provider = adapter(model.adapter)
    for item in shard.items:
        matches = by_key.pop(item.key, ())
        if len(matches) == 1:
            ((row, digest),) = matches
            result = (
                _anthropic_slot(item, row, digest, model, provider)
                if anthropic
                else _slot_from_row(item, row, digest, model, provider, gemini=gemini)
            )
            slots.append(result)
        else:
            slots.append(
                BatchSlotResult(
                    item=item,
                    state="duplicate" if matches else "missing",
                    row_digests=tuple(sorted(digest for _, digest in matches)),
                )
            )

    if anthropic:
        counts_disagree = bool(files) and not anthropic_outcomes_match(document, outcomes)
    elif gemini:
        counts_disagree = observation.counts_disagree
    else:
        counts_disagree = _counts_disagree(document, slots)
    return BatchResults(
        roster_digest=registration.roster.digest,
        shard_index=index,
        terminal_receipt=receipt_digest,
        provider_state=observation.provider_state,
        file_receipts={role: capture.digest for role, capture in files.items()},
        unavailable_files=unavailable,
        conflicting_files=conflicting_files,
        unexpected_keys=tuple(sorted(by_key)),
        malformed_rows=malformed,
        counts_disagree=counts_disagree,
        items=tuple(slots),
    )
