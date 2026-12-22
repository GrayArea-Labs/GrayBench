"""Detached approval of the exact screened and sandbox-qualified private cohort."""

from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from graybench.bundle_signature import read_regular_file
from graybench.contracts import Contract
from graybench.holdout import DeclaredText, _label
from graybench.holdout_preflight import PreparedHoldoutPreflight, verify_holdout_preflight
from graybench.holdout_review import (
    AnyHoldoutReviewTarget,
    HoldoutPairReviewNotes,
    HoldoutReviewNotes,
    check_holdout_notes,
)
from graybench.signed_admission_reviews import (
    MAX_NOTES_BYTES,
    MAX_TARGET_BYTES,
    Decision,
    Digest,
    Principal,
    load_canonical_record,
    verify_review_signatures,
)

NAMESPACE = "graybench-holdout-admission-v1@github.com"


class HoldoutAdmissionTarget(Contract):
    method: Literal["holdout-admission-target-v1"] = "holdout-admission-target-v1"
    screen: AnyHoldoutReviewTarget
    preflight_plan_digest: Digest
    qualification_evidence_sha256: Digest
    qualification_chain_head: Digest
    planned_controls: int = Field(ge=6)


class HoldoutAdmissionStatement(Contract):
    method: Literal["holdout-admission-statement-v1"] = "holdout-admission-statement-v1"
    target_digest: Digest
    principal: Principal
    decision: Decision
    review_sha256: Digest


class HoldoutAdmissionNotes(HoldoutReviewNotes):
    oracle_assessment: DeclaredText


class HoldoutAdmissionPairNotes(HoldoutPairReviewNotes):
    oracle_assessment: DeclaredText


def load_holdout_admission_target(path: Path) -> HoldoutAdmissionTarget:
    target, _ = load_canonical_record(
        HoldoutAdmissionTarget, path, MAX_TARGET_BYTES, "Holdout admission target"
    )
    return target


def make_holdout_admission_target(
    screen: AnyHoldoutReviewTarget, prepared: PreparedHoldoutPreflight, evidence: Path
) -> HoldoutAdmissionTarget:
    if prepared.plan.review_target_digest != screen.digest:
        raise ValueError("Holdout preflight belongs to a different screening target")
    result = verify_holdout_preflight(prepared.plan, prepared.controls, evidence)
    if result["state"] != "passed":
        raise ValueError("Admission requires complete passing holdout qualification evidence")
    return HoldoutAdmissionTarget(
        screen=screen,
        preflight_plan_digest=prepared.plan.digest,
        qualification_evidence_sha256=result["evidence_sha256"],
        qualification_chain_head=result["evidence_chain_head"],
        planned_controls=result["planned_controls"],
    )


def make_holdout_admission_statement(target, principal, decision, notes):
    raw = read_regular_file(notes, limit=MAX_NOTES_BYTES, label="Holdout admission notes")
    statement = HoldoutAdmissionStatement(
        target_digest=target.digest,
        principal=principal,
        decision=decision,
        review_sha256=sha256(raw).hexdigest(),
    )
    check_holdout_notes(
        target.screen,
        statement.decision,
        raw,
        notes_type=HoldoutAdmissionNotes,
        pair_notes_type=HoldoutAdmissionPairNotes,
    )
    return statement


def verify_holdout_admission(target, screen, prepared, evidence, policy, inputs, *, verify_at=None):
    rebound = make_holdout_admission_target(screen, prepared, evidence)
    if rebound != target:
        raise ValueError("Holdout admission target differs from the replayed qualification")
    authors = frozenset(_label(family.author) for family in prepared.split.families)

    def check_notes(statement, raw):
        if _label(statement.principal) in authors:
            raise ValueError("Holdout reviewer must be distinct from every declared author")
        check_holdout_notes(
            target.screen,
            statement.decision,
            raw,
            notes_type=HoldoutAdmissionNotes,
            pair_notes_type=HoldoutAdmissionPairNotes,
        )

    checks = verify_review_signatures(
        target.digest,
        policy,
        inputs,
        statement_type=HoldoutAdmissionStatement,
        namespace=NAMESPACE,
        target_label="holdout admission target",
        verify_at=verify_at,
        check_notes=check_notes,
    )
    status = {
        "two_approval_signatures_verified": "admitted",
        "rejection_recorded": "rejection_recorded",
        "awaiting_approvals": "awaiting_approvals",
    }[checks["review_status"]]
    return {
        **checks,
        "status": status,
        "target_digest": target.digest,
        "preflight_plan_digest": target.preflight_plan_digest,
        "qualification_evidence_sha256": target.qualification_evidence_sha256,
        "allowed_signers_sha256": checks["reviews"][0]["allowed_signers_sha256"],
        "publication_eligible": False,
        "provider_requests": 0,
    }
