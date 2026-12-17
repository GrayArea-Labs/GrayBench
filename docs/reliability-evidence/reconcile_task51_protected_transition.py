"""Carry verified Protected controls across the Task 51 registry update."""

import argparse
import ast
import io
import json
import tarfile
import zipfile
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path

from graybench.identity import canonical, identity

PRIOR_ARCHIVE = "c6532d94cc65ebaf78db60233b8bc1cd37b57b61df0e3e0f72d824feb3981b23"
CURRENT_ARCHIVE = "48c167c6ef9fb8ec1471c1c619ae753d7dd33a28594340fcd3f8e9d76ca0c72e"
PRIOR_WORKLIST = "f3971daaeeb4d2eba39d7b78f0f5ed0a05672f99dc1aefad627b8d86beb22089"
TASK51 = {"normal/qiskitHumanEval/51", "hard/qiskitHumanEval/51"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_file(path, digest):
    with path.open("rb") as handle:
        require(file_digest(handle, "sha256").hexdigest() == digest, f"Archive differs: {path}")


def source_diff(before, after):
    previous = ast.parse(before)
    updated = ast.parse(after)
    registry = next(
        node.value
        for node in updated.body
        if isinstance(node, ast.Assign)
        and any(isinstance(name, ast.Name) and name.id == "KNOWN_FINDINGS" for name in node.targets)
    )
    (index,) = (
        i
        for i, key in enumerate(registry.keys)
        if isinstance(key, ast.Constant) and key.value == 51
    )
    findings = ast.literal_eval(registry.values.pop(index))
    registry.keys.pop(index)
    require(ast.dump(previous) == ast.dump(updated), "Change exceeds the Task 51 registry entry")
    require(len(findings) == 2, "Expected the two Task 51 findings")
    return findings


def read_packet(read):
    report = json.loads(read("report.json"))
    source = report["source_digest"]
    sections = {
        "coverage": ("coverage.json", "coverage_sha256"),
        "recipes": ("private-recipe-oracles.json", "recipe_oracles_sha256"),
        "values": ("private-cases.json", "private_cases_sha256"),
        "manifest": ("manifest.json", "manifest_sha256"),
    }
    packet = {}
    for role, (name, field) in sections.items():
        raw = read(name)
        require(sha256(raw).hexdigest() == report[field], f"Packet digest differs: {name}")
        packet[role] = json.loads(raw)
    require(packet["coverage"]["engine_source_digest"] == source, "Coverage source differs")
    for role in ("recipes", "values"):
        require(packet[role]["source_digest"] == source, f"Packet source differs: {role}")
        require(
            packet[role]["coverage_sha256"] == report["coverage_sha256"],
            f"Packet coverage differs: {role}",
        )
    require(not report["publication_eligible"], "Expected unsigned development evidence")
    return {"source": source, "manifest_sha256": report["manifest_sha256"], **packet}


def compare_packets(prior, current, inputs, findings):
    previous_cards, current_cards = prior["coverage"]["tasks"], current["coverage"]["tasks"]
    recipes, updated_recipes = prior["recipes"]["tasks"], current["recipes"]["tasks"]
    require(previous_cards.keys() == current_cards.keys(), "Source roster changed")
    require(len(previous_cards) == 302, "Expected the 302 pinned task records")
    require(recipes.keys() == updated_recipes.keys(), "Recipe roster changed")
    require(len(recipes) == 262, "Expected 262 recipe cards")
    require(prior["values"]["tasks"] == current["values"]["tasks"], "A value judge or case changed")
    require(len(prior["values"]["tasks"]) == 24, "Expected 24 protected value cards")

    projections = {}
    for key, first in recipes.items():
        second = updated_recipes[key]
        before, after = first["judge_manifest"], second["judge_manifest"]
        files = []
        for recipe, manifest, cards, packet in (
            (first, before, previous_cards, prior),
            (second, after, current_cards, current),
        ):
            stamp = manifest["source"]
            require(identity(stamp["files"]) == stamp["digest"] == packet["source"], key)
            require(identity(manifest) == recipe["judge_digest"] == cards[key]["judge_digest"], key)
            files.append(stamp["files"])
        old_files, new_files = files
        require(old_files.keys() == new_files.keys(), f"Engine file roster changed for {key}")
        changed = [filename for filename in old_files if old_files[filename] != new_files[filename]]
        require(changed == ["datasets.py"], f"Unexpected changed engine files for {key}")
        require(tuple(row["datasets.py"] for row in files) == inputs, "Dataset module bytes differ")
        before_projection = {name: value for name, value in before.items() if name != "source"}
        after_projection = {name: value for name, value in after.items() if name != "source"}
        require(before_projection == after_projection, f"Judge execution inputs differ for {key}")
        require(
            first["trusted_payload"] == second["trusted_payload"],
            f"Trusted payload differs for {key}",
        )
        projections[key] = identity(
            {"manifest": before_projection, "payload": first["trusted_payload"]}
        )

    for key, after in current_cards.items():
        before = previous_cards[key]
        require(before.keys() == after.keys(), f"Coverage schema changed for {key}")
        changed = {name for name in before if before[name] != after[name]}
        allowed = {"judge_digest"} if key in recipes else set()
        if key in TASK51:
            allowed.update(("known_findings", "structural_admission_blockers"))
            require(before["known_findings"] == [] and after["known_findings"] == findings, key)
            require(
                set(after["structural_admission_blockers"])
                == set(before["structural_admission_blockers"]) | {"known_findings_unresolved"},
                f"Unexpected changed blockers for {key}",
            )
        require(changed == allowed, f"Unexpected coverage changes for {key}: {sorted(changed)}")
    return projections, current_cards


def selected_worklist(previous_worklist, cards, evidence, controls):
    coverage = {
        key for key, card in cards.items() if card["disposition"] == "pending_independent_review"
    }
    require(len(previous_worklist) == 286, "Expected 286 historical worklist rows")
    require(
        {row["card"] for row in previous_worklist} == coverage, "Offline worklist roster differs"
    )
    require(
        set(evidence["tasks"]) == set(evidence["finding_evidence"]) == TASK51, "Wrong review scope"
    )
    require({key.rsplit("/", 1)[0] for key in controls} == TASK51, "Wrong local control scope")
    local = Counter(key.rsplit("/", 1)[0] for key in controls)
    result = []
    for row in previous_worklist:
        key = row["card"]
        require(
            not row["independent_review_complete"], "Historical inventory claims independent review"
        )
        old_controls = row["current_source_controls"] or row["predecessor_controls"]
        old_requirements = (
            row["current_source_requirement_links"] or row["predecessor_requirement_links"]
        )
        require(old_controls and old_requirements, f"Missing historical witnesses for {key}")
        if not row["current_source_controls"]:
            require(
                row["predecessor_execution_inputs_match"], f"Unmatched earlier controls for {key}"
            )
        if key in TASK51:
            require(local[key] == 13 and len(evidence["tasks"][key]) == 11, key)
            require(len(evidence["finding_evidence"][key]) == 2, key)
        result.append(
            {
                "card": key,
                "judge_digest": cards[key]["judge_digest"],
                "known_findings": len(cards[key]["known_findings"]),
                "prior_protected_controls": old_controls,
                "prior_public_clause_links": old_requirements,
                "prior_execution_inputs_match": True,
                "current_source_controls": local[key],
                "current_source_clause_links": len(evidence["tasks"].get(key, ())),
                "independent_review_complete": False,
            }
        )
    return result


def reconcile(previous_archive, current_archive, before_file, after_file):
    checked_file(previous_archive, PRIOR_ARCHIVE)
    checked_file(current_archive, CURRENT_ARCHIVE)
    before, after = before_file.read_bytes(), after_file.read_bytes()
    inputs = (sha256(before).hexdigest(), sha256(after).hexdigest())
    findings = source_diff(before, after)

    with zipfile.ZipFile(previous_archive) as previous:
        worklist = previous.read("bb84/normal/review/updated-worklist.json")
        require(sha256(worklist).hexdigest() == PRIOR_WORKLIST, "Prior worklist differs")
        with zipfile.ZipFile(
            io.BytesIO(previous.read("base/graybench-protected-current-review.zip"))
        ) as base:
            prior = read_packet(lambda name: base.read(f"handoff/packet/{name}"))
    with tarfile.open(current_archive, "r:gz") as current:

        def read(name):
            handle = current.extractfile(name)
            if handle is None:
                raise ValueError(f"Missing archive file {name}")
            with handle:
                return handle.read()

        updated = read_packet(lambda name: read(f"review-packet/{name}"))
        notes = read("task51-unsigned-notes.json")
        verified = json.loads(read("review-verification.json"))
        require(sha256(notes).hexdigest() == verified["unsigned_notes_sha256"], "Notes differ")
        require(
            verified["packet_manifest_sha256"] == updated["manifest_sha256"], "Notes packet differs"
        )
        unsigned = json.loads(notes)
        require(unsigned["assessment"] == "", "Expected unsigned notes")

    projections, cards = compare_packets(prior, updated, inputs, findings)
    worklist = selected_worklist(
        json.loads(worklist),
        cards,
        unsigned["evidence"]["requirements"],
        verified["verification"],
    )
    receipt = {
        "schema": "graybench_task51_protected_evidence_transition_v1",
        "predecessor_source": prior["source"],
        "current_source": updated["source"],
        "predecessor_archive_sha256": PRIOR_ARCHIVE,
        "current_archive_sha256": CURRENT_ARCHIVE,
        "predecessor_manifest_sha256": prior["manifest_sha256"],
        "current_manifest_sha256": updated["manifest_sha256"],
        "only_changed_engine_file": "datasets.py",
        "changed_finding_cards": sorted(TASK51),
        "unchanged_recipe_execution_projections": len(projections),
        "recipe_execution_projection_digest": identity(projections),
        "identical_value_cards": len(prior["values"]["tasks"]),
        "pinned_source_records": len(cards),
        "prior_worklist_sha256": PRIOR_WORKLIST,
        "current_worklist_sha256": sha256(canonical(worklist)).hexdigest(),
        "cards_with_new_frozen_controls": len(TASK51),
        "cards_covered_by_retained_controls_only": len(worklist) - len(TASK51),
        "independently_reviewed_cards": 0,
        "publication_eligible": False,
        "provider_requests": 0,
    }
    return receipt, worklist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("previous_archive", "current_archive", "before_datasets", "after_datasets", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    receipt, worklist = reconcile(
        args.previous_archive,
        args.current_archive,
        args.before_datasets,
        args.after_datasets,
    )
    for name, record in (("receipt.json", receipt), ("worklist.json", worklist)):
        result = canonical(record)
        path = args.out / name
        if args.check:
            require(path.read_bytes() == result, f"Replayed evidence differs: {name}")
        else:
            with path.open("xb") as handle:
                handle.write(result)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
