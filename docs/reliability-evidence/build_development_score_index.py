"""Build the development result index from public GrayBench verification receipts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isclose
from pathlib import Path


ARTIFACTS = Path(__file__).with_name("artifacts")
ALLOWED_STATES = {"complete", "partial", "pilot", "held", "no_verified_result"}
SCOPE_FIELDS = ("source", "track", "suite", "protocol", "state")


def require_receipt(reference, hashes):
    source = reference["source"]
    if source not in hashes or hashes[source] != reference["source_lf_sha256"]:
        raise ValueError(f"Correction receipt hash differs for {source}")


def correction_scope(rows, scope, hashes):
    require_receipt(scope, hashes)
    selected = {
        index: row for index, row in enumerate(rows)
        if all(row[field] == scope[field] for field in SCOPE_FIELDS)
    }
    models = [row["model"] for row in selected.values()]
    if not selected or sorted(models) != sorted(scope["models"]):
        raise ValueError(f"Correction model roster differs for {scope['source']}")
    return selected


def apply_corrections(rows, hashes, notices):
    """Separate retired scores from the current index and bind their original receipts."""
    corrected = {}
    retired = {}
    successor_links = {}
    bound_notices = {}
    for notice in notices:
        name, disposition = notice["id"], notice["disposition"]
        if not name.strip() or name in bound_notices or not notice["reason"].strip():
            raise ValueError("Corrections require a unique ID and a reason")
        require_receipt(notice["evidence"], hashes)
        affected = correction_scope(rows, notice["affected"], hashes)
        if affected.keys() & corrected.keys():
            raise ValueError("The result row was already corrected")
        state = notice["affected"]["state"]
        replacement = notice["replacement"]
        if disposition == "held":
            if state != "held" or replacement is not None:
                raise ValueError("A held notice requires an unscored held result")
        elif disposition in {"withdrawn", "superseded"} and state in {
            "complete", "partial", "pilot"
        }:
            if (replacement is not None) != (disposition == "superseded"):
                raise ValueError("Only a superseded correction specifies a replacement")
            retired.update((index, {"correction_id": name, "result": row})
                           for index, row in affected.items())
        else:
            raise ValueError("Invalid disposition for the correction's result state")
        if replacement is not None:
            validated = correction_scope(rows, replacement, hashes)
            if replacement["state"] != "complete":
                raise ValueError("Supersession requires a complete verified replacement")
            replacements = {row["model"]: (index, row) for index, row in validated.items()}
            if set(replacements) != {row["model"] for row in affected.values()}:
                raise ValueError("Replacement must cover the full model roster")
            for index, old in affected.items():
                new_index, new = replacements[old["model"]]
                if any(old[key] != new[key] for key in (
                    "track", "suite", "task_count", "planned_answers"
                )):
                    raise ValueError("Replacement track, suite, task count or planned answers differ")
                successor_links[index] = new_index
        corrected.update((index, name) for index in affected)
        bound_notices[name] = {**notice, "affected_rows": len(affected)}

    for start in successor_links:
        path = set()
        current = start
        while current in successor_links:
            if current in path:
                raise ValueError("Score corrections contain a replacement cycle")
            path.add(current)
            current = successor_links[current]

    active = [row for index, row in enumerate(rows) if index not in retired]
    retained = [retired[index] for index in sorted(retired)]
    return active, retained, list(bound_notices.values())


def build():
    sources = {}
    results = []

    def receipt(name):
        path = ARTIFACTS / f"{name}.json"
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        sources[path.name] = sha256(raw).hexdigest()
        return json.loads(raw), path.name

    def add(model, track, suite, protocol, state, tasks, planned, returned, counts, source,
            *, reported_fraction=None, category="verdict", detail=None):
        assert state in ALLOWED_STATES and 0 < tasks <= planned
        assert returned is None or 0 <= returned <= planned
        if counts is None:
            assert state in {"held", "no_verified_result"}
            judged = passed = fraction = None
        else:
            assert all(type(value) is int and value >= 0 for value in counts.values())
            judged = sum(counts.values())
            assert 0 < judged <= returned <= planned
            if state in {"complete", "pilot"}:
                assert judged == returned == planned
            else:
                assert state == "partial" and judged < planned
            passed = counts.get("pass", 0)
            fraction = passed / judged
            if reported_fraction is not None:
                assert isclose(fraction, reported_fraction, rel_tol=0, abs_tol=1e-12)
        results.append({
            "model": model, "track": track, "suite": suite, "protocol": protocol,
            "state": state, "task_count": tasks, "planned_answers": planned,
            "returned_answers": returned, "judged_answers": judged, "passed_answers": passed,
            "pass_fraction_of_judged": fraction, "category_kind": category if counts is not None else None,
            "counts": counts, "source": source, "detail": detail, "publication_eligible": False,
        })

    for model in ("astra", "fable"):
        for suite in ("normal", "hard"):
            row, source = receipt(f"frontier-native-{model}-{suite}-2026-12-07")
            assert row["suite"] == suite and row["track"] == "qhe-pinned-native-v1"
            assert row["score_status"] == "development_only" and row["publication_eligible"] is False
            counts = Counter()
            for outcome in row["outcomes"]:
                counts[outcome["outcome"]] += outcome["count"]
            assert row["planned_answers"] == row["returned_answers"] == 143
            assert counts["pass"] == row["passed"]
            add(row["model_requested"], "native", suite, "native_batch", "complete", 143, 143, 143,
                counts, source, reported_fraction=row["pass_at_1"])

    row, source = receipt("frontier-native-carbon-normal-pilot-gate-2026-12-07")
    assert row["full_roster"]["generations"] == 0 and row["pilot"]["closing"] == "failed"
    add("gemini-4-carbon", "native", "normal", "native_batch", "held", 143, 143, 0, None, source,
        detail=f"Pilot closing control {row['pilot']['reference_control']} failed.")
    row, source = receipt("frontier-native-carbon-hard-retrieved-replay-2026-12-07")
    replay = row["windows_verification"]
    assert replay["evidence_complete"] and not row["original_batch_result_sealed"]
    assert replay["planned_samples"] == replay["returned_samples"] == replay["judged_samples"] == 143
    assert row["inline_rows"] == 143
    add("gemini-4-carbon", "native", "hard", "recovered_saved_answer_replay", "complete", 143, 143, 143,
        replay["outcome_counts"], source, reported_fraction=replay["external_answer_pass_fraction"],
        detail="The separately recovered answers have a verified replay. The original ledger is unsealed.")
    add("gemini-4-carbon", "native", "hard", "native_batch", "held", 143, 143, None, None, source,
        detail=f"Original capture was held for {row['original_batch_blocker']}.")

    row, source = receipt("native-hard-matched-paired-uncertainty-2026-12-08")
    assert row["task_families"] * row["answers_per_family_and_model"] == row["answers_per_model"]
    for model in row["observed_models"]:
        planned = row["answers_per_model"]
        counts = {"pass": model["passes"], "nonpass": planned - model["passes"]}
        add(model["id"], "native", "hard", "paired_archived_batch", "complete", row["task_families"],
            planned, planned, counts, source)

    row, source = receipt("native-normal-saved-answer-stages-2026-12-07")
    assert row["original_batch_status"] == "unscored"
    for model, slots in row["slots"].items():
        ix = row["columns"].index("task_id")
        tasks = len({slot[ix] for slot in slots})
        assert tasks == 143 and len(slots) == 429
        add(model, "native", "normal", "original_paired_batch", "held", tasks, len(slots), None,
            None, source, detail="Original comparison remained unscored.")
        for extraction, field in (("literal", "literal_replay_stage"), ("chat", "chat_v7_replay_stage")):
            stage_column = row["columns"].index(field)
            counts = Counter(slot[stage_column] for slot in slots)
            returned = len(slots) - counts.pop("unreturned", 0)
            evidence = row["replay_evidence"][model][extraction]
            assert evidence["linux_windows_reports_match"] and evidence["judged"] == returned
            add(model, "native", "normal", row["extraction"]["literal" if extraction == "literal" else "chat_v7"],
                "complete" if returned == len(slots) else "partial", tasks, len(slots), returned, counts,
                source, category="replay_stage", detail="Replacement archive. The original comparison is unscored.")

    qwen, source = receipt("ibm-qwen-native-baseline-verified-2026-12-08")
    for row in qwen["runs"]:
        assert row["returned"] == row["judged"] == row["planned"]
        count = row["planned"]
        pilot = row["population"] == "pilot"
        add(qwen["model"], "native", row["suite"], "pinned_local_gguf", "pilot" if pilot else "complete",
            count, count, count, row["outcomes"], source)
    hold = qwen["original_normal_hold"]
    assert hold["generation_requests"] == 0 and hold["reference_mismatches"]
    add(qwen["model"], "native", "normal", "original_pinned_local_gguf", "held", 143, 143, 0, None, source,
        detail="Opening reference failed. A separately recorded replacement used the same setup.")

    for name, field in (
        ("frontier-protected-astra-normal-saved-replay-2026-12-07", "receipt"),
        ("qwen-protected-normal-full-replay-2274dff-2026-12-08", "replay"),
        ("qwen-protected-hard-saved-replay-2026-12-07", "report"),
    ):
        row, source = receipt(name)
        replay = row[field]
        planned = replay["planned_samples"]
        assert replay["evidence_complete"] and replay["judged_samples"] == replay["returned_samples"] == planned
        assert planned == 143
        model = row.get("model", row.get("model_label"))
        assert model in {qwen["model"], "gpt-6.2-astra"}
        add(model, "protected", row["suite"], "saved_answer_replay", "complete", planned, planned, planned,
            replay["outcome_counts"], source, reported_fraction=replay["saved_answer_pass_fraction"])

    for suite, pilot_field in (("normal", "normal_pilot"), ("hard", "results")):
        row, source = receipt(f"frontier-protected-{suite}-pilot-2026-12-07")
        for model in row[pilot_field].values():
            assert model["independent_windows_replay"]["exact_report_match"]
            count = model["exact_request_matches"]
            assert count == 6
            add(model["model"], "protected", suite, "frontier_batch_pilot", "pilot", count, count, count,
                model["outcomes"], source, reported_fraction=model["pass_at_1"])

    row, source = receipt("qwen-protected-requalified-pilots-2026-12-07")
    assert row["model_weights_sha256"] == qwen["weights_sha256"]
    for pilot in row["results"]:
        count = len(set(row["pilot_ids"]))
        assert pilot["returned"] == count and pilot["counts"]["pass"] == pilot["passes"]
        add(qwen["model"], "protected", pilot["suite"], "pinned_local_gguf", "pilot", count, count, count,
            pilot["counts"], source, reported_fraction=pilot["pass_at_1"])

    row, source = receipt("adaptive-minds-hard-paired-pilot-verified-2026-12-08")
    assert row["state"] == "verified_pilot" and row["local_generations"] == 2 * row["tasks_per_arm"]
    for arm, counts in row["outcome_counts"].items():
        assert counts.get("pass", 0) == row["pass_counts"][arm]
        count = row["tasks_per_arm"]
        add(f"Qwen2.5-7B-Instruct ({arm})", "native", "hard", "adaptive_minds_local_pilot", "pilot",
            count, count, count, counts, source)

    row, source = receipt("frontier-protected-astra-normal-saved-replay-2026-12-07")
    assert row["original"]["score_status"] == "unscored"
    add(row["model"], "protected", "normal", "original_batch", "held", 143, 143, 143, None, source,
        detail="Separate replay reported under the revised judge.")
    row, source = receipt("qwen-protected-hard-saved-replay-2026-12-07")
    assert row["sealed_original_reconciliation"]["original_pass_at_1"] is None
    add(qwen["model"], "protected", "hard", "original_pinned_local_gguf", "held", 143, 143, 143, None, source,
        detail="Separate replay reported under the revised judge.")
    row, source = receipt("frontier-protected-frozen-registrations-2026-12-07")
    for suite, cohort in row["linux_registrations"]["suites"].items():
        for model in cohort["models"].values():
            if suite == "normal" and model["model"] == "gpt-6.2-astra":
                continue
            count = cohort["public_task_count"]
            add(model["model"], "protected", suite, "original_batch", "no_verified_result", count,
                count, None, None, source, detail="The source verifies registration and contains no score.")

    keys = [(r["model"], r["track"], r["suite"], r["protocol"], r["state"]) for r in results]
    assert len(keys) == len(set(keys))
    correction_catalog, _ = receipt("development-score-corrections")
    if correction_catalog["schema"] != "graybench_development_score_corrections_v1":
        raise ValueError("Unknown score correction catalog")
    active, retained, notices = apply_corrections(results, sources, correction_catalog["notices"])
    return {
        "schema": "graybench_development_score_index_v1",
        "scope": "Documented current development results and investigations in the comparison index.",
        "sources_lf_sha256": sources,
        "publication_eligible": False,
        "results": active,
        "historical_results": retained,
        "score_corrections": notices,
    }


def main():
    if not __debug__:
        raise SystemExit("Python assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    encoded = (json.dumps(build(), indent=2, sort_keys=True) + "\n").encode()
    if args.check:
        if args.output.read_bytes().replace(b"\r\n", b"\n") != encoded:
            raise SystemExit("Saved development score index differs from its receipts")
    else:
        with args.output.open("xb") as stream:
            stream.write(encoded)


if __name__ == "__main__":
    main()
