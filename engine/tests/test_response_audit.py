import httpx
import pytest
from test_batch_plan import ROUTES, RUN_ID
from test_batch_results import finish_gemini, gemini_row, planned

from graybench.contracts import ModelSpec
from graybench.providers import Ollama, OpenAIChat, OpenAIResponses
from graybench.response_audit import report_responses
from graybench.transport import Transport


def test_direct_output_limit_is_attributed_to_the_original_answer(ledger, protocol, task):
    protocol = protocol.model_copy(update={"repeats": 3})
    run = ledger.create_run(protocol)
    provider = Ollama()
    request = provider.prepare(protocol.model, task, None)
    first, second, _ = ledger.samples(run)
    rejected = ledger.begin_attempt(first["id"], request)
    ledger.finish_attempt(rejected, "rejected", {}, 429)
    for sample, reason, text, thinking, outcome, evidence in (
        (first, "length", "", "still working", "candidate_error", {"phase": "extraction"}),
        (second, "stop", "def answer(x): return x", None, "fail", {"phase": "test"}),
    ):
        response = {
            "model": protocol.model.model,
            "done": True,
            "done_reason": reason,
            "message": {"role": "assistant", "content": text, "thinking": thinking},
        }
        transport = httpx.MockTransport(lambda _, body=response: httpx.Response(200, json=body))
        with httpx.Client(transport=transport) as client:
            delivery = Transport(protocol.model, client=client).generate(request, provider)
        attempt = ledger.begin_attempt(sample["id"], request)
        ledger.finish_attempt(attempt, delivery.kind, delivery.evidence, 200, delivery.generation)
        ledger.judge(sample["id"], protocol.judge_digest, outcome, evidence)
    before = ledger.verify()
    report = report_responses(ledger, run)
    capped, ordinary, unreturned = report["slots"]
    assert report["ledger_chain_head"] == before["chain_head"]
    assert report["planned_samples"] == 3
    assert report["finish_by_judgment"] == {
        "reported_limit": {"extraction": {"candidate_error": 1}},
        "ordinary_stop": {"test": {"fail": 1}},
        "unreturned": {"unjudged": {"unjudged": 1}},
    }
    assert capped["attempts"] == 2
    assert capped["last_attempt_state"] == "returned"
    assert capped["answer_channel"] == "reasoning_only"
    assert capped["response_evidence"] == "replayed_http"
    assert ordinary["answer_channel"] == "nonempty_final_answer"
    assert unreturned["response_state"] == "not_dispatched"
    assert ledger.verify() == before
    assert not ledger.db.in_transaction


def test_batch_partial_results_keep_every_frozen_slot_without_provider_io(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=3)
    (shard,) = roster.shards
    before_poll = report_responses(ledger, RUN_ID)
    assert {slot["response_state"] for slot in before_poll["slots"]} == {
        "awaiting_terminal_results"
    }
    refused = gemini_row(shard.items[1].key, refused=True)
    capped = gemini_row(shard.items[0].key)
    capped["response"]["candidates"][0]["finishReason"] = "MAX_TOKENS"
    capped["response"]["candidates"][0]["content"]["parts"] = []
    capped["response"]["usageMetadata"]["thoughtsTokenCount"] = 32768
    finish_gemini(journal, shard, protocol.evaluation.model, [refused, capped])
    before = ledger.verify()
    first, second, third = report_responses(ledger, RUN_ID)["slots"]
    assert first["response_state"] == second["response_state"] == "returned"
    assert first["finish_class"] == "reported_limit"
    assert first["answer_channel"] == "reasoning_only"
    assert first["reported_reasoning_tokens"] == 32768
    assert second["finish_class"] == "other_finish"
    assert first["response_evidence"] == "replayed_batch_result"
    assert first["provider_row_digests"]
    assert third["response_state"] == "missing"
    assert third["finish_class"] == "unreturned"
    assert ledger.verify() == before


@pytest.mark.parametrize(
    "provider,usage_field,body",
    [
        (
            OpenAIResponses(),
            "output_tokens_details",
            {
                "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"},
                "output": [],
            },
        ),
        (
            OpenAIChat(),
            "completion_tokens_details",
            {
                "choices": [
                    {"message": {"role": "assistant", "content": ""}, "finish_reason": "length"}
                ]
            },
        ),
    ],
)
def test_audit_reports_token_only_reasoning_without_guessing_missing_counts(
    ledger, protocol, task, provider, usage_field, body
):
    model = ModelSpec(
        adapter=provider.name, model="test-model", base_url="https://api.openai.com/v1"
    )
    request = provider.prepare(model, task, None)
    protocol = protocol.model_copy(
        update={
            "model": model,
            "request_digests": {protocol.task_keys[0]: request.digest},
            "repeats": 4,
        }
    )
    run = ledger.create_run(protocol)
    usage = [
        {usage_field: {"reasoning_tokens": 2048}},
        {usage_field: {"reasoning_tokens": 0}},
        {usage_field: {"reasoning_tokens": True}},
        {usage_field: "unsupported shape"},
    ]
    for slot, counts in zip(ledger.samples(run), usage, strict=True):
        response = {**body, "model": model.model, "usage": counts}
        transport = httpx.MockTransport(lambda _, body=response: httpx.Response(200, json=body))
        with httpx.Client(transport=transport) as client:
            delivery = Transport(model, client=client).generate(request, provider)
        attempt = ledger.begin_attempt(slot["id"], request)
        ledger.finish_attempt(attempt, delivery.kind, delivery.evidence, 200, delivery.generation)
    before = ledger.verify()
    report = report_responses(ledger, run)
    assert report["method"] == "graybench_response_audit_v2"
    assert report["answer_channels_by_finish"] == {
        "reported_limit": {"reasoning_only": 1, "empty_final_answer": 3}
    }
    assert [slot["reported_reasoning_tokens"] for slot in report["slots"]] == [2048, 0, None, None]
    assert ledger.verify() == before


def test_batch_audit_uses_the_sealed_import_for_grading_identity(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=1)
    (shard,) = roster.shards
    (item,) = shard.items
    finish_gemini(journal, shard, protocol.evaluation.model, [gemini_row(item.key)])
    imported = journal.import_results(RUN_ID)
    (result,) = imported.shards
    (generation_slot,) = result.items
    (reported,) = report_responses(ledger, RUN_ID)["slots"]
    assert reported["result_source"] == "sealed_import"
    assert reported["generation_digest"] == generation_slot.generation.digest
    assert reported["terminal_receipt_digest"] == result.terminal_receipt


def test_audit_rejects_unknown_runs_and_releases_snapshot(ledger):
    with pytest.raises(ValueError, match="Unknown run"):
        report_responses(ledger, "missing-run")
    assert not ledger.db.in_transaction
