"""Exercise the guarded batch workflow through its public CLI."""

import json
import os
import sys
from contextlib import closing, contextmanager
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from provider_fixtures import fixture_settings
from test_batch_anthropic import (
    CREATE_PATH as CLAUDE_CREATE,
)
from test_batch_anthropic import (
    JOB_ID as CLAUDE_JOB_ID,
)
from test_batch_anthropic import (
    JOB_PATH as CLAUDE_JOB,
)
from test_batch_anthropic import (
    ORIGIN as CLAUDE_ORIGIN,
)
from test_batch_anthropic import (
    OUTPUT_PATH as CLAUDE_OUTPUT,
)
from test_batch_anthropic import (
    ROUTE as CLAUDE_ROUTE,
)
from test_batch_anthropic import (
    claude_job,
    claude_metadata,
    claude_row,
    jsonl,
)
from test_batch_campaign import frozen_judge
from test_batch_journal import gemini_ack
from test_batch_metadata import gemini_metadata
from test_batch_openai_input import (
    FILE_PATH,
    JOB_PATH,
    OUTPUT_PATH,
    accepted_job,
    responses_body,
    uploaded,
)
from test_batch_plan import RESPONSES_ROUTE, ROUTES, RUN_ID, batch_contract, frozen_inputs
from test_batch_poll import gemini_status
from test_batch_results import finish_gemini, gemini_row, planned

from graybench import cli
from graybench.batch_journal import BatchJournal
from graybench.batch_plan import batch_payload, build_batch_roster
from graybench.campaign_setup import build_setup
from graybench.contracts import BATCH_MODEL_METADATA, ModelSpec
from graybench.datasets import load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle
from graybench.providers import adapter
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
ENV = "GRAYBENCH_TEST_BATCH_CLI_KEY"
SECRET = "fixture-credential-for-batch-cli-01234"


@pytest.fixture
def run_cli(monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["graybench", *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    return run


def test_batch_cli_replays_an_unguarded_archive_without_provider_access(
    ledger, tmp_path, monkeypatch, run_cli
):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=1)
    (shard,) = roster.shards
    finish_gemini(journal, shard, protocol.evaluation.model, [gemini_row(shard.items[0].key)])

    def forbidden(*_args, **_kwargs):
        pytest.fail("Offline batch reporting tried to construct a provider transport")

    monkeypatch.setattr(cli.batch, "Transport", forbidden)
    state = run_cli("batch", "status", ledger.path, RUN_ID)
    assert state["shards"][0]["terminal"]
    expected = run_cli("batch", "report", ledger.path, RUN_ID)
    assert expected["pass_at_1"] is None
    assert expected["score_blockers"] == ["control_plan_missing"]
    archive = tmp_path / "archived"
    manifest = export_ledger_bundle(ledger.path, archive)
    assert (
        run_cli(
            "batch", "replay", archive, RUN_ID, "--manifest-sha256", manifest["manifest_sha256"]
        )
        == expected
    )
    with closing(Ledger(ledger.path, readonly=True)) as reopened:
        assert reopened.verify()["chain_head"] == expected["chain_head"]


def test_batch_cli_recovers_retained_gemini_body_after_frozen_capture_limit(
    ledger, tmp_path, monkeypatch, run_cli
):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2, max_response_bytes=1024)
    (shard,) = roster.shards
    first, second = shard.items
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    terminal["response"]["inlinedResponses"] = [
        gemini_row(second.key, refused=True),
        gemini_row(first.key),
    ]
    terminal["metadata"]["batchStats"] = {"requestCount": "2", "successfulRequestCount": "2"}
    # The response remains a normal result document when it exceeds the old capture cap.
    terminal["metadata"]["diagnosticPadding"] = " " * 1024
    raw = canonical(terminal)
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, stream=httpx.ByteStream(raw))
        )
    ) as client:
        transport = Transport(protocol.evaluation.model, client=client, max_response_bytes=1024)
        status = journal.poll(RUN_ID, 0, transport)
    assert status["last_poll"]["kind"] == "transport_error" and not status["terminal"]
    before = ledger.verify()

    def forbidden(*_args, **_kwargs):
        pytest.fail("Retained Gemini recovery attempted to construct a provider transport")

    monkeypatch.setattr(cli.batch, "Transport", forbidden)
    body = tmp_path / "retained.json"
    body.write_bytes(raw)
    output = tmp_path / "export.json"
    command = ("batch", "recover-inline", ledger.path, RUN_ID, output, "--response", "0", body)
    proof = run_cli(*command)
    assert proof["answers"] == 2 and proof["publication_eligible"] is False
    assert proof["source_chain_head"] == before["chain_head"]
    assert proof["shards"][0]["provenance"] == "operator_supplied_body"
    assert proof["shards"][0]["body_sha256"] == sha256(raw).hexdigest()
    assert proof["export_sha256"] == sha256(output.read_bytes()).hexdigest()
    answer = json.loads(output.read_bytes())["tasks"][0]
    assert answer["completions"] == ["return 12", ""]
    original = journal._registration(RUN_ID).requests[first.task_key]
    assert answer["task_prompt"] == original.body["contents"][0]["parts"][0]["text"]
    assert run_cli(*command, "--check") == proof
    with pytest.raises(StateError, match="at most one retained body"):
        run_cli(*command, "--response", "0", body, "--check")

    for invalid in ("wrong job", "missing row", "wrong count"):
        changed = json.loads(raw)
        if invalid == "wrong job":
            changed["name"] = changed["metadata"]["name"] = "batches/different-operation"
            message = "differ from the accepted batch"
        elif invalid == "missing row":
            changed["response"]["inlinedResponses"].pop()
            changed["metadata"].pop("batchStats")
            message = "complete frozen result roster"
        else:
            changed["metadata"]["batchStats"]["successfulRequestCount"] = "1"
            message = "contradictory Gemini batch counts"
        body.write_bytes(canonical(changed))
        with pytest.raises(StateError, match=message):
            run_cli(*command, "--check")
    assert sha256(output.read_bytes()).hexdigest() == proof["export_sha256"]
    assert ledger.verify() == before


def test_batch_cli_retrieves_only_the_accepted_oversized_gemini_result(
    ledger, tmp_path, monkeypatch, run_cli
):
    provider, origin, route = ROUTES[1]
    evaluation, requests = frozen_inputs(
        provider,
        origin,
        tasks=1,
        repeats=1,
        credential_env=ENV,
        credential_scope_id="gemini/fixture-project",
    )
    # An accepted job can outlive the engine source used to dispatch it.
    requests = {
        key: request.model_copy(update={"adapter_code_digest": "d" * 64})
        for key, request in requests.items()
    }
    evaluation = evaluation.model_copy(
        update={"request_digests": {key: request.digest for key, request in requests.items()}}
    )
    protocol = batch_contract(evaluation, route, max_response_bytes=1024)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    (shard,) = roster.shards
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    terminal["response"]["inlinedResponses"] = [gemini_row(shard.items[0].key)]
    terminal["metadata"]["diagnosticPadding"] = "π" * 1024
    raw = canonical(terminal)
    assert len(raw) > 1024
    response = raw
    calls = []

    def send(request):
        calls.append((request.method, str(request.url), request.headers["x-goog-api-key"]))
        return httpx.Response(200, stream=httpx.ByteStream(response))

    monkeypatch.setenv(ENV, SECRET)
    monkeypatch.setattr(
        cli.batch,
        "Transport",
        lambda spec, **kwargs: Transport(
            spec, client=httpx.Client(transport=httpx.MockTransport(send)), **kwargs
        ),
    )
    capture = tmp_path / "capture"
    command = ("batch", "retrieve-inline", ledger.path, RUN_ID, 0, capture)
    with pytest.raises(StateError, match="accepted job"):
        run_cli(*command, "--max-response-bytes", 8192)
    assert not calls and not capture.exists()

    before_acceptance = ledger.verify()["chain_head"]
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    before = ledger.verify()
    with pytest.raises(StateError, match="limit"):
        run_cli(*command, "--max-response-bytes", 67108865)
    assert not calls and not capture.exists()

    with pytest.raises(StateError, match="exceeded the response limit"):
        run_cli(*command, "--max-response-bytes", 1024)
    assert len(calls) == 1 and not capture.exists()

    changed = json.loads(raw)
    changed["name"] = changed["metadata"]["name"] = "batches/wrong-operation"
    response = canonical(changed)
    with pytest.raises(StateError, match="differ from the accepted batch"):
        run_cli(*command, "--max-response-bytes", 8192)
    assert len(calls) == 2 and not capture.exists()

    response = raw
    proof = run_cli(*command, "--max-response-bytes", 8192)
    assert calls == [("GET", origin + "/batches/test-operation", SECRET)] * 3
    assert (capture / "response.json").read_bytes() == raw
    assert SECRET.encode() not in (capture / "receipt.json").read_bytes()
    assert proof["provider_requests"] == 1 and proof["new_generations"] == 0
    assert proof["original_adapter_code_digest"] == "d" * 64
    assert proof["read_adapter_code_digest"] != proof["original_adapter_code_digest"]
    assert proof["publication_eligible"] is False
    assert proof["body_sha256"] == sha256(raw).hexdigest()
    with pytest.raises(StateError, match="exists"):
        run_cli(*command, "--max-response-bytes", 8192)
    assert len(calls) == 3
    assert ledger.verify() == before
    assert "terminal_receipt" not in journal.status(RUN_ID, 0)

    # Later events can extend the ledger without invalidating its capture ancestor.
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                200, stream=httpx.ByteStream(gemini_status(shard, state="BATCH_STATE_RUNNING"))
            )
        )
    ) as client:
        with pytest.raises(ValueError, match="Adapter code differs"):
            journal.poll(
                RUN_ID, 0, Transport(evaluation.model, client=client, max_response_bytes=1024)
            )
    journal.register(protocol, build_batch_roster(protocol, requests, run_id="2" * 32), requests)
    advanced = ledger.verify()
    assert advanced["chain_head"] != before["chain_head"]
    monkeypatch.delenv(ENV)
    checked = run_cli(*command, "--check")
    assert checked == {**proof, "provider_requests": 0}
    export = tmp_path / "export.json"
    recovered = run_cli(
        "batch", "recover-inline", ledger.path, RUN_ID, export, "--capture", 0, capture
    )
    row = recovered["shards"][0]
    assert row["provenance"] == "graybench_http_capture"
    assert (
        row["capture_receipt_sha256"] == sha256((capture / "receipt.json").read_bytes()).hexdigest()
    )
    assert json.loads(export.read_bytes())["tasks"][0]["completions"] == ["return 12"]
    assert len(calls) == 3 and ledger.verify() == advanced
    receipt_file = capture / "receipt.json"
    receipt_bytes = receipt_file.read_bytes()
    receipt = json.loads(receipt_bytes)
    receipt["source_chain_head"] = before_acceptance
    receipt_file.write_bytes(canonical(receipt))
    with pytest.raises(StateError, match="ledger history"):
        run_cli(*command, "--check")
    receipt_file.write_bytes(receipt_bytes)
    (capture / "response.json").write_bytes(raw.replace(b"return 12", b"return 13"))
    with pytest.raises(StateError, match="digest"):
        run_cli(*command, "--check")


def test_recovered_gemini_export_combines_shards_and_rejects_conflicting_saved_body(
    ledger, tmp_path, run_cli
):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2, max_items=1)
    recorded, retained = roster.shards
    bodies = []
    for shard in (recorded, retained):
        job_id = f"batches/test-shard-{shard.index}"
        create = journal.claim_creation(RUN_ID, shard.index)
        journal.record_acceptance(
            RUN_ID,
            shard.index,
            method="POST",
            path=create.path,
            http_status=200,
            body=gemini_ack(shard, job_id=job_id),
        )
        terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED", job_id=job_id))
        (item,) = shard.items
        terminal["response"]["inlinedResponses"] = [
            gemini_row(item.key, refused=shard.index == retained.index)
        ]
        bodies.append(canonical(terminal))
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, stream=httpx.ByteStream(bodies[0]))
        )
    ) as client:
        transport = Transport(protocol.evaluation.model, client=client)
        journal.poll(RUN_ID, recorded.index, transport)

    body = tmp_path / "retained.json"
    body.write_bytes(bodies[1])
    output = tmp_path / "export.json"
    command = (
        "batch",
        "recover-inline",
        ledger.path,
        RUN_ID,
        output,
        "--response",
        retained.index,
        body,
    )
    evidence = run_cli(*command)
    assert [entry["provenance"] for entry in evidence["shards"]] == [
        "recorded_terminal_capture",
        "operator_supplied_body",
    ]
    assert json.loads(output.read_bytes())["tasks"][0]["completions"] == ["return 12", ""]
    assert run_cli(*command, "--check") == evidence

    changed = json.loads(bodies[0])
    first_row = changed["response"]["inlinedResponses"][0]
    first_row["response"]["candidates"][0]["content"]["parts"][0]["text"] = "return 13"
    conflicting = tmp_path / "conflicting.json"
    conflicting.write_bytes(canonical(changed))
    with pytest.raises(StateError, match="differs from the recorded terminal result"):
        run_cli(*command, "--response", recorded.index, conflicting, "--check")


@pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
def test_batch_cli_create_keeps_a_legacy_gemini_registration(tmp_path, run_cli):
    from test_batch_plan import batch_contract

    cache = Path(CACHE)
    provider, origin, route = ROUTES[1]
    model = ModelSpec(
        adapter=provider,
        model="test-model",
        base_url=origin,
        credential_env=ENV,
        credential_scope_id="gemini/cli-fixture",
        settings=fixture_settings(provider),
    )
    (task,) = load_suite("hard", cache)[:1]
    setup = build_setup(
        "legacy-gemini-counts", model, (task,), "sha256:" + "a" * 64, protocol_version="3.3"
    )
    setup_file = tmp_path / "setup.json"
    setup_file.write_bytes(canonical(setup.model_dump(mode="json")))
    (key,) = setup.protocol.task_keys
    controls = tmp_path / "controls.json"
    incorrect = f"def {task.public.entry_point}(*args, **kwargs):\n    return None\n"
    controls.write_bytes(
        canonical(
            [
                {
                    "case_id": "correct",
                    "task_key": key,
                    "completion": task.canonical_solution,
                    "expected": "pass",
                },
                {
                    "case_id": "incorrect",
                    "task_key": key,
                    "completion": incorrect,
                    "expected": "fail",
                },
            ]
        )
    )
    plan = tmp_path / "controls-plan.json"
    run_cli("sentinel-plan", setup_file, cache, controls, plan, "--checkpointed")
    protocol = batch_contract(setup.protocol, route, model_metadata_policy=BATCH_MODEL_METADATA)
    requests = {key: adapter(provider).prepare(model, task.public, setup.protocol.system_prompt)}
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    path = tmp_path / "legacy.sqlite"
    with closing(Ledger(path)) as ledger:
        journal = BatchJournal(ledger)
        journal.register(
            protocol, roster, requests, control_context=cli._common._creation_context(setup, plan)
        )
        original_digest = journal._registration(RUN_ID).digest
        original = ledger.verify()

    result = run_cli(
        "batch", "create", setup_file, cache, path, "--run-id", RUN_ID, "--sentinel-plan", plan
    )
    assert result["registration_digest"] == original_digest
    with closing(Ledger(path, readonly=True)) as ledger:
        assert ledger.verify() == original
        registration = BatchJournal(ledger)._registration(RUN_ID)
        assert registration.protocol.generation.gemini_terminal_count_policy is None


@contextmanager
def batch_endpoint(serve):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            size = int(self.headers.get("Content-Length", "0"))
            result = serve(self.command, self.path, self.headers, self.rfile.read(size))
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        do_GET = do_POST = handle_request

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


def openai_rows(items, candidates, *, responses=False):
    return b"".join(
        canonical(
            {
                "id": f"batch_req_{item.replicate}",
                "custom_id": item.key,
                "error": None,
                "response": {
                    "status_code": 200,
                    "request_id": f"req_{item.replicate}",
                    "body": responses_body(item.replicate, content)
                    if responses
                    else {
                        "id": f"chatcmpl_{item.replicate}",
                        "model": "test-model",
                        "choices": [
                            {
                                "message": {"role": "assistant", "content": content},
                                "finish_reason": "stop",
                            }
                        ],
                    },
                },
            }
        )
        + b"\n"
        for item, content in zip(items, candidates, strict=True)
    )


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
@pytest.mark.parametrize(
    ("route", "suite", "track", "complete", "metadata_changed"),
    [
        (ROUTES[1], "normal", "native", True, False),
        (ROUTES[1], "hard", "protected", False, False),
        (ROUTES[0], "hard", "protected", True, False),
        (ROUTES[0], "normal", "native", False, False),
        (RESPONSES_ROUTE, "normal", "native", True, False),
        (RESPONSES_ROUTE, "hard", "protected", True, False),
        (ROUTES[1], "normal", "native", True, True),
        (("anthropic-messages", CLAUDE_ORIGIN, CLAUDE_ROUTE), "normal", "native", True, False),
        (("anthropic-messages", CLAUDE_ORIGIN, CLAUDE_ROUTE), "hard", "protected", True, False),
    ],
)
def test_batch_cli_socket_to_sandbox_with_offline_replay(
    route, suite, track, complete, metadata_changed, tmp_path, run_cli, monkeypatch
):
    provider, origin, _ = route
    gemini = provider == "gemini"
    claude = provider == "anthropic-messages"
    responses = provider == "openai-responses"
    uses_file_upload = provider == "openai-chat" or responses
    openai_endpoint = "/v1/responses" if responses else "/v1/chat/completions"
    model = ModelSpec(
        adapter=provider,
        model="test-model",
        base_url=origin,
        credential_env=ENV,
        credential_scope_id=f"{provider}/cli-fixture",
        settings=fixture_settings(provider),
    )
    cache = Path(CACHE)
    setup = frozen_judge(suite, track, model, cache)
    setup_file = tmp_path / "setup.json"
    setup_file.write_bytes(canonical(setup.model_dump(mode="json")))
    controls_file = tmp_path / "controls.json"
    candidates = (
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n",
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits + 1)\n",
    )
    controls_file.write_bytes(
        canonical(
            [
                {
                    "case_id": verdict,
                    "task_key": setup.protocol.task_keys[0],
                    "expected": verdict,
                    "completion": code,
                }
                for verdict, code in zip(("pass", "fail"), candidates, strict=True)
            ]
        )
    )
    plan_file = tmp_path / "controls-plan.json"
    run_cli("sentinel-plan", setup_file, cache, controls_file, plan_file, "--checkpointed")
    ledger_path = tmp_path / "study.sqlite"
    create_args = (
        "batch",
        "create",
        setup_file,
        cache,
        ledger_path,
        "--sentinel-plan",
        plan_file,
        "--run-id",
        RUN_ID,
    )
    created = run_cli(*create_args)
    assert created["state"] == "registered" and created["shard_sizes"] == [2]
    assert created["batch_route"] == route[2]
    assert run_cli(*create_args) == created
    with closing(Ledger(ledger_path, readonly=True)) as ledger:
        assert ledger.verify()["events"] == 1
        registration = BatchJournal(ledger)._registration(RUN_ID)
        assert registration.protocol.generation.gemini_terminal_count_policy == (
            "gemini-batch-counts-v1" if gemini else None
        )
        (shard,) = registration.roster.shards
        expected = batch_payload(
            registration.protocol,
            registration.roster,
            registration.requests,
            shard_index=0,
        )
    count = 2 if complete else 1
    selected = shard.items[:count]
    if gemini:
        job_id = "batches/test-operation"
        create_path = "/v1beta/models/test-model:batchGenerateContent"
        job_path = "/v1beta/" + job_id
        terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
        rows = []
        for item, code in zip(selected, candidates[:count], strict=True):
            row = gemini_row(item.key)
            row["response"]["candidates"][0]["content"]["parts"] = [{"text": code}]
            rows.append(row)
        terminal["response"]["inlinedResponses"] = rows[::-1]
    elif claude:
        job_id = CLAUDE_JOB_ID
        create_path = CLAUDE_CREATE
        job_path = CLAUDE_JOB
        terminal = claude_job(len(shard.items), "ended")
    else:
        job_id = "batch_verified"
        create_path = "/v1/batches"
        job_path = JOB_PATH
        terminal = {
            **accepted_job(shard, openai_endpoint),
            "status": "completed",
            "output_file_id": "file-verified-output",
            "error_file_id": None,
            "request_counts": {"total": 2, "completed": count, "failed": 0},
        }

    calls = []
    metadata_path = "/v1beta/models/test-model" if gemini else "/v1/models/test-model"

    def serve(method, path, headers, body):
        if claude:
            assert headers["x-api-key"] == SECRET and headers["anthropic-version"] == "2026-10-21"
        else:
            assert headers["x-goog-api-key" if gemini else "authorization"] == (
                SECRET if gemini else f"Bearer {SECRET}"
            )
        calls.append((method, path))
        if method == "GET" and path == metadata_path:
            if claude:
                return canonical(claude_metadata())
            changed = metadata_changed and calls.count(("GET", metadata_path)) > 1
            document = (
                gemini_metadata("different-snapshot" if changed else "fixture-snapshot")
                if gemini
                else {"id": "test-model", "object": "model", "owned_by": "fixture", "created": 1}
            )
            return canonical(document)
        if method == "POST" and path == "/v1/files" and uses_file_upload:
            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + body
            )
            purpose, file = tuple(message.iter_parts())
            assert purpose.get_payload(decode=True) == b"batch"
            assert file.get_payload(decode=True) == expected
            return uploaded(shard)
        if method == "GET" and path == FILE_PATH and uses_file_upload:
            return expected
        if method == "POST" and path == create_path:
            if gemini:
                assert body == expected
                return gemini_ack(shard)
            if claude:
                assert body == expected
                return canonical(claude_job(len(shard.items)))
            fields = accepted_job(shard, openai_endpoint)
            assert json.loads(body) == {
                k: v for k, v in fields.items() if k not in {"object", "id"}
            }
            return canonical(fields)
        if method == "GET" and path == job_path:
            return canonical(terminal)
        if claude:
            assert method == "GET" and path == CLAUDE_OUTPUT
            return jsonl(
                [
                    claude_row(item.key, code)
                    for item, code in zip(selected[::-1], candidates[:count][::-1], strict=True)
                ]
            )
        assert method == "GET" and path == OUTPUT_PATH and uses_file_upload
        return openai_rows(selected[::-1], candidates[:count][::-1], responses=responses)

    monkeypatch.setenv(ENV, SECRET)
    with batch_endpoint(serve) as url, httpx.Client(base_url=url, trust_env=False) as relay:

        def forward(request):
            sent = relay.request(
                request.method,
                request.url.path,
                content=request.content,
                headers={k: v for k, v in request.headers.items() if k != "host"},
            )
            if request.method == "POST" and request.url.path == create_path:
                raise httpx.ReadTimeout("simulated lost submission response", request=request)
            return httpx.Response(sent.status_code, stream=httpx.ByteStream(sent.content))

        with httpx.Client(transport=httpx.MockTransport(forward)) as client:
            monkeypatch.setattr(
                cli.batch, "Transport", lambda spec, **kw: Transport(spec, client=client, **kw)
            )
            with pytest.raises(StateError, match="before control"):
                run_cli(
                    "batch",
                    "prepare-input" if uses_file_upload else "submit",
                    ledger_path,
                    RUN_ID,
                    0,
                )
            assert calls == []
            controls_args = ("batch", "control", ledger_path, RUN_ID, cache, controls_file)
            assert (
                run_cli(*controls_args, "--phase", "before", "--max-steps", 1)["state"]
                == "in_progress"
            )
            assert run_cli(*controls_args, "--phase", "before")["state"] == "passed"
            if uses_file_upload:
                assert (
                    run_cli("batch", "prepare-input", ledger_path, RUN_ID, 0)["state"]
                    == "input_verified"
                )
            with pytest.raises(StateError, match="before model metadata"):
                run_cli("batch", "submit", ledger_path, RUN_ID, 0)
            observe_args = ("batch", "observe", ledger_path, RUN_ID, 0)
            assert run_cli(*observe_args, "--phase", "before")["before"] == "observed"
            assert (
                run_cli("batch", "submit", ledger_path, RUN_ID, 0)["state"]
                == "submission_unconfirmed"
            )
            assert (
                run_cli("batch", "recover", ledger_path, RUN_ID, 0, job_id)["state"] == "accepted"
            )
            assert run_cli("batch", "poll", ledger_path, RUN_ID, 0)["terminal"]
            received = run_cli("batch", "collect", ledger_path, RUN_ID)
            report_args = ("batch", "report", ledger_path, RUN_ID)
            if complete:
                assert received["state"] == "imported" and received["items"] == 2
                assert run_cli("batch", "grade", ledger_path, RUN_ID, cache)["state"] == "finished"
                assert run_cli(*controls_args, "--phase", "after")["state"] == "passed"
                assert run_cli(*report_args)["score_blockers"] == [
                    "provider_model_metadata_unresolved"
                ]
            assert run_cli(*observe_args, "--phase", "after")["state"] == (
                "changed" if metadata_changed else "stable_observed"
            )
    assert calls.count(("POST", create_path)) == 1
    if claude:
        assert calls.count(("GET", CLAUDE_OUTPUT)) == 1
    if not complete:
        assert received["reason"] == "batch_results_incomplete"
        assert received["slot_states"]["missing"] == 1
        with pytest.raises(StateError, match="all planned judgments"):
            run_cli(*controls_args, "--phase", "after")
    score = run_cli(*report_args)
    assert score["pass_at_1"] == (0.5 if complete and not metadata_changed else None)
    if metadata_changed:
        assert score["score_blockers"] == ["provider_model_metadata_changed"]
    archive = tmp_path / "bundle"
    sealed = run_cli("ledger-bundle", ledger_path, archive)
    monkeypatch.delenv(ENV)
    assert (
        run_cli("batch", "replay", archive, RUN_ID, "--manifest-sha256", sealed["manifest_sha256"])
        == score
    )
