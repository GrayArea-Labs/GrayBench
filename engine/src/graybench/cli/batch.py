"""Provider batch jobs."""

import sqlite3
from collections import Counter
from contextlib import ExitStack, closing
from pathlib import Path
from uuid import uuid4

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
    load_binary_json,
)
from graybench.bundle_signature import read_regular_file
from graybench.campaign_runner import (
    bind_campaign_runtime,
    drive_steps,
    unavailable_runtime,
)
from graybench.campaign_sentinel import (
    interrupted_control,
)
from graybench.campaign_setup import validate_host
from graybench.cli._common import (
    _creation_context,
    _load_analysis_setup,
    _sentinel_controls,
)
from graybench.comparison import frozen_public_tasks
from graybench.contracts import (
    BATCH_ADAPTERS,
    BATCH_MODEL_METADATA,
    GEMINI_BATCH_COUNTS,
    OPENAI_BATCH_PATHS,
    BatchGenerationCondition,
    BatchProtocol,
)
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import (
    verified_ledger_bundle_snapshot,
)
from graybench.providers import adapter
from graybench.transport import Transport


def register(commands):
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


def run_batch_command(args):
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
