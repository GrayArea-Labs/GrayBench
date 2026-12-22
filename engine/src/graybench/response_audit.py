"""Attribute retained answers and judgments to one verified ledger snapshot."""

from collections import Counter
from contextlib import contextmanager

from graybench.batch_journal import BatchJournal
from graybench.batch_results import BatchImportedResults
from graybench.budget_ladder import classify_finish
from graybench.condition_evidence import replay_returned_answer
from graybench.contracts import load_lossless
from graybench.ledger import StateError
from graybench.provenance import source_manifest
from graybench.providers import adapter

EXTRACTION_DETAILS = {
    "Ambiguous fence delimiters",
    "Empty answer",
    "Expected one unambiguous Python code block",
    "Expected one unambiguous entry point",
    "Expected one unambiguous entry-point Python code block",
    "Invalid exact prompt suffix",
    "Invalid Python source",
    "Response is not UTF-8 encodable",
}


@contextmanager
def _snapshot(db):
    if db.in_transaction:
        yield
    else:
        db.execute("BEGIN")
        try:
            yield
        finally:
            db.execute("ROLLBACK")


def _reported_reasoning_tokens(provider, usage):
    if provider == "gemini":
        count = usage.get("thoughtsTokenCount")
    elif provider in {"openai-chat", "openai-responses"}:
        field = (
            "output_tokens_details"
            if provider == "openai-responses"
            else "completion_tokens_details"
        )
        details = usage.get(field)
        count = details.get("reasoning_tokens") if isinstance(details, dict) else None
    else:
        return None
    return count if type(count) is int and count >= 0 else None


# Usage fields that already hold a total, then input and output fields by provider.
TOTAL_FIELDS = ("total_tokens", "totalTokenCount")
PART_FIELDS = (
    ("prompt_tokens", "completion_tokens"),
    ("input_tokens", "output_tokens"),
    ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount"),
    ("prompt_eval_count", "eval_count"),
)


def usage_tokens(usage: dict | None) -> int | None:
    """Total reported input and output tokens, including reasoning tokens, or None."""
    if not isinstance(usage, dict):
        return None
    for field in TOTAL_FIELDS:
        value = usage.get(field)
        if type(value) is int and value >= 0:
            return value
    for fields in PART_FIELDS:
        values = [usage.get(field) for field in fields]
        if any(type(value) is int for value in values):
            return sum(value for value in values if type(value) is int and value >= 0)
    return None


def _answer_channel(provider, generation, raw, reported_tokens):
    if generation.text.strip():
        return "nonempty_final_answer"
    if reported_tokens is not None and reported_tokens > 0:
        return "reasoning_only"
    metadata = generation.metadata
    for field in ("thinking", "thoughts", "reasoning", "reasoning_content"):
        value = metadata.get(field)
        parts = value if isinstance(value, list) else [value]
        if any(isinstance(part, str) and part.strip() for part in parts):
            return "reasoning_only"
    if provider == "anthropic-messages" and any(
        kind in {"thinking", "redacted_thinking"}
        for kind in metadata.get("content_block_types", ())
    ):
        return "reasoning_only"
    if (
        provider == "openai-responses"
        and raw is not None
        and any(item.get("type") == "reasoning" for item in raw.get("output", ()))
    ):
        return "reasoning_only"
    if provider in {"openai-chat", "openai-compatible-chat"} and raw is not None:
        # Some compatible servers send "reasoning" instead of "reasoning_content". The
        # stored generation keeps its original metadata, so read the replayed response.
        choices = raw.get("choices")
        message = choices[0].get("message") if type(choices) is list and choices else None
        value = message.get("reasoning") if type(message) is dict else None
        if isinstance(value, str) and value.strip():
            return "reasoning_only"
    return "empty_final_answer"


def _response_fields(provider, generation, evidence_scope, raw=None, include_usage=False):
    usage = (
        {"reported_total_tokens": usage_tokens(generation.usage if generation else None)}
        if include_usage
        else {}
    )
    if generation is None:
        return {
            "finish_class": "unreturned",
            "finish_reason": None,
            "answer_channel": None,
            "reported_reasoning_tokens": None,
            **usage,
        }
    tokens = _reported_reasoning_tokens(provider, generation.usage)
    return {
        "finish_class": classify_finish(provider, generation, raw or {})["finish_class"],
        "finish_reason": generation.finish_reason,
        "answer_channel": _answer_channel(provider, generation, raw, tokens),
        "reported_reasoning_tokens": tokens,
        "response_evidence": evidence_scope,
        **usage,
    }


def _judgment_fields(outcome, evidence_digest, evidence):
    if outcome is None:
        return {"judgment_stage": "unjudged", "outcome": None}
    judgment = evidence.get("judgment", evidence)
    method = judgment.get("extraction_method")
    phase = judgment.get("phase")
    if phase is None:
        worker = judgment.get("worker_result")
        if isinstance(worker, dict):
            phase = worker.get("phase")
        elif "case_results" in judgment:
            phase = "test"
        elif "trusted_judgment" in judgment:
            phase = "test" if outcome in {"pass", "fail"} else "trusted_judge"
        elif "candidate_execution" in judgment:
            phase = "candidate_execution"
        elif "error_type" in evidence:
            phase = "judge_infrastructure"
        elif (
            outcome == "candidate_error"
            and method is not None
            and "code_sha256" not in judgment
            and "extracted_code_sha256" not in judgment
        ):
            # Native and graph extraction rejections predate an explicit phase.
            phase = "extraction"
    detail = judgment.get("detail")
    return {
        "judgment_stage": phase if isinstance(phase, str) and phase else "unattributed",
        "outcome": outcome,
        "judgment_evidence_digest": evidence_digest,
        "extraction_method": method,
        **(
            {"extraction_detail": detail}
            if phase == "extraction" and isinstance(detail, str) and detail in EXTRACTION_DETAILS
            else {}
        ),
    }


def _direct_slots(ledger, run_id, protocol, include_usage=False):
    provider = adapter(protocol.model.adapter)
    rows = ledger.db.execute(
        "SELECT s.task_key,s.replicate,g.content AS generation,a.request,d.evidence,"
        "d.http_status,j.outcome,j.evidence AS judgment,"
        "CASE WHEN last.id IS NULL THEN NULL WHEN abort.attempt_id IS NOT NULL THEN 'aborted' "
        "ELSE coalesce(last_delivery.kind,'unresolved') END AS last_attempt_state,"
        "last_delivery.http_status AS last_http_status,"
        "(SELECT count(*) FROM attempts WHERE sample_id=s.id) AS attempts "
        "FROM samples s LEFT JOIN generations g ON g.sample_id=s.id "
        "LEFT JOIN attempts a ON a.id=g.attempt_id "
        "LEFT JOIN deliveries d ON d.attempt_id=g.attempt_id "
        "LEFT JOIN attempts last ON last.id=(SELECT id FROM attempts WHERE sample_id=s.id "
        "ORDER BY ordinal DESC LIMIT 1) "
        "LEFT JOIN deliveries last_delivery ON last_delivery.attempt_id=last.id "
        "LEFT JOIN attempt_dispatch_aborts abort ON abort.attempt_id=last.id "
        "LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? "
        "WHERE s.run_id=? ORDER BY s.task_key,s.replicate",
        (protocol.judge_digest, run_id),
    )
    for row in rows:
        generation, raw = (
            replay_returned_answer(ledger, row, protocol, provider)
            if row["generation"] is not None
            else (None, None)
        )
        state = "returned" if generation else "unreturned" if row["attempts"] else "not_dispatched"
        evidence_scope = "replayed_http" if raw is not None else "stored_generation"
        judgment = ledger.blob(row["judgment"]) if row["judgment"] is not None else {}
        yield {
            "task_key": row["task_key"],
            "replicate": row["replicate"],
            "attempts": row["attempts"],
            "response_state": state,
            "last_attempt_state": row["last_attempt_state"],
            "last_http_status": row["last_http_status"],
            "generation_digest": row["generation"],
            "delivery_evidence_digest": row["evidence"],
            **_response_fields(provider.name, generation, evidence_scope, raw, include_usage),
            **_judgment_fields(row["outcome"], row["judgment"], judgment),
        }


def _batch_slots(ledger, run_id, journal, registration, include_usage=False):
    imported_row = ledger.db.execute(
        "SELECT content FROM batch_result_imports WHERE run_id=?", (run_id,)
    ).fetchone()
    imported = (
        load_lossless(BatchImportedResults, ledger.blob(imported_row[0], lossless=True))
        if imported_row is not None
        else None
    )
    judgments = {
        row["item_key"]: row
        for row in ledger.db.execute(
            "SELECT item_key,outcome,content FROM batch_judgment_steps "
            "WHERE run_id=? AND stage='recorded'",
            (run_id,),
        )
    }
    provider = registration.protocol.evaluation.model.adapter
    for shard in registration.roster.shards:
        if imported is not None:
            result = imported.shards[shard.index]
        elif journal.status(run_id, shard.index).get("terminal_receipt"):
            result = journal.results(run_id, shard.index)
        else:
            result = None
        slots = {slot.item.key: slot for slot in result.items} if result is not None else {}
        for item in shard.items:
            slot = slots.get(item.key)
            observed = judgments.get(item.key)
            evidence_digest = observed["content"] if observed is not None else None
            evidence = ledger.blob(evidence_digest)["evidence"] if evidence_digest else {}
            generation = slot.generation if slot is not None else None
            yield {
                "task_key": item.task_key,
                "replicate": item.replicate,
                "batch_item": item.key,
                "response_state": slot.state if slot is not None else "awaiting_terminal_results",
                "result_source": (
                    "sealed_import" if imported is not None else "retained_provider_results"
                )
                if result is not None
                else None,
                "terminal_receipt_digest": result.terminal_receipt if result is not None else None,
                "provider_row_digests": list(slot.row_digests) if slot is not None else [],
                "generation_digest": generation.digest if generation is not None else None,
                **_response_fields(
                    provider, generation, "replayed_batch_result", include_usage=include_usage
                ),
                **_judgment_fields(
                    observed["outcome"] if observed is not None else None, evidence_digest, evidence
                ),
            }


def report_responses(ledger, run_id, *, include_usage=False):
    """Keep each frozen slot visible, including absent results and historical evidence.

    include_usage adds each slot's reported total tokens; the default output is unchanged.
    """
    with _snapshot(ledger.db):
        integrity = ledger.verify()
        direct = ledger.db.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone()
        if direct is not None:
            protocol = ledger.protocol(run_id)
            protocol_digest = ledger.protocol_manifest_digest(run_id)
            route = "direct"
            slots = list(_direct_slots(ledger, run_id, protocol, include_usage))
        else:
            exists = ledger.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_registrations'"
            ).fetchone()
            if (
                exists is None
                or ledger.db.execute(
                    "SELECT 1 FROM batch_registrations WHERE run_id=?", (run_id,)
                ).fetchone()
                is None
            ):
                raise StateError("Unknown run")
            journal = BatchJournal(ledger)
            registration = journal._registration(run_id)
            protocol = registration.protocol.evaluation
            protocol_digest = registration.protocol.digest
            route = registration.protocol.generation.route
            slots = list(_batch_slots(ledger, run_id, journal, registration, include_usage))
        expected = [(task, i) for task in protocol.task_keys for i in range(protocol.repeats)]
        observed = {(slot["task_key"], slot["replicate"]): slot for slot in slots}
        if len(slots) != len(expected) or observed.keys() != set(expected):
            raise StateError("Response audit does not match the frozen sample roster")
        ordered = [observed[key] for key in expected]
        counts = {}
        channels = {}
        for slot in ordered:
            by_stage = counts.setdefault(slot["finish_class"], {})
            outcomes = by_stage.setdefault(slot["judgment_stage"], Counter())
            outcomes[slot["outcome"] or "unjudged"] += 1
            answers = channels.setdefault(slot["finish_class"], Counter())
            answers[slot["answer_channel"] or "unreturned"] += 1
        return {
            "method": "graybench_response_audit_v2",
            "run_id": run_id,
            "protocol_digest": protocol_digest,
            "ledger_chain_head": integrity["chain_head"],
            "analysis_source_digest": source_manifest()["digest"],
            "route": route,
            "track": protocol.track,
            "adapter": protocol.model.adapter,
            "model": protocol.model.model,
            "extraction_policy": protocol.extraction,
            "planned_samples": len(expected),
            "response_states": dict(Counter(slot["response_state"] for slot in ordered)),
            "finish_by_judgment": counts,
            "answer_channels_by_finish": channels,
            "slots": ordered,
        }
