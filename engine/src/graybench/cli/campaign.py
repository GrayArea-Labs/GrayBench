"""Campaign planning, execution, controls, provider metadata and run closure."""

import json
import os
import sqlite3
import sys
from contextlib import ExitStack, closing
from pathlib import Path

from graybench.binary_comparison import (
    load_binary_json,
)
from graybench.campaign_runner import (
    bind_campaign_runtime,
    run_campaign,
    step_campaign,
    unavailable_runtime,
)
from graybench.campaign_sentinel import (
    CHECKPOINTED_METHODS,
    SENTINEL_CLAIMED,
    SENTINEL_EVERY_TASK,
    SENTINEL_SMOKE,
    interrupted_control,
    make_sentinel_plan,
    plan_from_context,
    prepare_sentinel,
    run_sentinel,
)
from graybench.campaign_setup import CampaignSetup, build_setup, validate_host
from graybench.capability_probe import CapabilityProbe, capture_probe, verify_accepted_probe
from graybench.cli._common import (
    QHE_SUITES,
    _creation_context,
    _load_analysis_setup,
    _read_ibm_snapshot,
    _sentinel_controls,
)
from graybench.contracts import (
    ModelObservationTiming,
    ModelSpec,
    Protocol,
)
from graybench.datasets import EXTERNAL_IDS, load_suite
from graybench.evaluation_recipes import RECIPES
from graybench.extraction import EXTRACTION_POLICIES
from graybench.identity import canonical, identity, reject_credential_value
from graybench.ledger import Ledger, StateError
from graybench.mixed_task_conditions import TASK_CONDITIONS, extend_offline_conditions
from graybench.model_discovery import observe_run
from graybench.native_cohort import (
    task_key,
)
from graybench.providers import adapter
from graybench.qhe_population import describe_offline_population, select_offline_conditions
from graybench.qhe_roster_audit import audit_offline_roster
from graybench.run_abandonment import AbandonmentPlan, abandon_run, plan_abandonment
from graybench.transport import Transport


def _read_task_conditions(path):
    return TASK_CONDITIONS.validate_json(canonical(load_binary_json(path.read_bytes())))


def register(commands):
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
    validate = commands.add_parser(
        "validate-protocol", help="Validate a frozen experiment contract"
    )
    validate.add_argument("path", type=Path)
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


def _cmd_abandonment_plan(args, parser):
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
    return result


def _cmd_campaign_observe(args, parser):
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
    return result


def _cmd_recover_post_check(args, parser):
    if not args.ledger.is_file():
        parser.error("Ledger does not exist")
    ledger = Ledger(args.ledger)
    try:
        ledger.verify()
        result = ledger.recover_post_observation_check(args.attempt_id)
    finally:
        ledger.close()
    return result


def _cmd_capability_probe(args, parser):
    spec = ModelSpec.model_validate_json(args.model_spec.read_bytes())
    provider = adapter(spec.adapter)
    # Reserve the evidence path before any billable call. A failed invocation
    # remains visible and is never silently retried into the same artifact.
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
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
    return result


def _cmd_ibm_snapshot_capture(args, parser):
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
    return result


def _cmd_campaign_plan(args, parser):
    task_conditions = None
    version = args.protocol_version
    if args.extended_suite is not None and (
        args.offline_suite is not None or args.task_conditions is None or args.ibm_snapshot is None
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
        tasks = tuple(t for t in all_tasks if args.suite == "both" or t.public.suite == args.suite)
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
            CapabilityProbe.model_validate_json(path.read_bytes()) for path in args.capability_probe
        ),
    )
    # Exclusive creation preserves an existing experiment instead of silently rewriting it.
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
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
    return result


def _cmd_campaign_roster_audit(args, parser):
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
    return result


def _cmd_sentinel_plan(args, parser):
    setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
    binding, _ = prepare_sentinel(setup, tasks, args.cache)
    method = SENTINEL_EVERY_TASK if args.require_every_task else SENTINEL_SMOKE
    if args.checkpointed:
        method = SENTINEL_CLAIMED
    plan = make_sentinel_plan(setup, binding, _sentinel_controls(args.controls), method=method)
    with args.output.open("xb") as stream:
        stream.write(canonical(plan.model_dump(mode="json")))
    result = {"plan_digest": plan.digest, "controls": len(plan.cases)}
    return result


def _cmd_sentinel_check(args, parser):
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
                return result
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
    return result


def _cmd_campaign_create(args, parser):
    setup = CampaignSetup.model_validate_json(canonical(load_binary_json(args.setup.read_bytes())))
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
    return result


def _cmd_campaign_run(args, parser):
    if not args.ledger.is_file():
        parser.error("Ledger does not exist")
    try:
        with closing(Ledger(args.ledger)) as ledger:
            result = run_campaign(
                ledger, args.run_id, args.cache, docker=args.docker, max_steps=args.max_steps
            )
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return result


def _cmd_campaign_step(args, parser):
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
    return result


def _cmd_validate_protocol(args, parser):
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
    return result


def _cmd_discover(args, parser):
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
    return result


HANDLERS = {
    "abandonment-plan": _cmd_abandonment_plan,
    "abandon-run": _cmd_abandonment_plan,
    "campaign-observe": _cmd_campaign_observe,
    "recover-post-check": _cmd_recover_post_check,
    "capability-probe": _cmd_capability_probe,
    "ibm-snapshot-capture": _cmd_ibm_snapshot_capture,
    "campaign-plan": _cmd_campaign_plan,
    "campaign-roster-audit": _cmd_campaign_roster_audit,
    "sentinel-plan": _cmd_sentinel_plan,
    "sentinel-check": _cmd_sentinel_check,
    "campaign-create": _cmd_campaign_create,
    "campaign-run": _cmd_campaign_run,
    "campaign-step": _cmd_campaign_step,
    "native-step": _cmd_campaign_step,
    "protected-step": _cmd_campaign_step,
    "validate-protocol": _cmd_validate_protocol,
    "discover": _cmd_discover,
}
