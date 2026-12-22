"""Judging saved and externally exported answers without provider calls."""

from pathlib import Path

from graybench.binary_comparison import (
    load_binary_json,
)
from graybench.bundle_signature import read_regular_file
from graybench.cli._common import (
    _load_analysis_setup,
)
from graybench.identity import canonical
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


def register(commands):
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


def _cmd_saved_answer_plan(args, parser):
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
    return result


def _cmd_saved_answer_run(args, parser):
    setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
    plan = SavedAnswerPlan.model_validate_json(canonical(load_binary_json(args.plan.read_bytes())))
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
        result = verify_saved_answers(plan, args.ledger, setup, tasks, args.cache, args.evidence)
    return result


def _cmd_external_answer_plan(args, parser):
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
    return result


def _cmd_external_answer_run(args, parser):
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
        result = verify_external_answers(plan, args.export, setup, tasks, args.cache, args.evidence)
    return result


HANDLERS = {
    "saved-answer-plan": _cmd_saved_answer_plan,
    "saved-answer-run": _cmd_saved_answer_run,
    "saved-answer-verify": _cmd_saved_answer_run,
    "external-answer-plan": _cmd_external_answer_plan,
    "external-answer-run": _cmd_external_answer_run,
    "external-answer-verify": _cmd_external_answer_run,
}
