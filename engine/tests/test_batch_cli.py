"""Exercise the guarded batch workflow through its public CLI."""

import json
import os
import sys
from contextlib import closing, contextmanager
from email.parser import BytesParser
from email.policy import default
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
from test_batch_plan import RESPONSES_ROUTE, ROUTES, RUN_ID
from test_batch_poll import gemini_status
from test_batch_results import finish_gemini, gemini_row, planned

from graybench import cli
from graybench.batch_journal import BatchJournal
from graybench.batch_plan import batch_payload
from graybench.contracts import ModelSpec
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle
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

    monkeypatch.setattr(cli, "Transport", forbidden)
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
                cli, "Transport", lambda spec, **kw: Transport(spec, client=client, **kw)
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
