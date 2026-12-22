"""Verify batch payloads against the durable item roster."""

import json
from contextlib import closing

import httpx
import pytest
from test_batch_journal import gemini_ack
from test_batch_plan import ROUTES, RUN_ID, batch_contract, frozen_inputs
from test_batch_poll import gemini_status

from graybench.batch_journal import BatchJournal
from graybench.batch_plan import batch_payload, build_batch_roster
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport


def planned(ledger, route, *, repeats, **generation_options):
    provider, origin, method = route
    evaluation, requests = frozen_inputs(provider, origin, tasks=1, repeats=repeats)
    protocol = batch_contract(evaluation, method, **generation_options)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    return journal, roster, protocol, requests


def gemini_row(key, *, refused=False):
    response = {"modelVersion": "test-model", "responseId": f"reply-{key}"}
    if refused:
        response["promptFeedback"] = {"blockReason": "SAFETY"}
    else:
        response["candidates"] = [
            {"content": {"role": "model", "parts": [{"text": "return 12"}]}, "finishReason": "STOP"}
        ]
        response["usageMetadata"] = {"promptTokenCount": 31}
    return {"metadata": {"key": key}, "response": response}


def finish_gemini(journal, shard, model, rows, *, batch_stats=None):
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    terminal["response"]["inlinedResponses"] = {"inlinedResponses": rows}
    if batch_stats is not None:
        terminal["metadata"]["batchStats"] = batch_stats
    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=canonical(terminal)))
    ) as client:
        return journal.poll(RUN_ID, 0, Transport(model, client=client))


def test_gemini_reconciliation_restores_roster_order_and_keeps_refusals(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2)
    shard = roster.shards[0]
    first, second = shard.items
    terminal = finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(second.key, refused=True), gemini_row(first.key)],
    )
    with closing(Ledger(ledger.path, readonly=True)) as reopened:
        report = BatchJournal(reopened).results(RUN_ID, 0)
    assert report.terminal_receipt == terminal["terminal_receipt"]
    assert report.complete
    assert [slot.item for slot in report.items] == list(shard.items)
    assert [slot.state for slot in report.items] == ["returned", "returned"]
    assert report.items[0].generation.text == "return 12"
    assert report.items[0].generation.usage["promptTokenCount"] == 31
    assert report.items[1].generation.text == ""
    assert report.items[1].generation.finish_reason == "prompt_blocked"
    assert report.items[0].row_digests != report.items[1].row_digests


@pytest.mark.parametrize(
    "stats,disagrees",
    [
        (None, False),
        ({"requestCount": "2", "successfulRequestCount": "2"}, False),
        ({"requestCount": 2, "successfulRequestCount": 2, "failedRequestCount": 0}, False),
        ({"requestCount": "3", "successfulRequestCount": "2"}, True),
        ({"requestCount": "2", "successfulRequestCount": "1", "failedRequestCount": "1"}, True),
        ({"requestCount": "2", "successfulRequestCount": "2", "pendingRequestCount": "1"}, True),
        ({"requestCount": "2"}, True),
    ],
)
def test_gemini_terminal_counts_gate_import_and_replay(ledger, stats, disagrees):
    journal, roster, protocol, _ = planned(
        ledger, ROUTES[1], repeats=2, gemini_terminal_count_policy="gemini-batch-counts-v1"
    )
    shard = roster.shards[0]
    status = finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(item.key) for item in shard.items],
        batch_stats=stats,
    )
    assert status["terminal"]
    before = journal.results(RUN_ID, 0)
    assert before.counts_disagree is disagrees
    assert before.complete is not disagrees
    assert all(slot.state == "returned" for slot in before.items)
    if disagrees:
        with pytest.raises(StateError, match="complete frozen result roster"):
            journal.import_results(RUN_ID)
        assert not ledger.db.execute("SELECT 1 FROM batch_result_imports").fetchone()
    else:
        assert journal.import_results(RUN_ID).shards == (before,)
    with closing(Ledger(ledger.path, readonly=True)) as reopened:
        assert reopened.verify()["integrity"] == "verified"
        assert BatchJournal(reopened).results(RUN_ID, 0) == before


def test_historical_gemini_registration_replays_original_count_policy(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=1)
    assert "gemini_terminal_count_policy" not in protocol.generation.model_dump(mode="json")
    shard = roster.shards[0]
    finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(shard.items[0].key)],
        batch_stats={"requestCount": "9", "successfulRequestCount": "9"},
    )
    assert journal.import_results(RUN_ID).shards[0].complete
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.parametrize(
    "malformed", [[], {"requestCount": True}, {"successfulRequestCount": "-1"}]
)
def test_unparseable_gemini_counts_do_not_bind_a_terminal_receipt(ledger, malformed):
    journal, roster, protocol, _ = planned(
        ledger, ROUTES[1], repeats=1, gemini_terminal_count_policy="gemini-batch-counts-v1"
    )
    shard = roster.shards[0]
    status = finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(shard.items[0].key)],
        batch_stats=malformed,
    )
    assert status["last_poll"]["kind"] == "invalid_receipt"
    assert status["terminal"] is False
    assert ledger.verify()["integrity"] == "verified"


def test_gemini_counts_distinguish_provider_errors_from_delivered_answers(ledger):
    journal, roster, protocol, _ = planned(
        ledger, ROUTES[1], repeats=2, gemini_terminal_count_policy="gemini-batch-counts-v1"
    )
    shard = roster.shards[0]
    first, second = shard.items
    finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [
            gemini_row(first.key, refused=True),
            {"metadata": {"key": second.key}, "error": {"code": 8}},
        ],
        batch_stats={"requestCount": "2", "successfulRequestCount": "1", "failedRequestCount": "1"},
    )
    report = journal.results(RUN_ID, 0)
    assert not report.counts_disagree
    assert [slot.state for slot in report.items] == ["returned", "provider_error"]
    assert report.items[0].generation.finish_reason == "prompt_blocked"
    with pytest.raises(StateError, match="complete frozen result roster"):
        journal.import_results(RUN_ID)
    assert ledger.verify()["integrity"] == "verified"


def test_duplicate_missing_and_unknown_rows_withhold_complete_results(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=3)
    shard = roster.shards[0]
    first, second, third = shard.items
    unknown = "gb-" + "f" * 32
    changed = gemini_row(third.key)
    changed["response"]["modelVersion"] = "unexpected-model"
    finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(first.key), gemini_row(first.key), gemini_row(unknown), changed, {}],
    )

    report = journal.results(RUN_ID, 0)
    assert not report.complete
    assert report.unexpected_keys == (unknown,)
    assert report.malformed_rows == 1
    assert [slot.item.key for slot in report.items] == [first.key, second.key, third.key]
    assert [slot.state for slot in report.items] == ["duplicate", "missing", "model_mismatch"]
    assert report.items[2].generation.returned_model == "unexpected-model"
    assert len(report.items[0].row_digests) == 2


def test_openai_results_fetch_only_terminal_files_and_replay_after_retry(ledger, tmp_path):
    journal, roster, protocol, requests = planned(ledger, ROUTES[0], repeats=2)
    first, second = roster.shards[0].items
    create = journal.claim_creation(
        RUN_ID,
        0,
        input_file_id="file-input",
        verified_file_bytes=batch_payload(protocol, roster, requests, shard_index=0),
    )
    job = {
        **json.loads(create.body),
        "id": "batch_test",
        "object": "batch",
        "status": "in_progress",
    }
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=canonical(job)
    )
    terminal = {
        **job,
        "status": "completed",
        "output_file_id": "file-output",
        "error_file_id": "file-errors",
        "request_counts": {"total": 2, "completed": 1, "failed": 1},
    }
    success = {
        "id": "batch_req_good",
        "custom_id": first.key,
        "error": None,
        "response": {
            "status_code": 200,
            "request_id": "req-good",
            "body": {
                "id": "chatcmpl-good",
                "model": "test-model",
                "usage": {"completion_tokens": 3},
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "return x"},
                        "finish_reason": "stop",
                    }
                ],
            },
        },
    }
    failure = {
        "id": "batch_req_error",
        "custom_id": second.key,
        "response": None,
        "error": {"code": "rate_limit_exceeded", "message": "Please try later"},
    }
    replies = iter(
        [
            ("/v1/batches/batch_test", 200, canonical(terminal)),
            ("/v1/files/file-output/content", 503, b"temporarily unavailable"),
            ("/v1/files/file-errors/content", 200, canonical(failure) + b"\n"),
            ("/v1/files/file-output/content", 200, canonical(success) + b"\n"),
        ]
    )

    def provider(request):
        path, status, payload = next(replies)
        assert request.method == "GET"
        assert request.url.path == path
        return httpx.Response(status, stream=httpx.ByteStream(payload))

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        transport = Transport(protocol.evaluation.model, client=client)
        journal.poll(RUN_ID, 0, transport)
        before = journal.fetch_result_files(RUN_ID, 0, transport)
        assert before.unavailable_files == ("output",)
        with closing(Ledger(ledger.path)) as reopened:
            after = BatchJournal(reopened).fetch_result_files(RUN_ID, 0, transport)
    assert after == journal.results(RUN_ID, 0)
    assert after.unavailable_files == ()
    assert not after.counts_disagree
    assert not after.complete
    assert [slot.state for slot in after.items] == ["returned", "provider_error"]
    assert after.items[0].provider_request_id == "req-good"
    assert after.items[1].provider_error["code"] == "rate_limit_exceeded"
    assert ledger.verify()["events"] == 7
    output = tmp_path / "package"
    sealed = export_ledger_bundle(ledger.path, output)
    assert (
        verify_ledger_bundle(output, expected_manifest_digest=sealed["manifest_sha256"])[
            "integrity"
        ]
        == "verified"
    )


def test_a_lone_surrogate_in_one_answer_does_not_block_the_batch(ledger, tmp_path):
    """Issue 38 follow-up: batch answers keep lone surrogates like direct answers do."""
    from graybench.contracts import lossless_identity
    from graybench.identity import identity
    from graybench.response_audit import report_responses

    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2)
    (shard,) = roster.shards
    first, second = shard.items
    odd = gemini_row(first.key)
    odd["response"]["candidates"][0]["content"]["parts"][0]["text"] = "return '\ud800'"
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    terminal["response"]["inlinedResponses"] = {"inlinedResponses": [odd, gemini_row(second.key)]}
    # Providers send the surrogate as a JSON escape, so the body itself is ASCII.
    body = json.dumps(terminal, sort_keys=True, separators=(",", ":")).encode("ascii")
    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=body))
    ) as client:
        status = journal.poll(RUN_ID, 0, Transport(protocol.evaluation.model, client=client))
    assert status["terminal"] is True
    report = journal.results(RUN_ID, 0)
    assert report.complete
    assert [slot.generation.text for slot in report.items] == ["return '\ud800'", "return 12"]
    imported = journal.import_results(RUN_ID)
    assert ledger.db.execute("SELECT content FROM batch_result_imports").fetchone()[0] == (
        imported.digest
    )
    ledger.verify()
    audit = report_responses(ledger, RUN_ID)
    assert [slot["response_state"] for slot in audit["slots"]] == ["returned", "returned"]
    sealed = export_ledger_bundle(ledger.path, tmp_path / "bundle")
    verify_ledger_bundle(tmp_path / "bundle", expected_manifest_digest=sealed["manifest_sha256"])
    # Valid text keeps its historical digest.
    assert lossless_identity({"text": "return 12"}) == identity({"text": "return 12"})
