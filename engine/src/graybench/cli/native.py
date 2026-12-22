"""Native track planning and ledger creation."""

from pathlib import Path

from graybench.capability_probe import CapabilityProbe
from graybench.cli._common import (
    _creation_context,
    _read_ibm_snapshot,
)
from graybench.contracts import (
    ModelSpec,
)
from graybench.datasets import EXTERNAL_IDS, load_suite
from graybench.extraction import EXTRACTION_POLICIES, SINGLE_FENCE_GUARD_POLICY
from graybench.ledger import Ledger
from graybench.native_campaign import NativeCampaignSetup, build_native_setup
from graybench.native_cohort import (
    NATIVE_EXCEPTION_POLICIES,
    NATIVE_NAMESPACE_POLICIES,
    freeze_native_cohort,
    revise_native_tasks,
    task_key,
)
from graybench.suites import population_names, suite_names


def register(commands):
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


def _cmd_native_plan(args, parser):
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
    external = {
        task_key(task)
        for task in all_tasks
        if int(task.public.task_id.rsplit("/", 1)[1]) in EXTERNAL_IDS
    }
    if selected & external and args.ibm_snapshot is None:
        # The sandbox has no network, so the original IBM-dependent test cannot pass.
        parser.error("Service-dependent native tasks require --ibm-snapshot")
    ibm_snapshot = _read_ibm_snapshot(args.ibm_snapshot)
    tasks = revise_native_tasks(
        tuple(task for task in all_tasks if task_key(task) in selected),
        ibm_snapshot,
    )
    excluded = {
        task_key(task): (
            "external_service" if task_key(task) in external else "out_of_scope_development"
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
        "extraction_policy": cohort.extraction,
        "exception_policy": cohort.exception_policy,
        "namespace_policy": cohort.namespace_policy,
        "planned_samples": len(tasks) * args.repeats,
        "publication_eligible": False,
        "output": str(args.output),
    }
    return result


def _cmd_native_create(args, parser):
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
    return result


HANDLERS = {
    "native-plan": _cmd_native_plan,
    "native-create": _cmd_native_create,
}
