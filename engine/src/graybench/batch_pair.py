"""Commit a matched batch plan before dispatch and compare verified output bundles."""

import re
import sqlite3
from contextlib import ExitStack, closing
from datetime import datetime
from typing import Literal

from graybench.batch_comparison import BatchComparisonPlan, make_batch_comparison
from graybench.batch_controls import BatchControlProgress, batch_score
from graybench.batch_journal import BatchJournal
from graybench.campaign_sentinel import Digest
from graybench.comparison import family_bootstrap
from graybench.contracts import BATCH_MODEL_METADATA, Contract
from graybench.identity import identity
from graybench.ledger import Ledger, StateError, now
from graybench.ledger_bundle import verified_ledger_bundle_snapshot


class BatchPairPlan(Contract):
    method: Literal["guarded-batch-pair-v2"] = "guarded-batch-pair-v2"
    comparison: BatchComparisonPlan
    left_registration: Digest
    right_registration: Digest
    control_roster: Digest
    host_contract: Digest


class BatchPairCommitment(Contract):
    plan_digest: Digest
    registration_digest: Digest
    side: Literal["left", "right"]


class BatchPairReadiness(Contract):
    plan_digest: Digest
    left_commitment: Digest
    right_commitment: Digest


def verify_pair_commitment(registration, value):
    commitment = BatchPairCommitment.model_validate(value)
    if (
        commitment.registration_digest != registration.digest
        or registration.control_context is None
        or registration.protocol.generation.model_metadata_policy != BATCH_MODEL_METADATA
    ):
        raise StateError("Batch pair commitment differs from its guarded registration")
    return commitment


def verify_pair_readiness(commitment, row_digest, value):
    ready = BatchPairReadiness.model_validate(value)
    own = ready.left_commitment if commitment.side == "left" else ready.right_commitment
    if (
        ready.plan_digest != commitment.plan_digest
        or ready.left_commitment == ready.right_commitment
        or own != row_digest
    ):
        raise StateError("Batch pair readiness differs from its prior commitment")
    return ready


def _compose_pair(left, right, tasks, **analysis):
    if left.peer_run_id != right.roster.run_id or right.peer_run_id != left.roster.run_id:
        raise StateError("Both batch registrations must name each other as their intended peer")
    if any(
        member.control_context is None
        or member.protocol.generation.model_metadata_policy != BATCH_MODEL_METADATA
        for member in (left, right)
    ):
        raise StateError("Both paired batches require frozen controls and model metadata checks")
    a, b = (BatchControlProgress(member) for member in (left, right))
    if a.plan.method != b.plan.method:
        raise StateError("Paired batches must use the same frozen control method")
    if a.plan.cases != b.plan.cases:
        raise StateError("Paired batches must use the same frozen control roster")
    if a.host_digest != b.host_digest:
        raise StateError("Paired batches must use the same frozen host contract")
    plan = make_batch_comparison(
        left.protocol,
        right.protocol,
        tasks,
        left_run_id=left.roster.run_id,
        right_run_id=right.roster.run_id,
        **analysis,
    )
    if plan.left_roster != left.roster or plan.right_roster != right.roster:
        raise StateError("Paired batch rosters differ from their frozen public requests")
    return BatchPairPlan(
        comparison=plan,
        left_registration=left.digest,
        right_registration=right.digest,
        control_roster=identity([case.model_dump(mode="json") for case in a.plan.cases]),
        host_contract=a.host_digest,
    )


def _first_dispatch(journal, run_id):
    return journal.ledger.db.execute(
        "SELECT MIN(at) FROM ("
        "SELECT recorded_at AS at FROM batch_job_steps WHERE stage='claimed' AND run_id=? "
        "UNION ALL SELECT created_at FROM batch_input_steps WHERE stage='claimed' AND run_id=?"
        ")",
        (run_id, run_id),
    ).fetchone()[0]


def make_batch_pair_plan(
    left,
    left_run,
    right,
    right_run,
    tasks,
    *,
    seed,
    configuration_comparison,
    resamples=10_000,
    confidence=0.95,
):
    journals, runs = (left, right), (left_run, right_run)
    for journal, run in zip(journals, runs, strict=True):
        journal.ledger.verify()
        if _first_dispatch(journal, run) is not None:
            raise StateError("Freeze the batch pair before either run claims dispatch")
    return _compose_pair(
        left._registration(left_run),
        right._registration(right_run),
        tasks,
        seed=seed,
        configuration_comparison=configuration_comparison,
        resamples=resamples,
        confidence=confidence,
    )


def _bound_members(plan, left, right, tasks):
    a = left._registration(plan.comparison.left_roster.run_id)
    b = right._registration(plan.comparison.right_roster.run_id)
    evaluation = plan.comparison.evaluation
    rebuilt = _compose_pair(
        a,
        b,
        tasks,
        seed=evaluation.seed,
        resamples=evaluation.resamples,
        confidence=evaluation.confidence,
        configuration_comparison=evaluation.configuration_comparison,
    )
    if rebuilt != plan:
        raise StateError("Batch pair differs from its frozen registrations and analysis")
    return ((left, a, "left"), (right, b, "right"))


def _commitment_row(journal, run_id):
    return journal.ledger.db.execute(
        "SELECT * FROM batch_pair_commitments WHERE run_id=?", (run_id,)
    ).fetchone()


def _readiness(journal, run_id):
    row = journal.ledger.db.execute(
        "SELECT content FROM batch_pair_readiness WHERE run_id=?", (run_id,)
    ).fetchone()
    return journal.ledger.blob(row["content"]) if row is not None else None


def require_batch_pair_ready(journal, registration):
    run = registration.roster.run_id
    row = _commitment_row(journal, run)
    if row is None and registration.peer_run_id is None:
        return
    ready = _readiness(journal, run)
    if row is None or ready is None:
        raise StateError("Paired dispatch requires both batch pair commitments")
    commitment = verify_pair_commitment(registration, journal.ledger.blob(row["content"]))
    verify_pair_readiness(commitment, identity(dict(row)), ready)


def _commitment(plan, registration, side):
    return BatchPairCommitment(
        plan_digest=plan.digest, registration_digest=registration.digest, side=side
    )


def _check_commitment(plan, journal, registration, side, *, required):
    run = registration.roster.run_id
    row = _commitment_row(journal, run)
    if row is not None:
        current = verify_pair_commitment(registration, journal.ledger.blob(row["content"]))
        if current != _commitment(plan, registration, side):
            raise StateError("Batch run already committed to different comparison evidence")
        return row
    if required or _first_dispatch(journal, run) is not None:
        raise StateError("Batch pair requires a matched commitment before dispatch")
    return None


def commit_batch_pair(plan, left, right, *, tasks):
    """Serialize competing plans and enable dispatch only after both commits are durable."""
    with ExitStack() as locks:
        for path in sorted({left.ledger.path, right.ledger.path}):
            lock_path = path.with_name(path.name + ".batch-pair-lock")
            db = locks.enter_context(closing(sqlite3.connect(lock_path, timeout=30)))
            db.execute("BEGIN IMMEDIATE")
        _commit_and_enable(plan, left, right, tasks)
    return {"plan_digest": plan.digest, "state": "committed"}


def _commit_and_enable(plan, left, right, tasks):
    for journal in (left, right):
        journal.ledger.verify()
    members = _bound_members(plan, left, right, tasks)
    for journal, registration, side in members:
        _check_commitment(plan, journal, registration, side, required=False)
    for journal, registration, side in members:
        ledger = journal.ledger
        with ledger.transaction():
            if _check_commitment(plan, journal, registration, side, required=False) is not None:
                continue
            run = registration.roster.run_id
            content = ledger._blob(_commitment(plan, registration, side).model_dump(mode="json"))
            ledger.db.execute(
                "INSERT INTO batch_pair_commitments VALUES (?,?,?)", (run, content, now())
            )
            ledger._event("batch_pair_committed", run_id=run, content=content)
    left_commitment, right_commitment = (
        identity(dict(_check_commitment(plan, *member, required=True))) for member in members
    )
    ready = BatchPairReadiness(
        plan_digest=plan.digest, left_commitment=left_commitment, right_commitment=right_commitment
    ).model_dump(mode="json")
    for journal, registration, _side in members:
        ledger, run = journal.ledger, registration.roster.run_id
        with ledger.transaction():
            prior = _readiness(journal, run)
            if prior is None:
                content = ledger._blob(ready)
                ledger.db.execute("INSERT INTO batch_pair_readiness VALUES (?,?)", (run, content))
                ledger._event("batch_pair_ready", run_id=run, content=content)
            elif prior != ready:
                raise StateError("Batch pair readiness differs from its two commitments")


def compare_batch_bundles(
    plan, left_path, left_anchor, right_path, right_anchor, *, tasks=None, load_tasks=None
):
    """Compare the two fully bound archives from read-only snapshots."""
    paths, anchors = (left_path, right_path), (left_anchor, right_anchor)
    if any(
        type(anchor) is not str or re.fullmatch(r"[0-9a-f]{64}", anchor) is None
        for anchor in anchors
    ):
        raise ValueError("Batch comparison requires both bundle manifest external anchors")
    if (tasks is None) == (load_tasks is None):
        raise ValueError("Specify either the frozen tasks or a task loader")
    with ExitStack() as resources:
        journals, verified = [], []
        for path, anchor in zip(paths, anchors, strict=True):
            database, evidence = resources.enter_context(
                verified_ledger_bundle_snapshot(path, expected_manifest_digest=anchor)
            )
            ledger = resources.enter_context(closing(Ledger(database, readonly=True)))
            ledger.db.execute("BEGIN")
            journals.append(BatchJournal(ledger))
            verified.append(evidence)
        if load_tasks is not None:
            tasks = load_tasks(journals[0].ledger)
        members = _bound_members(plan, *journals, tasks)
        reports, rows, claims, job_ids = [], [], [], set()
        for (journal, registration, side), anchor, evidence in zip(
            members, anchors, verified, strict=True
        ):
            run = registration.roster.run_id
            report = batch_score(journal, run)
            if report["chain_head"] != evidence["chain_head"]:
                raise StateError("Batch bundle ledger changed after archive verification")
            rows.append(_check_commitment(plan, journal, registration, side, required=True))
            if first := _first_dispatch(journal, run):
                claims.append(datetime.fromisoformat(first))
            jobs = {
                (registration.protocol.evaluation.model.base_url, row["provider_job_id"])
                for row in journal.ledger.db.execute(
                    "SELECT provider_job_id FROM batch_job_steps "
                    "WHERE stage='accepted' AND run_id=?",
                    (run,),
                )
            }
            if job_ids & jobs:
                raise StateError("Paired batches cannot share a provider job")
            job_ids.update(jobs)
            reports.append({**report, "side": side, "manifest_sha256": anchor})
        if claims and max(datetime.fromisoformat(row["recorded_at"]) for row in rows) >= min(
            claims
        ):
            raise StateError("Both batch commitments must precede the earliest dispatch")
        readiness = BatchPairReadiness(
            plan_digest=plan.digest,
            left_commitment=identity(dict(rows[0])),
            right_commitment=identity(dict(rows[1])),
        ).model_dump(mode="json")
        for journal, registration, _side in members:
            if _readiness(journal, registration.roster.run_id) != readiness:
                raise StateError("Both batch archives must attest to the same committed pair")
    return _comparison_report(plan, reports)


def _comparison_report(plan, reports):
    evaluation = plan.comparison.evaluation
    result = {
        "plan_digest": plan.digest,
        "runs": reports,
        "publication_eligible": False,
        "preregistration": "ledger_commitments_without_external_timestamp",
        "uncertainty_scope": "paired family resampling conditional on observed outcomes",
        "fixed_task_generation": {
            "interval": None,
            "interval_unavailable_reason": "batch_answer_independence_unverified",
        },
    }
    if any(report["score_status"] != "development_only" for report in reports):
        for report in reports:
            report["pass_at_1"] = None
            report.pop("per_task", None)
        return {**result, "status": "unscored", "comparison": None}

    side_tasks = [{row["task_key"]: row for row in report["per_task"]} for report in reports]
    families = {}
    for key, family in sorted(evaluation.families.items()):
        row = families.setdefault(
            family,
            {"family": family, "samples": 0, "left_passes": 0, "right_passes": 0, "tasks": []},
        )
        row["tasks"].append(key)
        row["samples"] += evaluation.left.repeats
        row["left_passes"] += side_tasks[0][key]["passes"]
        row["right_passes"] += side_tasks[1][key]["passes"]
    rows = list(families.values())
    return {
        **result,
        "status": "development_only",
        "families": rows,
        "comparison": family_bootstrap(
            rows,
            seed=evaluation.seed,
            resamples=evaluation.resamples,
            confidence=evaluation.confidence,
        ),
    }
