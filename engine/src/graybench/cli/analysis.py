"""Repeated-sample metrics, paired comparisons and planned studies."""

import hashlib
from contextlib import ExitStack, closing
from pathlib import Path

from graybench.baseline_audit import audit_baseline, load_baseline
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
from graybench.cli._common import (
    QHE_SUITES,
    _comparison_setup,
    _comparison_tasks,
    _load_analysis_setup,
)
from graybench.comparison import ComparisonPlan, compare_runs, make_plan
from graybench.contracts import (
    reject_model_credential,
)
from graybench.datasets import load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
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
)
from graybench.provenance import source_manifest
from graybench.sample_metrics import (
    SampleMetricsPlan,
    make_metrics_plan,
    sample_metrics_report,
    verify_sample_metrics,
)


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


def register(commands):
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


def _cmd_metrics_plan(args, parser):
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
    return result


def _cmd_metrics(args, parser):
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
    return result


def _cmd_binary_comparison_plan(args, parser):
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
    return result


def _cmd_binary_study_plan(args, parser):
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
    return result


def _cmd_binary_study(args, parser):
    plan = BinaryStudyPlan.model_validate_json(canonical(load_binary_json(args.plan.read_bytes())))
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
    return result


def _cmd_budget_ladder_plan(args, parser):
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
    return result


def _cmd_budget_ladder(args, parser):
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
    return result


def _cmd_prompt_study_plan(args, parser):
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
    return result


def _cmd_baseline_audit(args, parser):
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
    return result


def _cmd_comparison_plan(args, parser):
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
    return result


def _cmd_compare(args, parser):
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
    return result


HANDLERS = {
    "metrics-plan": _cmd_metrics_plan,
    "metrics": _cmd_metrics,
    "metrics-verify": _cmd_metrics,
    "binary-comparison-plan": _cmd_binary_comparison_plan,
    "binary-study-plan": _cmd_binary_study_plan,
    "binary-study": _cmd_binary_study,
    "binary-study-verify": _cmd_binary_study,
    "budget-ladder-plan": _cmd_budget_ladder_plan,
    "budget-ladder": _cmd_budget_ladder,
    "budget-ladder-verify": _cmd_budget_ladder,
    "prompt-study-plan": _cmd_prompt_study_plan,
    "prompt-study": _cmd_prompt_study_plan,
    "prompt-study-verify": _cmd_prompt_study_plan,
    "baseline-audit": _cmd_baseline_audit,
    "comparison-plan": _cmd_comparison_plan,
    "compare": _cmd_compare,
}
