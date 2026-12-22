import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import httpx
import pytest
from test_batch_plan import RUN_ID
from test_batch_poll import gemini_status
from test_batch_results import finish_gemini, gemini_row

from graybench import cli, reference_scan, saved_answer_judging
from graybench.batch_campaign import BatchGrader
from graybench.batch_journal import BatchJournal
from graybench.batch_plan import build_batch_roster
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import BatchGenerationCondition, BatchProtocol, Generation, ModelSpec
from graybench.datasets import load_suite
from graybench.evaluation_campaign import JudgmentRunner
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding
from graybench.ledger import Ledger, StateError
from graybench.providers import adapter
from graybench.transport import Transport
from graybench.upstream import UpstreamJudge
from graybench.upstream_evidence import capture_judgment

IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def saved_run(model, tmp_path, monkeypatch, capsys, fixture_docker_endpoint):
    cached = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cached:
        pytest.skip("Exact pinned cache required")
    cache = Path(cached)
    database, setup_file, plan_file, evidence_file = (
        tmp_path / name for name in ("source.sqlite", "target.json", "plan.json", "verdicts.jsonl")
    )
    calls = []

    def evaluate(judge, task, text):
        if judge.extraction == "unique_entrypoint_fence_v3":
            assert judge.docker.endpoint == fixture_docker_endpoint
            assert judge.docker.config.is_dir()
        calls.append(text)
        _, manifest = judge.configuration(task)
        outcome = (
            "candidate_error"
            if text == ""
            else "pass"
            if judge.extraction == "unique_entrypoint_fence_v3"
            else "fail"
        )
        message, artifact = capture_judgment(
            canonical({"kind": "judgment", "outcome": outcome, "evidence": {}}) + b"\n",
            limit=manifest["output_limit"],
        )
        return Judgment(
            outcome,
            identity(manifest),
            {
                "manifest": manifest,
                **completion_binding(text),
                "termination_source": "trusted_judgment",
                "trusted_judgment": message,
                "trusted_judgment_artifact": artifact,
            },
        )

    def forbidden(*args, **kwargs):
        pytest.fail("Archive workflow must not create a provider transport")

    monkeypatch.setattr(UpstreamJudge, "evaluate", evaluate)
    for module in (cli.batch, cli.campaign):
        monkeypatch.setattr(module, "Transport", forbidden)

    def seed(suite, number, returned):
        task = load_suite(suite, cache)[number]
        old = build_setup("recorded", model, (task,), IMAGE, repeats=2)
        req = adapter(model.adapter).prepare(model, task.public, None)
        with closing(Ledger(database)) as ledger:
            run = ledger.create_run(old.protocol, execution_context(old))
            for replicate, row in enumerate(ledger.samples(run)):
                aid = ledger.begin_attempt(row["id"], req)
                if replicate >= returned:
                    ledger.finish_attempt(aid, "ambiguous", {"why": "fixture"})
                    continue
                text = "" if replicate else task.canonical_solution
                generation = Generation(
                    text=text,
                    returned_model=model.model,
                    response_id=None,
                    finish_reason="stop",
                    usage={},
                )
                ledger.finish_attempt(aid, "returned", {}, 200, generation)
            runner = JudgmentRunner(ledger, run, (task,), old.judge())
            for _ in range(returned):
                assert runner.step()["state"] == "judged"
            ledger.verify()
        calls.clear()
        return task, run

    def target(task, *, recipe=None, model_override=None):
        setup = build_setup(
            "replacement judge",
            model if model_override is None else model_override,
            (task,),
            IMAGE,
            repeats=2,
            extraction="unique_entrypoint_fence_v3",
            evaluation_recipe=recipe,
        )
        setup_file.write_bytes(canonical(setup.model_dump(mode="json")))
        return setup

    def invoke(command, *args, exit_code=None):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        if exit_code is None:
            cli.main()
        else:
            with pytest.raises(SystemExit) as stopped:
                cli.main()
            assert stopped.value.code == exit_code
        return json.loads(capsys.readouterr().out)

    return seed, target, invoke, calls, (database, cache, setup_file, plan_file, evidence_file)


def test_resume_continues_verified_archive_without_rejudging_committed_slots(
    saved_run, monkeypatch
):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed("hard", 0, 2)
    target(task)
    invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    evaluate = UpstreamJudge.evaluate

    def interrupted(judge, task, text):
        if text == "":
            raise RuntimeError("fixture worker interrupted")
        return evaluate(judge, task, text)

    with monkeypatch.context() as patch:
        patch.setattr(UpstreamJudge, "evaluate", interrupted)
        with pytest.raises(RuntimeError, match="worker interrupted"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)

    prior = evidence.read_bytes()
    archive_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    partial = invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence, exit_code=1)
    assert partial["judged_samples"] == 1 and partial["pending_sample"] is not None
    output = evidence.with_name("recovered.jsonl")
    resumed = invoke(
        "saved-answer-run", db, plan_path, setup_path, cache, output, "--resume-from", evidence
    )
    assert calls == [task.canonical_solution, ""]
    assert resumed["evidence_complete"] and resumed["judged_samples"] == 2
    assert resumed == invoke("saved-answer-verify", db, plan_path, setup_path, cache, output)
    assert output.read_bytes().startswith(prior)
    marker = json.loads(output.read_bytes().removeprefix(prior).splitlines()[0])["event"]
    assert marker["kind"] == "resumed"
    assert marker["prior_sha256"] == hashlib.sha256(prior).hexdigest()
    assert marker["interrupted_task"] == partial["pending_sample"]
    assert evidence.read_bytes() == prior
    assert hashlib.sha256(db.read_bytes()).hexdigest() == archive_sha

    with pytest.raises(ValueError, match="already complete"):
        invoke(
            "saved-answer-run",
            db,
            plan_path,
            setup_path,
            cache,
            evidence.with_name("duplicate.jsonl"),
            "--resume-from",
            output,
        )
    assert not evidence.with_name("duplicate.jsonl").exists()


def test_resume_rejects_active_and_changed_prefixes(saved_run, monkeypatch):
    seed, target, invoke, _, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed("normal", 0, 2)
    target(task)
    invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    with monkeypatch.context() as patch:
        patch.setattr(UpstreamJudge, "evaluate", lambda *_: pytest.fail("fixture stop after claim"))
        with pytest.raises(pytest.fail.Exception, match="stop after claim"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    result = evidence.with_name("recovered.jsonl")
    with closing(sqlite3.connect(evidence.with_name(evidence.name + ".replay-lock"))) as lock:
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(StateError, match="already in use"):
            invoke(
                "saved-answer-run",
                db,
                plan_path,
                setup_path,
                cache,
                result,
                "--resume-from",
                evidence,
            )
        alias = evidence.with_name("alias.jsonl")
        os.link(evidence, alias)
        try:
            with pytest.raises(ValueError, match="single filesystem link"):
                invoke(
                    "saved-answer-run",
                    db,
                    plan_path,
                    setup_path,
                    cache,
                    result,
                    "--resume-from",
                    alias,
                )
        finally:
            alias.unlink()
    old = evidence.read_bytes()
    damaged = evidence.with_name("damaged.jsonl")
    damaged.write_bytes(old.replace(b'"sequence":2', b'"sequence":3', 1))
    with pytest.raises(ValueError, match="evidence chain mismatch"):
        invoke(
            "saved-answer-run",
            db,
            plan_path,
            setup_path,
            cache,
            result,
            "--resume-from",
            damaged,
        )
    assert not result.exists()
    assert evidence.read_bytes() == old


def test_resume_rejects_a_prefix_changed_after_verification_without_writing(saved_run, monkeypatch):
    seed, target, invoke, _, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed("normal", 0, 2)
    target(task)
    invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    with monkeypatch.context() as patch:
        patch.setattr(UpstreamJudge, "evaluate", lambda *_: pytest.fail("fixture stop after claim"))
        with pytest.raises(pytest.fail.Exception, match="stop after claim"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    inspect = reference_scan.inspect_reference_scan

    def replace_after_verification(path, **options):
        report = inspect(path, **options)
        assert os.path.samefile(path, evidence)
        evidence.write_bytes(evidence.read_bytes() + b"changed\n")
        return report

    monkeypatch.setattr(reference_scan, "inspect_reference_scan", replace_after_verification)
    output = evidence.with_name("new.jsonl")
    with pytest.raises(ValueError, match="changed during recovery"):
        invoke(
            "saved-answer-run", db, plan_path, setup_path, cache, output, "--resume-from", evidence
        )
    assert not output.exists()


def test_resume_keeps_the_locked_source_when_an_alias_changes(saved_run, monkeypatch):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed("hard", 0, 2)
    target(task)
    invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    evaluate = UpstreamJudge.evaluate

    def interrupted(judge, task, text):
        if text == "":
            raise RuntimeError("fixture worker interrupted")
        return evaluate(judge, task, text)

    with monkeypatch.context() as patch:
        patch.setattr(UpstreamJudge, "evaluate", interrupted)
        with pytest.raises(RuntimeError, match="worker interrupted"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    original = evidence.read_bytes()
    other = evidence.with_name("other.jsonl")
    other.write_bytes(b"".join(original.splitlines(keepends=True)[:2]))
    alias = evidence.with_name("latest.jsonl")
    try:
        alias.symlink_to(evidence)
    except OSError as exc:
        pytest.skip(f"Local filesystem does not support a test symlink: {type(exc).__name__}")
    lock = saved_answer_judging._replay_worker_lock

    @contextmanager
    def retarget_after_lock(path):
        with lock(path):
            if path.resolve() == evidence.resolve():
                alias.unlink()
                alias.symlink_to(other)
            yield

    output = evidence.with_name("recovered.jsonl")
    monkeypatch.setattr(saved_answer_judging, "_replay_worker_lock", retarget_after_lock)
    with closing(sqlite3.connect(other.with_name(other.name + ".replay-lock"))) as busy:
        busy.execute("BEGIN IMMEDIATE")
        invoke("saved-answer-run", db, plan_path, setup_path, cache, output, "--resume-from", alias)
    assert output.read_bytes().startswith(original)
    assert calls == [task.canonical_solution, ""]


@pytest.mark.parametrize("suite,complete", [("normal", True), ("hard", False)])
def test_archive_rejudgment_preserves_slots_and_original_bytes(
    saved_run, suite, complete, monkeypatch
):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed(suite, 0, 2 if complete else 1)
    target(task)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    planned = invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    assert planned["planned_samples"] == 2
    assert planned["returned_samples"] == (2 if complete else 1)
    assert not calls
    assert canonical(task.canonical_solution)[1:-1] not in plan_path.read_bytes()
    runtime_stop = {"state": "stopped", "reason": "frozen_judge_image_unavailable"}
    monkeypatch.setattr(
        "graybench.saved_answer_judging.unavailable_runtime", lambda *_: runtime_stop
    )
    assert invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence) == runtime_stop
    assert not evidence.exists() and not calls

    with monkeypatch.context() as patch:
        source = reference_scan.source_manifest()
        patch.setattr(reference_scan, "source_manifest", lambda: {**source, "digest": "b" * 64})
        patch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
        with pytest.raises(ValueError, match="source differs from the frozen plan"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    assert not evidence.exists() and not calls

    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    verdicts = invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    assert calls == ([task.canonical_solution, ""] if complete else [task.canonical_solution])
    assert verdicts["verdict_transitions"]["fail -> pass"] == 1
    assert verdicts["outcome_counts"]["pass"] == 1
    assert verdicts["saved_answer_pass_fraction"] == (0.5 if complete else None)
    assert verdicts["publication_eligible"] is False
    with pytest.raises(FileExistsError):
        invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)

    monkeypatch.setattr(
        "graybench.saved_answer_judging.unavailable_runtime", lambda *_: runtime_stop
    )
    assert invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence) == verdicts
    assert len(calls) == (2 if complete else 1)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    original_evidence = evidence.read_bytes()
    partial = b"".join(original_evidence.splitlines(keepends=True)[:2])
    evidence.write_bytes(partial)
    # A file cut after a whole event still prints its report but exits nonzero.
    stopped = invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence, exit_code=1)
    assert not stopped["evidence_complete"]
    assert stopped["pending_sample"] and stopped["judged_samples"] == 0
    assert stopped["saved_answer_pass_fraction"] is None

    # Rehash the changed stream, so verdict verification has to check the raw answer binding.
    records = [json.loads(line) for line in original_evidence.splitlines()]
    first_verdict = next(row["event"] for row in records if row["event"]["kind"] == "result")
    first_verdict["evidence"]["completion_sha256"] = "b" * 64
    previous = "0" * 64
    for row in records:
        row.pop("digest")
        row["previous"] = previous
        previous = row["digest"] = identity(row)
    evidence.write_bytes(b"".join(canonical(row) + b"\n" for row in records))
    with pytest.raises(ValueError, match="Judged completion differs"):
        invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)

    evidence.write_bytes(original_evidence)
    with closing(Ledger(db)) as ledger:
        ledger.create_run(ledger.protocol(run), ledger.context(run))
    with pytest.raises(StateError, match="differs from the frozen saved-answer plan"):
        invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)


@pytest.mark.parametrize("returned", [0, 2])
def test_archive_rejudgment_rejects_a_revised_public_request(saved_run, returned):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, _ = paths
    task, run = seed("normal", 6, returned)
    target(task, recipe="qhe6-basis-preparation-graph-v1")
    with pytest.raises(StateError, match="archived request"):
        invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    assert not plan_path.exists() and not calls


@pytest.mark.parametrize("revised_request", [False, True])
def test_batch_archive_rejudgment_uses_the_verified_complete_import(
    saved_run, revised_request, monkeypatch
):
    _, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task = load_suite("normal", cache)[6 if revised_request else 0]
    model = ModelSpec(
        adapter="gemini",
        model="test-model",
        base_url="https://generativelanguage.googleapis.com/v1beta",
    )
    original = build_setup("original batch", model, (task,), IMAGE, repeats=2)
    protocol = BatchProtocol(
        evaluation=original.protocol,
        generation=BatchGenerationCondition(route="gemini-inline-v1"),
    )
    (key,) = protocol.evaluation.task_keys
    requests = {key: adapter("gemini").prepare(model, task.public, None)}
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    shard = roster.shards[0]
    target(task, model_override=model)
    with closing(Ledger(db)) as book:
        journal = BatchJournal(book)
        journal.register(protocol, roster, requests)
        first, second = shard.items
        finish_gemini(
            journal, shard, model, [gemini_row(second.key, refused=True), gemini_row(first.key)]
        )
        with pytest.raises(StateError, match="requires a recorded batch result import"):
            invoke("saved-answer-plan", db, RUN_ID, setup_path, cache, plan_path)
        historical = db.with_name("historical-batch.sqlite")
        with closing(sqlite3.connect(historical)) as copy:
            book.db.backup(copy)
            copy.execute("DROP TABLE batch_judgment_steps")
            copy.execute("DROP TABLE batch_result_imports")
        with pytest.raises(StateError, match="requires a recorded batch result import"):
            invoke("saved-answer-plan", historical, RUN_ID, setup_path, cache, plan_path)
        imported = journal.import_results(RUN_ID)
        assert BatchGrader(journal, RUN_ID, original, cache).step()["outcome"] == "fail"
    calls.clear()
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    if revised_request:
        target(task, recipe="qhe6-basis-preparation-graph-v1", model_override=model)
        with pytest.raises(StateError, match="archived request"):
            invoke("saved-answer-plan", db, RUN_ID, setup_path, cache, plan_path)
        assert not plan_path.exists() and not calls
        return

    planned = invoke("saved-answer-plan", db, RUN_ID, setup_path, cache, plan_path)
    assert planned["returned_samples"] == planned["planned_samples"] == 2
    plan = json.loads(plan_path.read_bytes())
    assert plan["source_protocol_digest"] == protocol.digest
    assert plan["source_batch"]["import_digest"] == imported.digest
    assert [slot["sample_id"] for slot in plan["slots"]] == [first.key, second.key]
    assert plan["slots"][0]["original_outcome"] == "fail"
    assert plan["slots"][0]["original_judgment_digest"]
    assert plan["slots"][1]["original_outcome"] is None
    assert not calls
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    result = invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    assert calls == ["return 12", ""]
    assert result["verdict_transitions"] == {"fail -> pass": 1, "unjudged -> candidate_error": 1}
    assert result["saved_answer_pass_fraction"] == 0.5
    assert result["publication_eligible"] is False
    assert invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence) == result
    assert calls == ["return 12", ""]
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    with closing(Ledger(db)) as book:
        journal = BatchJournal(book)
        registration = journal._registration(RUN_ID)
        job = journal.status(RUN_ID, 0)
        changed = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
        changed["response"]["inlinedResponses"] = [gemini_row(first.key), gemini_row(second.key)]
        with httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=canonical(changed)))
        ) as client:
            capture = journal._read(
                registration, 0, job["poll_path"], Transport(model, client=client)
            )
        # A poll started before import can append contradictory terminal evidence later.
        with book.transaction():
            journal._record_poll(registration, 0, job["job_id"], capture)
    with pytest.raises(StateError, match="no longer has a complete, unambiguous import"):
        invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)


@pytest.mark.parametrize("right_returns", [1, 2])
def test_offline_saved_answer_comparison_checks_both_archives(
    saved_run, monkeypatch, right_returns
):
    from importlib.util import module_from_spec, spec_from_file_location

    script = Path(__file__).parents[2] / "docs/reliability-evidence/compare_saved_answers.py"
    spec = spec_from_file_location("compare_saved_answers", script)
    comparator = module_from_spec(spec)
    spec.loader.exec_module(comparator)

    seed, target, invoke, calls, paths = saved_run
    database, cache, setup_path, left_plan, left_log = paths
    task, left_run = seed("hard", 0, 2)
    _, right_run = seed("hard", 0, right_returns)
    target(task)
    right_plan = left_plan.with_name("right-plan.json")
    right_log = left_log.with_name("right-log.jsonl")
    pair = left_plan.with_name("pair.json")
    report = pair.with_name("report.json")
    invoke("saved-answer-plan", database, left_run, setup_path, cache, left_plan)
    invoke("saved-answer-plan", database, right_run, setup_path, cache, right_plan)
    comparator.main(
        list(
            map(
                str,
                [
                    "plan",
                    cache,
                    pair,
                    left_plan,
                    setup_path,
                    right_plan,
                    setup_path,
                    "--seed",
                    42,
                    "--configuration-comparison",
                    "identical configuration",
                ],
            )
        )
    )
    pair_digest = hashlib.sha256(pair.read_bytes()).hexdigest()
    monkeypatch.setattr(saved_answer_judging, "unavailable_runtime", lambda *_: None)
    for plan, log in ((left_plan, left_log), (right_plan, right_log)):
        invoke("saved-answer-run", database, plan, setup_path, cache, log)
    prior = hashlib.sha256(database.read_bytes()).hexdigest()
    args = [
        "verify",
        cache,
        pair,
        report,
        left_plan,
        setup_path,
        right_plan,
        setup_path,
        database,
        left_log,
        database,
        right_log,
        "--plan-sha256",
        pair_digest,
    ]
    comparator.main(list(map(str, args)))
    result = json.loads(report.read_bytes())
    assert result["publication_eligible"] is False
    assert result["plan_sha256"] == pair_digest
    assert len(calls) == 2 + right_returns
    assert hashlib.sha256(database.read_bytes()).hexdigest() == prior
    if right_returns == 2:
        assert result["status"] == "development_only"
        assert result["comparison"]["left_minus_right"] == 0
        assert [row["pass_at_1"] for row in result["runs"]] == [0.5, 0.5]
        assert result["families"][0]["samples"] == 2
    else:
        assert result["status"] == "unscored" and result["comparison"] is None
        assert [row["pass_at_1"] for row in result["runs"]] == [None, None]
        assert result["runs"][1]["returned_samples"] == 1
    invalid = report.with_name("invalid.json")
    args[3] = invalid
    args[9], args[11] = args[11], args[9]
    with pytest.raises(StateError, match="evidence differs"):
        comparator.main(list(map(str, args)))
    assert not invalid.exists()


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_external_export_replay_without_provider_ledger(saved_run, monkeypatch, suite):
    seed, target, invoke, calls, paths = saved_run
    database, cache, setup_path, plan_path, evidence = paths
    task, _ = seed(suite, 0, 0)
    target(task)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    export_path = plan_path.with_name("external.json")
    export = {
        "format": "graybench-external-answer-export-v1",
        "source": "Example external harness export",
        "model_label": "unobserved/local-model",
        "tasks": [
            {
                "task_key": f"{suite}/{task.public.task_id}",
                "task_prompt": task.public.prompt,
                "completions": [task.canonical_solution, ""],
            }
        ],
    }
    original = canonical(export)
    export_path.write_bytes(original)
    planned = invoke("external-answer-plan", export_path, setup_path, cache, plan_path)
    anchor = ("--plan-digest", planned["plan_digest"])
    args = (export_path, plan_path, setup_path, cache, evidence, *anchor)
    report = invoke("external-answer-run", *args)
    assert calls == [task.canonical_solution, ""]
    assert invoke("external-answer-verify", *args) == report
    assert report["evidence_complete"]
    assert report["model_label"] == "unobserved/local-model"
    assert report["external_answer_pass_fraction"] == 0.5
    assert report["outcome_counts"] == {"pass": 1, "candidate_error": 1}
    assert report["provider_requests"] == 0
    assert report["publication_eligible"] is False
    assert export_path.read_bytes() == original

    complete = evidence.read_bytes()
    evidence.write_bytes(b"".join(complete.splitlines(keepends=True)[:-1]))
    assert not invoke("external-answer-verify", *args, exit_code=1)["evidence_complete"]
    evidence.write_bytes(complete)

    export_path.write_bytes(original + b" ")
    with pytest.raises(StateError, match="Export or destination"):
        invoke("external-answer-verify", *args)
    export_path.write_bytes(original)
    with pytest.raises(ValueError, match="plan digest"):
        invoke("external-answer-verify", *args[:-1], "a" * 64)


def test_external_export_checks_exact_prompt_and_complete_roster(saved_run, monkeypatch):
    seed, target, invoke, calls, paths = saved_run
    _, cache, setup_path, plan_path, evidence = paths
    task, _ = seed("normal", 0, 0)
    target(task)
    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    export_path = plan_path.with_name("external.json")
    row = {
        "task_key": f"normal/{task.public.task_id}",
        "task_prompt": task.public.prompt + " ",
        "completions": [task.canonical_solution, None],
    }
    export = {
        "format": "graybench-external-answer-export-v1",
        "source": "Example external harness export",
        "model_label": "unknown",
        "tasks": [row],
    }
    export_path.write_bytes(canonical(export))
    with pytest.raises(StateError, match="public task prompt"):
        invoke("external-answer-plan", export_path, setup_path, cache, plan_path)
    row["task_prompt"] = task.public.prompt
    row["completions"].pop()
    export_path.write_bytes(canonical(export))
    with pytest.raises(StateError, match="replicate count"):
        invoke("external-answer-plan", export_path, setup_path, cache, plan_path)
    row["completions"].append(None)
    export_path.write_bytes(canonical(export))
    plan = invoke("external-answer-plan", export_path, setup_path, cache, plan_path)
    report = invoke(
        "external-answer-run",
        export_path,
        plan_path,
        setup_path,
        cache,
        evidence,
        "--plan-digest",
        plan["plan_digest"],
    )
    assert calls == [task.canonical_solution]
    assert report["returned_samples"] == 1
    assert report["planned_samples"] == 2
    assert report["external_answer_pass_fraction"] is None
