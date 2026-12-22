"""The experiment driver performs the documented low-level commands and resumes safely."""

import json
import os
import sqlite3
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

import httpx
import pytest
from loopback_campaign_support import endpoint

from graybench import cli
from graybench.experiment import ExperimentError, load_experiment
from graybench.identity import canonical
from graybench.images import ImageError, resolve_image
from graybench.run_driver import STATE_FILE, Driver, check_supported
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
FIXTURE_IMAGE = "sha256:" + "e" * 64
TASK = "normal/qiskitHumanEval/0"
PASSING = (
    "from qiskit import QuantumCircuit\n"
    "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n"
)
FAILING = (
    "from qiskit import QuantumCircuit\n"
    "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits + 1)\n"
)
BATCH_ENV = "GRAYBENCH_TEST_RUN_DRIVER_KEY"
BATCH_SECRET = "fixture-credential-for-run-driver-01234"
OPENAI = "https://api.openai.com/v1"
needs_cache = pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
needs_docker = pytest.mark.skipif(
    not CACHE or not IMAGE, reason="Pinned dataset and evaluator image required"
)


def gb(capsys, *args):
    cli.main([str(arg) for arg in args])
    return json.loads(capsys.readouterr().out)


def toml_text(fields: dict, tables: dict) -> str:
    def value(item):
        return json.dumps(item) if not isinstance(item, bool) else str(item).lower()

    lines = [f"{key} = {value(item)}" for key, item in fields.items()]
    for name, table in tables.items():
        lines.append(f"\n[{name}]")
        lines += [
            f"{key} = [{', '.join(value(v) for v in item)}]"
            if isinstance(item, list)
            else f"{key} = {value(item)}"
            for key, item in table.items()
        ]
    return "\n".join(lines) + "\n"


def write_experiment(
    directory: Path,
    *,
    model: dict,
    dispatch="live",
    controls=True,
    repeats=1,
    images=None,
    plan=None,
    batch=None,
    **fields,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.json").write_text(json.dumps(model), encoding="utf-8")
    (directory / "images.lock.json").write_text(
        json.dumps(
            {
                "schema": "graybench-images-lock-v1",
                "images": {
                    "evaluator": {
                        "id": IMAGE or FIXTURE_IMAGE,
                        "source": "pin",
                        "recorded_at": "2026-12-22T00:00:00+00:00",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (directory / "controls.json").write_text(
        json.dumps(
            [
                {"case_id": "pass", "task_key": TASK, "expected": "pass", "completion": PASSING},
                {"case_id": "fail", "task_key": TASK, "expected": "fail", "completion": FAILING},
            ]
        ),
        encoding="utf-8",
    )
    tables = {
        "images": images or {"evaluator": "evaluator", "lock": "images.lock.json"},
        "plan": plan
        or {
            "suite": "normal",
            "population": "custom_development",
            "task": [TASK],
            "repeats": repeats,
            "extraction": "unique_entrypoint_fence_v7",
            "exception_policy": "test_exception_is_failure_v1",
        },
    }
    if controls:
        tables["sentinel"] = {"controls": "controls.json", "method": "checkpointed"}
    if batch:
        tables["batch"] = batch
    top = {
        "name": "driver-fixture",
        "label": "One Native normal task",
        "track": "native",
        "model": "model.json",
        "cache": Path(CACHE or "cache").as_posix(),
        "run_dir": "run",
        "dispatch": dispatch,
        **fields,
    }
    path = directory / "experiment.toml"
    path.write_text(toml_text(top, tables), encoding="utf-8")
    return path


def ollama_model(url="http://localhost:11434"):
    return {"adapter": "ollama", "model": "fixture", "base_url": url}


def openai_model(**changes):
    return {
        "adapter": "openai-chat",
        "model": "test-model",
        "base_url": OPENAI,
        "credential_env": BATCH_ENV,
        "credential_scope_id": "openai/run-driver-fixture",
        **changes,
    }


def state_of(directory: Path) -> dict:
    return json.loads((directory / "run" / STATE_FILE).read_text(encoding="utf-8"))


# Experiment files ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("extra_top", "unknown_key: unknown key"),
        ("extra_images", "images.tag: unknown key"),
        ("missing_model", "model: Field required"),
        ("bad_track", "track: Input should be 'campaign', 'native' or 'protected'"),
        ("bad_dispatch", "dispatch: Input should be 'live' or 'batch'"),
        ("reserved_plan", "plan key 'image' is set by the driver"),
        ("missing_label", "The native track requires a label"),
        ("native_parser", "images.parser applies only to the campaign track"),
        ("bad_method", "sentinel.method: Input should be"),
        ("path_number", "plan key 'system_prompt' must name a file"),
        ("plan_table", "plan.nested"),
        ("syntax", "is not valid TOML"),
    ],
)
def test_experiment_file_is_validated_strictly(tmp_path, capsys, change, message):
    path = write_experiment(tmp_path, model=ollama_model())
    text = path.read_text(encoding="utf-8")
    edits = {
        "extra_top": ("run_dir = ", "unknown_key = 1\nrun_dir = "),
        "extra_images": ("[images]\n", '[images]\ntag = "latest"\n'),
        "missing_model": ('model = "model.json"\n', ""),
        "bad_track": ('track = "native"', 'track = "holdout"'),
        "bad_dispatch": ('dispatch = "live"', 'dispatch = "stream"'),
        "reserved_plan": ("[plan]\n", '[plan]\nimage = "sha256:x"\n'),
        "missing_label": ('label = "One Native normal task"\n', ""),
        "native_parser": ("[images]\n", '[images]\nparser = "qpy-parser"\n'),
        "bad_method": ('method = "checkpointed"', 'method = "sometimes"'),
        "path_number": ("[plan]\n", "[plan]\nsystem_prompt = 3\n"),
        "plan_table": ("[plan]\n", "[plan]\nnested = { a = 1 }\n"),
        "syntax": ("[plan]\n", "[plan\n"),
    }
    before, after = edits[change]
    assert before in text
    path.write_text(text.replace(before, after, 1), encoding="utf-8")
    with pytest.raises(ExperimentError, match="experiment.toml") as error:
        load_experiment(path)
    assert message in str(error.value)
    with pytest.raises(SystemExit, match="graybench run: experiment.toml"):
        cli.main(["run", str(path)])
    assert not (tmp_path / "run").exists()


def test_plan_table_becomes_flags_and_paths_resolve(tmp_path):
    path = write_experiment(
        tmp_path,
        model=ollama_model(),
        plan={
            "suite": "normal",
            "task": [TASK, "normal/qiskitHumanEval/1"],
            "repeats": 2,
            "system_prompt": "prompts/system.txt",
            "capability_probe": ["a.json", "b.json"],
            "verbose_flag": True,
            "skipped_flag": False,
        },
    )
    experiment = load_experiment(path)
    assert experiment.run_dir == (tmp_path / "run").resolve()
    assert experiment.controls == (tmp_path / "controls.json").resolve()
    command = experiment.plan_command(Path("out.json"))
    assert command[:7] == [
        "native-plan",
        str((tmp_path / "model.json").resolve()),
        str(Path(CACHE or tmp_path / "cache").resolve()),
        "out.json",
        "--name",
        "driver-fixture",
        "--label",
    ]
    assert command[8:10] == ["--image", IMAGE or FIXTURE_IMAGE]
    assert command[10:] == [
        "--suite",
        "normal",
        "--task",
        TASK,
        "--task",
        "normal/qiskitHumanEval/1",
        "--repeats",
        "2",
        "--system-prompt",
        str((tmp_path / "prompts" / "system.txt").resolve()),
        "--capability-probe",
        str((tmp_path / "a.json").resolve()),
        "--capability-probe",
        str((tmp_path / "b.json").resolve()),
        "--verbose-flag",
    ]


def test_image_names_resolve_through_the_lock(tmp_path, monkeypatch, capsys):
    path = write_experiment(tmp_path, model=ollama_model())
    lock = tmp_path / "images.lock.json"
    assert resolve_image("evaluator", lock) == (IMAGE or FIXTURE_IMAGE)
    assert resolve_image(FIXTURE_IMAGE, None) == FIXTURE_IMAGE
    with pytest.raises(ImageError, match="sha256: and 64 hex digits"):
        resolve_image("sha256:abc", lock)
    with pytest.raises(ImageError, match="'qpy-parser' is not in the image lock"):
        resolve_image("qpy-parser", lock)
    # Without an explicit lock the environment variable, then the working directory, apply.
    monkeypatch.setenv("GRAYBENCH_IMAGES_LOCK", str(lock))
    assert resolve_image("evaluator", None) == (IMAGE or FIXTURE_IMAGE)
    monkeypatch.delenv("GRAYBENCH_IMAGES_LOCK")
    monkeypatch.chdir(tmp_path)
    assert resolve_image("evaluator", None) == (IMAGE or FIXTURE_IMAGE)

    pinned = "sha256:" + "d" * 64
    monkeypatch.setattr("graybench.images.inspect_image", lambda reference, docker: pinned)
    result = gb(capsys, "images", "pin", "qpy-parser", "parser:tag", "--lock", lock)
    assert result == {"state": "pinned", "lock": str(lock), "name": "qpy-parser", "id": pinned}
    shown = gb(capsys, "images", "show", "--lock", lock)
    assert shown["images"]["qpy-parser"]["id"] == pinned
    assert shown["images"]["qpy-parser"]["tag"] == "parser:tag"
    assert shown["images"]["evaluator"]["id"] == (IMAGE or FIXTURE_IMAGE)

    # A campaign experiment passes both names through as immutable IDs.
    text = path.read_text(encoding="utf-8")
    text = text.replace('track = "native"', 'track = "campaign"')
    text = text.replace("[images]\n", '[images]\nparser = "qpy-parser"\n')
    path.write_text(text, encoding="utf-8")
    command = load_experiment(path).plan_command(Path("out.json"))
    assert "--label" not in command
    assert command[command.index("--image") + 1] == (IMAGE or FIXTURE_IMAGE)
    assert command[command.index("--parser-image") + 1] == pinned

    path.write_text(text.replace('evaluator = "evaluator"', 'evaluator = "missing"'), "utf-8")
    with pytest.raises(SystemExit, match="'missing' is not in the image lock"):
        cli.main(["run", str(path)])


@pytest.mark.parametrize(
    ("model", "options", "message"),
    [
        (ollama_model(), {}, "adapter 'ollama' has no batch route"),
        (
            openai_model(base_url="https://proxy.example/v1"),
            {},
            "batch openai-chat requires base_url 'https://api.openai.com/v1'",
        ),
        (openai_model(credential_env=None, credential_scope_id=None), {}, "credential_env"),
        (openai_model(), {"controls": False}, "batch requires [sentinel] controls"),
        (openai_model(), {"method": "smoke"}, "sentinel method 'checkpointed'"),
    ],
)
def test_batch_rejects_unsupported_combinations_before_any_command(
    tmp_path, capsys, model, options, message
):
    method = options.pop("method", None)
    path = write_experiment(tmp_path, model=model, **options)
    if method:
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace('"checkpointed"', f'"{method}"'), encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot use batch dispatch") as error:
        cli.main(["run", str(path), "--dispatch", "batch", "--confirm-spend"])
    assert message in str(error.value)
    assert not (tmp_path / "run").exists()


def test_example_experiments_are_valid():
    examples = Path(__file__).resolve().parents[1] / "examples"
    local = load_experiment(examples / "ollama-native-task0.toml")
    hosted = load_experiment(examples / "openai-native-task0.toml")
    assert local.cache == hosted.cache == (examples.parents[1] / "data" / "datasets").resolve()
    check_supported(local, "live")
    check_supported(hosted, "live")
    check_supported(hosted, "batch")
    assert hosted.plan_arguments()[:6] == [
        "--suite",
        "normal",
        "--population",
        "custom_development",
        "--task",
        TASK,
    ]


def test_status_before_the_first_run(tmp_path, capsys):
    path = write_experiment(tmp_path, model=ollama_model())
    status = gb(capsys, "status", path)
    assert status["state"] is None
    assert status["next"].startswith("graybench run will plan")


# Live dispatch -----------------------------------------------------------------


@needs_cache
def test_spend_gate_stops_before_any_provider_request(tmp_path, capsys):
    with endpoint("ollama", "normal", "returned") as (url, _path, records):
        path = write_experiment(tmp_path, model=ollama_model(url), controls=False, repeats=2)
        gated = gb(capsys, "run", path)
        assert records == []
    assert gated["state"] == "confirmation_required"
    assert gated["dispatch_plan"] == {
        "mode": "live",
        "adapter": "ollama",
        "model": "fixture",
        "base_url": url,
        "tasks": 1,
        "repeats": 2,
        "planned_samples": 2,
        "samples_to_dispatch": 2,
    }
    assert gated["last_completed_step"] == "controls_before"
    state = state_of(tmp_path)
    assert state["status"] == "confirmation_required" and state["run_id"] == gated["run_id"]
    assert state["completed_steps"] == ["plan", "create", "controls_before"]
    status = gb(capsys, "status", path)
    assert "--confirm-spend" in status["next"]
    assert status["remaining_steps"] == ["dispatch", "controls_after", "summary", "bundle"]
    assert status["summary"]["returned_samples"] == 0


@needs_cache
def test_changed_experiment_stops_before_reuse(tmp_path, capsys):
    path = write_experiment(tmp_path, model=ollama_model(), controls=False)
    assert gb(capsys, "run", path)["state"] == "confirmation_required"
    setup = (tmp_path / "run" / "setup.json").read_bytes()
    original = path.read_text(encoding="utf-8")
    path.write_text(original + '\n[sentinel]\ncontrols = "controls.json"\n', "utf-8")
    with pytest.raises(SystemExit, match="was created without \\[sentinel\\] controls"):
        cli.main(["run", str(path)])
    path.write_text(original.replace("repeats = 1", "repeats = 3"), "utf-8")
    with pytest.raises(SystemExit, match="Experiment changed: a fresh plan differs"):
        cli.main(["run", str(path), "--confirm-spend"])
    assert (tmp_path / "run" / "setup.json").read_bytes() == setup
    assert not list((tmp_path / "run").glob(".replan-*"))
    assert state_of(tmp_path)["status"] == "error"


def answers():
    sequence = iter((PASSING, FAILING))
    return lambda _body: next(sequence)


def check_complete(result, directory, *, passes, planned):
    assert result["state"] == "complete"
    assert result["score"]["score_status"] == "development_only"
    assert result["score"]["passes"] == passes
    assert result["score"]["planned_samples"] == planned
    assert result["score"]["score_blockers"] == []
    state = state_of(directory)
    assert state["manifest_sha256"] == result["manifest_sha256"]
    assert state["completed_steps"] == [
        "plan",
        "sentinel_plan",
        "create",
        "controls_before",
        "dispatch",
        "controls_after",
        "summary",
        "bundle",
    ]
    summary = json.loads((directory / "run" / "summary.json").read_text(encoding="utf-8"))
    assert summary["sentinels"]["before"] == summary["sentinels"]["after"] == "passed"
    assert (directory / "run" / "bundle").is_dir()


@needs_docker
def test_live_run_gates_stops_on_step_limit_and_resumes(tmp_path, capsys):
    with endpoint("ollama", "normal", "returned", completion_for=answers()) as (url, path, records):
        experiment = write_experiment(tmp_path, model=ollama_model(url), repeats=2)
        gated = gb(capsys, "run", experiment)
        assert gated["state"] == "confirmation_required"
        assert records == []
        limited = gb(capsys, "run", experiment, "--confirm-spend", "--max-steps", 1)
        assert limited["state"] == "stopped" and limited["reason"] == "step_limit"
        assert limited["next"] == "Rerun to continue dispatch"
        assert sum(record["path"] == path for record in records) == 1
        done = gb(capsys, "run", experiment, "--confirm-spend")
        check_complete(done, tmp_path, passes=1, planned=2)
        assert sum(record["path"] == path for record in records) == 2
        # A completed experiment reruns without dispatch and keeps the recorded digest.
        again = gb(capsys, "run", experiment)
        assert again["state"] == "complete"
        assert again["manifest_sha256"] == done["manifest_sha256"]
        assert sum(record["path"] == path for record in records) == 2
        status = gb(capsys, "status", experiment)
    assert status["state"]["status"] == "complete"
    assert status["remaining_steps"] == []
    assert status["summary"]["pass_at_1"] == 0.5
    commands = [
        json.loads(line)["argv"][0]
        for line in (tmp_path / "run" / "graybench-run-commands.jsonl").read_text().splitlines()
    ]
    for expected in (
        "native-plan",
        "sentinel-plan",
        "native-create",
        "sentinel-check",
        "campaign-observe",
        "campaign-run",
        "ledger-bundle",
        "ledger-bundle-verify",
    ):
        assert expected in commands


@needs_docker
def test_live_run_resumes_after_an_interrupted_create(tmp_path, capsys, monkeypatch):
    original = Driver.invoke

    def interrupt_after_create(self, *argv):
        result = original(self, *argv)
        if argv[0] == "native-create":
            raise KeyboardInterrupt
        return result

    with endpoint("ollama", "normal", "returned", completion_for=answers()) as (url, _, _):
        experiment = write_experiment(tmp_path, model=ollama_model(url))
        monkeypatch.setattr(Driver, "invoke", interrupt_after_create)
        with pytest.raises(KeyboardInterrupt):
            cli.main(["run", str(experiment), "--confirm-spend"])
        capsys.readouterr()
        monkeypatch.setattr(Driver, "invoke", original)
        state = state_of(tmp_path)
        assert state["run_id"] is None and state["last_completed_step"] == "sentinel_plan"
        with sqlite3.connect(tmp_path / "run" / "run.sqlite") as db:
            (run_id,) = (row[0] for row in db.execute("SELECT id FROM runs"))
        done = gb(capsys, "run", experiment, "--confirm-spend")
    assert done["run_id"] == run_id
    check_complete(done, tmp_path, passes=1, planned=1)


# Batch dispatch ----------------------------------------------------------------


class FakeOpenAIBatch:
    """An in-process OpenAI Batch service; each job finishes after a set number of polls."""

    def __init__(self, polls_before_done=2):
        self.polls_before_done = polls_before_done
        self.calls = []
        self.files = {}
        self.jobs = {}
        self.polls = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {BATCH_SECRET}"
        method, path = request.method, request.url.path
        self.calls.append((method, path))
        if (method, path) == ("GET", "/v1/models/test-model"):
            return self.json({"id": "test-model", "object": "model", "owned_by": "x", "created": 1})
        if (method, path) == ("POST", "/v1/files"):
            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: "
                + request.headers["content-type"].encode()
                + b"\r\n\r\n"
                + request.content
            )
            _purpose, upload = tuple(message.iter_parts())
            file_id = f"file-input-{len(self.files)}"
            self.files[file_id] = upload.get_payload(decode=True)
            return self.json(
                {
                    "object": "file",
                    "id": file_id,
                    "filename": upload.get_filename(),
                    "bytes": len(self.files[file_id]),
                    "purpose": "batch",
                }
            )
        if method == "GET" and path.startswith("/v1/files/") and path.endswith("/content"):
            return httpx.Response(200, content=self.files[path.split("/")[3]])
        if (method, path) == ("POST", "/v1/batches"):
            job_id = f"batch_job{len(self.jobs)}"
            self.jobs[job_id] = {**json.loads(request.content), "object": "batch", "id": job_id}
            self.polls[job_id] = 0
            return self.json(self.jobs[job_id])
        if method == "GET" and path.startswith("/v1/batches/"):
            job_id = path.rsplit("/", 1)[1]
            self.polls[job_id] += 1
            job = self.jobs[job_id]
            if self.polls[job_id] < self.polls_before_done:
                return self.json({**job, "status": "in_progress"})
            output = f"file-output-{job_id}"
            if output not in self.files:
                self.files[output] = self.output(job)
            rows = self.files[output].count(b"\n")
            return self.json(
                {
                    **job,
                    "status": "completed",
                    "output_file_id": output,
                    "error_file_id": None,
                    "request_counts": {"total": rows, "completed": rows, "failed": 0},
                }
            )
        raise AssertionError(f"Unexpected provider request {method} {path}")

    def output(self, job):
        lines = self.files[job["input_file_id"]].decode().splitlines()
        # The first job passes and the second fails, independent of submission order.
        content = PASSING if job["id"] == "batch_job0" else FAILING
        return b"".join(
            canonical(
                {
                    "id": f"batch_req_{number}",
                    "custom_id": json.loads(line)["custom_id"],
                    "error": None,
                    "response": {
                        "status_code": 200,
                        "request_id": f"req_{number}",
                        "body": {
                            "id": f"chatcmpl_{number}",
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
            for number, line in enumerate(lines)
        )

    @staticmethod
    def json(document):
        return httpx.Response(200, content=canonical(document))


@needs_docker
def test_batch_submits_returns_waiting_and_resumes_to_completion(tmp_path, capsys, monkeypatch):
    provider = FakeOpenAIBatch(polls_before_done=3)
    client = httpx.Client(transport=httpx.MockTransport(provider))
    for module in (cli.batch, cli.campaign):
        monkeypatch.setattr(
            module, "Transport", lambda spec, **kw: Transport(spec, client=client, **kw)
        )
    monkeypatch.setenv(BATCH_ENV, BATCH_SECRET)
    experiment = write_experiment(
        tmp_path, model=openai_model(), repeats=2, batch={"max_items_per_job": 1}
    )
    # The experiment says live; the flag selects batch for the same setup.
    gated = gb(capsys, "run", experiment, "--dispatch", "batch")
    assert gated["state"] == "confirmation_required"
    assert gated["dispatch_plan"] == {
        "mode": "batch",
        "adapter": "openai-chat",
        "model": "test-model",
        "base_url": OPENAI,
        "batch_route": "openai-chat-jsonl-v1",
        "shards": [{"index": 0, "items": 1}, {"index": 1, "items": 1}],
        "planned_samples": 2,
        "samples_to_dispatch": 2,
    }
    assert provider.calls == []

    waiting = gb(capsys, "run", experiment, "--dispatch", "batch", "--confirm-spend")
    assert waiting["state"] == "waiting"
    assert [shard["provider_state"] for shard in waiting["shards"]] == ["in_progress"] * 2
    assert [shard["job_id"] for shard in waiting["shards"]] == ["batch_job0", "batch_job1"]
    assert provider.calls.count(("POST", "/v1/batches")) == 2
    assert provider.calls.count(("POST", "/v1/files")) == 2
    status = gb(capsys, "status", experiment)
    assert status["state"]["status"] == "waiting"
    assert status["remaining_steps"][0] == "poll"
    assert [shard["state"] for shard in status["shards"]] == ["accepted", "accepted"]

    with pytest.raises(SystemExit, match="was created for batch dispatch"):
        cli.main(["run", str(experiment), "--dispatch", "live"])

    # Polling and every later step need no spend confirmation.
    still = gb(capsys, "run", experiment, "--dispatch", "batch")
    assert still["state"] == "waiting"
    done = gb(capsys, "run", experiment, "--dispatch", "batch", "--wait", "--poll-interval", 0)
    client.close()
    assert done["state"] == "complete"
    assert done["score"]["score_status"] == "development_only"
    assert done["score"]["pass_at_1"] == 0.5
    assert provider.calls.count(("POST", "/v1/batches")) == 2
    state = state_of(tmp_path)
    assert state["dispatch"] == "batch" and state["manifest_sha256"] == done["manifest_sha256"]
    assert state["completed_steps"][-8:] == [
        "submit",
        "poll",
        "observe_after",
        "collect",
        "grade",
        "controls_after",
        "report",
        "bundle",
    ]
    report = json.loads((tmp_path / "run" / "report.json").read_text(encoding="utf-8"))
    assert report["controls"] == {"before": "passed", "after": "passed"}
    assert report["score_blockers"] == []
