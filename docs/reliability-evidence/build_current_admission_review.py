"""Prepare an unsigned admission-review packet from two frozen Protected plans."""

import argparse
import hashlib
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

from graybench.admission_bundle import verify_admission_bundle
from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.campaign_setup import CampaignSetup
from graybench.datasets import load_suite
from graybench.fs_paths import readable_path
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import TASK_CONDITIONS, ValueCondition, task_key
from graybench.oracle_case_roster import SCOPE
from graybench.protected_semantic_judge import ProtectedSemanticTask
from graybench.provenance import source_manifest
from graybench.qhe_population import offline_task_keys, select_offline_conditions
from graybench.signed_admission_reviews import make_review_target
from graybench.task_admission import (
    AdmissionInventory,
    admission_blockers,
    audit_control_coverage,
    build_pending_inventory,
    validate_inventory,
)

ARCHIVE = Path(__file__).with_name("artifacts") / "admission-task139-current-2026-10-06"
CONDITIONS = (
    Path(__file__).resolve().parents[2]
    / "engine"
    / "examples"
    / "qhe-protected-development-conditions.json"
)
SUITES = ("normal", "hard")
RECIPE_ORACLES_FILE = "private-recipe-oracles.json"
RECIPE_SCHEMA_VERSION = "3"
BOUND_RECIPE_SCHEMA_VERSIONS = ("2", RECIPE_SCHEMA_VERSION)
REPORT_LIMIT = 64 * 1024
CURRENT_CONTROL_FILE = re.compile(r"current-control-[0-9a-f]{64}\.jsonl")


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(directory, name, value):
    raw = canonical(value)
    with (directory / name).open("xb") as stream:
        stream.write(raw)
    return {"file": name, "bytes": len(raw), "sha256": sha256(raw)}


def plan_review(path, cache, suite, source, conditions, *, include_recipe_oracles=False):
    setup = CampaignSetup.model_validate_json(path.read_bytes())
    protocol = setup.protocol
    if (
        protocol.mixed_offline_suite != suite
        or protocol.generation_code_digest != source
        or setup.task_conditions != select_offline_conditions(conditions, suite)
    ):
        raise ValueError(f"Supply the current full Protected offline plan for {suite}")
    tasks = {task_key(task): task for task in setup.tasks(cache)}
    if tuple(tasks) != offline_task_keys(suite):
        raise ValueError(f"Review requires all offline tasks in pinned order for {suite}")
    judge = setup.judge()
    review_rows, value_rows, recipe_rows = {}, {}, {}
    for pinned in load_suite(suite, cache):
        key = task_key(pinned)
        if key not in tasks:
            review_rows[key] = {
                "source_task_digest": pinned.digest,
                "source_public": pinned.public.model_dump(mode="json"),
                "disposition": "excluded_external_service",
            }
            continue
        routed = tasks[key]
        if routed.source.digest != pinned.digest:
            raise ValueError(f"Source ancestry changed for {key}")
        payload, manifest = judge.configuration(routed)
        judge_digest = identity(manifest)
        review_rows[key] = {
            "source_task_digest": pinned.digest,
            "source_public_digest": pinned.public.digest,
            "source_public": pinned.public.model_dump(mode="json"),
            "protected_public_digest": routed.public.digest,
            "protected_public": routed.public.model_dump(mode="json"),
            "protected_task_digest": routed.digest,
            "judge_digest": judge_digest,
            "condition": routed.condition.model_dump(mode="json"),
            "disposition": "pending_independent_review",
        }
        if not isinstance(routed.condition, ValueCondition):
            if include_recipe_oracles:
                recipe_rows[key] = {
                    "judge_digest": judge_digest,
                    "judge_manifest": manifest,
                    "trusted_payload": payload,
                }
            continue
        if not isinstance(revision := routed.revised, ProtectedSemanticTask):
            raise ValueError(f"Protected value task has no value contract for {key}")
        review_rows[key]["protected_value_contract"] = revision.contract.model_dump(mode="json")
        cases = [case.model_dump(mode="json") for case in revision.cases]
        value_rows[key] = {
            "source_key": key,
            "source_task_digest": pinned.digest,
            "public_contract_digest": revision.contract.digest,
            "protected_judge_digest": judge_digest,
            "judge_manifest": manifest,
            "requirements": [],
            "requirement_case_links": [],
            "cases": [{**case, "digest": identity(case)} for case in cases],
        }
    cohort = {
        "dataset_digest": protocol.dataset_digest,
        "judge_digest": protocol.judge_digest,
        "runtime_digest": protocol.runtime_digest,
        "conditions_digest": protocol.task_conditions_digest,
        "extraction_policy": protocol.extraction,
        "image": setup.image,
        "parser_image": setup.parser_image,
    }
    return review_rows, value_rows, recipe_rows, cohort


def build(
    cache,
    normal,
    hard,
    output,
    archive=ARCHIVE,
    *,
    include_recipe_oracles=False,
    condition_map=None,
    recipe_schema_version=RECIPE_SCHEMA_VERSION,
    control_logs=(),
):
    if recipe_schema_version not in ("1", *BOUND_RECIPE_SCHEMA_VERSIONS):
        raise ValueError("Unsupported recipe oracle packet version")
    archive = readable_path(Path(archive))
    output = readable_path(output)
    if output.exists():
        raise FileExistsError(output)
    source = source_manifest()["digest"]
    conditions_bytes = readable_path(condition_map or CONDITIONS).read_bytes()
    condition_hash_field = (
        "condition_map_sha256" if condition_map is not None else "checked_in_condition_map_sha256"
    )
    conditions = TASK_CONDITIONS.validate_json(canonical(load_binary_json(conditions_bytes)))
    pending = build_pending_inventory(cache)
    verified_archive = verify_admission_bundle(archive, cache)
    archive_manifest = (archive / "manifest.json").read_bytes()
    if sha256(archive_manifest) != verified_archive["manifest_sha256"]:
        raise ValueError("Historical admission manifest changed during verification")
    archived = json.loads(archive_manifest)
    review_rows, value_rows, recipe_rows = {}, {}, {}
    cohorts = {}
    for suite, path in zip(SUITES, (normal, hard), strict=True):
        suite_rows, suite_values, suite_recipes, cohorts[suite] = plan_review(
            path, cache, suite, source, conditions, include_recipe_oracles=include_recipe_oracles
        )
        review_rows.update(suite_rows)
        value_rows.update(suite_values)
        recipe_rows.update(suite_recipes)
    if not value_rows:
        raise ValueError("The Protected plans have no value contracts to review")
    cards = []
    for card in pending.cards:
        key = card.source_key
        value = value_rows.get(key)
        if value is not None:
            card = card.model_copy(
                update={
                    "public_contract_digest": value["public_contract_digest"],
                    "protected_judge_digest": value["protected_judge_digest"],
                }
            )
        elif recipe_schema_version in BOUND_RECIPE_SCHEMA_VERSIONS and key in recipe_rows:
            row = review_rows[key]
            manifest = recipe_rows[key]["judge_manifest"]
            bindings = {
                "public_contract_digest": row["protected_public_digest"],
                "protected_judge_digest": recipe_rows[key]["judge_digest"],
            }
            if recipe_schema_version == RECIPE_SCHEMA_VERSION:
                recipe = row["condition"]["recipe"]
                if (
                    manifest.get("track") != recipe
                    or manifest.get("source_task_digest") != card.source_task_digest
                    or manifest.get("public_contract_digest") != bindings["public_contract_digest"]
                ):
                    raise ValueError(f"Recipe manifest differs from the frozen condition for {key}")
                bindings["protected_recipe"] = recipe
            card = card.model_copy(update=bindings)
        cards.append(card)
        review_rows[key]["private_case_count"] = len(value["cases"]) if value else None
        review_rows[key]["known_findings"] = card.known_findings
        review_rows[key]["structural_admission_blockers"] = admission_blockers(card)
    inventory = AdmissionInventory.model_validate_json(
        pending.model_copy(update={"cards": tuple(cards)}).model_dump_json()
    )
    validate_inventory(inventory, cache)

    with tempfile.TemporaryDirectory(prefix=".review-", dir=output.parent) as temporary:
        staging = Path(temporary) / "packet"
        staging.mkdir(mode=0o700 if include_recipe_oracles or control_logs else 0o777)
        inventory_file = write_json(staging, "inventory.json", inventory.model_dump(mode="json"))
        review_paths = []
        for entry in archived["reviews"]:
            raw = (archive / entry["file"]).read_bytes()
            if len(raw) != entry["bytes"] or sha256(raw) != entry["sha256"]:
                raise ValueError("Historical control bytes changed during verification")
            path = staging / entry["file"]
            with path.open("xb") as stream:
                stream.write(raw)
            review_paths.append(path)
        current_reviews = {}
        for input_path in control_logs:
            raw = read_regular_file(
                readable_path(input_path), limit=64 * 1024**2, label="Current oracle control log"
            )
            digest = sha256(raw)
            if digest in current_reviews:
                raise ValueError("Duplicate current oracle control log")
            name = f"current-control-{digest}.jsonl"
            with (staging / name).open("xb") as stream:
                stream.write(raw)
            current_reviews[digest] = {"file": name, "bytes": len(raw), "sha256": digest}
        added_reviews = [current_reviews[digest] for digest in sorted(current_reviews)]
        review_paths.extend(staging / entry["file"] for entry in added_reviews)
        audit = audit_control_coverage(inventory, cache, tuple(review_paths))
        current_observations = [
            control
            for task in audit["tasks"]
            for control in task["controls"]
            if control["artifact_file_sha256"] in current_reviews
        ]
        if any(
            artifact["source_digest"] != source
            for artifact in audit["artifacts"]
            if artifact["file_sha256"] in current_reviews
        ) or any(not row["declared_frozen_judge_matches_card"] for row in current_observations):
            raise ValueError("Current controls must match the campaign source and frozen judges")
        audit_file = write_json(staging, "audit.json", audit)
        manifest = write_json(
            staging,
            "manifest.json",
            {
                **archived,
                "inventory": inventory_file,
                "audit": audit_file,
                "reviews": [*archived["reviews"], *added_reviews],
            },
        )
        coverage = write_json(
            staging,
            "coverage.json",
            {
                "engine_source_digest": source,
                "source_pins": inventory.source_pins,
                "cohorts": cohorts,
                condition_hash_field: sha256(conditions_bytes),
                "historical_control_archive_sha256": verified_archive["manifest_sha256"],
                "tasks": review_rows,
                "publication_eligible": False,
            },
        )
        private_roster = write_json(
            staging,
            "private-cases.json",
            {
                "schema_version": "1",
                "scope": SCOPE,
                "source_digest": source,
                "admission_inventory_sha256": inventory_file["sha256"],
                "coverage_sha256": coverage["sha256"],
                "publication_eligible": False,
                "independent_review": False,
                "tasks": list(value_rows.values()),
            },
        )
        target, checks = make_review_target(
            staging, cache, value_rows, oracle_roster=staging / private_roster["file"]
        )
        verified = verify_admission_bundle(staging, cache)
        target_file = write_json(staging, "review-target.json", target.model_dump(mode="json"))
        if source_manifest()["digest"] != source:
            raise ValueError("Engine source changed during review packet creation")
        report = {
            "source_digest": source,
            "population": dict(Counter(row["disposition"] for row in review_rows.values())),
            "value_cards": checks["tasks"],
            "private_calls": sum(checks["oracle_cases_by_task"].values()),
            "historical_controls": verified_archive["control_count"],
            "bound_current_source_controls": verified["inventory_source_bound_control_count"],
            "manifest_sha256": manifest["sha256"],
            "target_sha256": target_file["sha256"],
            "private_cases_sha256": private_roster["sha256"],
            "coverage_sha256": coverage["sha256"],
            "publication_eligible": False,
        }
        if added_reviews:
            report["current_controls"] = {
                "logs": len(added_reviews),
                "observations": len(current_observations),
                "unexpected_outcomes": sum(
                    row["actual"] != row["expected"] for row in current_observations
                ),
            }
        if include_recipe_oracles:
            recipe_oracles = write_json(
                staging,
                RECIPE_ORACLES_FILE,
                {
                    "schema_version": recipe_schema_version,
                    "source_digest": source,
                    "coverage_sha256": coverage["sha256"],
                    "publication_eligible": False,
                    "tasks": recipe_rows,
                },
            )
            report["recipe_cards"] = len(recipe_rows)
            report["recipe_oracles_sha256"] = recipe_oracles["sha256"]
            if recipe_schema_version in BOUND_RECIPE_SCHEMA_VERSIONS:
                report["recipe_oracles_schema_version"] = recipe_schema_version
        write_json(staging, "report.json", report)
        staging.rename(output)
    return report


def replay_packet(
    cache,
    normal,
    hard,
    packet,
    *,
    include_recipe_oracles=False,
    condition_map=None,
    control_logs=(),
):
    packet = readable_path(packet)
    recipe_schema_version = RECIPE_SCHEMA_VERSION
    if include_recipe_oracles:
        raw = read_regular_file(packet / "report.json", limit=REPORT_LIMIT, label="Review report")
        saved_report = load_binary_json(raw)
        if not isinstance(saved_report, dict):
            raise ValueError("Expected a review packet report object")
        recipe_schema_version = saved_report.get("recipe_oracles_schema_version", "1")
    if not control_logs:
        manifest = load_binary_json(
            read_regular_file(
                packet / "manifest.json", limit=64 * 1024, label="Review packet manifest"
            )
        )
        if not isinstance(manifest, dict) or not isinstance(manifest.get("reviews"), list):
            raise ValueError("Expected a review packet manifest with control descriptors")
        names = []
        for review in manifest["reviews"]:
            if not isinstance(review, dict) or not isinstance(review.get("file"), str):
                raise ValueError("Invalid review packet control descriptor")
            if CURRENT_CONTROL_FILE.fullmatch(review["file"]):
                names.append(review["file"])
        control_logs = tuple(packet / name for name in names)
    with tempfile.TemporaryDirectory(prefix=".review-", dir=packet.parent) as directory:
        rebuilt = Path(directory) / "rebuilt"
        report = build(
            cache,
            normal,
            hard,
            rebuilt,
            include_recipe_oracles=include_recipe_oracles,
            condition_map=condition_map,
            recipe_schema_version=recipe_schema_version,
            control_logs=control_logs,
        )
        files = tuple(rebuilt.iterdir())
        for file in files:
            expected = file.read_bytes()
            mismatch = f"Review packet differs from the rebuilt {file.name}"
            actual = read_regular_file(packet / file.name, limit=len(expected), label=mismatch)
            if actual != expected:
                raise ValueError(mismatch)
        report["files_verified"] = len(files)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("cache", "normal", "hard", "output"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--check", action="store_true", help="Rebuild and compare the packet bytes")
    parser.add_argument(
        "--condition-map", type=Path, help="Exact frozen Normal and Hard condition map"
    )
    parser.add_argument(
        "--include-recipe-oracles",
        action="store_true",
        help="Include exact private trusted payloads and judge manifests for recipe conditions",
    )
    parser.add_argument(
        "--control-log",
        type=Path,
        action="append",
        default=[],
        help="Include a current-source oracle-review log bound to the frozen task cards",
    )
    args = parser.parse_args()
    operation = replay_packet if args.check else build
    report = operation(
        args.cache,
        args.normal,
        args.hard,
        args.output,
        include_recipe_oracles=args.include_recipe_oracles,
        condition_map=args.condition_map,
        control_logs=args.control_log,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
