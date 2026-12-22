"""The campaign command reuses durable steps and resumes from the ledger."""

import json
import os
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from test_evaluation_recipes import PARSER_IMAGE, file_task
from test_fresh_protected_cases import UNIFORM_COMPLETION
from test_fresh_protected_cases import authored_worker as authored_worker
from test_native_campaign import native_cache as native_cache
from test_native_campaign import native_setup
from test_protected_campaign import MODEL, handler
from test_protected_campaign import synthetic_cache as synthetic_cache
from test_protected_value_runner import IMAGE

from graybench.campaign_setup import build_setup, execution_context
from graybench.cli import main
from graybench.contracts import Generation, RetryPolicy
from graybench.datasets import JudgeTask, load_suite
from graybench.ledger import Ledger
from graybench.protected_campaign import build_protected_setup, freeze_protected_cohort
from graybench.protected_task_registry import revised_value_task
from graybench.protected_value_contract import FRESH_CASE_CONTAINERS
from graybench.provenance import environment
from graybench.providers import adapter
from graybench.transport import Transport


def invoke(monkeypatch, capsys, ledger, run_id, cache, *options):
    monkeypatch.setattr(
        sys,
        "argv",
        ["graybench", "campaign-run", str(ledger), run_id, str(cache), *options],
    )
    main()
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize(
    "terminal, state, reason",
    [
        ({"state": "dispatched", "delivery": "ambiguous"}, "stopped", "ambiguous"),
        ({"state": "dispatched", "delivery": "rejected"}, "stopped", "rejected"),
        ({"state": "judged", "outcome": "infrastructure_error"}, "stopped", "infrastructure_error"),
        ({"state": "judged", "outcome": "unsupported"}, "stopped", "unsupported"),
        ({"state": "deferred", "not_before": "later"}, "deferred", None),
        ({"state": "stopped", "reason": "unresolved_judgment"}, "stopped", "unresolved_judgment"),
        ({"state": "judgments_complete"}, "finished", None),
        ({"state": "unexpected"}, "stopped", "unexpected_step_state"),
    ],
)
def test_driver_stops_at_a_nonprogress_result(terminal, state, reason):
    from graybench.campaign_runner import drive_steps

    steps = iter(
        [
            {"state": "dispatched", "delivery": "returned"},
            {"state": "judged", "outcome": "candidate_error"},
            {"state": "judged", "outcome": "timeout"},
            terminal,
        ]
    )
    result = drive_steps(lambda: next(steps), 10)
    assert result["state"] == state and result.get("reason") == reason
    assert result["steps_called"] == 4
    assert result["last_step"] == terminal


@pytest.mark.parametrize("file_recipe", [False, True])
@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_upstream_run_preflight_stops_before_transport(
    tmp_path, task, model, monkeypatch, capsys, file_recipe
):
    private = JudgeTask(
        public=task,
        canonical_solution="def answer(x): return x + 1",
        upstream_test="def check(candidate): assert candidate(1) == 2",
        upstream_difficulty="fixture",
    )
    setup = (
        build_setup(
            "fixture",
            model,
            (file_task(task),),
            IMAGE,
            evaluation_recipe="task82-file-semantic-v2",
            parser_image=PARSER_IMAGE,
        )
        if file_recipe
        else build_setup("fixture", model, (private,), IMAGE)
    )
    missing_image = PARSER_IMAGE if file_recipe else IMAGE
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))
        before = ledger.verify()

    def need_no_transport(*_args, **_kwargs):
        pytest.fail("Image preflight must precede construction of a provider client")

    monkeypatch.setattr("graybench.campaign_runner.Transport", need_no_transport)
    inspected = []

    def missing(docker, image):
        inspected.append((docker, image))
        return image != missing_image

    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", missing)
    monkeypatch.setattr("graybench.campaign_runner.local_engine_available", lambda _: True)
    result = invoke(monkeypatch, capsys, path, run, tmp_path, "--docker", "docker-test")
    expected = [IMAGE]
    if file_recipe:
        expected.append(PARSER_IMAGE)
    assert [image for _, image in inspected] == expected
    runtime = inspected[0][0]
    assert runtime.executable == "docker-test"
    assert all(inspected_runtime is runtime for inspected_runtime, _ in inspected)
    assert result["track"] == setup.protocol.track
    assert result["state"] == "stopped"
    assert result["reason"] == "frozen_judge_image_unavailable"
    assert result["missing_images"] == [missing_image] and result["steps_called"] == 0
    with closing(Ledger(path)) as ledger:
        assert ledger.verify() == before


@pytest.mark.usefixtures("fixture_docker_endpoint")
@pytest.mark.parametrize("command", ["campaign-step", "native-step", "protected-step"])
def test_single_step_blocks_provider_when_docker_engine_is_down(
    command, request, tmp_path, task, model, monkeypatch, capsys
):
    cache = tmp_path
    if command == "native-step":
        cache = request.getfixturevalue("native_cache")
        setup = native_setup(cache)
    elif command == "protected-step":
        from graybench.protected_task20 import TASK20_SOURCE_DIGESTS

        cache = request.getfixturevalue("synthetic_cache")
        pinned = load_suite("normal", cache)
        monkeypatch.setitem(TASK20_SOURCE_DIGESTS, "normal", pinned[20].digest)
        revised = revised_value_task(pinned[20])
        cohort = freeze_protected_cohort(
            (revised,),
            cache=cache,
            suite="normal",
            image=IMAGE,
            label="offline preflight fixture",
            excluded={
                f"normal/{source.public.task_id}": "out_of_scope_development"
                for source in pinned
                if source is not pinned[20]
            },
        )
        setup = build_protected_setup("preflight fixture", MODEL, cohort, (revised,), cache=cache)
    else:
        private = JudgeTask(
            public=task,
            canonical_solution="def answer(x): return x + 1",
            upstream_test="def check(candidate): assert candidate(1) == 2",
            upstream_difficulty="fixture",
        )
        setup = build_setup("step fixture", model, (private,), IMAGE)
        monkeypatch.setattr(
            "graybench.campaign_setup.load_suite",
            lambda suite, _: (private,) if suite == "hard" else (),
        )
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))
        before = ledger.verify()

    def unreachable(*_args, **_kwargs):
        pytest.fail("Runtime preflight must precede provider transport")

    monkeypatch.setattr("graybench.cli.campaign.Transport", unreachable)
    monkeypatch.setattr("graybench.campaign_runner.Transport", unreachable)
    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", lambda *_: False)
    monkeypatch.setattr("graybench.campaign_runner.local_engine_available", lambda _: False)
    monkeypatch.setattr(sys, "argv", ["graybench", command, str(path), run, str(cache)])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["state"] == "stopped"
    assert result["reason"] == "docker_engine_unavailable"
    assert "missing_images" not in result
    with closing(Ledger(path, readonly=True)) as ledger:
        assert ledger.verify() == before


def test_campaign_checks_and_judge_share_one_endpoint(tmp_path, task, model, monkeypatch, capsys):
    private = JudgeTask(
        public=task,
        canonical_solution="def answer(x): return x + 1",
        upstream_test="def check(candidate): assert candidate(1) == 2",
        upstream_difficulty="fixture",
    )
    setup = build_setup("endpoint fixture", model, (private,), IMAGE)
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))
    monkeypatch.setattr(
        "graybench.campaign_setup.load_suite",
        lambda suite, _: (private,) if suite == "hard" else (),
    )
    selected = ["unix:///first.sock"]
    inspected = []

    def inspect(runtime, image):
        assert image == IMAGE and runtime.config.is_dir()
        inspected.append(runtime)
        return True

    class Campaign:
        def __init__(self, _ledger, _run, _tasks, judge, _transport):
            assert judge.docker is inspected[0]
            self.steps = iter(
                ({"state": "dispatched", "delivery": "returned"}, {"state": "judgments_complete"})
            )

        def step(self):
            selected[0] = "unix:///second.sock"
            return next(self.steps)

    monkeypatch.setattr(
        "graybench.docker_runtime.local_docker_endpoint", lambda *_args, **_kwargs: selected[0]
    )
    monkeypatch.setattr("graybench.docker_runtime.resolve_docker_executable", lambda name: name)
    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", inspect)
    monkeypatch.setattr("graybench.campaign_runner.UpstreamCampaign", Campaign)
    monkeypatch.setattr(
        "graybench.campaign_runner.Transport",
        lambda *_args, **_kwargs: SimpleNamespace(close=lambda: None),
    )
    result = invoke(monkeypatch, capsys, path, run, tmp_path)
    assert result["steps_called"] == 2
    assert len(inspected) == 2 and inspected[0] is inspected[1]
    assert inspected[0].endpoint == "unix:///first.sock"
    assert not inspected[0].config.exists()


@pytest.mark.parametrize(
    "returncode, body, available",
    [(0, b'"29.7.2"\n', True), (1, b"", False), (0, b"null\n", False), (0, b"broken", False)],
)
def test_docker_version_probe_uses_the_bound_host(
    tmp_path, monkeypatch, returncode, body, available
):
    from graybench.campaign_runner import local_engine_available
    from graybench.docker_runtime import DockerRuntime

    runtime = DockerRuntime("docker-test", "unix:///selected.sock", tmp_path)
    monkeypatch.setenv("DOCKER_CONTEXT", "other")

    def version(command, **options):
        assert command == ["docker-test", "version", "--format", "{{json .Server.Version}}"]
        assert options["env"]["DOCKER_HOST"] == runtime.endpoint
        assert options["env"]["DOCKER_CONFIG"] == str(runtime.config)
        assert "DOCKER_CONTEXT" not in options["env"]
        return SimpleNamespace(returncode=returncode, stdout=body)

    monkeypatch.setattr("graybench.campaign_runner.subprocess.run", version)
    assert local_engine_available(runtime) is available


@pytest.mark.usefixtures("fixture_docker_endpoint")
@pytest.mark.parametrize("unresolved", [False, True])
def test_manual_step_can_judge_saved_answer_with_another_delivery_unresolved(
    tmp_path, task, model, monkeypatch, capsys, unresolved
):
    private = JudgeTask(
        public=task,
        canonical_solution="def answer(x): return x + 1",
        upstream_test="def check(candidate): assert candidate(1) == 2",
        upstream_difficulty="fixture",
    )
    setup = build_setup(
        "pending delivery fixture", model, (private,), IMAGE, repeats=2, protocol_version="3.1"
    )
    path = tmp_path / "ledger.sqlite"
    prepared = adapter(model.adapter).prepare(model, task, None)
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))
        first, second = ledger.samples(run)
        attempt = ledger.begin_attempt(first["id"], prepared)
        ledger.finish_attempt(
            attempt,
            "returned",
            {},
            200,
            Generation(
                text="",
                returned_model=model.model,
                response_id=None,
                finish_reason="stop",
                usage={},
            ),
        )
        pending = ledger.begin_attempt(second["id"], prepared)
        if not unresolved:
            ledger.finish_attempt(pending, "rejected", {}, 404)
    monkeypatch.setattr(
        "graybench.campaign_setup.load_suite",
        lambda suite, _: (private,) if suite == "hard" else (),
    )
    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", lambda *_: True)

    def no_provider(*_args, **_kwargs):
        pytest.fail("Judging a saved answer must not access the provider")

    monkeypatch.setattr(
        "graybench.campaign_runner.Transport",
        lambda spec, **_: SimpleNamespace(
            spec=spec, close=lambda: None, generate=no_provider, discover=no_provider
        ),
    )
    bulk = invoke(monkeypatch, capsys, path, run, tmp_path)
    assert bulk["reason"] == ("unresolved_delivery" if unresolved else "retry_exhausted")
    assert bulk["steps_called"] == 0 and bulk["summary"]["judged_samples"] == 0
    monkeypatch.setattr(sys, "argv", ["graybench", "campaign-step", str(path), run, str(tmp_path)])
    main()
    manual = json.loads(capsys.readouterr().out)
    assert manual["state"] == "judged" and manual["outcome"] == "candidate_error"
    assert manual["sample_id"] == first["id"]
    assert manual["summary"]["judged_samples"] == 1


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_resume_does_not_bill_other_samples_during_frozen_backoff(
    tmp_path, task, monkeypatch, capsys
):
    private = JudgeTask(
        public=task,
        canonical_solution="def answer(x): return x + 1",
        upstream_test="def check(candidate): assert candidate(1) == 2",
        upstream_difficulty="fixture",
    )
    setup = build_setup("retry fixture", MODEL, (private,), IMAGE, repeats=2)
    setup = setup.model_copy(
        update={
            "protocol": setup.protocol.model_copy(
                update={"retry": RetryPolicy(max_attempts=2, delays_seconds=(300.0,))}
            )
        }
    )
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run_id = ledger.create_run(setup.protocol, execution_context(setup))
    monkeypatch.setattr(
        "graybench.campaign_setup.load_suite",
        lambda suite, _: (private,) if suite == "hard" else (),
    )
    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", lambda *_: True)
    monkeypatch.setattr("graybench.ledger.now", lambda: "2026-02-01T00:00:00+00:00")
    requests = []

    def reply(request):
        if request.url.path == "/api/chat":
            requests.append(request)
            return httpx.Response(429)
        return handler(request)

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        monkeypatch.setattr(
            "graybench.campaign_runner.Transport", lambda spec, **_: Transport(spec, client=client)
        )
        first = invoke(monkeypatch, capsys, path, run_id, tmp_path)
        assert first["state"] == "stopped" and first["reason"] == "rejected"
        assert first["steps_called"] == 1 and len(requests) == 1
        with closing(Ledger(path)) as ledger:
            after_first = ledger.verify()
        resumed = invoke(monkeypatch, capsys, path, run_id, tmp_path)
        assert resumed["state"] == "deferred" and resumed["steps_called"] == 0
        assert resumed["not_before"] == "2026-02-01T00:05:00+00:00"
        assert len(requests) == 1
        with closing(Ledger(path)) as ledger:
            assert ledger.verify() == after_first


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_native_run_restores_the_frozen_track(request, tmp_path, monkeypatch, capsys):
    cache = request.getfixturevalue("native_cache")
    setup = native_setup(cache)
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))
    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", lambda *_: True)
    monkeypatch.setattr("graybench.campaign.observe_run", lambda *_: {"status": "unresolved"})

    result = invoke(monkeypatch, capsys, path, run, cache)
    assert result["track"] == setup.protocol.track
    assert result["state"] == "stopped"
    assert result["reason"] == "model_discovery_unresolved"
    assert result["steps_called"] == 1
    assert result["summary"]["returned_samples"] == 0


def test_driver_preserves_the_last_step_when_preflight_stops_next_work():
    from graybench.campaign_runner import drive_steps

    returned = {"state": "dispatched", "delivery": "returned"}
    steps = iter([returned])
    gate = {
        "state": "stopped",
        "reason": "frozen_judge_image_unavailable",
        "missing_images": [IMAGE],
    }
    result = drive_steps(lambda: next(steps), 2, before_next=lambda: gate)
    assert result == {**gate, "steps_called": 1, "last_step": returned}


@pytest.mark.parametrize(
    "endpoint, host, accepted",
    [
        ("unix:///var/run/docker.sock", None, True),
        ("npipe:////./pipe/desktop", "npipe:////./pipe/desktop", True),
        ("ssh://example.invalid", None, False),
        ("npipe:////example.invalid/pipe/docker", None, False),
        ("unix:///var/run/docker.sock", "unix:///other.sock", False),
        ("unix:///var/run/docker.sock", "tcp://example.invalid:1234", False),
    ],
)
def test_docker_context_requires_a_matching_local_endpoint(monkeypatch, endpoint, host, accepted):
    from graybench.docker_runtime import local_docker_endpoint

    monkeypatch.setenv("DOCKER_CONTEXT", "evaluation")
    if host is None:
        monkeypatch.delenv("DOCKER_HOST", raising=False)
    else:
        monkeypatch.setenv("DOCKER_HOST", host)

    def inspect(command, **_kwargs):
        assert command == [
            "docker",
            "context",
            "inspect",
            "--format",
            "{{json .Endpoints.docker.Host}}",
            "--",
            "evaluation",
        ]
        return SimpleNamespace(stdout=json.dumps(endpoint).encode(), returncode=0)

    monkeypatch.setattr("graybench.docker_runtime.subprocess.run", inspect)
    assert (local_docker_endpoint("docker") is not None) is accepted


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_protected_run_resumes_with_the_saved_generation(request, tmp_path, monkeypatch, capsys):
    root = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not root:
        pytest.skip("Pinned source cache required")
    cache = Path(root)
    sources = load_suite("normal", cache)
    task = revised_value_task(sources[140])
    excluded = {
        f"normal/{source.public.task_id}": "out_of_scope_development"
        for source in sources
        if source.public.task_id != task.contract.public.task_id
    }
    cohort = freeze_protected_cohort(
        (task,), cache=cache, suite="normal", image=IMAGE, label="resume fixture", excluded=excluded
    )
    setup = build_protected_setup(
        "limit and resume",
        MODEL,
        cohort,
        (task,),
        cache=cache,
        repeats=2,
        case_execution=FRESH_CASE_CONTAINERS,
        judge_timeout=45,
    )
    path = tmp_path / "ledger.sqlite"
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(setup.protocol, execution_context(setup))

    observation = environment()
    launches, _ = request.getfixturevalue("authored_worker")
    monkeypatch.setattr("graybench.campaign_setup.environment", lambda: observation)
    requests = []

    def reply(request):
        if request.url.path != "/api/chat":
            return handler(request)
        requests.append(request)
        answer = (
            UNIFORM_COMPLETION
            if len(requests) == 1
            else "def shannon_entropy_data(epsilon): return [[0]*16]*10"
        )
        return httpx.Response(
            200,
            json={
                "model": "fixture",
                "done": True,
                "message": {"role": "assistant", "content": answer},
            },
        )

    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", lambda *_: True)
    monkeypatch.setattr(
        "graybench.protected_value_runner.ValueRunner.local_image_ready", lambda _: True
    )
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        monkeypatch.setattr(
            "graybench.campaign_runner.Transport", lambda spec, **_: Transport(spec, client=client)
        )
        first = invoke(monkeypatch, capsys, path, run, cache, "--max-steps", "1")
        assert first["state"] == "stopped" and first["reason"] == "step_limit"
        assert first["steps_called"] == 1
        assert first["summary"]["returned_samples"] == 1
        assert len(requests) == 1 and not launches
        resumed = invoke(monkeypatch, capsys, path, run, cache)
        assert resumed["state"] == "complete" and resumed["steps_called"] == 4
        assert len(requests) == 2
        assert resumed["summary"]["passes"] == 1
        assert resumed["summary"]["judgment_evidence_binding"] == {"bound": 2, "legacy_unbound": 0}
        assert resumed["summary"]["request_evidence_binding"] == {"bound": 2, "unbound": 0}
        assert resumed["summary"]["pass_at_1"] == 0.5
        assert resumed["summary"]["publication_eligible"] is False

    def need_no_runtime(*_args, **_kwargs):
        pytest.fail("A complete campaign must not need Docker or a provider client")

    monkeypatch.setattr("graybench.campaign_runner.local_image_ready", need_no_runtime)
    monkeypatch.setattr("graybench.campaign_runner.Transport", need_no_runtime)
    complete = invoke(monkeypatch, capsys, path, run, tmp_path)
    assert complete["state"] == "complete" and complete["steps_called"] == 0
    assert complete["summary"] == resumed["summary"]
