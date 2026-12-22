"""Reference scans and authored-control oracle reviews."""

from pathlib import Path
from typing import get_args

from graybench.cli._common import (
    QHE_SUITES,
)
from graybench.datasets import EXTERNAL_IDS, load_suite
from graybench.extraction import EXTRACTION_POLICIES
from graybench.native_cohort import (
    NATIVE_EXCEPTION_POLICIES,
    NATIVE_NAMESPACE_POLICIES,
)
from graybench.oracle_review import inspect_oracle_review
from graybench.protected_oracle_review import run_protected_review
from graybench.protected_task_registry import VALUE_TASKS
from graybench.protected_value_contract import SHARED_CASE_WORKER, CaseExecution
from graybench.reference_scan import (
    inspect_reference_scan,
    run_native_reference_scan,
    run_reference_scan,
)
from graybench.suites import suite_names
from graybench.upstream import UpstreamJudge


def register(commands):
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


def _cmd_reference_inspect(args, parser):
    result = inspect_reference_scan(args.path, allow_resume=True)
    return result


def _cmd_oracle_review_inspect(args, parser):
    result = inspect_oracle_review(args.path, args.cache)
    return result


def _cmd_reference_scan(args, parser):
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
    tasks = tuple(t for t in all_tasks if f"{t.public.suite}/{t.public.task_id}" not in excluded)
    result = run_reference_scan(
        tasks,
        UpstreamJudge(image=args.image, docker=args.docker, protocol=args.bridge_protocol),
        args.output,
        selection={"offline": args.offline, "excluded": excluded},
    )
    return result


def _cmd_native_reference_scan(args, parser):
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
    return result


def _cmd_protected_oracle_review(args, parser):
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
    return result


HANDLERS = {
    "reference-inspect": _cmd_reference_inspect,
    "oracle-review-inspect": _cmd_oracle_review_inspect,
    "reference-scan": _cmd_reference_scan,
    "native-reference-scan": _cmd_native_reference_scan,
    "protected-oracle-review": _cmd_protected_oracle_review,
}
