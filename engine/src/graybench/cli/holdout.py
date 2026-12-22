"""Private holdout screening, review, admission, campaigns and comparisons."""

import hashlib
import sqlite3
from contextlib import ExitStack, closing
from pathlib import Path

from graybench.campaign_runner import (
    bind_campaign_runtime,
    run_campaign,
)
from graybench.campaign_setup import execution_context
from graybench.capability_probe import CapabilityProbe
from graybench.comparison import ComparisonPlan
from graybench.contracts import (
    ModelSpec,
)
from graybench.extraction import EXTRACTION_POLICIES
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
from graybench.identity import canonical
from graybench.ledger import Ledger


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


def register(commands):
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


def _cmd_holdout_screen(args, parser):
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
    return result


def _cmd_holdout_review_target(args, parser):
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
    return result


def _cmd_holdout_preflight_plan(args, parser):
    try:
        result = _holdout_preflight(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return result


def _cmd_holdout_admission_target(args, parser):
    try:
        result = _holdout_admission(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return result


def _cmd_holdout_campaign_plan(args, parser):
    try:
        result = _holdout_campaign(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return result


def _cmd_holdout_comparison_plan(args, parser):
    try:
        result = _holdout_comparison(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return result


HANDLERS = {
    "holdout-screen": _cmd_holdout_screen,
    "holdout-review-target": _cmd_holdout_review_target,
    "holdout-review-statement": _cmd_holdout_review_target,
    "holdout-review-verify": _cmd_holdout_review_target,
    "holdout-preflight-plan": _cmd_holdout_preflight_plan,
    "holdout-preflight": _cmd_holdout_preflight_plan,
    "holdout-preflight-verify": _cmd_holdout_preflight_plan,
    "holdout-admission-target": _cmd_holdout_admission_target,
    "holdout-admission-statement": _cmd_holdout_admission_target,
    "holdout-admission-verify": _cmd_holdout_admission_target,
    "holdout-campaign-plan": _cmd_holdout_campaign_plan,
    "holdout-campaign-create": _cmd_holdout_campaign_plan,
    "holdout-campaign-run": _cmd_holdout_campaign_plan,
    "holdout-campaign-verify": _cmd_holdout_campaign_plan,
    "holdout-comparison-plan": _cmd_holdout_comparison_plan,
    "holdout-compare": _cmd_holdout_comparison_plan,
    "holdout-compare-verify": _cmd_holdout_comparison_plan,
}
