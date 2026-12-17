"""Verify the manifests and task evidence links in a consolidated GrayBench review handoff."""

import argparse
import hashlib
import io
import json
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

MANIFEST = "MANIFEST.json"
LEGACY_HANDOFF = "graybench_consolidated_private_review_v1"
VALUE_HANDOFF = "graybench_consolidated_private_review_v2"
PARTS = {
    "review": "packets/GrayBench-private-Protected-review-05ebc74.zip",
    "references": "packets/GrayBench-private-Protected-V3-reference-supplement.zip",
    "task63": "packets/GrayBench-private-BB84-Task63-review-supplement.zip",
    "recipes": "packets/GrayBench-private-Protected-clause-review-supplement.zip",
    "task9": "packets/GrayBench-private-Task9-cross-track-review.zip",
    "values": "packets/GrayBench-private-current-value-review-16-cards.zip",
}
NOTE_FILES = {
    "review": ("task82-unsigned-notes.json", "targets/task-82-artifact.json"),
    "task63": ("notes.json", "target.json"),
    "recipes": ("notes.json", "target.json"),
    "task9": ("notes.json", "target.json"),
    "values": ("initial-review/notes.json", "initial-review/target.json"),
}
RECEIPTS = {
    "review": "protected-qpy-v3-review-handoff-2026-12-08.json",
    "references": "protected-v3-full-reference-packet-2026-12-08.json",
    "task63": "protected-task63-current-review-2026-12-08.json",
    "recipes": "protected-current-recipe-review-expansion-2026-12-08.json",
    "task9": "task9-native-protected-known-finding-2026-12-08.json",
    "values": "current-value-review-16-cards-2026-12-08.json",
}


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def contents(archive, name):
    return json.loads(archive.read(name))


def verify_files(archive):
    manifest = contents(archive, MANIFEST)
    names = archive.namelist()
    require(len(names) == len(set(names)), "Duplicate archive member")
    require(
        set(names) == set(manifest["files"]) | {MANIFEST},
        "Archive roster differs from its manifest",
    )
    for name, record in manifest["files"].items():
        path = PurePosixPath(name)
        require(
            not path.is_absolute()
            and ".." not in path.parts
            and "\\" not in name
            and name == path.as_posix(),
            "Unsafe archive member path",
        )
        require(archive.getinfo(name).file_size == record["bytes"], "Archive member size differs")
        with archive.open(name) as member:
            require(
                hashlib.file_digest(member, "sha256").hexdigest() == record["sha256"],
                f"Archive member hash differs: {name}",
            )
    return manifest


def assemble_index(parts, receipts):
    base = parts["review"]
    source = contents(base, MANIFEST)["engine_source_digest"]
    coverage_raw = base.read("packet/coverage.json")
    coverage = json.loads(coverage_raw)
    inventory_raw = base.read("packet/inventory.json")
    inventory = json.loads(inventory_raw)
    bound_manifest = digest(base.read("packet/manifest.json"))
    audit_sha = digest(base.read("packet/audit.json"))
    require(
        source == coverage["engine_source_digest"] == inventory["source_digest"],
        "Packet source identity differs",
    )
    require(
        digest(coverage_raw) == receipts["review"]["coverage_sha256"],
        "Coverage differs from the published handoff",
    )
    cards = {card["source_key"]: card for card in inventory["cards"]}
    require(
        len(cards) == 302 and set(cards) == coverage["tasks"].keys(),
        "Coverage or inventory roster differs",
    )

    ref = parts["references"]
    ref_sha = digest(ref.read("reference-task-matrix.json"))
    ref_summary = contents(ref, "reference-summary.json")
    require(
        ref_sha
        == receipts["references"]["reference_matrix_sha256"]
        == ref_summary["task_matrix_sha256"],
        "Reference matrix hash differs",
    )
    reference = contents(ref, "reference-task-matrix.json")
    by_task = {}
    for suite, rows in reference.items():
        require(
            suite in ("normal", "hard") and len(rows) == 143,
            "Unexpected reference suite or roster size",
        )
        require(
            ref_summary["suites"][suite]["matched"] == 286,
            "Reference suite did not match its controls",
        )
        for key, row in rows.items():
            card = cards[key]
            bound = coverage["tasks"][key]
            require(
                not card["external_service"] and card["source_suite"] == suite,
                "References name an excluded task or a different suite",
            )
            require(
                row["source_task_digest"] == card["source_task_digest"]
                and row["judge_digest"] == card["protected_judge_digest"] == bound["judge_digest"]
                and row["public_task_digest"] == bound["protected_public_digest"],
                f"Reference or judge binding differs: {key}",
            )
            require(set(row["controls"]) == {"pass", "fail"}, "Reference control coverage differs")
            by_task[key] = {
                "task_card_digest": digest(canonical(card)),
                "judge_digest": row["judge_digest"],
                "reference_checkpoint_digests": {
                    expected: item["checkpoint_digest"]
                    for expected, item in row["controls"].items()
                },
                "structural_blockers": bound["structural_admission_blockers"],
                "draft_notes": [],
                "known_findings": card["known_findings"],
                "independent_assessments": len(card["reviews"]),
            }
    require(
        set(by_task) == {key for key, card in cards.items() if not card["external_service"]},
        "Reference matrix does not cover the exact offline roster",
    )

    clauses = {}
    finding_links = set()
    note_rows = 0
    for role, (notes_name, target_name) in NOTE_FILES.items():
        if role == "values" and role not in parts:
            continue
        archive = parts[role]
        raw = archive.read(notes_name)
        notes = json.loads(raw)
        target_raw = archive.read(target_name)
        target = json.loads(target_raw)
        evidence = notes["evidence"]
        if role == "values":
            published_notes = receipts[role]["notes_sha256"]
            prefix = "initial-review/packet/"
            roster_raw = base.read("packet/private-cases.json")
            require(
                archive.read(prefix + "inventory.json") == inventory_raw
                and archive.read(prefix + "coverage.json") == coverage_raw
                and archive.read(prefix + "private-cases.json") == roster_raw
                and evidence["oracle_case_roster_sha256"]
                == target["oracle_case_roster_sha256"]
                == digest(roster_raw),
                "Value review packet differs from the base inventory, coverage or private cases",
            )
            packet_manifest = digest(archive.read(prefix + "manifest.json"))
            packet_audit = digest(archive.read(prefix + "audit.json"))
            oracle_cases = {
                card["source_key"]: {case["case_id"]: case["digest"] for case in card["cases"]}
                for card in json.loads(roster_raw)["tasks"]
            }
            links = evidence
            selected = set(links["tasks"])
        else:
            published_notes = {
                "review": receipts["review"]["task82_requirement_notes_sha256"],
                "task63": receipts["task63"]["unsigned_notes_sha256"],
                "recipes": receipts["recipes"]["current_notes_sha256"],
                "task9": receipts["task9"]["review"]["unsigned_notes_sha256"],
            }[role]
            packet_manifest, packet_audit = bound_manifest, audit_sha
            oracle_cases = None
            links = evidence["requirements"]
            selected = set(evidence["task_keys"])
        require(
            digest(raw) == published_notes and notes["assessment"] == "",
            f"Review notes differ or contain an assessment: {role}",
        )
        require(
            digest(target_raw) == evidence["target_digest"]
            and target["bundle_manifest_sha256"] == packet_manifest
            and target["audit_sha256"] == packet_audit
            and target["inventory_source_digest"] == source
            and evidence["source_digest"] == source
            and evidence["coverage_sha256"] == digest(coverage_raw),
            f"Notes or target link to a different packet: {role}",
        )
        require(
            set(target["card_digests"]) == selected == set(links["tasks"]),
            "Review note selection differs",
        )
        for key in sorted(selected):
            card = by_task[key]
            require(
                target["card_digests"][key] == card["task_card_digest"],
                f"Review note uses another task-card revision: {key}",
            )
            ids = []
            for record in links["tasks"][key]:
                if oracle_cases is not None:
                    linked_cases = record["oracle_case_digests"]
                    require(
                        key in oracle_cases
                        and bool(linked_cases)
                        and linked_cases.items() <= oracle_cases[key].items(),
                        f"Value clause uses a different private case roster: {key}",
                    )
                clause = record["public_clause"]
                requirement = record["requirement_id"]
                role_key = key, requirement
                require(
                    clause in coverage["tasks"][key]["protected_public"]["prompt"],
                    f"Review clause is missing from its pinned public task: {key}",
                )
                require(
                    clauses.setdefault(role_key, clause) == clause, "Conflicting requirement text"
                )
                ids.append(requirement)
                note_rows += 1
            require(len(ids) == len(set(ids)), "Duplicate clause ID in a single note")
            for finding, record in links.get("finding_evidence", {}).get(key, {}).items():
                require(
                    finding == digest(record["finding"].encode())
                    and record["finding"] in card["known_findings"]
                    and set(record["requirement_ids"]) <= set(ids),
                    f"Known finding links are invalid: {key}",
                )
                finding_links.add((key, finding))
            card["draft_notes"].append(
                {
                    "archive": PARTS[role],
                    "target_digest": evidence["target_digest"],
                    "notes_sha256": digest(raw),
                    "requirements": ids,
                }
            )

    summary = {
        "engine_source_digest": source,
        "offline_cards": len(by_task),
        "excluded_external_service_tasks": len(cards) - len(by_task),
        "reference_controls": sum(
            len(row["reference_checkpoint_digests"]) for row in by_task.values()
        ),
        "cards_with_draft_notes": sum(bool(card["draft_notes"]) for card in by_task.values()),
        "note_requirement_rows": note_rows,
        "distinct_task_requirements": len(clauses),
        "cards_with_known_findings": sum(bool(card["known_findings"]) for card in by_task.values()),
        "known_findings_with_draft_links": len(finding_links),
        "independent_assessments": sum(
            card["independent_assessments"] for card in by_task.values()
        ),
        "publication_eligible": False,
    }
    priorities = sorted(
        by_task,
        key=lambda key: (
            not bool(by_task[key]["draft_notes"]),
            not bool(by_task[key]["known_findings"]),
            int(key.rsplit("/", 1)[-1]),
            key,
        ),
    )
    return {
        "schema": "graybench_protected_reviewer_worklist_v1",
        "summary": summary,
        "review_order": priorities,
        "tasks": by_task,
    }


def verify(path, expected_sha256):
    if expected_sha256:
        with path.open("rb") as blob:
            require(
                hashlib.file_digest(blob, "sha256").hexdigest() == expected_sha256,
                "Handoff differs from the published archive hash",
            )
    with ExitStack() as stack:
        bundle = stack.enter_context(ZipFile(path))
        manifest = verify_files(bundle)
        schema = manifest["schema"]
        require(schema in {LEGACY_HANDOFF, VALUE_HANDOFF}, "Unexpected handoff format")
        has_values = schema == VALUE_HANDOFF
        require(
            (PARTS["values"] in manifest["files"]) == has_values,
            "Handoff version differs from its value-review component",
        )
        parts = {}
        receipts = {}
        base_sha = manifest["files"][PARTS["review"]]["sha256"]
        for role, name in PARTS.items():
            if role == "values" and not has_values:
                continue
            raw = bundle.read(name)
            child = stack.enter_context(ZipFile(io.BytesIO(raw)))
            child_manifest = verify_files(child)
            receipts[role] = contents(bundle, "receipts/" + RECEIPTS[role])
            stamp = receipts[role]["private_archive" if role == "review" else "private_supplement"]
            require(
                stamp["sha256"] == digest(raw)
                and stamp["manifest_sha256"] == digest(child.read(MANIFEST)),
                f"Component differs from its evidence receipt: {role}",
            )
            if role != "review":
                parent_key = (
                    "review_packet_archive_sha256"
                    if role == "references"
                    else "required_private_review_archive_sha256"
                )
                require(
                    child_manifest[parent_key] == base_sha,
                    f"Supplement targets another review archive: {role}",
                )
            parts[role] = child
        worklist = assemble_index(parts, receipts)
        require(
            canonical(worklist) == bundle.read("review-worklist.json"),
            "Worklist differs from the sealed review and reference evidence",
        )
        return worklist["summary"]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("archive", type=Path)
    args.add_argument("--expected-sha256")
    values = args.parse_args()
    print(json.dumps(verify(values.archive, values.expected_sha256), sort_keys=True))


if __name__ == "__main__":
    main()
