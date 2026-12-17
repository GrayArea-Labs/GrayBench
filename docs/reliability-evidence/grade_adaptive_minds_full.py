"""Run or independently verify the registered Adaptive Minds Native Hard judgments."""

import argparse
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.native_cohort import NativeCohort, task_key, validate_native_cohort
from graybench.native_judge import NativeJudge
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def setup(stage, cache, registration_digest):
    registration = stage / "registration.json"
    assert sha(registration) == registration_digest
    pinned = read(registration)
    assert pinned["engine_source_digest"] == source_manifest()["digest"]
    for name, field in (
        ("plan.json", "plan_sha256"),
        ("opening.json", "reference_receipt_sha256"),
        ("prompt-map.json", "prompt_map_sha256"),
        ("runtime.json", "pilot_runtime_sha256"),
    ):
        assert sha(stage / name) == pinned[field], f"Changed {name}"
    opening = read(stage / "opening.json")
    assert opening["state"] == "verified_controls"
    control = opening["reference_controls"]
    assert control["matched"] == control["planned"] == 286
    assert control["outcomes"] == {"pass": 143, "fail": 143}
    assert control["cohort_digest"] == pinned["native_cohort_digest"]
    plan = read(stage / "plan.json")
    cohort = NativeCohort.model_validate_json(canonical(plan["full_native_cohort"]))
    assert cohort.digest == pinned["native_cohort_digest"]
    tasks = tuple(task for task in load_suite("hard", cache) if task_key(task) in cohort.task_digests)
    validate_native_cohort(cohort, tasks, cache=cache)
    return pinned, plan, cohort, tasks, NativeJudge(cohort, tasks, cache=cache)


def build_cases(stage, plan, tasks, terminal):
    assert terminal["state"] == "generated" and terminal["hosted_generation_requests"] == 0
    assert terminal["local_model_requests"] == len(terminal["results"]) == 286
    keys = plan["task_selection"]["full_task_keys"]
    lookup = {task_key(task): task for task in tasks}
    index = {key: i for i, key in enumerate(keys)}
    prompt_map = read(stage / "prompt-map.json")
    assert lookup.keys() == prompt_map.keys() == set(keys)
    expected = [(key, arm) for key in keys for arm in plan["generation"]["arms"]]
    assert [(row["task_key"], row["arm"]) for row in terminal["results"]] == expected
    answers = {}
    for row in terminal["results"]:
        key, arm = row["task_key"], row["arm"]
        stem = stage / "answers" / f"{index[key]:03d}-{arm}"
        record = read(stem.with_suffix(".result.json"))
        claim = read(stem.with_suffix(".started.json"))
        assert claim == {k: row[k] for k in ("task_key", "task_sha256", "arm", "prompt_tokens_sha256", "attempt")}
        assert identity(record) == row["generation_digest"]
        assert len(record["new_token_ids"]) == row["new_token_count"] <= plan["generation"]["max_new_tokens"]
        assert all(record[k] == row[k] for k in (
            "arm", "task_key", "task_sha256", "prompt_tokens_sha256", "attempt", "finish_reason",
        ))
        assert row["attempt"] == 0 and lookup[key].digest == row["task_sha256"]
        assert row["prompt_tokens_sha256"] == prompt_map[key]["rendered_prompt_tokens_sha256"]
        answers[f"{key}/{arm}"] = (lookup[key], record["text"], {"pass", "fail", "candidate_error", "timeout"})
    closing = {}
    for task in tasks:
        key = task_key(task)
        closing[f"{key}/positive"] = (task, task.canonical_solution, {"pass"})
        incorrect = f"def {task.public.entry_point}(*args, **kwargs):\n    return None\n"
        closing[f"{key}/negative"] = (task, incorrect, {"fail", "candidate_error"})
    return {"answers": answers, "closing": closing}


def check_phase(action, phase, path, cases, judge, selection, source):
    planned = {}
    queue = []
    for key, (task, completion, outcomes) in cases.items():
        _, manifest = judge.configuration(task)
        judge_digest = identity(manifest)
        slot_digest = identity({
            "task": task.digest, "judge": judge_digest, "completion": sha256(completion.encode()).hexdigest(),
            "accepted_outcomes": sorted(outcomes),
        })
        planned[key] = (slot_digest, judge_digest)
        queue.append((key, slot_digest, (task, completion)))

    def validate(event):
        if event["kind"] == "header":
            assert event["selection"] == selection
            assert event["source"]["digest"] == source
            assert event["tasks"] == {key: slot[0] for key, slot in planned.items()}
        elif event["kind"] == "result":
            key = event["task_key"]
            assert event["judge_digest"] == planned[key][1]
            validate_judgment_result(
                event["outcome"], event["evidence"], event["judge_digest"],
                completion=cases[key][1], require_completion=True,
            )

    if action == "run":
        run_evidence_cases(
            queue, lambda pair: judge.evaluate(*pair), path,
            purpose=f"Adaptive Minds Native Hard full {phase}",
            selection=selection, expected_source_digest=source,
        )
    report = inspect_reference_scan(path, check_event=validate)
    assert report["complete"] and list(report["results"]) == list(cases)
    return report


def main():
    if not __debug__:
        raise SystemExit("Python assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "run", "verify"))
    parser.add_argument("stage", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("registration_digest")
    args = parser.parse_args()
    stage = args.stage
    pinned, plan, cohort, tasks, judge = setup(stage, args.cache, args.registration_digest)
    if args.action == "preflight":
        assert len(tasks) == 143
        print(f"Verified the 143-task Hard grader and opening controls at {cohort.digest}")
        return
    terminal_path = stage / "generation-terminal.json"
    terminal = read(terminal_path)
    assert terminal["plan_sha256"] == pinned["plan_sha256"]
    assert terminal["native_cohort_digest"] == cohort.digest
    selection = {"registration_sha256": args.registration_digest, "generations_sha256": sha(terminal_path)}
    cases = build_cases(stage, plan, tasks, terminal)
    receipts = {}
    failures = {}
    counts = {}
    for phase, roster in cases.items():
        assert len(roster) == 286
        phase_selection = {**selection, "phase": phase}
        report = check_phase(args.action, phase, stage / f"{phase}.jsonl", roster, judge, phase_selection,
                             pinned["engine_source_digest"])
        outcomes = report["results"]
        failures[phase] = [key for key, outcome in outcomes.items() if outcome not in roster[key][2]]
        receipts[phase] = {k: report[k] for k in ("chain_head", "file_sha256", "planned")}
        if phase == "answers":
            for arm in plan["generation"]["arms"]:
                counts[arm] = Counter(outcome for key, outcome in outcomes.items() if key.endswith("/" + arm))
    result = {
        **selection, "engine_source_digest": pinned["engine_source_digest"], "cohort_digest": cohort.digest,
        "state": "held_outcomes" if any(failures.values()) else "verified_full_hard",
        "tasks_per_arm": 143, "outcomes_by_arm": counts, "phase_receipts": receipts,
        "unresolved": failures, "opening_controls_matched": 286,
        "closing_controls_matched": 286 - len(failures["closing"]),
        "local_model_generations": 286, "hosted_model_requests": 0, "publication_eligible": False,
    }
    terminal = stage / "judgment-terminal.json"
    if args.action == "run":
        with terminal.open("xb") as stream:
            stream.write(canonical(result))
    else:
        assert read(terminal) == result
        with (stage / "verified-full-hard.json").open("xb") as stream:
            stream.write(canonical({**result, "linux_judgment_sha256": sha(terminal),
                                    "independent_candidate_executions": 0}) + b"\n")
    print(canonical(result).decode())


if __name__ == "__main__":
    main()
