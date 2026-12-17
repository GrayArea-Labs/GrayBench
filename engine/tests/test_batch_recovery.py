"""Transport-backed recovery resumes a committed batch without another POST."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import httpx
import pytest
from test_batch_journal import gemini_ack
from test_batch_openai_input import (
    FILE_PATH,
    accepted_job,
    remote,
    uploaded,
)
from test_batch_openai_input import setup as openai_input_fixture
from test_batch_plan import RUN_ID
from test_batch_submission import TEST_KEY
from test_batch_submission import registered_gemini as gemini_submission_fixture

from graybench.batch_journal import BatchJournal
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport

registered_openai = openai_input_fixture
registered_gemini = gemini_submission_fixture


def test_gemini_recovery_checks_authentication_roster_and_exact_id_after_restart(
    ledger, registered_gemini, tmp_path
):
    journal, roster, protocol, _ = registered_gemini
    (shard,) = roster.shards
    model = protocol.evaluation.model
    calls = []
    recovered_id = "batches/confirmed"
    expected = "/v1beta/" + recovered_id
    failed = json.loads(gemini_ack(shard, job_id=recovered_id))
    failed["metadata"]["state"] = "BATCH_STATE_FAILED"
    failed.update(done=True, error={"code": 13, "message": "Fixture generation failed"})
    replies = iter(
        (
            remote(503, b"temporarily unavailable"),
            remote(200, gemini_ack(shard, job_id="batches/different")),
            remote(200, gemini_ack(shard, job_id=recovered_id)),
            remote(200, canonical(failed)),
        )
    )

    def provider(request):
        assert request.headers["x-goog-api-key"] == TEST_KEY
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            raise httpx.ReadTimeout("create reply lost", request=request)
        assert request.method == "GET" and request.url.path == expected
        return next(replies)

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        transport = Transport(model, client=client, max_response_bytes=1024)
        with pytest.raises(StateError, match="unconfirmed creation claim"):
            journal.recover(RUN_ID, 0, recovered_id, transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            with pytest.raises(StateError, match="Malformed provider batch ID"):
                resumed.recover(RUN_ID, 0, recovered_id + "?key=wrong", transport)
            with pytest.raises(StateError, match="authenticated HTTP capture"):
                resumed.record_acceptance(
                    RUN_ID,
                    0,
                    method="GET",
                    path="/" + recovered_id,
                    http_status=200,
                    body=gemini_ack(shard, job_id=recovered_id),
                )
            assert (
                resumed.recover(RUN_ID, 0, recovered_id, transport)["state"]
                == "submission_unconfirmed"
            )
            assert (
                resumed.recover(RUN_ID, 0, recovered_id, transport)["state"]
                == "submission_unconfirmed"
            )
            recovered = resumed.recover(RUN_ID, 0, recovered_id, transport)
            assert recovered["state"] == "accepted" and recovered["job_id"] == recovered_id
            assert resumed.recover(RUN_ID, 0, recovered_id, transport) == recovered
            terminal = resumed.poll(RUN_ID, 0, transport)
            assert terminal["terminal"] and terminal["provider_state"] == "BATCH_STATE_FAILED"
            assert not resumed.results(RUN_ID, 0).complete
            with pytest.raises(StateError, match="complete"):
                resumed.import_results(RUN_ID)
    assert calls == [
        ("POST", "/v1beta/models/test-model:batchGenerateContent"),
        ("GET", expected),
        ("GET", expected),
        ("GET", expected),
        ("GET", expected),
    ]
    package = tmp_path / "recovered"
    exported = export_ledger_bundle(ledger.path, package)
    assert (
        verify_ledger_bundle(package, expected_manifest_digest=exported["manifest_sha256"])[
            "integrity"
        ]
        == "verified"
    )
    rows = ledger.db.execute(
        "SELECT content, observed_job_id FROM batch_recovery_reads ORDER BY ordinal"
    ).fetchall()
    captures = [ledger.blob(row["content"]) for row in rows]
    assert [item["http_status"] for item in captures] == [503, 200, 200]
    assert [row["observed_job_id"] for row in rows] == [None, None, recovered_id]
    assert TEST_KEY.encode() not in (package / "ledger.sqlite").read_bytes()


def test_openai_recovery_uses_the_verified_upload_and_never_resubmits(ledger, registered_openai):
    journal, shard, model, body, endpoint = registered_openai
    job = accepted_job(shard, endpoint)
    recovered_id = job["id"]
    calls = []

    def provider(request):
        method, path = request.method, request.url.path
        calls.append((method, path))
        if path == "/v1/files":
            return remote(200, uploaded(shard))
        if path == FILE_PATH:
            return remote(200, body)
        if path == "/v1/batches":
            raise httpx.ReadTimeout("create reply lost", request=request)
        assert request.method == "GET" and path == f"/v1/batches/{recovered_id}"
        reads = calls.count(("GET", path))
        document = {**job, "input_file_id": "file-other"} if reads == 1 else job
        if reads > 2:
            document = {**job, "status": "failed", "errors": {"data": [{"code": "fixture"}]}}
        return remote(200, canonical(document))

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        transport = Transport(model, client=client)
        assert journal.prepare_input(RUN_ID, 0, transport)["state"] == "input_verified"
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            assert (
                resumed.recover(RUN_ID, 0, recovered_id, transport)["state"]
                == "submission_unconfirmed"
            )
            assert resumed.recover(RUN_ID, 0, recovered_id, transport)["job_id"] == recovered_id
            assert resumed.poll(RUN_ID, 0, transport)["provider_state"] == "failed"
            assert not resumed.results(RUN_ID, 0).complete
    assert calls == [
        ("POST", "/v1/files"),
        ("GET", FILE_PATH),
        ("POST", "/v1/batches"),
        ("GET", f"/v1/batches/{recovered_id}"),
        ("GET", f"/v1/batches/{recovered_id}"),
        ("GET", f"/v1/batches/{recovered_id}"),
    ]
    assert ledger.verify()["integrity"] == "verified"


def test_two_authenticated_recovery_ids_quarantine_the_shard(ledger, registered_gemini):
    journal, roster, protocol, _ = registered_gemini
    (shard,) = roster.shards
    journal.claim_creation(RUN_ID, 0)
    barrier = Barrier(2)
    job_ids = ("batches/first", "batches/second")

    def recover(job_id):
        def provider(request):
            assert request.method == "GET" and request.url.path == "/v1beta/" + job_id
            barrier.wait(timeout=10)
            return remote(200, gemini_ack(shard, job_id=job_id))

        with (
            closing(Ledger(ledger.path)) as reopened,
            httpx.Client(transport=httpx.MockTransport(provider)) as client,
        ):
            transport = Transport(protocol.evaluation.model, client=client, max_response_bytes=1024)
            return BatchJournal(reopened).recover(RUN_ID, 0, job_id, transport)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(recover, job_id) for job_id in job_ids]
        [future.result(timeout=15) for future in futures]
    assert journal.status(RUN_ID, 0) == {"state": "submission_conflict"}
    accepted = ledger.db.execute(
        "SELECT count(*) FROM batch_job_steps WHERE stage='accepted'"
    ).fetchone()[0]
    assert accepted == 1
    with pytest.raises(StateError, match="complete"):
        journal.import_results(RUN_ID)
    assert ledger.verify()["integrity"] == "verified"
