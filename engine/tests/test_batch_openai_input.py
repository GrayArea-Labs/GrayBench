"""Test authenticated upload, readback and job creation against the frozen roster."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from email.parser import BytesParser
from email.policy import default
from threading import Event

import httpx
import pytest
from test_batch_plan import RESPONSES_ROUTE, ROUTES, RUN_ID, batch_contract, frozen_inputs

from graybench.batch_evidence import BatchAcceptance, bind_creation, bound_batch_id
from graybench.batch_journal import BatchJournal
from graybench.batch_plan import batch_payload, build_batch_roster
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport

TEST_KEY = "fixture-openai-batch-credential-01234"
TEST_ENV = "GRAYBENCH_TEST_OPENAI_BATCH_KEY"
FILE_ID = "file-verified-input"
FILE_PATH = f"/v1/files/{FILE_ID}/content"
OUTPUT_PATH = "/v1/files/file-verified-output/content"
JOB_PATH = "/v1/batches/batch_verified"


@pytest.fixture(params=(ROUTES[0], RESPONSES_ROUTE), ids=("chat", "responses"))
def setup(ledger, monkeypatch, request):
    monkeypatch.setenv(TEST_ENV, TEST_KEY)
    provider, origin, route = request.param
    evaluation, requests = frozen_inputs(
        provider,
        origin,
        tasks=1,
        repeats=2,
        credential_env=TEST_ENV,
        credential_scope_id="openai/fixture-project",
    )
    protocol = batch_contract(evaluation, route)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    body = batch_payload(protocol, roster, requests, shard_index=0)
    endpoint = "/v1/responses" if provider == "openai-responses" else "/v1/chat/completions"
    return journal, roster.shards[0], evaluation.model, body, endpoint


def remote(status, content):
    return httpx.Response(status, stream=httpx.ByteStream(content))


def uploaded(shard):
    return canonical(
        {
            "object": "file",
            "id": FILE_ID,
            "filename": f"{shard.name}.jsonl",
            "bytes": shard.input_bytes,
            "purpose": "batch",
        }
    )


def accepted_job(shard, endpoint="/v1/chat/completions"):
    return {
        "object": "batch",
        "id": "batch_verified",
        "completion_window": "24h",
        "endpoint": endpoint,
        "input_file_id": FILE_ID,
        "metadata": {"graybench_job": shard.name, "input_sha256": shard.input_sha256},
    }


def responses_body(replicate, text):
    return {
        "id": f"resp-{replicate}",
        "model": "test-model",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "phase": phase,
                "content": [{"type": "output_text", "text": content}],
            }
            for phase, content in (
                ("commentary", "I'll work through the task."),
                ("final_answer", text),
            )
        ],
    }


def output_rows(shard, endpoint):
    return b"".join(
        canonical(
            {
                "id": f"batch_req_{item.replicate}",
                "custom_id": item.key,
                "error": None,
                "response": {
                    "status_code": 200,
                    "request_id": f"request-{item.replicate}",
                    "body": responses_body(item.replicate, f"return {item.replicate}")
                    if endpoint == "/v1/responses"
                    else {
                        "id": f"chatcmpl-{item.replicate}",
                        "model": "test-model",
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": f"return {item.replicate}",
                                },
                                "finish_reason": "stop",
                            }
                        ],
                    },
                },
            }
        )
        + b"\n"
        for item in reversed(shard.items)
    )


def test_restart_reuses_upload_and_creates_only_after_exact_readback(ledger, setup, tmp_path):
    journal, shard, model, body, endpoint = setup
    calls = []

    def provider(request):
        assert request.headers["authorization"] == f"Bearer {TEST_KEY}"
        method, path = request.method, request.url.path
        calls.append((method, path))
        if path == "/v1/files":
            assert method == "POST"
            with closing(Ledger(ledger.path, readonly=True)) as reader:
                assert BatchJournal(reader).input_status(RUN_ID, 0)["state"] == "upload_unconfirmed"
            content_type = request.headers["content-type"].encode("ascii")
            form = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + content_type + b"\r\n\r\n" + request.content
            )
            purpose, file = list(form.iter_parts())
            assert purpose.get_param("name", header="content-disposition") == "purpose"
            assert purpose.get_payload(decode=True) == b"batch"
            assert file.get_param("name", header="content-disposition") == "file"
            assert file.get_filename() == f"{shard.name}.jsonl"
            assert file.get_payload(decode=True) == body
            return remote(200, uploaded(shard))
        if path == FILE_PATH:
            assert method == "GET" and request.content == b""
            if calls.count(("GET", FILE_PATH)) == 1:
                return remote(503, b'{"error":"temporary"}')
            return remote(200, body)
        if path == JOB_PATH:
            assert method == "GET"
            return remote(
                200,
                canonical(
                    {
                        **accepted_job(shard, endpoint),
                        "status": "completed",
                        "output_file_id": "file-verified-output",
                        "error_file_id": None,
                        "request_counts": {"total": 2, "completed": 2, "failed": 0},
                    }
                ),
            )
        if path == OUTPUT_PATH:
            assert method == "GET"
            return remote(200, output_rows(shard, endpoint))
        assert path == "/v1/batches" and method == "POST"
        with closing(Ledger(ledger.path, readonly=True)) as reader:
            saved = BatchJournal(reader)
            assert saved.input_status(RUN_ID, 0)["state"] == "input_verified"
            assert saved.status(RUN_ID, 0)["state"] == "submission_unconfirmed"
        sent = json.loads(request.content)
        assert sent == {
            "completion_window": "24h",
            "endpoint": endpoint,
            "input_file_id": FILE_ID,
            "metadata": {"graybench_job": shard.name, "input_sha256": shard.input_sha256},
        }
        return remote(200, canonical(accepted_job(shard, endpoint)))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(model, client=http)
        with pytest.raises(StateError, match="verified provider upload"):
            journal.submit(RUN_ID, 0, transport)
        assert journal.prepare_input(RUN_ID, 0, transport)["state"] == "uploaded"
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            assert resumed.prepare_input(RUN_ID, 0, transport)["state"] == "input_verified"
            assert resumed.submit(RUN_ID, 0, transport)["job_id"] == "batch_verified"
            with pytest.raises(StateError, match="already claimed"):
                resumed.submit(RUN_ID, 0, transport)
            assert resumed.poll(RUN_ID, 0, transport)["terminal"]
            assert resumed.fetch_result_files(RUN_ID, 0, transport).complete
            imported = resumed.import_results(RUN_ID)
            assert [slot.generation.text for slot in imported.shards[0].items] == [
                "return 0",
                "return 1",
            ]
    assert calls == [
        ("POST", "/v1/files"),
        ("GET", FILE_PATH),
        ("GET", FILE_PATH),
        ("POST", "/v1/batches"),
        ("GET", JOB_PATH),
        ("GET", OUTPUT_PATH),
    ]
    package = tmp_path / "sealed"
    exported = export_ledger_bundle(ledger.path, package)
    verified = verify_ledger_bundle(package, expected_manifest_digest=exported["manifest_sha256"])
    assert verified["integrity"] == "verified"
    assert TEST_KEY.encode() not in (package / "ledger.sqlite").read_bytes()


def test_responses_claim_requires_verified_provider_upload(setup):
    journal, _, _, body, endpoint = setup
    if endpoint != "/v1/responses":
        pytest.skip("Historical Chat Completions claims can use legacy file evidence")
    with pytest.raises(StateError, match="verified provider upload"):
        journal.claim_creation(RUN_ID, 0, input_file_id=FILE_ID, verified_file_bytes=body)
    assert journal.status(RUN_ID, 0)["state"] == "ready"


def test_openai_receipt_must_match_the_frozen_endpoint(setup):
    journal, shard, _, _, endpoint = setup
    registration = journal._registration(RUN_ID)
    _, claim = bind_creation(
        registration, 0, input_file_id=FILE_ID, file_read_sha256=shard.input_sha256
    )
    other = "/v1/chat/completions" if endpoint == "/v1/responses" else "/v1/responses"
    receipt = BatchAcceptance(
        method="POST",
        path="/batches",
        http_status=200,
        body=canonical(accepted_job(shard, other)).decode(),
    )
    with pytest.raises(ValueError, match="does not match the frozen batch"):
        bound_batch_id(registration, 0, claim, receipt)


@pytest.mark.parametrize("mode", ("timeout", "wrong_file", "wrong_readback"))
def test_uncertain_or_conflicting_upload_cannot_start_a_generation(ledger, setup, mode):
    journal, shard, model, body, _ = setup
    calls = []

    def provider(request):
        method, path = request.method, request.url.path
        calls.append((method, path))
        if path == FILE_PATH:
            assert mode == "wrong_readback" and method == "GET"
            return remote(200, b" " + body[1:])
        assert path == "/v1/files" and method == "POST"
        if mode == "timeout":
            raise httpx.ReadTimeout("upload acknowledgment lost", request=request)
        if mode == "wrong_file":
            value = json.loads(uploaded(shard))
            value["purpose"] = "fine-tune"
            return remote(200, canonical(value))
        return remote(200, uploaded(shard))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(model, client=http)
        state = journal.prepare_input(RUN_ID, 0, transport)
        expected = "input_conflict" if mode == "wrong_readback" else "upload_unconfirmed"
        assert state["state"] == expected
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            assert resumed.prepare_input(RUN_ID, 0, transport) == state
            with pytest.raises(StateError, match="verified provider upload"):
                resumed.submit(RUN_ID, 0, transport)
            with pytest.raises(StateError, match="verified provider upload"):
                resumed.claim_creation(RUN_ID, 0, input_file_id=FILE_ID, verified_file_bytes=body)
        assert journal.status(RUN_ID, 0)["state"] == "ready"
    expected_calls = [("POST", "/v1/files")]
    if mode == "wrong_readback":
        expected_calls.append(("GET", FILE_PATH))
    assert calls == expected_calls
    assert ledger.verify()["integrity"] == "verified"


def test_late_inconsistent_readback_blocks_use_of_existing_job(ledger, setup):
    journal, shard, model, body, endpoint = setup
    started, release = Event(), Event()

    def slow_provider(request):
        if request.url.path == "/v1/files":
            return remote(200, uploaded(shard))
        assert request.url.path == FILE_PATH
        started.set()
        assert release.wait(10)
        return remote(200, b"x" + body[1:])

    def fast_provider(request):
        if request.url.path == FILE_PATH:
            return remote(200, body)
        assert request.method == "POST" and request.url.path == "/v1/batches"
        return remote(200, canonical(accepted_job(shard, endpoint)))

    def stale_read():
        with (
            closing(Ledger(ledger.path)) as reopened,
            httpx.Client(transport=httpx.MockTransport(slow_provider)) as http,
        ):
            return BatchJournal(reopened).prepare_input(RUN_ID, 0, Transport(model, client=http))

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(stale_read)
        try:
            assert started.wait(10)
            with httpx.Client(transport=httpx.MockTransport(fast_provider)) as http:
                transport = Transport(model, client=http)
                assert journal.prepare_input(RUN_ID, 0, transport)["state"] == "input_verified"
                assert journal.submit(RUN_ID, 0, transport)["state"] == "accepted"
        finally:
            release.set()
        assert future.result(timeout=10)["state"] == "input_conflict"
    assert journal.status(RUN_ID, 0)["state"] == "input_conflict"
    with pytest.raises(StateError, match="complete"):
        journal.import_results(RUN_ID)
    assert ledger.verify()["integrity"] == "verified"
