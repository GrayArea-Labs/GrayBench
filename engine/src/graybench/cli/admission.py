"""Task admission inventories, control audits and signed reviews."""

import hashlib
from pathlib import Path

from graybench.admission_bundle import verify_admission_bundle
from graybench.identity import canonical
from graybench.signed_admission_reviews import (
    load_review_target,
    make_review_statement,
    make_review_target,
    verify_admission_reviews,
)
from graybench.task_admission import (
    AdmissionInventory,
    admission_blockers,
    audit_control_coverage,
    build_pending_inventory,
    refresh_finding_registry,
)


def register(commands):
    admission = commands.add_parser(
        "admission-inventory", help="Write all 302 pinned task cards as pending review"
    )
    admission.add_argument("cache", type=Path)
    admission.add_argument("output", type=Path)
    admission_refresh = commands.add_parser(
        "admission-refresh-findings",
        help="Carry historical task reviews into the current frozen finding registry",
    )
    admission_refresh.add_argument("inventory", type=Path)
    admission_refresh.add_argument("cache", type=Path)
    admission_refresh.add_argument("output", type=Path)
    admission_controls = commands.add_parser(
        "admission-control-audit", help="Join locally checked oracle controls to all task cards"
    )
    admission_controls.add_argument("inventory", type=Path)
    admission_controls.add_argument("cache", type=Path)
    admission_controls.add_argument("output", type=Path)
    admission_controls.add_argument("review_logs", type=Path, nargs="+")
    admission_bundle = commands.add_parser(
        "admission-bundle-verify",
        help="Verify exact committed local-control evidence and recompute its audit",
    )
    admission_bundle.add_argument("bundle", type=Path)
    admission_bundle.add_argument("cache", type=Path)
    admission_target = commands.add_parser(
        "admission-review-target", help="Freeze exact admission evidence for selected tasks"
    )
    for argument in ("bundle", "cache", "output"):
        admission_target.add_argument(argument, type=Path)
    admission_target.add_argument("--task", action="append", required=True)
    admission_target.add_argument("--oracle-roster", type=Path)
    admission_statement = commands.add_parser(
        "admission-review-statement", help="Prepare an unsigned assessment for external signing"
    )
    admission_statement.add_argument("target", type=Path)
    admission_statement.add_argument("principal")
    admission_statement.add_argument("decision", choices=("approve", "reject"))
    admission_statement.add_argument("notes", type=Path)
    admission_statement.add_argument("output", type=Path)
    admission_verify = commands.add_parser(
        "admission-review-verify", help="Verify signed assessments against the exact task evidence"
    )
    for argument in ("target", "bundle", "cache", "allowed_signers"):
        admission_verify.add_argument(argument, type=Path)
    admission_verify.add_argument(
        "--review",
        nargs=3,
        type=Path,
        action="append",
        required=True,
        metavar=("STATEMENT", "NOTES", "SIGNATURE"),
    )
    admission_verify.add_argument("--oracle-roster", type=Path)
    admission_verify.add_argument("--verify-at", help="Operator-selected UTC time YYYYMMDDHHMMSSZ")


def _cmd_admission_inventory(args, parser):
    admission_inventory = build_pending_inventory(args.cache)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(admission_inventory.model_dump_json(indent=2) + "\n")
    result = {
        "inventory_digest": admission_inventory.digest,
        "task_count": len(admission_inventory.cards),
        "pending_cards": sum(bool(admission_blockers(card)) for card in admission_inventory.cards),
        "external_service_cards": sum(card.external_service for card in admission_inventory.cards),
        "publication_eligible": admission_inventory.publication_eligible,
        "output": str(args.output),
    }
    return result


def _cmd_admission_refresh_findings(args, parser):
    historical = AdmissionInventory.model_validate_json(args.inventory.read_bytes())
    refreshed = refresh_finding_registry(historical, args.cache)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(refreshed.model_dump_json(indent=2) + "\n")
    result = {
        "source_inventory_digest": historical.digest,
        "inventory_digest": refreshed.digest,
        "new_finding_card_count": sum(
            old.known_findings != new.known_findings
            for old, new in zip(historical.cards, refreshed.cards, strict=True)
        ),
        "publication_eligible": refreshed.publication_eligible,
        "output": str(args.output),
    }
    return result


def _cmd_admission_control_audit(args, parser):
    inventory_record = AdmissionInventory.model_validate_json(args.inventory.read_bytes())
    report = audit_control_coverage(inventory_record, args.cache, tuple(args.review_logs))
    payload = canonical(report)
    with args.output.open("xb") as output:
        output.write(payload)
    result = {
        "report_digest": hashlib.sha256(payload).hexdigest(),
        "covered_task_count": report["covered_task_count"],
        "uncovered_task_count": report["uncovered_task_count"],
        "control_count": report["control_count"],
        "declared_frozen_judge_control_count": report["declared_frozen_judge_control_count"],
        "unexpected_outcome_count": report["unexpected_outcome_count"],
        "false_pass_count": report["false_pass_count"],
        "false_rejection_count": report["false_rejection_count"],
        "other_mismatch_count": report["other_mismatch_count"],
        "publication_eligible": False,
        "output": str(args.output),
    }
    return result


def _cmd_admission_bundle_verify(args, parser):
    result = verify_admission_bundle(args.bundle, args.cache)
    return result


def _cmd_admission_review_target(args, parser):
    target, result = make_review_target(
        args.bundle, args.cache, args.task, oracle_roster=args.oracle_roster
    )
    with args.output.open("xb") as stream:
        stream.write(canonical(target.model_dump(mode="json")))
    return result


def _cmd_admission_review_statement(args, parser):
    target = load_review_target(args.target)
    statement = make_review_statement(target, args.principal, args.decision, args.notes)
    with args.output.open("xb") as stream:
        stream.write(canonical(statement.model_dump(mode="json")))
    result = statement.model_dump(mode="json")
    return result


def _cmd_admission_review_verify(args, parser):
    result = verify_admission_reviews(
        load_review_target(args.target),
        args.bundle,
        args.cache,
        args.allowed_signers,
        args.review,
        oracle_roster=args.oracle_roster,
        verify_at=args.verify_at,
    )
    return result


HANDLERS = {
    "admission-inventory": _cmd_admission_inventory,
    "admission-refresh-findings": _cmd_admission_refresh_findings,
    "admission-control-audit": _cmd_admission_control_audit,
    "admission-bundle-verify": _cmd_admission_bundle_verify,
    "admission-review-target": _cmd_admission_review_target,
    "admission-review-statement": _cmd_admission_review_statement,
    "admission-review-verify": _cmd_admission_review_verify,
}
