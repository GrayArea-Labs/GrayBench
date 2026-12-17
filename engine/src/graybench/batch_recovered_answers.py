"""Retrieve and bind retained Gemini inline results for diagnostic replay."""

from contextlib import closing, contextmanager
from hashlib import sha256
from typing import Literal

from pydantic import Field

from graybench.adapter_provenance import adapter_code_manifest, validate_adapter_code_manifest
from graybench.batch_evidence import (
    BatchRead,
    gemini_counts_disagree,
    gemini_inline_rows,
    inspect_retained_gemini_document,
    verify_batch_read,
)
from graybench.batch_journal import BatchJournal
from graybench.batch_results import reconcile_batch_document
from graybench.bundle_signature import read_regular_file
from graybench.contracts import MAX_BATCH_RECEIPT_BYTES, Contract, reject_model_credential
from graybench.identity import canonical, identity
from graybench.ledger import Ledger, StateError
from graybench.provenance import source_manifest
from graybench.providers import adapter
from graybench.saved_answer_judging import (
    MAX_EXPORT_BYTES,
    ExternalAnswerExport,
    ExternalTaskAnswers,
)
from graybench.transport import parse_provider_json

MAX_INLINE_RECEIPT_BYTES = 64 * 1024


class InlineReadReceipt(Contract):
    format: Literal["graybench-gemini-inline-read-v1"]
    source_run_id: str
    source_chain_head: str = Field(pattern=r"^[0-9a-f]{64}$")
    registration_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    shard: int
    accepted_job_id: str
    max_response_bytes: int = Field(ge=1024, le=MAX_BATCH_RECEIPT_BYTES)
    read_adapter: dict[str, str]
    capture: BatchRead


@contextmanager
def _inline_snapshot(ledger_path, run_id):
    if not ledger_path.is_file():
        raise StateError("Batch ledger must already exist")
    with closing(Ledger(ledger_path, readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        try:
            chain = ledger.verify()["chain_head"]
            journal = BatchJournal(ledger)
            registration = journal._registration(run_id)
            if registration.protocol.generation.route != "gemini-inline-v1":
                raise StateError("Inline result recovery requires a Gemini batch")
            yield journal, registration, chain
        finally:
            ledger.db.execute("ROLLBACK")


def _accepted_inline_job(journal, registration, index):
    status = journal.status(registration.roster.run_id, index)
    if status["state"] != "accepted" or status.get("terminal_conflict"):
        raise StateError(
            f"Shard {index} requires an accepted job without conflicting terminal reads"
        )
    return status


def _reconcile_inline_body(registration, shard, status, body, recorded):
    index = shard.index
    model = registration.protocol.evaluation.model
    raw = body.decode()
    reject_model_credential(model, raw, "retained Gemini response")
    document = parse_provider_json(raw)
    reject_model_credential(model, document, "retained Gemini response")
    observation = inspect_retained_gemini_document(registration, index, status["job_id"], document)
    if observation.provider_state != "BATCH_STATE_SUCCEEDED":
        raise StateError(f"Shard {index} has no successful terminal inline result")
    if recorded is not None and observation != recorded:
        raise StateError(f"Shard {index} differs from the recorded terminal result")
    if gemini_counts_disagree(document, gemini_inline_rows(document), len(shard.items)):
        raise StateError(f"Shard {index} has contradictory Gemini batch counts")
    digest = sha256(body).hexdigest()
    results = reconcile_batch_document(registration, index, digest, document, observation, {}, ())
    if not results.complete:
        raise StateError(f"Shard {index} does not contain the complete frozen result roster")
    return results, digest


def _captured_response(registration, index, status, captured, limit, read_adapter):
    manifest = validate_adapter_code_manifest(read_adapter)
    if manifest["adapter"] != "gemini" or manifest["coverage"] != "engine_source":
        raise StateError("Inline read requires a built-in Gemini adapter manifest")
    raw = verify_batch_read(
        registration,
        index,
        status["poll_path"],
        captured,
        response_limit=limit,
        read_adapter_digest=identity(manifest),
    )
    if (
        not registration.protocol.evaluation.model.credential_env
        or not captured.evidence["auth_header_names"]
    ):
        raise StateError("Gemini inline retrieval requires the frozen credential")
    if "error" in captured.evidence:
        if captured.evidence["error"].startswith("Response exceeded frozen "):
            raise StateError("Gemini read exceeded the response limit")
        raise StateError(f"Gemini read failed ({captured.evidence['error_type']})")
    if captured.http_status != 200 or not raw:
        raise StateError("Gemini read did not return a complete HTTP 200 response")
    return raw.encode()


def _read_capture(journal, registration, index, status, directory):
    encoded = read_regular_file(
        directory / "receipt.json", limit=MAX_INLINE_RECEIPT_BYTES, label="Inline read receipt"
    )
    receipt = InlineReadReceipt.model_validate(parse_provider_json(encoded.decode()))
    if canonical(receipt.model_dump(mode="json")) != encoded:
        raise StateError("Inline read receipt is not canonical")
    if (
        receipt.source_run_id != registration.roster.run_id
        or receipt.registration_digest != registration.digest
        or receipt.shard != index
        or receipt.accepted_job_id != status["job_id"]
        or not _includes_acceptance(journal, receipt)
    ):
        raise StateError(
            "Inline read receipt differs from the accepted batch or its ledger history"
        )
    if receipt.capture.evidence.get("response_body") is not None:
        raise StateError("Inline read receipt contains an embedded response")
    body = read_regular_file(
        directory / "response.json", limit=receipt.max_response_bytes, label="Inline read response"
    )
    if sha256(body).hexdigest() != receipt.capture.evidence.get("decoded_body_sha256"):
        raise StateError("Inline read response digest differs from its receipt")
    capture = receipt.capture.model_copy(
        update={"evidence": {**receipt.capture.evidence, "response_body": body.decode()}}
    )
    return _captured_response(
        registration, index, status, capture, receipt.max_response_bytes, receipt.read_adapter
    ), receipt


def _includes_acceptance(journal, receipt):
    return (
        journal.ledger.db.execute(
            """
        SELECT 1
        FROM events AS head
        JOIN events AS accepted ON accepted.seq <= head.seq
        JOIN blobs AS event ON event.digest = accepted.payload
        WHERE head.digest = ?
          AND json_extract(CAST(event.content AS TEXT), '$.kind') = 'batch_creation_accepted'
          AND json_extract(CAST(event.content AS TEXT), '$.run_id') = ?
          AND json_extract(CAST(event.content AS TEXT), '$.shard_index') = ?
        LIMIT 1
        """,
            (receipt.source_chain_head, receipt.source_run_id, receipt.shard),
        ).fetchone()
        is not None
    )


def retrieve_inline(ledger_path, run_id, index, directory, *, limit, transport_factory):
    """Write one verified read of an accepted job, or check a saved read offline."""
    with _inline_snapshot(ledger_path, run_id) as (journal, registration, chain):
        status = _accepted_inline_job(journal, registration, index)
        shard = registration.shard(index)
        _, recorded = (
            journal._terminal_context(run_id, index, registration)
            if status.get("terminal_receipt")
            else (None, None)
        )
        if limit is None:
            body, receipt = _read_capture(journal, registration, index, status, directory)
        else:
            if not 1024 <= limit <= MAX_BATCH_RECEIPT_BYTES:
                raise StateError(
                    f"Gemini read limit must be between 1024 and {MAX_BATCH_RECEIPT_BYTES} bytes"
                )
            if directory.exists() or directory.is_symlink():
                raise StateError("Inline read output already exists")
            if not directory.parent.is_dir():
                raise StateError("Inline read output requires an existing parent directory")
            if not registration.protocol.evaluation.model.credential_env:
                raise StateError("Gemini inline retrieval requires the frozen credential")
            # A retrieval is a new observation, so its code identity is separate from dispatch.
            read_adapter = adapter_code_manifest(adapter("gemini"))
            with closing(transport_factory(registration, max_response_bytes=limit)) as transport:
                request = journal._transport_request(
                    registration, index, transport, response_limit=limit
                )
                captured = journal._exchange(
                    request,
                    transport,
                    "GET",
                    status["poll_path"],
                    read_adapter_digest=identity(read_adapter),
                )
            body = _captured_response(registration, index, status, captured, limit, read_adapter)
            receipt = InlineReadReceipt(
                format="graybench-gemini-inline-read-v1",
                source_run_id=run_id,
                source_chain_head=chain,
                registration_digest=registration.digest,
                shard=index,
                accepted_job_id=status["job_id"],
                max_response_bytes=limit,
                read_adapter=read_adapter,
                capture=captured.model_copy(
                    update={"evidence": {**captured.evidence, "response_body": None}}
                ),
            )
        results, digest = _reconcile_inline_body(registration, shard, status, body, recorded)
        if limit is not None:
            encoded = canonical(receipt.model_dump(mode="json"))
            if len(encoded) > MAX_INLINE_RECEIPT_BYTES:
                raise StateError("Inline read receipt exceeds its size limit")
            directory.mkdir()
            with (directory / "response.json").open("xb") as stream:
                stream.write(body)
            with (directory / "receipt.json").open("xb") as stream:
                stream.write(encoded)
        return {
            "schema": receipt.format,
            "source_run_id": run_id,
            "source_chain_head": receipt.source_chain_head,
            "registration_digest": receipt.registration_digest,
            "shard": index,
            "accepted_job_id": receipt.accepted_job_id,
            "frozen_response_limit": registration.protocol.generation.max_response_bytes,
            "capture_response_limit": receipt.max_response_bytes,
            "original_adapter_code_digest": (
                registration.requests[shard.items[0].task_key].adapter_code_digest
            ),
            "read_adapter_code_digest": identity(receipt.read_adapter),
            "capture_receipt_sha256": receipt.digest,
            "body_sha256": digest,
            "body_bytes": len(body),
            "answers": len(results.items),
            "provider_requests": int(limit is not None),
            "new_generations": 0,
            "publication_eligible": False,
        }


def _recover_shard(journal, registration, shard, response_path, capture_path):
    run_id, index = registration.roster.run_id, shard.index
    status = _accepted_inline_job(journal, registration, index)
    if status.get("terminal_receipt"):
        terminal, recorded = journal._terminal_context(run_id, index, registration)
    else:
        terminal = recorded = None
    extra = {}
    if response_path is not None:
        body = read_regular_file(
            response_path, limit=MAX_BATCH_RECEIPT_BYTES, label=f"Retained Gemini shard {index}"
        )
        provenance = "operator_supplied_body"
    elif capture_path is not None:
        body, receipt = _read_capture(journal, registration, index, status, capture_path)
        provenance = "graybench_http_capture"
        extra = {"capture_receipt_sha256": receipt.digest}
    elif terminal is not None:
        body = terminal.evidence["response_body"].encode()
        provenance = "recorded_terminal_capture"
    else:
        raise StateError(f"Shard {index} requires a retained inline response body")

    results, digest = _reconcile_inline_body(registration, shard, status, body, recorded)
    return results, {
        **extra,
        "shard": index,
        "accepted_job_id": status["job_id"],
        "provenance": provenance,
        "recorded_terminal_receipt": status.get("terminal_receipt"),
        "body_sha256": digest,
        "body_bytes": len(body),
        "reconciled_results_digest": results.digest,
        "answers": len(results.items),
    }


def _task_prompt(request):
    contents = request.body.get("contents")
    try:
        prompt = contents[0]["parts"][0]["text"]
    except (AttributeError, IndexError, KeyError, TypeError):
        raise StateError("Frozen Gemini request lacks a single public task prompt") from None
    if type(prompt) is not str or contents != [{"role": "user", "parts": [{"text": prompt}]}]:
        raise StateError("Frozen Gemini request lacks a single public task prompt")
    return prompt


def recovered_inline_export(ledger_path, run_id, response_paths, capture_paths):
    """Return export bytes and provenance under one read-only ledger snapshot."""
    with _inline_snapshot(ledger_path, run_id) as (journal, registration, chain):
        return _build_export(journal, registration, chain, response_paths, capture_paths)


def _build_export(journal, registration, chain, response_paths, capture_paths):
    shards = registration.roster.shards
    if response_paths.keys() & capture_paths.keys():
        raise StateError("Supply at most one retained body per shard")
    supplied = response_paths.keys() | capture_paths.keys()
    if not supplied or not supplied <= {shard.index for shard in shards}:
        raise StateError("Supply retained bodies for known Gemini shard indices")
    protocol = registration.protocol.evaluation
    completions = {key: [None] * protocol.repeats for key in protocol.task_keys}
    summary, retained_bytes = [], 0
    for shard in shards:
        results, proof = _recover_shard(
            journal,
            registration,
            shard,
            response_paths.get(shard.index),
            capture_paths.get(shard.index),
        )
        summary.append(proof)
        for slot in results.items:
            text = slot.generation.text
            retained_bytes += len(text.encode())
            if retained_bytes > MAX_EXPORT_BYTES:
                raise StateError("Recovered answers exceed the external export size limit")
            completions[slot.item.task_key][slot.item.replicate] = text
    provenance = {
        "source_run_id": registration.roster.run_id,
        "source_chain_head": chain,
        "registration_digest": registration.digest,
        "roster_digest": registration.roster.digest,
        "shards": summary,
    }
    export = ExternalAnswerExport(
        format="graybench-external-answer-export-v1",
        source="Gemini inline result recovery for diagnostic replay, binding "
        + identity(provenance),
        model_label=protocol.model.model,
        tasks=tuple(
            ExternalTaskAnswers(
                task_key=key,
                task_prompt=_task_prompt(registration.requests[key]),
                completions=tuple(completions[key]),
            )
            for key in protocol.task_keys
        ),
    )
    reject_model_credential(
        protocol.model, export.model_dump(mode="json"), "recovered answer export"
    )
    encoded = canonical(export.model_dump(mode="json"))
    if len(encoded) > MAX_EXPORT_BYTES:
        raise StateError("Recovered answers exceed the external export size limit")
    return encoded, {
        **provenance,
        "schema": "graybench-retained-gemini-inline-result-v1",
        "engine_source_digest": source_manifest()["digest"],
        "export_sha256": sha256(encoded).hexdigest(),
        "task_count": len(protocol.task_keys),
        "answers": sum(row["answers"] for row in summary),
        "provider_requests": 0,
        "publication_eligible": False,
    }
