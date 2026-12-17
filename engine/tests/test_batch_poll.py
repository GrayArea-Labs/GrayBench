"""Polling uses the recorded job identity and preserves read-only receipts."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import httpx
import pytest
from test_batch_journal import gemini_ack, registered
from test_batch_plan import ROUTES, RUN_ID, batch_contract, frozen_inputs

from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport


def gemini_status(shard, *, state, job_id="batches/test-operation"):
    metadata = {
        "name": job_id,
        "displayName": shard.name,
        "model": "models/test-model",
        "state": state,
    }
    if state == "BATCH_STATE_SUCCEEDED":
        return canonical(
            {
                "name": job_id,
                "metadata": metadata,
                "done": True,
                "response": {"inlinedResponses": [{"metadata": {"key": shard.items[0].key}}]},
            }
        )
    return canonical({"name": job_id, "metadata": metadata})


def test_gemini_polls_resume_and_preserve_transient_reads(ledger, tmp_path):
    from graybench.batch_journal import BatchJournal

    journal, roster, protocol, _ = registered(ledger, ROUTES[1])
    shard = roster.shards[0]
    job = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=job.path, http_status=200, body=gemini_ack(shard)
    )
    steps = iter(
        (
            (503, b'{"error":{"status":"UNAVAILABLE"}}'),
            None,
            (200, gemini_status(shard, state="BATCH_STATE_RUNNING")),
            (200, gemini_status(shard, state="BATCH_STATE_SUCCEEDED")),
        )
    )
    calls = []

    def provider(request):
        calls.append((request.method, str(request.url)))
        reply = next(steps)
        if reply is None:
            raise httpx.ReadTimeout("Fixture read timeout", request=request)
        status, body = reply
        return httpx.Response(status, stream=httpx.ByteStream(body))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(protocol.evaluation.model, client=http)
        assert journal.poll(RUN_ID, 0, transport)["last_poll"]["kind"] == "http_error"
        with closing(Ledger(ledger.path)) as restarted:
            resumed = BatchJournal(restarted)
            observation = resumed.poll(RUN_ID, 0, transport)
            assert observation["last_poll"]["kind"] == "transport_error"
            assert observation["last_poll"]["error_type"] == "ReadTimeout"
            running = resumed.poll(RUN_ID, 0, transport)
            assert running["provider_state"] == "BATCH_STATE_RUNNING"
            assert running["terminal"] is False
            completed = resumed.poll(RUN_ID, 0, transport)
            assert completed["provider_state"] == "BATCH_STATE_SUCCEEDED"
            assert completed["terminal"] is True
            assert completed["poll_count"] == 4
            assert resumed.poll(RUN_ID, 0, transport) == completed

    assert (
        calls
        == [("GET", "https://generativelanguage.googleapis.com/v1beta/batches/test-operation")] * 4
    )
    assert ledger.verify()["events"] == 7
    bundle = export_ledger_bundle(ledger.path, tmp_path / "evidence")
    assert (
        verify_ledger_bundle(
            tmp_path / "evidence", expected_manifest_digest=bundle["manifest_sha256"]
        )["integrity"]
        == "verified"
    )


def test_poll_cannot_query_a_different_origin_or_a_job_without_acceptance(ledger):
    journal, roster, protocol, _ = registered(ledger, ROUTES[1])
    create = journal.claim_creation(RUN_ID, 0)

    def provider(_request):
        pytest.fail("Read should have been blocked before issuing anything")

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        expected = Transport(protocol.evaluation.model, client=http)
        with pytest.raises(StateError, match="accepted job ID"):
            journal.poll(RUN_ID, 0, expected)
        journal.record_acceptance(
            RUN_ID,
            0,
            method="POST",
            path=create.path,
            http_status=200,
            body=gemini_ack(roster.shards[0]),
        )
        changed = protocol.evaluation.model.model_copy(update={"base_url": "https://example.com"})
        with pytest.raises(StateError, match="frozen model"):
            journal.poll(RUN_ID, 0, Transport(changed, client=http))
    assert ledger.verify()["events"] == 3


def test_unmatched_job_response_is_retained_without_becoming_a_status(ledger):
    journal, roster, protocol, _ = registered(ledger, ROUTES[1])
    shard = roster.shards[0]
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    body = gemini_status(shard, state="BATCH_STATE_SUCCEEDED", job_id="batches/other-job")
    with httpx.Client(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, content=body))
    ) as http:
        result = journal.poll(RUN_ID, 0, Transport(protocol.evaluation.model, client=http))
    assert result["last_poll"]["kind"] == "invalid_receipt"
    assert result["terminal"] is False
    assert result["provider_state"] is None
    assert ledger.verify()["events"] == 4


def test_openai_terminal_receipt_retains_the_bound_file_ids(ledger):
    from graybench.batch_plan import batch_payload

    journal, roster, protocol, requests = registered(ledger, ROUTES[0])
    public_input = batch_payload(protocol, roster, requests, shard_index=0)
    create = journal.claim_creation(
        RUN_ID, 0, input_file_id="file-input", verified_file_bytes=public_input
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
    completed = {
        **job,
        "status": "completed",
        "output_file_id": "file-output",
        "error_file_id": "file-errors",
    }

    def provider(request):
        assert request.method == "GET"
        assert str(request.url) == "https://api.openai.com/v1/batches/batch_test"
        return httpx.Response(200, stream=httpx.ByteStream(canonical(completed)))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        status = journal.poll(RUN_ID, 0, Transport(protocol.evaluation.model, client=http))
    assert status["terminal"] is True
    assert status["last_poll"]["output_file_id"] == "file-output"
    assert status["last_poll"]["error_file_id"] == "file-errors"
    capture = journal.terminal_poll(RUN_ID, 0)
    assert capture.digest == status["terminal_receipt"]
    assert capture.evidence["response_body"].encode() == canonical(completed)


def test_poll_rejects_a_different_response_limit_before_the_request(ledger):
    journal, roster, protocol, _ = registered(ledger, ROUTES[1])
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID,
        0,
        method="POST",
        path=create.path,
        http_status=200,
        body=gemini_ack(roster.shards[0]),
    )

    def provider(_request):
        pytest.fail("Poll should be rejected before issuing a GET")

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        mismatched = Transport(protocol.evaluation.model, client=http, max_response_bytes=2048)
        with pytest.raises(StateError, match="frozen batch response limit"):
            journal.poll(RUN_ID, 0, mismatched)
    assert ledger.verify()["events"] == 3


@pytest.mark.parametrize(
    "change,conflicting",
    [
        ("reordered", False),
        ("response", True),
        ("counts", True),
        ("omitted-counts", False),
        ("zero-counts", False),
    ],
)
def test_concurrent_terminal_polls_agree_by_result_content(ledger, change, conflicting):
    from graybench.batch_journal import BatchJournal
    from graybench.batch_plan import build_batch_roster

    provider, origin, route = ROUTES[1]
    evaluation, requests = frozen_inputs(provider, origin, tasks=1, repeats=2)
    policy = (
        "gemini-batch-counts-v1" if change in {"counts", "omitted-counts", "zero-counts"} else None
    )
    protocol = batch_contract(evaluation, route, gemini_terminal_count_policy=policy)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    shard = roster.shards[0]
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    first_rows = [
        {"metadata": {"key": item.key}, "response": {"responseId": f"response-{item.replicate}"}}
        for item in shard.items
    ]
    other_rows = first_rows[::-1]
    if change == "response":
        other_rows[0] = {**other_rows[0], "response": {"responseId": "different-result"}}
    first_counts = {"requestCount": "2", "successfulRequestCount": "2"} if policy else None
    other_counts = first_counts
    if change == "counts":
        other_counts = {
            "requestCount": "2",
            "successfulRequestCount": "1",
            "failedRequestCount": "1",
        }
    elif change == "omitted-counts":
        other_counts = None
    elif change == "zero-counts":
        other_counts = {"requestCount": 2, "successfulRequestCount": 2, "pendingRequestCount": 0}
    ready = Barrier(2)

    def poll(rows, counts):
        terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
        terminal["response"]["inlinedResponses"] = rows
        if counts is not None:
            terminal["metadata"]["batchStats"] = counts

        def provider(_request):
            ready.wait(timeout=10)
            return httpx.Response(200, stream=httpx.ByteStream(canonical(terminal)))

        with (
            closing(Ledger(ledger.path)) as connection,
            httpx.Client(transport=httpx.MockTransport(provider)) as http,
        ):
            transport = Transport(evaluation.model, client=http)
            BatchJournal(connection).poll(RUN_ID, 0, transport)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(poll, first_rows, first_counts),
            executor.submit(poll, other_rows, other_counts),
        ]
        for future in futures:
            future.result(timeout=15)
    status = journal.status(RUN_ID, 0)
    assert status["poll_count"] == 2
    assert status.get("terminal_conflict", False) is conflicting
    assert ("terminal_receipt" in status) is not conflicting
    assert ledger.verify()["events"] == 5
