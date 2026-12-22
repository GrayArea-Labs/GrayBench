"""Explicit paired family bootstrap for complete development cohorts."""

import random
from math import comb, log, sqrt
from platform import python_version
from typing import Literal

from pydantic import Field

from graybench.comparison_requests import PairedRequestAudit, audit_paired_requests
from graybench.contracts import PRIVATE_HOLDOUT_TRACK, Contract, Protocol
from graybench.datasets import JudgeTask
from graybench.identity import identity
from graybench.ledger import StateError
from graybench.mixed_task_conditions import RoutedTask
from graybench.protected_semantic_judge import ProtectedSemanticTask
from graybench.provenance import source_manifest
from graybench.qhe_population import QHE_SUITES

FIXED_TASK_GENERATION = "fixed-task-independent-hoeffding-v1"
HOLDOUT_METHOD = "paired-holdout-family-v1"


class HoldoutComparisonRun(Contract):
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    creation_event_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    execution_context_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class ComparisonPlan(Contract):
    method: Literal["paired-family-percentile-v1", "paired-holdout-family-v1"] = (
        "paired-family-percentile-v1"
    )
    left: Protocol
    right: Protocol
    families: dict[str, str]
    seed: int = Field(ge=0, le=2**32 - 1)
    resamples: int = Field(default=10000, ge=1000, le=100000)
    confidence: float = Field(default=0.95, gt=0, lt=1, allow_inf_nan=False)
    configuration_comparison: str = Field(min_length=1)
    analysis_source: str
    fixed_task_generation_method: Literal["fixed-task-independent-hoeffding-v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    request_audit: PairedRequestAudit | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    holdout_runs: tuple[HoldoutComparisonRun, HoldoutComparisonRun] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


def validate_plan(plan):
    holdout_runs = getattr(plan, "holdout_runs", None)
    if plan.analysis_source != source_manifest()["digest"]:
        raise StateError("Comparison analysis source differs from the frozen plan")
    for field in (
        "track",
        "schema_version",
        "native_cohort_digest",
        "native_suite",
        "native_population",
        "native_exception_policy",
        "native_namespace_policy",
        "protected_cohort_digest",
        "protected_suite",
        "protected_population",
        "protected_excluded",
        "holdout_admission_digest",
        "dataset_digest",
        "task_conditions_digest",
        "mixed_offline_suite",
        "mixed_extended_suite",
        "ibm_snapshot_digest",
        "judge_digest",
        "runtime_digest",
        "generation_code_digest",
        "analysis_digest",
        "repeats",
        "system_prompt",
        "extraction",
        "retry",
        "model_observation_timing",
        "predispatch_metadata_policy",
        "postdispatch_metadata_policy",
        "judgment_evidence_policy",
    ):
        if getattr(plan.left, field) != getattr(plan.right, field):
            raise StateError("Comparison protocols differ in " + field)
    if plan.left.track == PRIVATE_HOLDOUT_TRACK:
        if plan.method != HOLDOUT_METHOD or holdout_runs is None:
            raise StateError("A private holdout comparison requires two bound runs")
        if holdout_runs[0].run_id == holdout_runs[1].run_id:
            raise StateError("A private holdout comparison requires two distinct runs")
    elif plan.method == HOLDOUT_METHOD or holdout_runs is not None:
        raise StateError("Private holdout bindings require the private holdout track")
    if set(plan.left.task_keys) != set(plan.right.task_keys) or set(plan.families) != set(
        plan.left.task_keys
    ):
        raise StateError("Comparison requires identical frozen task sets")
    if any(not family.strip() for family in plan.families.values()):
        raise StateError("Each task requires an explicit nonempty family")
    if plan.left.analysis_digest != plan.analysis_source:
        raise StateError("Run analysis identity differs from comparison analysis")


def frozen_public_tasks(protocol, tasks):
    protected = protocol.track == "graybench-protected-semantic-v1"
    types = {
        "graybench-protected-semantic-v1": ProtectedSemanticTask,
        "strengthened": (JudgeTask, RoutedTask),
    }
    if any(not isinstance(task, types.get(protocol.track, JudgeTask)) for task in tasks):
        raise StateError("Comparison task type differs from frozen track")
    keyed = {
        f"{public.suite}/{public.task_id}": (task, public)
        for task in tasks
        for public in (task.contract.public if protected else task.public,)
    }
    if len(keyed) != len(tasks) or set(keyed) != set(protocol.task_keys):
        raise StateError("Task records do not match the comparison cohort")
    datasets = {
        key: (
            {"source": task.contract.source_task_digest, "revised_task": task.digest}
            if protected
            else task.digest
        )
        for key, (task, _) in keyed.items()
    }
    if identity(datasets) != protocol.dataset_digest:
        raise StateError("Comparison dataset identity mismatch")
    return {key: public for key, (_, public) in keyed.items()}


def make_plan(
    left,
    right,
    tasks,
    *,
    seed,
    configuration_comparison,
    resamples=10000,
    confidence=0.95,
    holdout_runs=None,
):
    public_tasks = frozen_public_tasks(left, tasks)
    plan = ComparisonPlan(
        method=HOLDOUT_METHOD if holdout_runs is not None else "paired-family-percentile-v1",
        left=left,
        right=right,
        families={key: public.family_id for key, public in public_tasks.items()},
        seed=seed,
        resamples=resamples,
        confidence=confidence,
        configuration_comparison=configuration_comparison,
        analysis_source=source_manifest()["digest"],
        fixed_task_generation_method=FIXED_TASK_GENERATION if left.repeats > 1 else None,
        request_audit=audit_paired_requests(left, right, public_tasks),
        holdout_runs=holdout_runs,
    )
    validate_plan(plan)
    return plan


def family_bootstrap(families, *, seed, resamples, confidence):
    """Resample paired cluster totals; preserve task weighting for unequal cluster sizes."""
    rows = sorted(families, key=lambda row: row["family"])
    samples = sum(row["samples"] for row in rows)
    point = sum(row["left_passes"] - row["right_passes"] for row in rows) / samples
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        chosen = [rows[rng.randrange(len(rows))] for _ in rows]
        draws.append(
            sum(row["left_passes"] - row["right_passes"] for row in chosen)
            / sum(row["samples"] for row in chosen)
        )
    ordered = sorted(draws)

    def quantile(p):
        index = (len(ordered) - 1) * p
        lower = int(index)
        upper = min(lower + 1, len(ordered) - 1)
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)

    reason = (
        "fewer_than_two_families"
        if len(rows) < 2
        else ("no_empirical_between_family_variation" if ordered[0] == ordered[-1] else None)
    )
    alpha = (1 - confidence) / 2
    return {
        "left_minus_right": point,
        "interval": None if reason else [quantile(alpha), quantile(1 - alpha)],
        "interval_unavailable_reason": reason,
        "confidence_level": confidence,
        "distribution_digest": identity(draws),
        "family_count": len(rows),
        "rng": "Python 3.12 random.Random/randrange",
        "python": python_version(),
    }


def fixed_task_generation_uncertainty(tasks, *, repeats, confidence):
    """Bound the mean difference on the fixed roster under independent answer outcomes."""
    task_count = len(tasks[0])
    samples = task_count * repeats
    passes = [[row["passes"] for row in indexed.values()] for indexed in tasks]
    point = (sum(passes[0]) - sum(passes[1])) / samples
    # Each of the 2N signed Bernoulli terms has range width 1/N.
    margin = sqrt(log(2 / (1 - confidence)) / samples)
    pairs = task_count * comb(repeats, 2)
    disagreeing = {
        side: sum(count * (repeats - count) for count in counts)
        for side, counts in zip(("left", "right"), passes, strict=True)
    }
    return {
        "method": FIXED_TASK_GENERATION,
        "conditional_on": ["fixed_task_roster", "mutually_independent_answer_outcomes"],
        "task_count": task_count,
        "repeats": repeats,
        "samples_per_model": samples,
        "left_minus_right": point,
        "confidence_level": confidence,
        "interval": [max(-1, point - margin), min(1, point + margin)],
        "within_task_repeat_pairs_per_model": pairs,
        "disagreeing_pairs": disagreeing,
    }


def compare_runs(plan, left_ledger, left_run, right_ledger, right_run, *, tasks):
    validate_plan(plan)
    bound = make_plan(
        plan.left,
        plan.right,
        tasks,
        seed=plan.seed,
        resamples=plan.resamples,
        confidence=plan.confidence,
        configuration_comparison=plan.configuration_comparison,
        holdout_runs=plan.holdout_runs,
    )
    if bound.request_audit != plan.request_audit:
        raise StateError("Comparison request audit differs from the frozen requests")
    if bound.fixed_task_generation_method != plan.fixed_task_generation_method:
        raise StateError("Comparison generation uncertainty method differs from the frozen plan")
    if bound.digest != plan.digest:
        raise StateError("Comparison family mapping differs from the bound task records")
    reports = verified_comparison_reports(plan, left_ledger, left_run, right_ledger, right_run)
    result = {
        "plan_digest": plan.digest,
        "plan": plan.model_dump(mode="json"),
        "runs": reports,
        "publication_eligible": False,
        "preregistration": "not_externally_attested",
        "configuration_equivalence": "not_certified",
        "uncertainty_scope": "paired family resampling conditional on observed outcomes",
        "limitations": [
            "Families are assumed exchangeable, not sampled randomly from all possible tasks.",
            "Fixed-roster generation intervals assume independence across tasks and models.",
            "Percentile bootstrap coverage can be poor for small or unusual samples.",
            "No multiple-comparison correction or publication admission.",
        ],
    }
    complete = all(report["complete"] for report in reports)
    if plan.holdout_runs is not None:
        result["holdout_by_suite"] = dict.fromkeys(QHE_SUITES)
    if plan.fixed_task_generation_method is not None and (not complete or left_run == right_run):
        result["fixed_task_generation"] = {
            "method": plan.fixed_task_generation_method,
            "interval": None,
            "interval_unavailable_reason": "same_run_reused" if complete else "incomplete_cohort",
        }
    if not complete:
        return {**result, "status": "unscored", "comparison": None}
    tasks = [{row["task_key"]: row for row in report["per_task"]} for report in reports]
    if plan.fixed_task_generation_method is not None and left_run != right_run:
        result["fixed_task_generation"] = fixed_task_generation_uncertainty(
            tasks, repeats=plan.left.repeats, confidence=plan.confidence
        )
    if plan.holdout_runs is not None:
        for suite in QHE_SUITES:
            selected = {
                key: family for key, family in plan.families.items() if key.startswith(f"{suite}/")
            }
            classified = family_results(selected, tasks, plan.left.repeats)
            result["holdout_by_suite"][suite] = {
                "left": reports[0]["holdout_suites"][suite],
                "right": reports[1]["holdout_suites"][suite],
                "comparison": family_bootstrap(
                    classified, seed=plan.seed, resamples=plan.resamples, confidence=plan.confidence
                ),
            }
    rows = family_results(plan.families, tasks, plan.left.repeats)
    return {
        **result,
        "status": "development_only",
        "families": rows,
        "comparison": family_bootstrap(
            rows, seed=plan.seed, resamples=plan.resamples, confidence=plan.confidence
        ),
    }


def family_results(mapping, tasks, repeats):
    families = {}
    for key, family in sorted(mapping.items()):
        row = families.setdefault(
            family,
            {"family": family, "samples": 0, "left_passes": 0, "right_passes": 0, "tasks": []},
        )
        row["tasks"].append(key)
        row["samples"] += repeats
        row["left_passes"] += tasks[0][key]["passes"]
        row["right_passes"] += tasks[1][key]["passes"]
    return list(families.values())


def capture_holdout_run(ledger, run):
    created = ledger.db.execute(
        "SELECT e.digest FROM events e JOIN blobs b ON e.payload=b.digest "
        "WHERE json_extract(CAST(b.content AS TEXT), '$.kind')='run_created' "
        "AND json_extract(CAST(b.content AS TEXT), '$.run_id')=?",
        (run,),
    ).fetchall()
    if len(created) != 1:
        raise StateError("Cannot bind the holdout run creation event")
    return HoldoutComparisonRun(
        run_id=run,
        creation_event_digest=created[0]["digest"],
        execution_context_digest=identity(ledger.context(run)),
    )


def verified_comparison_reports(plan, left_ledger, left_run, right_ledger, right_run):
    """Read each protocol-bound, verified summary inside its ledger snapshot."""
    bound = getattr(plan, "holdout_runs", None) or (None, None)
    return [
        verified_run_report(protocol, book, run, holdout_run=holdout)
        for protocol, book, run, holdout in zip(
            (plan.left, plan.right),
            (left_ledger, right_ledger),
            (left_run, right_run),
            bound,
            strict=True,
        )
    ]


def verified_run_report(protocol, ledger, run, *, holdout_run=None):
    """Bind one verified summary to its expected protocol in a single snapshot."""
    ledger.db.execute("BEGIN")
    try:
        if holdout_run is not None and capture_holdout_run(ledger, run) != holdout_run:
            raise StateError("Recorded run differs from the frozen holdout run identity")
        if ledger.protocol(run).digest != protocol.digest:
            raise StateError("Run does not match its frozen analysis protocol")
        report = ledger.summary(run)
        ledger.db.execute("COMMIT")
    except BaseException:
        ledger.db.execute("ROLLBACK")
        raise
    return report
