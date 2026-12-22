"""Protected track planning and ledger creation."""

from pathlib import Path
from typing import get_args

from graybench.capability_probe import CapabilityProbe
from graybench.cli._common import (
    _creation_context,
)
from graybench.contracts import (
    ModelSpec,
)
from graybench.datasets import EXTERNAL_IDS, load_suite
from graybench.extraction import EXTRACTION_POLICIES
from graybench.ledger import Ledger
from graybench.protected_campaign import (
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_task_registry import VALUE_TASKS, revised_value_task, value_output_limit
from graybench.protected_value_contract import SHARED_CASE_WORKER, CaseExecution
from graybench.suites import suite_names


def register(commands):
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


def _cmd_protected_plan(args, parser):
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
        output_limit=value_output_limit(tasks) if args.output_limit is None else args.output_limit,
        system_prompt=args.system_prompt.read_text(encoding="utf-8")
        if args.system_prompt
        else None,
        capability_probes=tuple(
            CapabilityProbe.model_validate_json(path.read_bytes()) for path in args.capability_probe
        ),
    )
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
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
    return result


def _cmd_protected_create(args, parser):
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
    return result


HANDLERS = {
    "protected-plan": _cmd_protected_plan,
    "protected-create": _cmd_protected_create,
}
