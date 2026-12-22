"""Inspection commands for the replacement engine; campaign release gates remain explicit."""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from collections import Counter
from contextlib import ExitStack, closing
from pathlib import Path
from typing import get_args
from uuid import uuid4

from graybench.admission_bundle import verify_admission_bundle
from graybench.baseline_audit import audit_baseline, load_baseline
from graybench.batch_campaign import BatchGrader
from graybench.batch_controls import BatchControls, batch_score, read_batch_controls
from graybench.batch_journal import BatchJournal
from graybench.batch_metadata import observe_batch_model, read_batch_metadata
from graybench.batch_pair import (
    BatchPairPlan,
    commit_batch_pair,
    compare_batch_bundles,
    make_batch_pair_plan,
)
from graybench.batch_plan import build_batch_roster
from graybench.batch_recovered_answers import recovered_inline_export, retrieve_inline
from graybench.binary_comparison import (
    BinaryComparisonPlan,
    BinaryContrast,
    BinaryStudyPlan,
    BinaryStudyRun,
    compare_binary_study,
    load_binary_json,
    make_binary_plan,
    make_binary_study,
    verify_binary_study,
)
from graybench.budget_ladder import (
    BudgetLadder,
    BudgetRunInput,
    make_budget_ladder,
    report_budget_ladder,
)
from graybench.bundle_signature import BundleSignature, read_regular_file
from graybench.campaign_runner import (
    bind_campaign_runtime,
    drive_steps,
    run_campaign,
    step_campaign,
    unavailable_runtime,
)
from graybench.campaign_sentinel import (
    CHECKPOINTED_METHODS,
    SENTINEL_CLAIMED,
    SENTINEL_EVERY_TASK,
    SENTINEL_SMOKE,
    SentinelControl,
    SentinelPlan,
    interrupted_control,
    make_sentinel_plan,
    plan_from_context,
    prepare_sentinel,
    run_sentinel,
)
from graybench.campaign_setup import CampaignSetup, build_setup, execution_context, validate_host
from graybench.capability_probe import CapabilityProbe, capture_probe, verify_accepted_probe
from graybench.comparison import ComparisonPlan, compare_runs, frozen_public_tasks, make_plan
from graybench.contracts import (
    BATCH_ADAPTERS,
    BATCH_MODEL_METADATA,
    GEMINI_BATCH_COUNTS,
    OPENAI_BATCH_PATHS,
    BatchGenerationCondition,
    BatchProtocol,
    ModelObservationTiming,
    ModelSpec,
    Protocol,
    reject_model_credential,
)
from graybench.datasets import EXTERNAL_IDS, inventory, load_suite
from graybench.driver_cli import DRIVER_COMMANDS, add_driver_commands, run_driver_command
from graybench.evaluation_recipes import RECIPES
from graybench.extraction import EXTRACTION_POLICIES, SINGLE_FENCE_GUARD_POLICY
from graybench.holdout import screen_holdout
from graybench.holdout_admission import (
    load_holdout_admission_target,
    make_holdout_admission_statement,
    make_holdout_admission_target,
    verify_holdout_admission,
)
from graybench.holdout_campaign import (
    HoldoutCampaignSetup,
    build_holdout_setup,
    replay_campaign_admission,
    replay_holdout_setup,
)
from graybench.holdout_comparison import freeze_holdout_comparison, replay_holdout_comparison
from graybench.holdout_preflight import (
    DEFAULT_EXTRACTION as HOLDOUT_PREFLIGHT_EXTRACTION,
)
from graybench.holdout_preflight import (
    prepare_holdout_preflight,
    replay_holdout_preflight,
    run_holdout_preflight,
    verify_holdout_preflight,
)
from graybench.holdout_review import (
    load_holdout_review_target,
    make_holdout_review_statement,
    make_holdout_review_target,
    verify_holdout_reviews,
)
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import canonical, identity, reject_credential_value
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import (
    export_ledger_bundle,
    verified_ledger_bundle_snapshot,
    verify_ledger_bundle,
)
from graybench.mixed_task_conditions import TASK_CONDITIONS, extend_offline_conditions
from graybench.model_discovery import observe_run
from graybench.native_campaign import NativeCampaignSetup, build_native_setup
from graybench.native_cohort import (
    NATIVE_EXCEPTION_POLICIES,
    NATIVE_NAMESPACE_POLICIES,
    freeze_native_cohort,
    revise_native_tasks,
    task_key,
)
from graybench.oracle_review import inspect_oracle_review
from graybench.prompt_study import (
    DEFAULT_METHOD as PROMPT_STUDY_DEFAULT_METHOD,
)
from graybench.prompt_study import (
    PROMPT_STUDY_METHODS,
    PromptStudyPlan,
    PromptStudyRun,
    make_prompt_study,
    report_prompt_study,
)
from graybench.protected_campaign import (
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_oracle_review import run_protected_review
from graybench.protected_task_registry import VALUE_TASKS, revised_value_task, value_output_limit
from graybench.protected_value_contract import SHARED_CASE_WORKER, CaseExecution
from graybench.provenance import environment, source_manifest
from graybench.providers import adapter
from graybench.qhe_population import describe_offline_population, select_offline_conditions
from graybench.qhe_roster_audit import audit_offline_roster
from graybench.readiness import readiness
from graybench.reference_scan import (
    inspect_reference_scan,
    run_native_reference_scan,
    run_reference_scan,
)
from graybench.response_audit import report_responses
from graybench.results_report import export_report
from graybench.run_abandonment import AbandonmentPlan, abandon_run, plan_abandonment
from graybench.sample_metrics import (
    SampleMetricsPlan,
    make_metrics_plan,
    sample_metrics_report,
    verify_sample_metrics,
)
from graybench.saved_answer_judging import (
    MAX_EXPORT_BYTES,
    ExternalAnswerPlan,
    SavedAnswerPlan,
    external_answer_snapshot,
    run_external_answers,
    run_saved_answers,
    saved_answer_snapshot,
    verify_external_answers,
    verify_saved_answers,
)
from graybench.signed_admission_reviews import (
    load_review_target,
    make_review_statement,
    make_review_target,
    verify_admission_reviews,
)
from graybench.suites import population_names, suite_names
from graybench.task_admission import (
    AdmissionInventory,
    admission_blockers,
    audit_control_coverage,
    build_pending_inventory,
    refresh_finding_registry,
)
from graybench.transport import Transport
from graybench.upstream import UpstreamJudge

# Commands that accept "both" or mix suites are specific to Qiskit HumanEval.
QHE_SUITES = suite_names(benchmark="qhe")


def _comparison_setup(payload: bytes):
    record = load_binary_json(payload)
    track = record.get("protocol", {}).get("track")
    setup_type = {
        "qhe-pinned-native-v1": NativeCampaignSetup,
        "graybench-protected-semantic-v1": ProtectedCampaignSetup,
    }.get(track, CampaignSetup)
    return setup_type.model_validate_json(canonical(record))


def _comparison_tasks(setup, cache: Path):
    if isinstance(setup, NativeCampaignSetup):
        tasks = setup.tasks(cache)
        setup.validate_for_run(cache, setup.protocol, tasks=tasks)
        return tasks
    if isinstance(setup, ProtectedCampaignSetup):
        setup.validate_for_run(cache, setup.protocol)
        return setup.tasks
    return setup.tasks(cache)


def _load_analysis_setup(payload: bytes, cache: Path):
    setup = _comparison_setup(payload)
    return setup, _comparison_tasks(setup, cache)


def _sentinel_controls(path):
    raw = load_binary_json(path.read_bytes())
    if type(raw) is not list:
        raise StateError("Sentinel controls must be an ordered JSON array")
    return tuple(SentinelControl.model_validate(value) for value in raw)


def _read_task_conditions(path):
    return TASK_CONDITIONS.validate_json(canonical(load_binary_json(path.read_bytes())))


def _read_ibm_snapshot(path):
    if path is None:
        return None
    data = read_regular_file(path, limit=4 * 1024 * 1024, label="IBM snapshot")
    return IbmSnapshot.model_validate_json(canonical(load_binary_json(data)))


def _creation_context(setup, sentinel_path):
    context = execution_context(setup)
    if sentinel_path is not None:
        plan = SentinelPlan.model_validate_json(
            canonical(load_binary_json(sentinel_path.read_bytes()))
        )
        context["sentinel_plan"] = plan.model_dump(mode="json")
        plan_from_context(setup.protocol, context)
    return context


def _comparison_ledger_tasks(plan, left, left_run, right, right_run, cache):
    tasks = _run_tasks(plan.left, left, left_run, cache)
    _run_tasks(plan.right, right, right_run, cache)
    return tasks


def _run_tasks(protocol, ledger, run, cache):
    if protocol.track == "upstream":
        return tuple(
            task
            for suite in QHE_SUITES
            for task in load_suite(suite, cache)
            if f"{suite}/{task.public.task_id}" in protocol.task_keys
        )
    setup = _comparison_setup(canonical(ledger.context(run)["setup"]))
    if setup.protocol != protocol:
        raise StateError("Stored setup differs from frozen analysis protocol")
    return _comparison_tasks(setup, cache)


def _binary_study_analysis(plan, run_file, cache, report=...):
    raw = load_binary_json(run_file.read_bytes())
    if not isinstance(raw, dict) or set(raw) != {c.contrast_id for c in plan.contrasts}:
        raise StateError("Study requires every planned contrast and no extras")
    runs = {key: BinaryStudyRun.model_validate_json(canonical(value)) for key, value in raw.items()}
    paths = {
        key: tuple(
            (run_file.parent / value).resolve() for value in (run.left_ledger, run.right_ledger)
        )
        for key, run in runs.items()
    }
    if any(not path.is_file() for pair in paths.values() for path in pair):
        raise StateError("Comparison ledgers must already exist")
    # Resolve all declared files before opening; never initialize or write evidence ledgers.
    with ExitStack() as stack:
        books = {}
        for path in {path for pair in paths.values() for path in pair}:
            books[path] = Ledger(path, readonly=True)
            stack.callback(books[path].close)
        inputs, tasks = {}, {}
        for contrast in plan.contrasts:
            key = contrast.contrast_id
            run = runs[key]
            left, right = (books[path] for path in paths[key])
            inputs[key] = (left, run.left_run, right, run.right_run)
            tasks[key] = _comparison_ledger_tasks(contrast.plan, *inputs[key], cache)
        if report is not ...:
            return verify_binary_study(report, plan, inputs, tasks=tasks)
        return compare_binary_study(plan, inputs, tasks=tasks)


def _batch_arguments(commands):
    batch = commands.add_parser("batch", help="Run and replay guarded provider batches")
    actions = batch.add_subparsers(dest="batch_action", required=True)
    create = actions.add_parser("create", help="Freeze the public requests and judge controls")
    for name in ("setup", "cache", "ledger"):
        create.add_argument(name, type=Path)
    create.add_argument("--sentinel-plan", type=Path, required=True)
    create.add_argument("--run-id")
    create.add_argument("--peer-run-id", help="Require a committed comparison with this peer")
    for option in ("max-items-per-job", "max-input-bytes", "max-response-bytes"):
        create.add_argument(f"--{option}", type=int)
    descriptions = {
        "status": "Inspect the state of each shard without a provider call",
        "control": "Run the frozen before or after judge controls",
        "prepare-input": "Upload and verify the OpenAI input file",
        "observe": "Record provider model metadata before or after a batch job",
        "submit": "Submit an unclaimed shard once",
        "recover": "Look up an independently identified provider job",
        "poll": "Read the accepted job's current provider state",
        "collect": "Retrieve terminal outputs and import all verified results",
        "grade": "Grade the saved results in the frozen sandbox",
        "report": "Recompute score eligibility without a provider call",
    }
    for name, description in descriptions.items():
        action = actions.add_parser(name, help=description)
        action.add_argument("ledger", type=Path)
        action.add_argument("run_id")
        if name in {"observe", "prepare-input", "submit", "recover", "poll"}:
            action.add_argument("shard", type=int)
        if name == "recover":
            action.add_argument("job_id")
        if name in {"control", "grade"}:
            action.add_argument("cache", type=Path)
            action.add_argument("--docker", default="docker")
            action.add_argument("--max-steps", type=int)
        if name == "control":
            action.add_argument("controls", type=Path)
        if name in {"control", "observe"}:
            action.add_argument("--phase", choices=("before", "after"), required=True)
    replay = actions.add_parser("replay", help="Verify a sealed bundle and reproduce its report")
    replay.add_argument("bundle", type=Path)
    replay.add_argument("run_id")
    replay.add_argument("--manifest-sha256", required=True)
    retrieve = actions.add_parser(
        "retrieve-inline", help="Save or verify a bounded read of an accepted Gemini job"
    )
    retrieve.add_argument("ledger", type=Path)
    retrieve.add_argument("run_id")
    retrieve.add_argument("shard", type=int)
    retrieve.add_argument("directory", type=Path)
    mode = retrieve.add_mutually_exclusive_group(required=True)
    mode.add_argument("--max-response-bytes", type=int)
    mode.add_argument("--check", action="store_true", help="Verify a saved read offline")
    recover_inline = actions.add_parser(
        "recover-inline", help="Bind retained Gemini inline bodies to an offline replay export"
    )
    recover_inline.add_argument("ledger", type=Path)
    recover_inline.add_argument("run_id")
    recover_inline.add_argument("output", type=Path)
    recover_inline.add_argument(
        "--response", action="append", nargs=2, default=[], metavar=("SHARD", "RETAINED_BODY")
    )
    recover_inline.add_argument(
        "--capture", action="append", nargs=2, default=[], metavar=("SHARD", "CAPTURE_DIR")
    )
    recover_inline.add_argument("--check", action="store_true", help="Verify an existing export")
    pair = actions.add_parser("pair-plan", help="Freeze a matched comparison before dispatch")
    for side in ("left", "right"):
        pair.add_argument(f"{side}_ledger", type=Path)
        pair.add_argument(f"{side}_run")
    pair.add_argument("cache", type=Path)
    pair.add_argument("output", type=Path)
    pair.add_argument("--seed", type=int, required=True)
    pair.add_argument("--configuration-comparison", required=True)
    pair.add_argument("--resamples", type=int, default=10_000)
    pair.add_argument("--confidence", type=float, default=0.95)
    commit = actions.add_parser("pair-commit", help="Commit the frozen pair in both ledgers")
    for name in ("plan", "left_ledger", "right_ledger", "cache"):
        commit.add_argument(name, type=Path)
    compare = actions.add_parser("compare", help="Compare matched, sealed batch bundles offline")
    for name in ("plan", "left_bundle", "right_bundle", "cache", "output"):
        compare.add_argument(name, type=Path)
    for side in ("left", "right"):
        compare.add_argument(f"--{side}-manifest-sha256", required=True)


def _create_batch(args):
    if args.peer_run_id is not None and args.run_id is None:
        raise StateError("Paired batch creation requires both predetermined run IDs")
    setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
    model = setup.protocol.model
    route = next(
        (r for r, (provider, _) in BATCH_ADAPTERS.items() if provider == model.adapter), None
    )
    if route is None:
        raise StateError("The frozen model adapter has no supported batch route")
    limits = {
        field: getattr(args, field)
        for field in ("max_items_per_job", "max_input_bytes", "max_response_bytes")
        if getattr(args, field) is not None
    }
    protocol = BatchProtocol(
        evaluation=setup.protocol,
        generation=BatchGenerationCondition(
            route=route,
            model_metadata_policy=BATCH_MODEL_METADATA,
            gemini_terminal_count_policy=GEMINI_BATCH_COUNTS if model.adapter == "gemini" else None,
            **limits,
        ),
    )
    provider = adapter(model.adapter)
    requests = {
        key: provider.prepare(model, public, setup.protocol.system_prompt)
        for key, public in frozen_public_tasks(setup.protocol, tasks).items()
    }
    context = _creation_context(setup, args.sentinel_plan)
    run_id = uuid4().hex if args.run_id is None else args.run_id
    with closing(Ledger(args.ledger)) as ledger:
        journal = BatchJournal(ledger)
        if (
            model.adapter == "gemini"
            and args.run_id is not None
            and ledger.db.execute(
                "SELECT 1 FROM batch_registrations WHERE run_id=?", (run_id,)
            ).fetchone()
        ):
            prior = journal._registration(run_id).protocol.generation
            generation = protocol.generation.model_copy(
                update={"gemini_terminal_count_policy": prior.gemini_terminal_count_policy}
            )
            protocol = protocol.model_copy(update={"generation": generation})
        roster = build_batch_roster(protocol, requests, run_id=run_id)
        journal.register(
            protocol, roster, requests, control_context=context, peer_run_id=args.peer_run_id
        )
        registration_digest = journal._registration(run_id).digest
    return {
        "run_id": roster.run_id,
        "batch_route": route,
        "roster_digest": roster.digest,
        "protocol_digest": protocol.digest,
        "registration_digest": registration_digest,
        "shard_sizes": [len(shard.items) for shard in roster.shards],
        "state": "registered",
    }


def _batch_transport(registration, *, max_response_bytes=None):
    context = registration.control_context
    timeout = context["setup"]["http_timeout"] if context else 600
    return Transport(
        registration.protocol.evaluation.model,
        timeout_seconds=timeout,
        max_response_bytes=(
            registration.protocol.generation.max_response_bytes
            if max_response_bytes is None
            else max_response_bytes
        ),
    )


def _collect_batch(journal, registration):
    run_id = registration.roster.run_id
    with ExitStack() as resources:
        transport = None
        for shard in registration.roster.shards:
            index = shard.index
            if "terminal_receipt" not in journal.status(run_id, index):
                return {"state": "stopped", "reason": "terminal_result_missing", "shard": index}
            result = journal.results(run_id, index)
            if result.unavailable_files:
                if transport is None:
                    transport = resources.enter_context(closing(_batch_transport(registration)))
                result = journal.fetch_result_files(run_id, index, transport)
            if not result.complete:
                return {
                    "state": "stopped",
                    "reason": "batch_results_incomplete",
                    "shard": index,
                    "provider_state": result.provider_state,
                    "slot_states": dict(Counter(slot.state for slot in result.items)),
                    "unavailable_files": result.unavailable_files,
                    "conflicting_files": result.conflicting_files,
                }
    imported = journal.import_results(run_id)
    return {
        "state": "imported",
        "import_digest": imported.digest,
        "items": sum(len(shard.items) for shard in imported.shards),
    }


def _batch_judge_command(args, journal, registration):
    context = registration.control_context
    if context is None:
        raise StateError("Batch controls and grading require a guarded run")
    if args.max_steps is not None and args.max_steps < 1:
        raise StateError("Batch step limit must be positive")
    if args.batch_action == "control":

        def pending_index():
            progress = read_batch_controls(journal, registration)
            if progress.state(args.phase) == "unresolved":
                return len(progress.outcomes[args.phase])
            return None

        if stopped := interrupted_control(journal.ledger, pending_index):
            return stopped
    validate_host(context)
    setup, _tasks = _load_analysis_setup(canonical(context["setup"]), args.cache)
    with ExitStack() as resources:
        try:
            runtime = bind_campaign_runtime(args.docker, resources)
        except OSError:
            return {"state": "stopped", "reason": "local_docker_context_required"}
        if unavailable := unavailable_runtime(setup, runtime):
            return unavailable
        if args.batch_action == "grade":
            planned = len(setup.protocol.task_keys) * setup.protocol.repeats
            grader = BatchGrader(journal, args.run_id, setup, args.cache, docker=runtime)
            return drive_steps(grader.step, args.max_steps or (planned + 1))
        controls = _sentinel_controls(args.controls)
        runner = BatchControls(journal, args.run_id, setup, controls, args.cache, docker=runtime)
        for _ in range(args.max_steps or len(controls)):
            result = runner.step(args.phase)
            if result["state"] != "in_progress":
                return result
        return result


def _batch_pair_tasks(ledger, run_id, cache):
    context = BatchJournal(ledger)._registration(run_id).control_context
    if context is None:
        raise StateError("Batch pair requires a frozen control setup")
    _setup, tasks = _load_analysis_setup(canonical(context["setup"]), cache)
    return tasks


def _batch_pair_command(args):
    action = args.batch_action
    plan = None
    if action != "pair-plan":
        plan = BatchPairPlan.model_validate_json(
            canonical(load_binary_json(args.plan.read_bytes()))
        )
    if action == "compare":
        report = compare_batch_bundles(
            plan,
            args.left_bundle,
            args.left_manifest_sha256,
            args.right_bundle,
            args.right_manifest_sha256,
            load_tasks=lambda ledger: _batch_pair_tasks(
                ledger, plan.comparison.left_roster.run_id, args.cache
            ),
        )
        with args.output.open("xb") as stream:
            stream.write(canonical(report))
        return report
    if not args.left_ledger.is_file() or not args.right_ledger.is_file():
        raise StateError("Both batch pair ledgers must already exist")
    readonly = action == "pair-plan"
    with (
        closing(Ledger(args.left_ledger, readonly=readonly)) as left,
        closing(Ledger(args.right_ledger, readonly=readonly)) as right,
    ):
        journals = BatchJournal(left), BatchJournal(right)
        if action == "pair-commit":
            tasks = _batch_pair_tasks(left, plan.comparison.left_roster.run_id, args.cache)
            return commit_batch_pair(plan, *journals, tasks=tasks)
        tasks = _batch_pair_tasks(left, args.left_run, args.cache)
        plan = make_batch_pair_plan(
            journals[0],
            args.left_run,
            journals[1],
            args.right_run,
            tasks,
            seed=args.seed,
            configuration_comparison=args.configuration_comparison,
            resamples=args.resamples,
            confidence=args.confidence,
        )
    with args.output.open("xb") as stream:
        stream.write(canonical(plan.model_dump(mode="json")))
    return {"state": "planned", "plan_digest": plan.digest, "output": str(args.output)}


def _run_batch_command(args):
    action = args.batch_action
    if action == "create":
        return _create_batch(args)
    if action in {"pair-plan", "pair-commit", "compare"}:
        return _batch_pair_command(args)
    if action == "retrieve-inline":
        try:
            return retrieve_inline(
                args.ledger,
                args.run_id,
                args.shard,
                args.directory,
                limit=args.max_response_bytes,
                transport_factory=_batch_transport,
            )
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise StateError(str(exc)) from exc
    if action == "recover-inline":
        if not args.ledger.is_file():
            raise StateError("Batch ledger must already exist")
        try:
            paths = {int(index): Path(path) for index, path in args.response}
            captures = {int(index): Path(path) for index, path in args.capture}
            if (
                len(paths) != len(args.response)
                or len(captures) != len(args.capture)
                or paths.keys() & captures.keys()
            ):
                raise ValueError("Supply at most one retained body per shard")
            encoded, proof = recovered_inline_export(args.ledger, args.run_id, paths, captures)
            if args.check:
                if (
                    read_regular_file(
                        args.output, limit=len(encoded), label="Recovered answer export"
                    )
                    != encoded
                ):
                    raise ValueError("Recovered answer export differs from the bound result")
            else:
                with args.output.open("xb") as stream:
                    stream.write(encoded)
            return proof
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise StateError(str(exc)) from exc
    if action == "replay":
        with (
            verified_ledger_bundle_snapshot(
                args.bundle, expected_manifest_digest=args.manifest_sha256
            ) as (database, _verified),
            closing(Ledger(database, readonly=True)) as ledger,
        ):
            return batch_score(BatchJournal(ledger), args.run_id)
    if not args.ledger.is_file():
        raise StateError("Batch ledger must already exist")
    with closing(Ledger(args.ledger, readonly=action in {"status", "report"})) as ledger:
        journal = BatchJournal(ledger)
        if action == "report":
            return batch_score(journal, args.run_id)
        ledger.verify()
        registration = journal._registration(args.run_id)
        if action == "status":
            shards = []
            for shard in registration.roster.shards:
                status = {
                    "index": shard.index,
                    "items": len(shard.items),
                    **journal.status(args.run_id, shard.index),
                }
                if registration.protocol.generation.route in OPENAI_BATCH_PATHS:
                    status["input"] = journal.input_status(args.run_id, shard.index)
                if registration.protocol.generation.model_metadata_policy is not None:
                    status["model_metadata"] = read_batch_metadata(
                        journal, registration, shard.index
                    )
                shards.append(status)
            return {
                "run_id": args.run_id,
                "roster_digest": registration.roster.digest,
                "shards": shards,
            }
        if action in {"control", "grade"}:
            return _batch_judge_command(args, journal, registration)
        if action == "collect":
            return _collect_batch(journal, registration)
        with closing(_batch_transport(registration)) as transport:
            if action == "observe":
                return observe_batch_model(journal, args.run_id, args.shard, args.phase, transport)
            if action == "recover":
                return journal.recover(args.run_id, args.shard, args.job_id, transport)
            operation = {
                "prepare-input": journal.prepare_input,
                "submit": journal.submit,
                "poll": journal.poll,
            }[action]
            return operation(args.run_id, args.shard, transport)


def _holdout_preflight(args):
    target = load_holdout_review_target(args.target)
    common = (target, args.holdout, args.cache, args.report, args.controls)
    if args.command == "holdout-preflight-plan":
        prepared = prepare_holdout_preflight(
            *common,
            image=args.image,
            extraction=args.extraction,
            judge_timeout=args.judge_timeout,
            candidate_timeout=args.candidate_timeout,
            output_limit=args.output_limit,
            development=args.development,
        )
        plan = prepared.plan
        with args.plan.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        return {
            "plan_digest": plan.digest,
            "planned_controls": len(plan.cases),
            "tasks": len({case.task_key for case in plan.cases}),
            "provider_requests": 0,
            "publication_eligible": False,
        }
    prepared = replay_holdout_preflight(*common, args.plan, development=args.development)
    if args.command == "holdout-preflight-verify":
        return verify_holdout_preflight(prepared.plan, prepared.controls, args.evidence)
    with ExitStack() as resources:
        prepared.judge.docker = bind_campaign_runtime(args.docker, resources)
        return run_holdout_preflight(
            prepared.plan,
            prepared.controls,
            prepared.judge,
            args.evidence,
            resume_from=args.resume_from,
        )


def _holdout_admission(args):
    if args.command == "holdout-admission-statement":
        target = load_holdout_admission_target(args.admission)
        statement = make_holdout_admission_statement(
            target, args.principal, args.decision, args.notes
        )
        result = statement.model_dump(mode="json")
        with args.output.open("xb") as stream:
            stream.write(canonical(result))
        return result
    screen = load_holdout_review_target(args.target)
    prepared = replay_holdout_preflight(
        screen,
        args.holdout,
        args.cache,
        args.report,
        args.controls,
        args.plan,
        development=args.development,
    )
    if args.command == "holdout-admission-verify":
        target = load_holdout_admission_target(args.admission)
        return verify_holdout_admission(
            target,
            screen,
            prepared,
            args.evidence,
            args.allowed_signers,
            args.review,
            verify_at=args.verify_at,
        )
    target = make_holdout_admission_target(screen, prepared, args.evidence)
    result = target.model_dump(mode="json")
    with args.admission.open("xb") as stream:
        stream.write(canonical(result))
    return {**result, "target_digest": target.digest, "publication_eligible": False}


def _replay_campaign_admission(args):
    return replay_campaign_admission(
        args.holdout,
        args.cache,
        args.report,
        args.target,
        args.controls,
        args.plan,
        args.evidence,
        args.admission,
        args.allowed_signers,
        args.review,
        development=args.development,
    )


def _holdout_campaign(args):
    verified = _replay_campaign_admission(args)
    if args.command == "holdout-campaign-plan":
        setup = build_holdout_setup(
            args.name,
            ModelSpec.model_validate_json(args.model_spec.read_bytes()),
            verified,
            repeats=args.repeats,
            capability_probes=tuple(
                CapabilityProbe.model_validate_json(path.read_bytes())
                for path in args.capability_probe
            ),
        )
        with args.output.open("xb") as stream:
            stream.write(canonical(setup.model_dump(mode="json")))
        return {
            "setup_digest": setup.digest,
            "holdout_admission_digest": verified.binding.digest,
            "planned_samples": len(setup.protocol.task_keys) * setup.protocol.repeats,
            "provider_requests": 0,
            "publication_eligible": False,
        }
    if args.command == "holdout-campaign-create":
        setup = HoldoutCampaignSetup.model_validate_json(args.setup.read_bytes())
        setup.validate_for_run(verified)
        context = execution_context(setup)
        with closing(Ledger(args.ledger)) as ledger:
            run_id = ledger.create_run(setup.protocol, context)
        return {
            "run_id": run_id,
            "holdout_admission_digest": verified.binding.digest,
            "provider_requests": 0,
            "publication_eligible": False,
        }
    if not args.ledger.is_file():
        raise ValueError("Ledger does not exist")
    if args.command == "holdout-campaign-verify":
        with closing(Ledger(args.ledger, readonly=True)) as ledger:
            replay_holdout_setup(ledger, args.run_id, verified)
            return {
                "summary": ledger.summary(args.run_id),
                "admission_verified": True,
                "provider_requests": 0,
                "publication_eligible": False,
            }
    with closing(Ledger(args.ledger)) as ledger:
        return run_campaign(
            ledger,
            args.run_id,
            args.cache,
            docker=args.docker,
            max_steps=args.max_steps,
            holdout=verified,
        )


def _holdout_comparison(args):
    verified = _replay_campaign_admission(args)
    with (
        closing(Ledger(args.left_ledger, readonly=True)) as left,
        closing(Ledger(args.right_ledger, readonly=True)) as right,
    ):
        runs = (left, args.left_run, right, args.right_run)
        if args.command == "holdout-comparison-plan":
            plan = freeze_holdout_comparison(
                verified,
                *runs,
                seed=args.seed,
                resamples=args.resamples,
                confidence=args.confidence,
                configuration_comparison=args.configuration_comparison,
            )
            with args.plan_file.open("xb") as stream:
                stream.write(canonical(plan.model_dump(mode="json")))
            return {
                "plan_digest": plan.digest,
                "provider_requests": 0,
                "publication_eligible": False,
            }
        raw = args.plan_file.read_bytes()
        plan = ComparisonPlan.model_validate_json(raw)
        if raw != canonical(plan.model_dump(mode="json")):
            raise ValueError("Use the exact canonical holdout comparison plan")
        report = replay_holdout_comparison(verified, plan, *runs)
    payload = canonical(report)
    check = args.command == "holdout-compare-verify"
    if check:
        if args.comparison_report.read_bytes() != payload:
            raise ValueError("Saved holdout comparison differs from the verified replay")
    else:
        with args.comparison_report.open("xb") as stream:
            stream.write(payload)
    return {
        "status": report["status"],
        "plan_digest": plan.digest,
        "holdout_by_suite": report["holdout_by_suite"],
        "report_sha256": hashlib.sha256(payload).hexdigest(),
        "verified": check,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="GrayBench 3 replacement engine (development)")
    commands = parser.add_subparsers(dest="command", required=True)
    _batch_arguments(commands)
    add_driver_commands(commands)
    doctor = commands.add_parser("doctor", help="Record relevant runtime and source provenance")
    doctor.add_argument(
        "--check",
        action="store_true",
        help="Also check Docker, the pinned datasets, the image lock and the model's API key; "
        "exit 1 when one fails",
    )
    doctor.add_argument("--docker", default="docker")
    doctor.add_argument("--cache", type=Path, help="Dataset cache to check")
    doctor.add_argument("--lock", type=Path, help="Image lock to check")
    doctor.add_argument("--model-spec", type=Path, help="Model spec whose API key to check")
    holdout = commands.add_parser("holdout-screen", help="Audit private holdout overlap offline")
    holdout.add_argument("holdout", type=Path)
    holdout.add_argument("cache", type=Path)
    holdout.add_argument("output", type=Path)
    holdout.add_argument("--development", type=Path, action="append", default=[])
    holdout.add_argument("--check", action="store_true")
    holdout_target = commands.add_parser(
        "holdout-review-target", help="Bind the replayed private screen to a review target"
    )
    holdout_verify = commands.add_parser(
        "holdout-review-verify", help="Verify signed assessments of a private holdout"
    )
    for operation in (holdout_target, holdout_verify):
        for name in ("holdout", "cache", "report", "target"):
            operation.add_argument(name, type=Path)
        operation.add_argument("--development", type=Path, action="append", default=[])
    holdout_verify.add_argument("allowed_signers", type=Path)
    holdout_verify.add_argument(
        "--review",
        nargs=3,
        type=Path,
        action="append",
        required=True,
        metavar=("STATEMENT", "NOTES", "SIGNATURE"),
    )
    holdout_verify.add_argument("--verify-at", help="Operator-selected UTC time YYYYMMDDHHMMSSZ")
    holdout_statement = commands.add_parser(
        "holdout-review-statement", help="Prepare an unsigned holdout assessment"
    )
    holdout_statement.add_argument("target", type=Path)
    holdout_statement.add_argument("principal")
    holdout_statement.add_argument("decision", choices=("approve", "reject"))
    holdout_statement.add_argument("notes", type=Path)
    holdout_statement.add_argument("output", type=Path)
    preflight_plan = commands.add_parser(
        "holdout-preflight-plan", help="Freeze private holdout judge controls"
    )
    preflight_run = commands.add_parser(
        "holdout-preflight", help="Run frozen holdout controls in the Protected sandbox"
    )
    preflight_verify = commands.add_parser(
        "holdout-preflight-verify", help="Verify a private holdout control evidence chain offline"
    )
    for operation in (preflight_plan, preflight_run, preflight_verify):
        for name in ("holdout", "cache", "report", "target", "controls", "plan"):
            operation.add_argument(name, type=Path)
        operation.add_argument("--development", type=Path, action="append", default=[])
    preflight_plan.add_argument("--image", required=True)
    preflight_plan.add_argument(
        "--extraction", choices=EXTRACTION_POLICIES, default=HOLDOUT_PREFLIGHT_EXTRACTION
    )
    preflight_plan.add_argument("--judge-timeout", default=120.0, type=float)
    preflight_plan.add_argument("--candidate-timeout", default=120.0, type=float)
    preflight_plan.add_argument("--output-limit", default=1024**2, type=int)
    for operation in (preflight_run, preflight_verify):
        operation.add_argument("evidence", type=Path)
    preflight_run.add_argument("--resume-from", type=Path)
    preflight_run.add_argument("--docker", default="docker")
    admission_target = commands.add_parser(
        "holdout-admission-target", help="Bind the private holdout to the passing sandbox controls"
    )
    admission_verify = commands.add_parser(
        "holdout-admission-verify", help="Verify independent signatures on the qualified holdout"
    )
    holdout_plan = commands.add_parser(
        "holdout-campaign-plan", help="Freeze private holdout requests after replaying admission"
    )
    holdout_create = commands.add_parser(
        "holdout-campaign-create", help="Create a ledger for a signed private holdout"
    )
    holdout_run = commands.add_parser(
        "holdout-campaign-run", help="Replay admission and run or resume a private holdout"
    )
    holdout_campaign_verify = commands.add_parser(
        "holdout-campaign-verify",
        help="Replay admission and check a private campaign ledger offline",
    )
    holdout_comparison_plan = commands.add_parser(
        "holdout-comparison-plan", help="Bind two admitted runs before dispatch"
    )
    holdout_compare = commands.add_parser(
        "holdout-compare", help="Compare both suites from complete admitted holdout runs"
    )
    holdout_compare_verify = commands.add_parser(
        "holdout-compare-verify", help="Verify a saved private comparison report offline"
    )
    holdout_comparisons = (holdout_comparison_plan, holdout_compare, holdout_compare_verify)
    for operation in (
        admission_target,
        admission_verify,
        holdout_plan,
        holdout_create,
        holdout_run,
        holdout_campaign_verify,
        *holdout_comparisons,
    ):
        for name in (
            "holdout",
            "cache",
            "report",
            "target",
            "controls",
            "plan",
            "evidence",
            "admission",
        ):
            operation.add_argument(name, type=Path)
        operation.add_argument("--development", type=Path, action="append", default=[])
    for operation in (
        admission_verify,
        holdout_plan,
        holdout_create,
        holdout_run,
        holdout_campaign_verify,
        *holdout_comparisons,
    ):
        operation.add_argument("allowed_signers", type=Path)
        operation.add_argument(
            "--review",
            nargs=3,
            type=Path,
            action="append",
            required=True,
            metavar=("STATEMENT", "NOTES", "SIGNATURE"),
        )
    admission_verify.add_argument("--verify-at", help="Operator-selected UTC time YYYYMMDDHHMMSSZ")
    admission_statement = commands.add_parser(
        "holdout-admission-statement",
        help="Prepare an unsigned assessment of the qualified holdout",
    )
    admission_statement.add_argument("admission", type=Path)
    admission_statement.add_argument("principal")
    admission_statement.add_argument("decision", choices=("approve", "reject"))
    admission_statement.add_argument("notes", type=Path)
    admission_statement.add_argument("output", type=Path)
    holdout_plan.add_argument("model_spec", type=Path)
    holdout_plan.add_argument("output", type=Path)
    holdout_plan.add_argument("--name", required=True)
    holdout_plan.add_argument("--repeats", type=int, default=1)
    holdout_plan.add_argument("--capability-probe", type=Path, action="append", default=[])
    holdout_create.add_argument("setup", type=Path)
    holdout_create.add_argument("ledger", type=Path)
    for operation in (holdout_run, holdout_campaign_verify):
        operation.add_argument("ledger", type=Path)
        operation.add_argument("run_id")
    holdout_run.add_argument("--docker", default="docker")
    holdout_run.add_argument("--max-steps", type=int)
    for operation in holdout_comparisons:
        operation.add_argument("left_ledger", type=Path)
        operation.add_argument("left_run")
        operation.add_argument("right_ledger", type=Path)
        operation.add_argument("right_run")
        operation.add_argument("plan_file", type=Path)
    holdout_comparison_plan.add_argument("--seed", type=int, required=True)
    holdout_comparison_plan.add_argument("--resamples", type=int, default=10000)
    holdout_comparison_plan.add_argument("--confidence", type=float, default=0.95)
    holdout_comparison_plan.add_argument("--configuration-comparison", required=True)
    for operation in (holdout_compare, holdout_compare_verify):
        operation.add_argument("comparison_report", type=Path)
    abandonment_plan = commands.add_parser(
        "abandonment-plan", help="Freeze an incomplete ledger snapshot for terminal abandonment"
    )
    abandonment_plan.add_argument("ledger", type=Path)
    abandonment_plan.add_argument("run_id")
    abandonment_plan.add_argument("output", type=Path)
    abandonment_plan.add_argument("--reason", required=True)
    abandonment_plan.add_argument("--workers-stopped", action="store_true", required=True)
    abandon = commands.add_parser("abandon-run", help="Commit a frozen terminal abandonment")
    abandon.add_argument("ledger", type=Path)
    abandon.add_argument("plan", type=Path)
    metrics_plan = commands.add_parser(
        "metrics-plan", help="Freeze equal-task pass@1 and requested pass@k opportunity metrics"
    )
    for name in ("setup", "cache", "output"):
        metrics_plan.add_argument(name, type=Path)
    metrics_plan.add_argument(
        "--k",
        type=int,
        action="append",
        help="Distinct requested k, repeatable; pass@1 is always included",
    )
    for name, help_text in (
        ("metrics", "Report all frozen repeated samples from a read-only ledger"),
        ("metrics-verify", "Replay a frozen repeated-sample metric report"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("plan", type=Path)
        command.add_argument("ledger", type=Path)
        command.add_argument("run_id")
        command.add_argument("cache", type=Path)
        command.add_argument("report", type=Path)
    comparison_plan = commands.add_parser(
        "comparison-plan", help="Freeze an explicit paired family analysis"
    )
    comparison_plan.add_argument("left_setup", type=Path)
    comparison_plan.add_argument("right_setup", type=Path)
    comparison_plan.add_argument("cache", type=Path)
    comparison_plan.add_argument("output", type=Path)
    comparison_plan.add_argument("--seed", type=int, required=True)
    comparison_plan.add_argument("--resamples", type=int, default=10000)
    comparison_plan.add_argument("--confidence", type=float, default=0.95)
    comparison_plan.add_argument("--configuration-comparison", required=True)
    comparison = commands.add_parser(
        "compare", help="Compare complete frozen cohorts; development only"
    )
    comparison.add_argument("plan", type=Path)
    comparison.add_argument("left_ledger", type=Path)
    comparison.add_argument("left_run")
    comparison.add_argument("right_ledger", type=Path)
    comparison.add_argument("right_run")
    comparison.add_argument("cache", type=Path)
    comparison.add_argument("output", type=Path)
    baseline_audit = commands.add_parser(
        "baseline-audit", help="Audit a published reference against a frozen campaign plan"
    )
    baseline_audit.add_argument("baseline", type=Path)
    baseline_audit.add_argument("setup", type=Path)
    baseline_audit.add_argument("cache", type=Path)
    baseline_audit.add_argument("output", type=Path)
    baseline_audit.add_argument("--reference-jsonl", type=Path)
    budget_plan = commands.add_parser(
        "budget-ladder-plan", help="Freeze a cap-only development protocol ladder"
    )
    budget_plan.add_argument("cache", type=Path)
    budget_plan.add_argument("output", type=Path)
    budget_plan.add_argument("--setup", action="append", required=True, type=Path)
    budget_plan.add_argument("--max-limit-finishes", required=True, type=int)
    budget_plan.add_argument("--target-setup", type=Path)
    for name, detail in (
        ("budget-ladder", "Report observed output limits from frozen runs"),
        ("budget-ladder-verify", "Recompute a saved output budget report"),
    ):
        command = commands.add_parser(name, help=detail)
        for argument in ("plan", "runs", "cache", "report"):
            command.add_argument(argument, type=Path)
        command.add_argument("--target-setup", type=Path)
    prompt_plan = commands.add_parser(
        "prompt-study-plan",
        help="Freeze a code-format study or separate runtime and format factors",
    )
    for argument in ("base_setup", "cache", "output_directory"):
        prompt_plan.add_argument(argument, type=Path)
    prompt_plan.add_argument("--target-setup", type=Path)
    prompt_plan.add_argument(
        "--method", choices=PROMPT_STUDY_METHODS, default=PROMPT_STUDY_DEFAULT_METHOD
    )
    for name, detail in (
        ("prompt-study", "Report frozen prompt conditions from verified ledgers"),
        ("prompt-study-verify", "Recompute and verify a saved prompt study"),
    ):
        command = commands.add_parser(name, help=detail)
        for argument in ("plan", "base_setup", "runs", "cache", "report"):
            command.add_argument(argument, type=Path)
        command.add_argument("--target-setup", type=Path)
    binary_plan = commands.add_parser(
        "binary-comparison-plan", help="Freeze one sample per independent task family"
    )
    for name in ("left_setup", "right_setup", "cache", "output"):
        binary_plan.add_argument(name, type=Path)
    binary_plan.add_argument("--configuration-comparison", required=True)
    binary_plan.add_argument(
        "--independence-basis",
        required=True,
        help="Declare justification for pairing, independence and the conditional discordance null",
    )
    binary_study_plan = commands.add_parser(
        "binary-study-plan", help="Freeze all planned exact binary contrasts and Holm alpha"
    )
    binary_study_plan.add_argument("contrasts", type=Path)
    binary_study_plan.add_argument("output", type=Path)
    binary_study_plan.add_argument("--purpose", required=True)
    binary_study_plan.add_argument("--alpha", type=float, default=0.05)
    for name, help_text in (
        ("binary-study", "Analyze every planned contrast from read-only ledgers"),
        ("binary-study-verify", "Recompute and verify a saved complete binary study"),
    ):
        command = commands.add_parser(name, help=help_text)
        for argument in ("plan", "runs", "cache", "report"):
            command.add_argument(argument, type=Path)
    reference = commands.add_parser(
        "reference-scan", help="Calibrate pinned references; never a model score"
    )
    reference.add_argument("cache", type=Path)
    reference.add_argument("output", type=Path)
    reference.add_argument("--image", required=True)
    reference.add_argument("--docker", default="docker")
    reference.add_argument("--bridge-protocol", type=int, choices=(3, 4), default=3)
    reference.add_argument("--suite", choices=(*QHE_SUITES, "both"), default="both")
    reference.add_argument(
        "--offline", action="store_true", help="Explicitly omit known external-service tasks"
    )
    native_reference = commands.add_parser(
        "native-reference-scan",
        help="Calibrate canonical answers in the native track; no model score",
    )
    native_reference.add_argument("cache", type=Path)
    native_reference.add_argument("output", type=Path)
    native_reference.add_argument("--suite", choices=suite_names(track="native"), required=True)
    native_reference.add_argument("--image", required=True)
    native_reference.add_argument("--docker", default="docker")
    native_reference.add_argument("--extraction", choices=EXTRACTION_POLICIES, required=True)
    native_reference.add_argument(
        "--exception-policy",
        choices=NATIVE_EXCEPTION_POLICIES,
        default="conservative_unattributed_v1",
    )
    native_reference.add_argument(
        "--namespace-policy",
        choices=NATIVE_NAMESPACE_POLICIES,
        default="shared_globals_v1",
    )
    native_reference.add_argument("--task", action="append", default=[])
    native_reference.add_argument("--include-external", action="store_true")
    native_reference.add_argument(
        "--resume-from", type=Path, help="Continue an interrupted scan into a new evidence file"
    )
    inspect_scan = commands.add_parser(
        "reference-inspect", help="Verify reference evidence and identify incomplete invocations"
    )
    inspect_scan.add_argument("path", type=Path)
    inspect_oracle = commands.add_parser(
        "oracle-review-inspect", help="Check local oracle controls against pinned task bytes"
    )
    inspect_oracle.add_argument("path", type=Path)
    inspect_oracle.add_argument("cache", type=Path)
    protected_controls = commands.add_parser(
        "protected-oracle-review",
        help="Run predeclared local controls for selected value revisions; never a model score",
    )
    protected_controls.add_argument("cache", type=Path)
    protected_controls.add_argument("output", type=Path)
    protected_controls.add_argument("--suite", choices=(*QHE_SUITES, "both"), required=True)
    protected_controls.add_argument("--image", required=True)
    protected_controls.add_argument(
        "--task",
        choices=tuple(sorted((task.rsplit("/", 1)[-1] for task in VALUE_TASKS), key=int)),
        action="append",
    )
    protected_controls.add_argument("--docker", default="docker")
    protected_controls.add_argument("--timeout", type=float, default=120.0)
    protected_controls.add_argument("--extraction", choices=EXTRACTION_POLICIES)
    protected_controls.add_argument(
        "--case-execution", choices=get_args(CaseExecution), default=SHARED_CASE_WORKER
    )
    validate = commands.add_parser(
        "validate-protocol", help="Validate a frozen experiment contract"
    )
    validate.add_argument("path", type=Path)
    verify = commands.add_parser("verify-ledger", help="Verify artifact hashes and event chain")
    verify.add_argument("path", type=Path)
    bundle = commands.add_parser(
        "ledger-bundle", help="Export a verified snapshot of all ledger runs"
    )
    bundle.add_argument("ledger", type=Path)
    bundle.add_argument("output", type=Path)
    bundle_verify = commands.add_parser(
        "ledger-bundle-verify", help="Verify and replay a ledger bundle"
    )
    bundle_verify.add_argument("directory", type=Path)
    bundle_verify.add_argument("--expected-manifest-digest")
    bundle_verify.add_argument("--signature", type=Path, help="Detached OpenSSH manifest signature")
    bundle_verify.add_argument("--allowed-signers", type=Path, help="Trusted OpenSSH signers file")
    bundle_verify.add_argument("--signer", help="Expected signer principal")
    summary = commands.add_parser("summary", help="Report completeness before computing a score")
    summary.add_argument("path", type=Path)
    summary.add_argument("run_id")
    response_audit = commands.add_parser(
        "response-audit", help="Audit provider finishes and judgment stages on a retained run"
    )
    response_audit.add_argument("path", type=Path)
    response_audit.add_argument("run_id")
    report = commands.add_parser(
        "report", help="Export a run as rows in the published results.csv format, or Markdown"
    )
    report.add_argument("path", type=Path, help="Ledger")
    report.add_argument("run_id")
    report.add_argument("output", type=Path, help="File to write")
    report.add_argument("--format", choices=("csv", "markdown"), default="csv")
    report.add_argument("--model-name", help="Display name for the model column")
    report.add_argument(
        "--cache", type=Path, help="Dataset cache; fills the function column from pinned tasks"
    )
    discover = commands.add_parser("discover", help="Read model/server metadata without generation")
    discover.add_argument("model_spec", type=Path)
    probe = commands.add_parser(
        "capability-probe", help="Make one non-benchmark provider request and save its evidence"
    )
    probe.add_argument("model_spec", type=Path)
    probe.add_argument("output", type=Path)
    observe = commands.add_parser(
        "campaign-observe", help="Save provider metadata and establish a discovery baseline"
    )
    observe.add_argument("ledger", type=Path)
    observe.add_argument("run_id")
    recover_post = commands.add_parser(
        "recover-post-check", help="Record a missing protocol 3.3 post-observation timing check"
    )
    recover_post.add_argument("ledger", type=Path)
    recover_post.add_argument("attempt_id")
    catalog = commands.add_parser(
        "inventory", help="Import both pinned suites and emit review cards"
    )
    catalog.add_argument("cache", type=Path)
    catalog.add_argument("--download", action="store_true")
    admission = commands.add_parser(
        "admission-inventory", help="Write all 302 pinned task cards as pending review"
    )
    admission.add_argument("cache", type=Path)
    admission.add_argument("output", type=Path)
    admission_refresh = commands.add_parser(
        "admission-refresh-findings",
        help="Carry historical task reviews into the current frozen finding registry",
    )
    admission_refresh.add_argument("inventory", type=Path)
    admission_refresh.add_argument("cache", type=Path)
    admission_refresh.add_argument("output", type=Path)
    admission_controls = commands.add_parser(
        "admission-control-audit", help="Join locally checked oracle controls to all task cards"
    )
    admission_controls.add_argument("inventory", type=Path)
    admission_controls.add_argument("cache", type=Path)
    admission_controls.add_argument("output", type=Path)
    admission_controls.add_argument("review_logs", type=Path, nargs="+")
    admission_bundle = commands.add_parser(
        "admission-bundle-verify",
        help="Verify exact committed local-control evidence and recompute its audit",
    )
    admission_bundle.add_argument("bundle", type=Path)
    admission_bundle.add_argument("cache", type=Path)
    admission_target = commands.add_parser(
        "admission-review-target", help="Freeze exact admission evidence for selected tasks"
    )
    for argument in ("bundle", "cache", "output"):
        admission_target.add_argument(argument, type=Path)
    admission_target.add_argument("--task", action="append", required=True)
    admission_target.add_argument("--oracle-roster", type=Path)
    admission_statement = commands.add_parser(
        "admission-review-statement", help="Prepare an unsigned assessment for external signing"
    )
    admission_statement.add_argument("target", type=Path)
    admission_statement.add_argument("principal")
    admission_statement.add_argument("decision", choices=("approve", "reject"))
    admission_statement.add_argument("notes", type=Path)
    admission_statement.add_argument("output", type=Path)
    admission_verify = commands.add_parser(
        "admission-review-verify", help="Verify signed assessments against the exact task evidence"
    )
    for argument in ("target", "bundle", "cache", "allowed_signers"):
        admission_verify.add_argument(argument, type=Path)
    admission_verify.add_argument(
        "--review",
        nargs=3,
        type=Path,
        action="append",
        required=True,
        metavar=("STATEMENT", "NOTES", "SIGNATURE"),
    )
    admission_verify.add_argument("--oracle-roster", type=Path)
    admission_verify.add_argument("--verify-at", help="Operator-selected UTC time YYYYMMDDHHMMSSZ")
    plan = commands.add_parser(
        "campaign-plan", help="Freeze selected tasks and requests offline; no generations"
    )
    plan.add_argument("model_spec", type=Path)
    plan.add_argument("cache", type=Path)
    plan.add_argument("output", type=Path)
    plan.add_argument("--image", required=True)
    plan.add_argument("--parser-image", help="Immutable task82 QPY parser image digest")
    plan.add_argument("--name", required=True)
    plan.add_argument("--evaluation-recipe", choices=RECIPES)
    plan.add_argument(
        "--extraction",
        choices=EXTRACTION_POLICIES,
        default="raw_or_single_python_fence_v1",
    )
    plan.add_argument("--repeats", type=int, default=1)
    plan.add_argument("--protocol-version", choices=("3.1", "3.2", "3.3"))
    plan.add_argument("--max-pre-observation-age", type=float)
    plan.add_argument("--max-post-observation-delay", type=float)
    plan.add_argument("--system-prompt", type=Path)
    plan.add_argument("--capability-probe", action="append", type=Path, default=[])
    selection = plan.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--task", action="append", help="Exact suite/task key; repeat for multiple tasks"
    )
    selection.add_argument("--suite", choices=(*QHE_SUITES, "both"))
    selection.add_argument("--task-conditions", type=Path, help="JSON map of exact task conditions")
    plan.add_argument(
        "--offline-suite",
        choices=QHE_SUITES,
        help="Require an explicit mixed condition for all 143 offline tasks of one pinned suite",
    )
    plan.add_argument(
        "--extended-suite",
        choices=QHE_SUITES,
        help="Combine the 143 offline conditions with the eight IBM snapshot conditions",
    )
    plan.add_argument("--ibm-snapshot", type=Path)
    capture_ibm = commands.add_parser(
        "ibm-snapshot-capture", help="Capture Open Plan backend metadata using read-only calls"
    )
    capture_ibm.add_argument("output", type=Path)
    capture_ibm.add_argument("--instance", help="Exact name or CRN of the Open Plan instance")
    capture_ibm.add_argument("--key-env", help="Environment variable containing the IBM key")
    roster = commands.add_parser(
        "campaign-roster-audit",
        help="Audit explicit mixed conditions against one full pinned suite",
    )
    roster.add_argument("cache", type=Path)
    roster.add_argument("task_conditions", type=Path)
    roster.add_argument("output", type=Path)
    roster.add_argument("--suite", choices=QHE_SUITES, required=True)
    roster.add_argument("--image", required=True)
    roster.add_argument("--parser-image")
    roster.add_argument(
        "--extraction", choices=EXTRACTION_POLICIES, default="raw_or_single_python_fence_v1"
    )
    create = commands.add_parser(
        "campaign-create", help="Validate and save a development campaign; no generations"
    )
    create.add_argument("setup", type=Path)
    create.add_argument("cache", type=Path)
    create.add_argument("ledger", type=Path)
    create.add_argument("--sentinel-plan", type=Path)
    sentinel_plan = commands.add_parser(
        "sentinel-plan", help="Freeze authored controls for an exact campaign judge"
    )
    for argument in ("setup", "cache", "controls", "output"):
        sentinel_plan.add_argument(argument, type=Path)
    sentinel_methods = sentinel_plan.add_mutually_exclusive_group()
    sentinel_methods.add_argument(
        "--require-every-task",
        action="store_true",
        help="Require distinct expected pass and fail controls for every scheduled task",
    )
    sentinel_methods.add_argument(
        "--checkpointed",
        action="store_true",
        help="Require controls for every task and save each claim and receipt",
    )
    sentinel_check = commands.add_parser(
        "sentinel-check", help="Judge a frozen reference roster without a model request"
    )
    sentinel_check.add_argument("ledger", type=Path)
    sentinel_check.add_argument("run_id")
    sentinel_check.add_argument("cache", type=Path)
    sentinel_check.add_argument("controls", type=Path)
    sentinel_check.add_argument("--phase", choices=("before", "after"), required=True)
    sentinel_check.add_argument("--docker", default="docker")
    sentinel_check.add_argument(
        "--max-controls", type=int, help="Stop after this many new checkpointed controls"
    )
    saved_plan = commands.add_parser(
        "saved-answer-plan", help="Freeze rejudgment of an entire archived run without a model call"
    )
    saved_plan.add_argument("ledger", type=Path)
    saved_plan.add_argument("run_id")
    for argument in ("setup", "cache", "output"):
        saved_plan.add_argument(argument, type=Path)
    saved_run = commands.add_parser(
        "saved-answer-run", help="Judge recorded answers in the frozen local runtime"
    )
    saved_verify = commands.add_parser(
        "saved-answer-verify", help="Verify saved-answer judgments offline"
    )
    for command in (saved_run, saved_verify):
        for argument in ("ledger", "plan", "setup", "cache", "evidence"):
            command.add_argument(argument, type=Path)
    saved_run.add_argument("--docker", default="docker")
    saved_run.add_argument(
        "--resume-from", type=Path, help="Continue an interrupted verified replay in a new file"
    )
    external_plan = commands.add_parser(
        "external-answer-plan", help="Freeze a third-party answer export for local evaluation"
    )
    for argument in ("export", "setup", "cache", "output"):
        external_plan.add_argument(argument, type=Path)
    external_run = commands.add_parser(
        "external-answer-run", help="Judge a frozen external export in the local runtime"
    )
    external_verify = commands.add_parser(
        "external-answer-verify", help="Verify the export and its judgment evidence offline"
    )
    for command in (external_run, external_verify):
        for argument in ("export", "plan", "setup", "cache", "evidence"):
            command.add_argument(argument, type=Path)
        command.add_argument("--plan-digest", required=True)
    external_run.add_argument("--docker", default="docker")
    external_run.add_argument("--resume-from", type=Path)
    step = commands.add_parser(
        "campaign-step", help="Perform at most one generation or protected judgment"
    )
    step.add_argument("ledger", type=Path)
    step.add_argument("run_id")
    step.add_argument("cache", type=Path)
    step.add_argument("--docker", default="docker")
    campaign_run = commands.add_parser(
        "campaign-run", help="Run a frozen campaign until complete or stopped"
    )
    campaign_run.add_argument("ledger", type=Path)
    campaign_run.add_argument("run_id")
    campaign_run.add_argument("cache", type=Path)
    campaign_run.add_argument("--docker", default="docker")
    campaign_run.add_argument("--max-steps", type=int, help="Limit steps in this invocation")
    native_plan = commands.add_parser(
        "native-plan", help="Freeze one pinned native QHE suite; development only"
    )
    native_plan.add_argument("model_spec", type=Path)
    native_plan.add_argument("cache", type=Path)
    native_plan.add_argument("output", type=Path)
    native_plan.add_argument("--name", required=True)
    native_plan.add_argument("--label", required=True)
    native_plan.add_argument("--suite", choices=suite_names(track="native"), required=True)
    native_plan.add_argument("--population", choices=population_names(), default="offline_143")
    native_plan.add_argument("--ibm-snapshot", type=Path)
    native_plan.add_argument("--image", required=True)
    native_plan.add_argument(
        "--task", action="append", help="Exact suite/task key for a custom cohort"
    )
    native_plan.add_argument(
        "--extraction",
        choices=EXTRACTION_POLICIES,
        default=SINGLE_FENCE_GUARD_POLICY,
        help=f"Answer extraction rule (default: {SINGLE_FENCE_GUARD_POLICY})",
    )
    native_plan.add_argument(
        "--exception-policy",
        choices=NATIVE_EXCEPTION_POLICIES,
        default="conservative_unattributed_v1",
    )
    native_plan.add_argument(
        "--namespace-policy",
        choices=NATIVE_NAMESPACE_POLICIES,
        default="shared_globals_v1",
    )
    native_plan.add_argument("--repeats", type=int, default=1)
    native_plan.add_argument("--system-prompt", type=Path)
    native_plan.add_argument("--capability-probe", action="append", type=Path, default=[])
    native_create = commands.add_parser(
        "native-create", help="Create a frozen native development run"
    )
    native_create.add_argument("setup", type=Path)
    native_create.add_argument("cache", type=Path)
    native_create.add_argument("ledger", type=Path)
    native_create.add_argument("--sentinel-plan", type=Path)
    native_step = commands.add_parser(
        "native-step", help="Perform one native generation or judgment"
    )
    native_step.add_argument("ledger", type=Path)
    native_step.add_argument("run_id")
    native_step.add_argument("cache", type=Path)
    native_step.add_argument("--docker", default="docker")
    protected_plan = commands.add_parser(
        "protected-plan", help="Freeze development value tasks and all exclusions"
    )
    protected_plan.add_argument("model_spec", type=Path)
    protected_plan.add_argument("cache", type=Path)
    protected_plan.add_argument("output", type=Path)
    protected_plan.add_argument("--name", required=True)
    protected_plan.add_argument("--label", required=True)
    protected_plan.add_argument("--suite", choices=suite_names(track="protected"), required=True)
    protected_plan.add_argument("--task", action="append", required=True)
    protected_plan.add_argument("--image", required=True)
    protected_plan.add_argument("--repeats", type=int, default=1)
    protected_plan.add_argument("--judge-timeout", type=float, default=120.0)
    protected_plan.add_argument("--extraction", choices=EXTRACTION_POLICIES)
    protected_plan.add_argument(
        "--case-execution", choices=get_args(CaseExecution), default=SHARED_CASE_WORKER
    )
    protected_plan.add_argument(
        "--output-limit",
        type=int,
        help="Candidate output bytes across all cases of one answer "
        "(default: the condition-map limit, 3 MiB with Task 62 and 1 MiB otherwise)",
    )
    protected_plan.add_argument("--system-prompt", type=Path)
    protected_plan.add_argument("--capability-probe", action="append", type=Path, default=[])
    protected_create = commands.add_parser(
        "protected-create", help="Create a frozen protected development run"
    )
    protected_create.add_argument("setup", type=Path)
    protected_create.add_argument("cache", type=Path)
    protected_create.add_argument("ledger", type=Path)
    protected_create.add_argument("--sentinel-plan", type=Path)
    protected_step = commands.add_parser(
        "protected-step", help="Perform one protected generation or judgment"
    )
    protected_step.add_argument("ledger", type=Path)
    protected_step.add_argument("run_id")
    protected_step.add_argument("cache", type=Path)
    protected_step.add_argument("--docker", default="docker")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        result = environment()
        if args.check:
            result["readiness"] = readiness(
                docker=args.docker, cache=args.cache, lock=args.lock, model_spec=args.model_spec
            )
    elif args.command in DRIVER_COMMANDS:
        result = run_driver_command(args)
    elif args.command == "batch":
        result = _run_batch_command(args)
    elif args.command in ("abandonment-plan", "abandon-run"):
        if not args.ledger.is_file():
            raise StateError("Abandonment ledger must already exist")
        if args.command == "abandonment-plan" and args.output.exists():
            raise FileExistsError(args.output)
        plan = (
            AbandonmentPlan.model_validate_json(canonical(load_binary_json(args.plan.read_bytes())))
            if args.command == "abandon-run"
            else None
        )
        book = Ledger(args.ledger, readonly=args.command == "abandonment-plan")
        try:
            if args.command == "abandonment-plan":
                plan = plan_abandonment(
                    book, args.run_id, reason=args.reason, workers_stopped=args.workers_stopped
                )
                with args.output.open("xb") as stream:
                    stream.write(canonical(plan.model_dump(mode="json")))
                result = {
                    "plan_digest": plan.digest,
                    "output": str(args.output),
                    "publication_eligible": False,
                }
            else:
                result = abandon_run(book, plan)
        finally:
            book.close()
    elif args.command == "metrics-plan":
        setup = _comparison_setup(args.setup.read_bytes())
        tasks = _comparison_tasks(setup, args.cache)
        plan = make_metrics_plan(setup.protocol, tasks, ks=tuple(args.k or (1,)))
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "ks": plan.ks,
            "output": str(args.output),
            "publication_eligible": False,
        }
    elif args.command in ("metrics", "metrics-verify"):
        plan = SampleMetricsPlan.model_validate_json(
            canonical(load_binary_json(args.plan.read_bytes()))
        )
        if not args.ledger.is_file():
            raise StateError("Metric ledger must already exist")
        if args.command == "metrics" and args.report.exists():
            raise FileExistsError(args.report)
        book = Ledger(args.ledger, readonly=True)
        try:
            tasks = _run_tasks(plan.protocol, book, args.run_id, args.cache)
            if args.command == "metrics-verify":
                result = verify_sample_metrics(
                    load_binary_json(args.report.read_bytes()), plan, book, args.run_id, tasks=tasks
                )
            else:
                report = sample_metrics_report(plan, book, args.run_id, tasks=tasks)
                with args.report.open("xb") as stream:
                    stream.write(canonical(report))
                result = {
                    "output": str(args.report),
                    "status": report["status"],
                    "metrics": report["metrics"],
                    "publication_eligible": False,
                }
        finally:
            book.close()
    elif args.command == "binary-comparison-plan":
        left = _comparison_setup(args.left_setup.read_bytes())
        right = _comparison_setup(args.right_setup.read_bytes())
        tasks = _comparison_tasks(left, args.cache)
        _comparison_tasks(right, args.cache)
        plan = make_binary_plan(
            left.protocol,
            right.protocol,
            tasks,
            configuration_comparison=args.configuration_comparison,
            independence_basis=args.independence_basis,
        )
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "request_audit": plan.request_audit.model_dump(mode="json"),
            "output": str(args.output),
            "publication_eligible": False,
        }
    elif args.command == "binary-study-plan":
        raw = load_binary_json(args.contrasts.read_bytes())
        if (
            not isinstance(raw, dict)
            or not 1 <= len(raw) <= 100
            or any(not isinstance(value, str) for value in raw.values())
        ):
            raise StateError("Contrasts must map planned IDs to binary plan filenames")
        contrasts = [
            BinaryContrast(
                contrast_id=key,
                plan=BinaryComparisonPlan.model_validate_json(
                    canonical(load_binary_json((args.contrasts.parent / value).read_bytes()))
                ),
            )
            for key, value in raw.items()
        ]
        plan = make_binary_study(contrasts, purpose=args.purpose, alpha=args.alpha)
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "output": str(args.output),
            "publication_eligible": False,
        }
    elif args.command in ("binary-study", "binary-study-verify"):
        plan = BinaryStudyPlan.model_validate_json(
            canonical(load_binary_json(args.plan.read_bytes()))
        )
        if args.command == "binary-study-verify":
            result = _binary_study_analysis(
                plan, args.runs, args.cache, load_binary_json(args.report.read_bytes())
            )
        else:
            if args.report.exists():
                raise FileExistsError(args.report)
            report = _binary_study_analysis(plan, args.runs, args.cache)
            with args.report.open("xb") as stream:
                stream.write(canonical(report))
            result = {
                "output": str(args.report),
                "status": report["status"],
                "holm": report["holm"],
                "publication_eligible": False,
            }
    elif args.command == "budget-ladder-plan":
        setups = [_load_analysis_setup(path.read_bytes(), args.cache) for path in args.setup]
        target = (
            _load_analysis_setup(args.target_setup.read_bytes(), args.cache)
            if args.target_setup
            else None
        )
        plan = make_budget_ladder(setups, max_limit_finishes=args.max_limit_finishes, target=target)
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {"plan_digest": plan.digest, "caps": [stage.cap for stage in plan.conditions]}
    elif args.command in {"budget-ladder", "budget-ladder-verify"}:
        plan = BudgetLadder.model_validate_json(canonical(load_binary_json(args.plan.read_bytes())))
        entries = load_binary_json(args.runs.read_bytes())
        if type(entries) is not list or len(entries) != len(plan.conditions):
            parser.error("Supply one budget run entry per frozen cap, in cap order")
        target = (
            _load_analysis_setup(args.target_setup.read_bytes(), args.cache)
            if args.target_setup
            else None
        )
        with ExitStack() as stack:
            cases = []
            for entry in entries:
                reference = BudgetRunInput.model_validate(entry)
                path = Path(reference.ledger)
                if not path.is_file():
                    parser.error("Budget ledgers must already exist")
                book = stack.enter_context(closing(Ledger(path, readonly=True)))
                setup, tasks = _load_analysis_setup(
                    canonical(book.context(reference.run_id)["setup"]), args.cache
                )
                cases.append((setup, tasks, book, reference.run_id))
            report = report_budget_ladder(plan, cases, target=target)
        payload = canonical(report)
        if args.command == "budget-ladder-verify":
            if canonical(load_binary_json(args.report.read_bytes())) != payload:
                raise StateError("Saved budget report differs from its ledger replay")
        else:
            with args.report.open("xb") as stream:
                stream.write(payload)
        result = {
            "plan_digest": plan.digest,
            "status": report["status"],
            "report_sha256": hashlib.sha256(payload).hexdigest(),
            "verified": args.command == "budget-ladder-verify",
            "publication_eligible": False,
        }
    elif args.command in {"prompt-study-plan", "prompt-study", "prompt-study-verify"}:
        base, tasks = _load_analysis_setup(args.base_setup.read_bytes(), args.cache)
        target = (
            _load_analysis_setup(args.target_setup.read_bytes(), args.cache)
            if args.target_setup
            else None
        )
        if args.command == "prompt-study-plan":
            plan, setups = make_prompt_study(base, tasks, target=target, method=args.method)
            args.output_directory.mkdir()
            for name, setup in setups.items():
                with (args.output_directory / f"{name}.json").open("xb") as stream:
                    stream.write(canonical(setup.model_dump(mode="json")))
            with (args.output_directory / "plan.json").open("xb") as stream:
                stream.write(canonical(plan.model_dump(mode="json")))
            result = {
                "plan": str(args.output_directory / "plan.json"),
                "plan_digest": plan.digest,
                "conditions": list(setups),
                "publication_eligible": False,
            }
        else:
            plan = PromptStudyPlan.model_validate_json(
                canonical(load_binary_json(args.plan.read_bytes()))
            )
            entries = load_binary_json(args.runs.read_bytes())
            if type(entries) is not dict or set(entries) != set(plan.conditions):
                parser.error("Supply one named ledger and run ID for each frozen prompt condition")
            with ExitStack() as stack:
                runs = {}
                for name in plan.conditions:
                    record = PromptStudyRun.model_validate(entries[name])
                    path = Path(record.ledger)
                    if not path.is_file():
                        parser.error("Prompt study ledgers must already exist")
                    ledger = stack.enter_context(closing(Ledger(path, readonly=True)))
                    runs[name] = ledger, record.run_id
                report = report_prompt_study(plan, base, tasks, runs, target=target)
            payload = canonical(report)
            if args.command == "prompt-study-verify":
                if canonical(load_binary_json(args.report.read_bytes())) != payload:
                    raise StateError("Saved prompt study differs from its ledger replay")
            else:
                with args.report.open("xb") as stream:
                    stream.write(payload)
            result = {
                "plan_digest": plan.digest,
                "status": report["status"],
                "report_sha256": hashlib.sha256(payload).hexdigest(),
                "verified": args.command == "prompt-study-verify",
                "publication_eligible": False,
            }
    elif args.command == "holdout-screen":
        try:
            result = screen_holdout(
                args.holdout,
                args.cache,
                args.output,
                development=args.development,
                check=args.check,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    elif args.command in {
        "holdout-review-target",
        "holdout-review-statement",
        "holdout-review-verify",
    }:
        try:
            if args.command == "holdout-review-target":
                target, _ = make_holdout_review_target(
                    args.holdout, args.cache, args.report, development=args.development
                )
                payload = target.model_dump(mode="json")
                with args.target.open("xb") as stream:
                    stream.write(canonical(payload))
                result = {**payload, "target_digest": target.digest, "publication_eligible": False}
            elif args.command == "holdout-review-statement":
                target = load_holdout_review_target(args.target)
                statement = make_holdout_review_statement(
                    target, args.principal, args.decision, args.notes
                )
                result = statement.model_dump(mode="json")
                with args.output.open("xb") as stream:
                    stream.write(canonical(result))
            else:
                result = verify_holdout_reviews(
                    load_holdout_review_target(args.target),
                    args.holdout,
                    args.cache,
                    args.report,
                    args.allowed_signers,
                    args.review,
                    development=args.development,
                    verify_at=args.verify_at,
                )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    elif args.command in {
        "holdout-preflight-plan",
        "holdout-preflight",
        "holdout-preflight-verify",
    }:
        try:
            result = _holdout_preflight(args)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    elif args.command in {
        "holdout-admission-target",
        "holdout-admission-statement",
        "holdout-admission-verify",
    }:
        try:
            result = _holdout_admission(args)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    elif args.command in {
        "holdout-campaign-plan",
        "holdout-campaign-create",
        "holdout-campaign-run",
        "holdout-campaign-verify",
    }:
        try:
            result = _holdout_campaign(args)
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
    elif args.command in {"holdout-comparison-plan", "holdout-compare", "holdout-compare-verify"}:
        try:
            result = _holdout_comparison(args)
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
    elif args.command == "baseline-audit":
        baseline_bytes = args.baseline.read_bytes()
        setup_bytes = args.setup.read_bytes()
        baseline = load_baseline(baseline_bytes)
        setup = _comparison_setup(setup_bytes)
        source_digest = source_manifest()["digest"]
        if setup.protocol.generation_code_digest != source_digest:
            raise StateError("Campaign generation source differs from the frozen setup")
        tasks = _comparison_tasks(setup, args.cache)
        if isinstance(setup, ProtectedCampaignSetup):
            public = tuple(task.contract.public for task in tasks)
        else:
            public = tuple(task.public for task in tasks)
        reference_bytes = args.reference_jsonl.read_bytes() if args.reference_jsonl else None
        pinned = ()
        if reference_bytes is not None and baseline.reference_corpus is not None:
            pinned = tuple(
                task
                for suite in sorted({task.suite for task in public})
                for task in load_suite(suite, args.cache)
                if f"{suite}/{task.public.task_id}" in setup.protocol.task_keys
            )
        report = audit_baseline(baseline, setup.protocol, public, pinned, reference_bytes)
        report["graybench_plan"]["setup_sha256"] = hashlib.sha256(setup_bytes).hexdigest()
        report["published_baseline_sha256"] = hashlib.sha256(baseline_bytes).hexdigest()
        report["analysis_source_digest"] = source_digest
        reject_model_credential(setup.protocol.model, report, "published baseline audit")
        payload = canonical(report)
        with args.output.open("xb") as stream:
            stream.write(payload)
        result = {
            "output": str(args.output),
            "report_sha256": hashlib.sha256(payload).hexdigest(),
            "classification": report["classification"],
            "score_comparison_status": report["score_comparison_status"],
        }
    elif args.command == "comparison-plan":
        left = _comparison_setup(args.left_setup.read_bytes())
        right = _comparison_setup(args.right_setup.read_bytes())
        tasks = _comparison_tasks(left, args.cache)
        _comparison_tasks(right, args.cache)
        plan = make_plan(
            left.protocol,
            right.protocol,
            tasks,
            seed=args.seed,
            resamples=args.resamples,
            confidence=args.confidence,
            configuration_comparison=args.configuration_comparison,
        )
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "request_audit": plan.request_audit.model_dump(mode="json"),
            "fixed_task_generation_method": plan.fixed_task_generation_method,
            "output": str(args.output),
            "publication_eligible": False,
        }
    elif args.command == "compare":
        plan = ComparisonPlan.model_validate_json(args.plan.read_bytes())
        tasks = ()
        if plan.left.track == "upstream":
            tasks = tuple(
                task
                for suite in QHE_SUITES
                for task in load_suite(suite, args.cache)
                if f"{suite}/{task.public.task_id}" in plan.left.task_keys
            )
        if not args.left_ledger.is_file() or not args.right_ledger.is_file():
            parser.error("Comparison ledgers must already exist")
        with (
            closing(Ledger(args.left_ledger, readonly=True)) as left,
            closing(Ledger(args.right_ledger, readonly=True)) as right,
        ):
            if plan.left.track != "upstream":
                setups = [
                    _comparison_setup(canonical(book.context(run)["setup"]))
                    for book, run in ((left, args.left_run), (right, args.right_run))
                ]
                for setup, expected in zip(setups, (plan.left, plan.right), strict=True):
                    if setup.protocol != expected:
                        parser.error("Stored setup differs from comparison protocol")
                    _comparison_tasks(setup, args.cache)
                tasks = _comparison_tasks(setups[0], args.cache)
            report = compare_runs(plan, left, args.left_run, right, args.right_run, tasks=tasks)
        with args.output.open("xb") as stream:
            stream.write(canonical(report))
        result = {
            "output": str(args.output),
            "status": report["status"],
            "comparison": report["comparison"],
        }
    elif args.command == "reference-inspect":
        result = inspect_reference_scan(args.path, allow_resume=True)
    elif args.command == "oracle-review-inspect":
        result = inspect_oracle_review(args.path, args.cache)
    elif args.command == "reference-scan":
        all_tasks = tuple(
            task
            for suite in QHE_SUITES
            if args.suite in (suite, "both")
            for task in load_suite(suite, args.cache)
        )
        excluded = {
            f"{t.public.suite}/{t.public.task_id}": t.digest
            for t in all_tasks
            if args.offline and int(t.public.task_id.rsplit("/", 1)[1]) in EXTERNAL_IDS
        }
        tasks = tuple(
            t for t in all_tasks if f"{t.public.suite}/{t.public.task_id}" not in excluded
        )
        result = run_reference_scan(
            tasks,
            UpstreamJudge(image=args.image, docker=args.docker, protocol=args.bridge_protocol),
            args.output,
            selection={"offline": args.offline, "excluded": excluded},
        )
    elif args.command == "native-reference-scan":
        result = run_native_reference_scan(
            args.cache,
            args.output,
            suite=args.suite,
            image=args.image,
            extraction=args.extraction,
            exception_policy=args.exception_policy,
            namespace_policy=args.namespace_policy,
            task_keys=tuple(args.task),
            include_external=args.include_external,
            docker=args.docker,
            resume_from=args.resume_from,
        )
    elif args.command == "campaign-observe":
        if not args.ledger.is_file():
            parser.error("Ledger does not exist")
        ledger = Ledger(args.ledger)
        try:
            ledger.verify()
            transport = Transport(ledger.protocol(args.run_id).model)
            try:
                result = observe_run(ledger, args.run_id, transport)
            finally:
                transport.close()
        finally:
            ledger.close()
    elif args.command == "recover-post-check":
        if not args.ledger.is_file():
            parser.error("Ledger does not exist")
        ledger = Ledger(args.ledger)
        try:
            ledger.verify()
            result = ledger.recover_post_observation_check(args.attempt_id)
        finally:
            ledger.close()
    elif args.command == "capability-probe":
        spec = ModelSpec.model_validate_json(args.model_spec.read_bytes())
        provider = adapter(spec.adapter)
        # Reserve the evidence path before any billable call. A failed invocation
        # remains visible and is never silently retried into the same artifact.
        with args.output.open("x", encoding="utf-8") as output:
            record = capture_probe(spec, provider)
            output.write(record.model_dump_json(indent=2) + "\n")
        qualification_error = None
        try:
            verify_accepted_probe(record, spec, provider)
        except ValueError as exc:
            qualification_error = str(exc)
        result = {
            "probe_digest": record.digest,
            "delivery_kind": record.delivery_kind,
            "http_status": record.status,
            "qualifies_for_probe_accepted": qualification_error is None,
            "qualification_error": qualification_error,
        }
    elif args.command == "ibm-snapshot-capture":
        from getpass import getpass

        import httpx

        from graybench.ibm_snapshot import IbmSnapshotError, capture_ibm_snapshot

        if args.output.exists():
            parser.error("IBM snapshot output already exists")
        if not args.key_env and not sys.stdin.isatty():
            parser.error("Use a terminal for hidden key entry or supply --key-env")
        key = os.getenv(args.key_env) if args.key_env else getpass("IBM Quantum API key: ")
        if not key:
            parser.error("IBM Quantum API key is unavailable")
        try:
            with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
                snapshot = capture_ibm_snapshot(key, client=client, instance=args.instance)
        except IbmSnapshotError as exc:
            parser.error(str(exc))
        with args.output.open("xb") as output:
            output.write(canonical(snapshot.model_dump(mode="json")))
        result = {"snapshot_digest": snapshot.digest, "backends": len(snapshot.backends)}
    elif args.command == "campaign-plan":
        task_conditions = None
        version = args.protocol_version
        if args.extended_suite is not None and (
            args.offline_suite is not None
            or args.task_conditions is None
            or args.ibm_snapshot is None
        ):
            parser.error("Extended scope requires --task-conditions and --ibm-snapshot")
        if args.ibm_snapshot is not None and (
            args.task_conditions is None or args.offline_suite is not None
        ):
            parser.error("IBM snapshots require explicit service-task conditions")
        ibm_snapshot = _read_ibm_snapshot(args.ibm_snapshot)
        if args.offline_suite is not None and args.task_conditions is None:
            parser.error("--offline-suite requires --task-conditions")
        if args.task_conditions is not None:
            if args.evaluation_recipe is not None or version not in (None, "3.3"):
                parser.error("Explicit task conditions require protocol 3.3 and no global recipe")
            task_conditions = _read_task_conditions(args.task_conditions)
            if args.offline_suite is not None:
                task_conditions = select_offline_conditions(task_conditions, args.offline_suite)
            if args.extended_suite is not None:
                task_conditions = extend_offline_conditions(task_conditions, args.extended_suite)
            version = "3.3"
        if version != "3.3" and (
            args.max_pre_observation_age is not None or args.max_post_observation_delay is not None
        ):
            parser.error("Model-observation timing bounds require protocol 3.3")
        model = ModelSpec.model_validate_json(args.model_spec.read_bytes())
        scope = args.offline_suite or args.extended_suite
        suites = (scope,) if scope is not None else QHE_SUITES
        all_tasks = tuple(task for suite in suites for task in load_suite(suite, args.cache))
        if task_conditions is not None:
            available = {task_key(task): task for task in all_tasks}
            if not task_conditions or task_conditions.keys() - available.keys():
                parser.error("Task condition map must select known pinned tasks")
            tasks = tuple(task for key, task in available.items() if key in task_conditions)
        elif args.task:
            if len(set(args.task)) != len(args.task):
                parser.error("Duplicate task selection")
            keyed = {f"{t.public.suite}/{t.public.task_id}": t for t in all_tasks}
            if set(args.task) - keyed.keys():
                parser.error("Unknown task selection")
            tasks = tuple(keyed[key] for key in args.task)
        else:
            tasks = tuple(
                t for t in all_tasks if args.suite == "both" or t.public.suite == args.suite
            )
        setup = build_setup(
            args.name,
            model,
            tasks,
            args.image,
            repeats=args.repeats,
            evaluation_recipe=args.evaluation_recipe,
            task_conditions=task_conditions,
            offline_suite=args.offline_suite,
            extended_suite=args.extended_suite,
            ibm_snapshot=ibm_snapshot,
            extraction=args.extraction,
            protocol_version=version,
            model_observation_timing=(
                ModelObservationTiming(
                    max_pre_age_seconds=args.max_pre_observation_age
                    if args.max_pre_observation_age is not None
                    else 30.0,
                    max_post_delay_seconds=args.max_post_observation_delay
                    if args.max_post_observation_delay is not None
                    else 120.0,
                )
                if version == "3.3"
                else None
            ),
            parser_image=args.parser_image,
            system_prompt=args.system_prompt.read_text(encoding="utf-8")
            if args.system_prompt
            else None,
            capability_probes=tuple(
                CapabilityProbe.model_validate_json(path.read_bytes())
                for path in args.capability_probe
            ),
        )
        # Exclusive creation preserves an existing experiment instead of silently rewriting it.
        with args.output.open("x", encoding="utf-8") as output:
            output.write(setup.model_dump_json(indent=2) + "\n")
        result = {
            "setup_digest": setup.digest,
            "evaluation_recipe": setup.evaluation_recipe,
            "planned_samples": len(tasks) * args.repeats,
            "certification": "not_certified",
            "purpose": "development",
            **(
                describe_offline_population(setup.protocol.mixed_offline_suite)
                if setup.protocol.mixed_offline_suite is not None
                else {}
            ),
            **(
                {"population": "extended_151", "suite": setup.protocol.mixed_extended_suite}
                if setup.protocol.mixed_extended_suite is not None
                else {}
            ),
            "external_task_keys": [
                f"{t.public.suite}/{t.public.task_id}"
                for t in tasks
                if int(t.public.task_id.rsplit("/", 1)[1]) in EXTERNAL_IDS
            ],
        }
    elif args.command == "campaign-roster-audit":
        report = audit_offline_roster(
            args.cache,
            args.suite,
            _read_task_conditions(args.task_conditions),
            image=args.image,
            parser_image=args.parser_image,
            extraction=args.extraction,
        )
        with args.output.open("xb") as output:
            output.write(canonical(report))
        result = {
            "report_digest": identity(report),
            "counts": report["counts"],
            "offline_plan_ready": report["offline_plan_ready"],
            "publication_eligible": False,
        }
    elif args.command == "sentinel-plan":
        setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
        binding, _ = prepare_sentinel(setup, tasks, args.cache)
        method = SENTINEL_EVERY_TASK if args.require_every_task else SENTINEL_SMOKE
        if args.checkpointed:
            method = SENTINEL_CLAIMED
        plan = make_sentinel_plan(setup, binding, _sentinel_controls(args.controls), method=method)
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {"plan_digest": plan.digest, "controls": len(plan.cases)}
    elif args.command == "sentinel-check":
        if not args.ledger.is_file():
            parser.error("Ledger does not exist")
        with ExitStack() as resources:
            ledger = resources.enter_context(closing(Ledger(args.ledger)))
            ledger.verify()
            protocol, context = ledger.protocol(args.run_id), ledger.context(args.run_id)
            plan = plan_from_context(protocol, context)
            if plan is None:
                raise StateError("Run has no frozen sentinel plan")
            if args.max_controls is not None and (
                args.max_controls < 1 or plan.method not in CHECKPOINTED_METHODS
            ):
                parser.error("--max-controls requires a positive count and a checkpointed plan")
            if plan.method == SENTINEL_CLAIMED:

                def pending_index():
                    ledger.require_run_open(args.run_id)
                    status = ledger.sentinel_status(args.run_id)
                    if status[args.phase] == "unresolved":
                        return status["progress"][args.phase]
                    return None

                if stopped := interrupted_control(ledger, pending_index):
                    result = {"run_id": args.run_id, "phase": args.phase, **stopped}
                    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
                    return
            setup, tasks = _load_analysis_setup(canonical(context["setup"]), args.cache)
            validate_host(context)
            controls = _sentinel_controls(args.controls)
            saved = plan.method in CHECKPOINTED_METHODS and ledger.sentinel_status(args.run_id)[
                args.phase
            ] in {"passed", "failed"}
            result, runtime = None, args.docker
            if not saved:
                try:
                    runtime = bind_campaign_runtime(args.docker, resources)
                except OSError:
                    result = {"state": "stopped", "reason": "local_docker_context_required"}
            binding, evaluate = prepare_sentinel(setup, tasks, args.cache, docker=runtime)
            replay = make_sentinel_plan(setup, binding, controls, method=plan.method)
            if replay.digest != plan.digest:
                raise StateError("Sentinel setup or controls differ from their frozen plan")
            if not saved and result is None:
                result = unavailable_runtime(setup, runtime)
            if result is None:
                result = run_sentinel(
                    ledger,
                    args.run_id,
                    args.phase,
                    controls,
                    evaluate,
                    max_controls=args.max_controls,
                )
    elif args.command == "saved-answer-plan":
        setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
        with saved_answer_snapshot(args.ledger, args.run_id, setup, tasks) as (plan, _):
            returned = sum(slot.generation_digest is not None for slot in plan.slots)
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "planned_samples": len(plan.slots),
            "returned_samples": returned,
        }
    elif args.command in {"saved-answer-run", "saved-answer-verify"}:
        setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
        plan = SavedAnswerPlan.model_validate_json(
            canonical(load_binary_json(args.plan.read_bytes()))
        )
        if args.command == "saved-answer-run":
            result = run_saved_answers(
                plan,
                args.ledger,
                setup,
                tasks,
                args.cache,
                args.evidence,
                docker=args.docker,
                resume_from=args.resume_from,
            )
        else:
            result = verify_saved_answers(
                plan, args.ledger, setup, tasks, args.cache, args.evidence
            )
    elif args.command == "external-answer-plan":
        setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
        plan, texts = external_answer_snapshot(args.export, setup, tasks)
        with args.output.open("xb") as stream:
            stream.write(canonical(plan.model_dump(mode="json")))
        result = {
            "plan_digest": plan.digest,
            "export_sha256": plan.export_sha256,
            "planned_samples": len(plan.slots),
            "returned_samples": len(texts),
        }
    elif args.command in {"external-answer-run", "external-answer-verify"}:
        raw = read_regular_file(args.plan, limit=MAX_EXPORT_BYTES, label="External answer plan")
        plan = ExternalAnswerPlan.model_validate_json(canonical(load_binary_json(raw)))
        if plan.digest != args.plan_digest:
            raise ValueError("External answer plan digest differs from the supplied digest")
        setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
        if args.command == "external-answer-run":
            result = run_external_answers(
                plan,
                args.export,
                setup,
                tasks,
                args.cache,
                args.evidence,
                docker=args.docker,
                resume_from=args.resume_from,
            )
        else:
            result = verify_external_answers(
                plan, args.export, setup, tasks, args.cache, args.evidence
            )
    elif args.command == "campaign-create":
        setup = CampaignSetup.model_validate_json(
            canonical(load_binary_json(args.setup.read_bytes()))
        )
        setup.tasks(args.cache)
        context = _creation_context(setup, args.sentinel_plan)
        ledger = Ledger(args.ledger)
        try:
            result = {
                "run_id": ledger.create_run(setup.protocol, context),
                "evaluation_recipe": setup.evaluation_recipe,
                "certification": "not_certified",
            }
        finally:
            ledger.close()
    elif args.command == "campaign-run":
        if not args.ledger.is_file():
            parser.error("Ledger does not exist")
        try:
            with closing(Ledger(args.ledger)) as ledger:
                result = run_campaign(
                    ledger, args.run_id, args.cache, docker=args.docker, max_steps=args.max_steps
                )
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
    elif args.command in {"campaign-step", "native-step", "protected-step"}:
        if not args.ledger.is_file():
            parser.error("Ledger does not exist")
        tracks = {
            "campaign-step": {"upstream", "strengthened", "robustness"},
            "native-step": {"qhe-pinned-native-v1"},
            "protected-step": {"graybench-protected-semantic-v1"},
        }
        with closing(Ledger(args.ledger)) as ledger:
            if ledger.protocol(args.run_id).track not in tracks[args.command]:
                parser.error("Step command does not match the run's frozen track")
            result = step_campaign(ledger, args.run_id, args.cache, docker=args.docker)
    elif args.command == "native-plan":
        if args.population == "offline_143" and args.task:
            parser.error("The offline_143 population cannot have a custom task selection")
        if args.population == "extended_151" and (args.task or args.ibm_snapshot is None):
            parser.error("The extended_151 population requires --ibm-snapshot and the full suite")
        if args.population == "offline_143" and args.ibm_snapshot is not None:
            parser.error("Use an extended or custom population with an IBM snapshot")
        if args.population == "custom_development" and not args.task:
            parser.error("Custom native cohorts require at least one --task")
        all_tasks = load_suite(args.suite, args.cache)
        selected = set(args.task or ())
        valid = {task_key(task) for task in all_tasks}
        if len(selected) != len(args.task or ()) or selected - valid:
            parser.error("Native task selection must contain unique keys from one pinned suite")
        if args.population == "offline_143":
            selected = {
                task_key(task)
                for task in all_tasks
                if int(task.public.task_id.rsplit("/", 1)[1]) not in EXTERNAL_IDS
            }
        if args.population == "extended_151":
            selected = valid
        ibm_snapshot = _read_ibm_snapshot(args.ibm_snapshot)
        tasks = revise_native_tasks(
            tuple(task for task in all_tasks if task_key(task) in selected),
            ibm_snapshot,
        )
        excluded = {
            task_key(task): (
                "external_service"
                if args.population == "offline_143"
                else "out_of_scope_development"
            )
            for task in all_tasks
            if task_key(task) not in selected
        }
        cohort = freeze_native_cohort(
            tasks,
            cache=args.cache,
            suite=args.suite,
            population=args.population,
            image=args.image,
            extraction=args.extraction,
            exception_policy=args.exception_policy,
            namespace_policy=args.namespace_policy,
            label=args.label,
            excluded=excluded,
            ibm_snapshot=ibm_snapshot,
        )
        model = ModelSpec.model_validate_json(args.model_spec.read_bytes())
        setup = build_native_setup(
            args.name,
            model,
            cohort,
            tasks,
            cache=args.cache,
            repeats=args.repeats,
            system_prompt=args.system_prompt.read_text(encoding="utf-8")
            if args.system_prompt
            else None,
            capability_probes=tuple(
                CapabilityProbe.model_validate_json(path.read_bytes())
                for path in args.capability_probe
            ),
        )
        with args.output.open("x", encoding="utf-8") as output:
            output.write(setup.model_dump_json(indent=2) + "\n")
        result = {
            "setup_digest": setup.digest,
            "track": setup.protocol.track,
            "suite": cohort.suite,
            "population": cohort.population,
            "extraction_policy": cohort.extraction,
            "exception_policy": cohort.exception_policy,
            "namespace_policy": cohort.namespace_policy,
            "planned_samples": len(tasks) * args.repeats,
            "publication_eligible": False,
            "output": str(args.output),
        }
    elif args.command == "native-create":
        setup = NativeCampaignSetup.model_validate_json(args.setup.read_bytes())
        setup.validate_for_run(args.cache, setup.protocol)
        context = _creation_context(setup, args.sentinel_plan)
        ledger = Ledger(args.ledger)
        try:
            result = {
                "run_id": ledger.create_run(setup.protocol, context),
                "track": setup.protocol.track,
                "suite": setup.cohort.suite,
                "population": setup.cohort.population,
                "extraction_policy": setup.cohort.extraction,
                "exception_policy": setup.cohort.exception_policy,
                "namespace_policy": setup.cohort.namespace_policy,
                "publication_eligible": False,
            }
        finally:
            ledger.close()
    elif args.command == "protected-plan":
        requested = set(args.task)
        available = {f"{args.suite}/{task_id}" for task_id in VALUE_TASKS}
        if len(requested) != len(args.task) or not requested <= available:
            parser.error("Each --task must be a distinct available development value task")
        pinned = load_suite(args.suite, args.cache)
        tasks = tuple(
            revised_value_task(source, extraction=args.extraction)
            for source in pinned
            if f"{args.suite}/{source.public.task_id}" in requested
        )
        if len(tasks) != len(requested):
            parser.error("Requested protected tasks are missing from the pinned suite")
        excluded = {
            f"{args.suite}/qiskitHumanEval/{number}": (
                "external_service_unqualified"
                if number in EXTERNAL_IDS
                else "unreviewed_or_unsupported"
            )
            for number in range(151)
            if f"{args.suite}/qiskitHumanEval/{number}" not in requested
        }
        cohort = freeze_protected_cohort(
            tasks,
            cache=args.cache,
            suite=args.suite,
            image=args.image,
            label=args.label,
            excluded=excluded,
        )
        model = ModelSpec.model_validate_json(args.model_spec.read_bytes())
        setup = build_protected_setup(
            args.name,
            model,
            cohort,
            tasks,
            cache=args.cache,
            repeats=args.repeats,
            case_execution=args.case_execution,
            judge_timeout=args.judge_timeout,
            output_limit=value_output_limit(tasks)
            if args.output_limit is None
            else args.output_limit,
            system_prompt=args.system_prompt.read_text(encoding="utf-8")
            if args.system_prompt
            else None,
            capability_probes=tuple(
                CapabilityProbe.model_validate_json(path.read_bytes())
                for path in args.capability_probe
            ),
        )
        with args.output.open("x", encoding="utf-8") as output:
            output.write(setup.model_dump_json(indent=2) + "\n")
        result = {
            "setup_digest": setup.digest,
            "track": setup.protocol.track,
            "suite": cohort.suite,
            "population": cohort.population,
            "planned_samples": len(cohort.task_keys) * args.repeats,
            "output_limit": setup.output_limit,
            "excluded": cohort.excluded,
            "publication_eligible": False,
            "output": str(args.output),
        }
    elif args.command == "protected-create":
        setup = ProtectedCampaignSetup.model_validate_json(args.setup.read_bytes())
        setup.validate_for_run(args.cache, setup.protocol)
        context = _creation_context(setup, args.sentinel_plan)
        ledger = Ledger(args.ledger)
        try:
            result = {
                "run_id": ledger.create_run(setup.protocol, context),
                "track": setup.protocol.track,
                "suite": setup.cohort.suite,
                "population": setup.cohort.population,
                "publication_eligible": False,
            }
        finally:
            ledger.close()
    elif args.command == "admission-inventory":
        admission_inventory = build_pending_inventory(args.cache)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(admission_inventory.model_dump_json(indent=2) + "\n")
        result = {
            "inventory_digest": admission_inventory.digest,
            "task_count": len(admission_inventory.cards),
            "pending_cards": sum(
                bool(admission_blockers(card)) for card in admission_inventory.cards
            ),
            "external_service_cards": sum(
                card.external_service for card in admission_inventory.cards
            ),
            "publication_eligible": admission_inventory.publication_eligible,
            "output": str(args.output),
        }
    elif args.command == "admission-refresh-findings":
        historical = AdmissionInventory.model_validate_json(args.inventory.read_bytes())
        refreshed = refresh_finding_registry(historical, args.cache)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(refreshed.model_dump_json(indent=2) + "\n")
        result = {
            "source_inventory_digest": historical.digest,
            "inventory_digest": refreshed.digest,
            "new_finding_card_count": sum(
                old.known_findings != new.known_findings
                for old, new in zip(historical.cards, refreshed.cards, strict=True)
            ),
            "publication_eligible": refreshed.publication_eligible,
            "output": str(args.output),
        }
    elif args.command == "protected-oracle-review":
        task_ids = (
            tuple(f"qiskitHumanEval/{number}" for number in args.task)
            if args.task
            else ("qiskitHumanEval/2", "qiskitHumanEval/20")
        )
        execution_options = {}
        if args.case_execution != SHARED_CASE_WORKER:
            execution_options["case_execution"] = args.case_execution
        if args.extraction is not None:
            execution_options["extraction"] = args.extraction
        report = run_protected_review(
            args.cache,
            args.output,
            suite=args.suite,
            image=args.image,
            task_ids=task_ids,
            docker=args.docker,
            timeout=args.timeout,
            **execution_options,
        )
        result = {
            "file_sha256": report["file_sha256"],
            "control_count": report["control_count"],
            "controls_matching_expectation": report["controls_matching_expectation"],
            "task_keys": report["task_keys"],
            "publication_eligible": False,
            "output": str(args.output),
        }
    elif args.command == "admission-control-audit":
        inventory_record = AdmissionInventory.model_validate_json(args.inventory.read_bytes())
        report = audit_control_coverage(inventory_record, args.cache, tuple(args.review_logs))
        payload = canonical(report)
        with args.output.open("xb") as output:
            output.write(payload)
        result = {
            "report_digest": hashlib.sha256(payload).hexdigest(),
            "covered_task_count": report["covered_task_count"],
            "uncovered_task_count": report["uncovered_task_count"],
            "control_count": report["control_count"],
            "declared_frozen_judge_control_count": report["declared_frozen_judge_control_count"],
            "unexpected_outcome_count": report["unexpected_outcome_count"],
            "false_pass_count": report["false_pass_count"],
            "false_rejection_count": report["false_rejection_count"],
            "other_mismatch_count": report["other_mismatch_count"],
            "publication_eligible": False,
            "output": str(args.output),
        }
    elif args.command == "admission-bundle-verify":
        result = verify_admission_bundle(args.bundle, args.cache)
    elif args.command == "admission-review-target":
        target, result = make_review_target(
            args.bundle, args.cache, args.task, oracle_roster=args.oracle_roster
        )
        with args.output.open("xb") as stream:
            stream.write(canonical(target.model_dump(mode="json")))
    elif args.command == "admission-review-statement":
        target = load_review_target(args.target)
        statement = make_review_statement(target, args.principal, args.decision, args.notes)
        with args.output.open("xb") as stream:
            stream.write(canonical(statement.model_dump(mode="json")))
        result = statement.model_dump(mode="json")
    elif args.command == "admission-review-verify":
        result = verify_admission_reviews(
            load_review_target(args.target),
            args.bundle,
            args.cache,
            args.allowed_signers,
            args.review,
            oracle_roster=args.oracle_roster,
            verify_at=args.verify_at,
        )
    elif args.command == "validate-protocol":
        payload = args.path.read_bytes()
        raw = json.loads(payload)
        protocol = Protocol.model_validate_json(payload)
        recorded_digest = identity(raw)
        result = {
            "valid": True,
            "protocol_digest": recorded_digest,
            "interpreted_protocol_digest": protocol.digest,
            "serialization_stable": recorded_digest == protocol.digest,
            "release_validation": "not_performed",
        }
    elif args.command in {"ledger-bundle", "ledger-bundle-verify"}:
        try:
            if args.command == "ledger-bundle":
                result = export_ledger_bundle(args.ledger, args.output)
            else:
                inputs = (args.signature, args.allowed_signers, args.signer)
                required = [value is not None for value in inputs]
                if any(required) and not all(required):
                    parser.error(
                        "--signature, --allowed-signers and --signer are required together"
                    )
                signature = BundleSignature(*inputs) if all(required) else None
                result = verify_ledger_bundle(
                    args.directory,
                    expected_manifest_digest=args.expected_manifest_digest,
                    signature=signature,
                )
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
    elif args.command == "report":
        if not args.path.is_file():
            parser.error("Ledger does not exist")
        with closing(Ledger(args.path, readonly=True)) as ledger:
            try:
                result = export_report(
                    ledger,
                    args.run_id,
                    args.output,
                    fmt=args.format,
                    model_name=args.model_name,
                    cache=args.cache,
                )
            except (OSError, ValueError, StateError) as exc:
                parser.error(str(exc))
    elif args.command in {"verify-ledger", "summary", "response-audit"}:
        if not args.path.is_file():
            parser.error("Ledger does not exist")
        with closing(Ledger(args.path, readonly=True)) as ledger:
            if args.command == "verify-ledger":
                result = ledger.verify()
            elif args.command == "summary":
                result = ledger.summary(args.run_id)
            else:
                result = report_responses(ledger, args.run_id)
    elif args.command == "discover":
        spec = ModelSpec.model_validate_json(args.model_spec.read_bytes())
        transport = Transport(spec)
        try:
            result = {
                "model": spec.model_dump(mode="json"),
                "observations": [
                    o.model_dump(mode="json") for o in transport.discover(adapter(spec.adapter))
                ],
            }
            reject_credential_value(result, transport.secret, "discovery output")
        finally:
            transport.close()
    else:
        tasks = load_suite("normal", args.cache, download=args.download) + load_suite(
            "hard", args.cache, download=args.download
        )
        result = inventory(tasks)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    if args.command == "doctor" and result.get("readiness", {}).get("ready") is False:
        print("error: A readiness check failed", file=sys.stderr)
        raise SystemExit(1)
    if (
        args.command in {"saved-answer-verify", "external-answer-verify"}
        and result["evidence_complete"] is not True
    ):
        # The report stays visible, but a truncated verdict file must not pass a script.
        print("error: Judgment evidence is incomplete", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
