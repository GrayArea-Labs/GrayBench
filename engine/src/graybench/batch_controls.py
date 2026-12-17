"""Verify frozen before and after judge controls and derive a development batch score."""

from collections import Counter

from graybench.batch_metadata import read_batch_metadata
from graybench.batch_results import BatchImportedResults, completed_batch_import
from graybench.campaign_sentinel import (
    CHECKPOINTED_METHODS,
    SENTINEL_CLAIMED,
    SentinelCaseClaim,
    SentinelCheckpointReceipt,
    _roster,
    evaluate_sentinel_receipt,
    outcomes_passed,
    phase_binding,
    plan_from_context,
    prepare_sentinel,
    sentinel_host,
    sentinel_worker_lock,
    unresolved_control,
    verified_case_claim,
    verified_checkpoint_receipt,
)
from graybench.campaign_setup import validate_host
from graybench.contracts import reject_model_credential
from graybench.identity import canonical
from graybench.ledger import StateError, now
from graybench.native_cohort import verified_native_cohort
from graybench.protected_campaign import ProtectedCampaignSetup
from graybench.provenance import source_manifest
from graybench.qhe_population import extended_score

SCORED_OUTCOMES = frozenset({"pass", "fail", "candidate_error", "timeout"})


class BatchControlProgress:
    """The same ordered control checks are used at execution and during ledger replay."""

    def __init__(self, registration):
        self.protocol = registration.protocol.evaluation
        self.run_id = registration.roster.run_id
        self.context = registration.control_context
        self.plan = plan_from_context(self.protocol, self.context)
        if self.plan is None or self.plan.method not in CHECKPOINTED_METHODS:
            raise StateError("Batch scoring requires checkpointed pass and fail controls")
        if self.protocol.ibm_snapshot_digest is not None:
            setup = self.context["setup"]
            self.protocol.verified_task_conditions(setup)
            verified_native_cohort(self.protocol, setup, self.protocol.digest)
        reject_model_credential(self.protocol.model, self.context, "batch control context")
        self.host_digest = sentinel_host(self.protocol, self.context)
        self.outcomes = {"before": [], "after": []}
        self.unresolved = set()

    def binding(self, phase):
        return phase_binding(self.plan, self.run_id, phase, self.host_digest)

    def state(self, phase):
        if phase in self.unresolved:
            return "unresolved"
        outcomes = self.outcomes[phase]
        if not outcomes:
            return "pending"
        if len(outcomes) != len(self.plan.cases):
            return "in_progress"
        return "passed" if outcomes_passed(self.plan, outcomes) else "failed"

    def require_before(self):
        if self.state("before") != "passed":
            raise StateError("Batch dispatch requires every before control to pass")

    def _require_next_case(self, phase, index):
        if index != len(self.outcomes[phase]):
            raise StateError("Batch controls must follow their frozen order")
        if phase == "after":
            self.require_before()

    def claim(self, phase, index, value):
        self._require_next_case(phase, index)
        if phase in self.unresolved:
            raise StateError("An unresolved batch control already claims this phase")
        verified_case_claim(self.plan, self.binding(phase), index, value)
        self.unresolved.add(phase)

    def record(self, phase, index, value):
        self._require_next_case(phase, index)
        if self.plan.method == SENTINEL_CLAIMED and phase not in self.unresolved:
            raise StateError("Batch control receipt lacks its prior case claim")
        step = verified_checkpoint_receipt(self.plan, self.binding(phase), index, value)
        reject_model_credential(self.protocol.model, value, "batch control evidence")
        self.unresolved.discard(phase)
        self.outcomes[phase].append(step.receipt.outcome)


def read_batch_controls(journal, registration):
    progress = BatchControlProgress(registration)
    query = (
        "SELECT phase,case_index,content,1 AS recorded "
        "FROM batch_control_receipts WHERE run_id=:run"
    )
    if progress.plan.method == SENTINEL_CLAIMED:
        query += (
            " UNION ALL SELECT phase,case_index,content,0 "
            "FROM batch_control_claims WHERE run_id=:run"
        )
    rows = journal.ledger.db.execute(
        f"SELECT * FROM ({query}) ORDER BY phase DESC,case_index,recorded",
        {"run": registration.roster.run_id},
    )
    for row in rows:
        step = progress.record if row["recorded"] else progress.claim
        step(row["phase"], row["case_index"], journal.ledger.blob(row["content"]))
    return progress


def require_batch_dispatch(journal, registration):
    if registration.control_context is not None:
        journal.ledger.verify()
        read_batch_controls(journal, registration).require_before()
        validate_host(registration.control_context)


def _completed_judgments(journal, registration):
    ledger = journal.ledger
    run_id = registration.roster.run_id
    imported_row = ledger.db.execute(
        "SELECT content FROM batch_result_imports WHERE run_id=?", (run_id,)
    ).fetchone()
    if imported_row is None:
        return None
    imported = BatchImportedResults.model_validate_json(canonical(ledger.blob(imported_row[0])))
    expected = {slot.item.key for shard in imported.shards for slot in shard.items}
    judgments = dict(
        ledger.db.execute(
            "SELECT item_key,outcome FROM batch_judgment_steps WHERE run_id=? AND stage='recorded'",
            (run_id,),
        )
    )
    if judgments.keys() != expected or not set(judgments.values()) <= SCORED_OUTCOMES:
        return None
    try:
        current = completed_batch_import(
            registration,
            (journal.results(run_id, shard.index) for shard in registration.roster.shards),
        )
    except ValueError:
        return None
    return judgments if current == imported else None


class BatchControls:
    """Run each predeclared control once per phase, checkpointing between invocations."""

    def __init__(self, journal, run_id, setup, controls, cache, *, docker="docker"):
        self.journal = journal
        self.ledger = journal.ledger
        self.registration = journal._registration(run_id)
        self.run_id = run_id
        self.controls = tuple(controls)
        progress = BatchControlProgress(self.registration)
        self.context = progress.context
        if canonical(self.context["setup"]) != canonical(setup.model_dump(mode="json")):
            raise StateError("Batch control setup differs from frozen context")
        if _roster(self.controls) != progress.plan.cases:
            raise StateError("Batch controls differ from the frozen roster")
        validate_host(self.context)
        tasks = setup.tasks if isinstance(setup, ProtectedCampaignSetup) else setup.tasks(cache)
        binding, self.evaluate = prepare_sentinel(setup, tasks, cache, docker=docker)
        if binding["judges"] != progress.plan.judges:
            raise StateError("Batch controls use a different judge")

    def step(self, phase):
        if phase not in {"before", "after"}:
            raise StateError("Unknown batch control phase")
        with sentinel_worker_lock(self.ledger) as acquired:
            if not acquired:
                return {"state": "stopped", "reason": "sentinel_phase_busy"}
            return self._check_one(phase)

    def _check_one(self, phase):
        validate_host(self.context)
        with self.ledger.transaction():
            self.ledger.verify()
            progress = read_batch_controls(self.journal, self.registration)
            state = progress.state(phase)
            index = len(progress.outcomes[phase])
            if state in {"passed", "failed"}:
                return {"state": state, "completed_controls": index}
            if state == "unresolved":
                return unresolved_control(index)
            if (
                phase == "after"
                and state == "pending"
                and (
                    progress.state("before") != "passed"
                    or _completed_judgments(self.journal, self.registration) is None
                )
            ):
                raise StateError("After controls require all planned judgments and before controls")
            if progress.plan.method == SENTINEL_CLAIMED:
                claim = SentinelCaseClaim(**progress.binding(phase), case_index=index)
                value = claim.model_dump(mode="json")
                progress.claim(phase, index, value)
                content = self.ledger._blob(value)
                self.ledger.db.execute(
                    "INSERT INTO batch_control_claims VALUES (?,?,?,?,?)",
                    (self.run_id, phase, index, content, now()),
                )
                self.ledger._event(
                    "batch_control_claimed",
                    run_id=self.run_id,
                    phase=phase,
                    case_index=index,
                    content=content,
                )
        receipt = evaluate_sentinel_receipt(
            progress.protocol,
            progress.plan,
            self.evaluate,
            self.controls[index],
            index,
        )
        validate_host(self.context)
        step = SentinelCheckpointReceipt(
            **progress.binding(phase), case_index=index, receipt=receipt
        ).model_dump(mode="json")
        with self.ledger.transaction():
            # In v4 admission is checked at the claim and late conflicts block scoring.
            if (
                progress.plan.method != SENTINEL_CLAIMED
                and phase == "after"
                and index == 0
                and (_completed_judgments(self.journal, self.registration) is None)
            ):
                raise StateError("After controls require all planned judgments and before controls")
            progress.record(phase, index, step)
            content = self.ledger._blob(step)
            self.ledger.db.execute(
                "INSERT INTO batch_control_receipts VALUES (?,?,?,?,?)",
                (self.run_id, phase, index, content, now()),
            )
            self.ledger._event(
                "batch_control_receipt",
                run_id=self.run_id,
                phase=phase,
                case_index=index,
                content=content,
            )
        return {"state": progress.state(phase), "completed_controls": index + 1}


def batch_score(journal, run_id):
    """Rebuild a guarded development score from one read-only ledger snapshot."""
    db = journal.ledger.db
    if db.in_transaction:
        return _score_snapshot(journal, run_id)
    db.execute("BEGIN")
    try:
        report = _score_snapshot(journal, run_id)
        db.execute("COMMIT")
        return report
    except BaseException:
        db.execute("ROLLBACK")
        raise


def _score_snapshot(journal, run_id):
    integrity = journal.ledger.verify()
    registration = journal._registration(run_id)
    protocol = registration.protocol.evaluation
    report = {
        "run_id": run_id,
        "chain_head": integrity["chain_head"],
        "registration_digest": registration.digest,
        "protocol_digest": registration.protocol.digest,
        "roster_digest": registration.roster.digest,
        "model": protocol.model.model,
        "track": protocol.track,
        "batch_route": registration.protocol.generation.route,
        "planned": len(protocol.task_keys) * protocol.repeats,
        "score_status": "unscored",
        "pass_at_1": None,
        "publication_eligible": False,
    }
    if protocol.ibm_snapshot_digest is not None:
        report["ibm_snapshot_digest"] = protocol.ibm_snapshot_digest
    if protocol.extended_suite is not None:
        report["extended_qhe"] = extended_score(
            protocol.extended_suite, protocol.repeats, None
        )
    if registration.control_context is None:
        return {**report, "score_blockers": ["control_plan_missing"]}
    progress = read_batch_controls(journal, registration)
    states = {phase: progress.state(phase) for phase in ("before", "after")}
    blocked = [f"{phase}_controls_{state}" for phase, state in states.items() if state != "passed"]
    if protocol.analysis_digest != source_manifest()["digest"]:
        blocked.append("analysis_source_mismatch")
    if registration.protocol.generation.model_metadata_policy is not None:
        metadata = [
            {"shard": shard.index, **read_batch_metadata(journal, registration, shard.index)}
            for shard in registration.roster.shards
        ]
        report["provider_metadata"] = metadata
        report["metadata_verification_scope"] = "provider_reported_metadata"
        if any(info["state"] == "changed" for info in metadata):
            blocked.append("provider_model_metadata_changed")
        if any(info["state"] == "unresolved" for info in metadata):
            blocked.append("provider_model_metadata_unresolved")
    judgments = _completed_judgments(journal, registration)
    if judgments is None:
        blocked.append("batch_judgments_incomplete_or_unresolved")
    report.update(control_plan_digest=progress.plan.digest, controls=states, score_blockers=blocked)
    if not blocked:
        passes = Counter(
            item.task_key
            for shard in registration.roster.shards
            for item in shard.items
            if judgments[item.key] == "pass"
        )
        report.update(
            score_status="development_only",
            pass_at_1=sum(outcome == "pass" for outcome in judgments.values()) / len(judgments),
            per_task=[
                {"task_key": key, "passes": passes[key], "samples": protocol.repeats}
                for key in protocol.task_keys
            ],
        )
        if protocol.extended_suite is not None:
            report["extended_qhe"] = extended_score(
                protocol.extended_suite, protocol.repeats, passes
            )
    return report
