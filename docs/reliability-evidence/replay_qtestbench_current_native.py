"""Replay QTestBench's frozen Normal solution corpus in the Native sandbox."""

import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.native_assembly import native_payload
from graybench.native_cohort import freeze_native_cohort, suite_keys, task_key
from graybench.native_judge import NativeJudge, WORKER
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
ARMS = ("released_checker_raw", "pinned_checker_raw", "graybench_native")
PURPOSE = "QTestBench archived-solution Native Normal diagnostic"
SOURCE = "38588c30c222813ec25816cbfc1192df38a743d8f3fdbe41fc5fec91e18ab68e"
MAX_EVENT_BYTES = 4 * 1024 * 1024
SCORABLE = {"pass", "fail", "candidate_error", "timeout"}

def read(path):
    return json.loads(path.read_bytes())

def write(path, record):
    with path.open("xb") as stream:
        stream.write(canonical(record))

def code_hash(text):
    return sha256(text.encode()).hexdigest()

def checker_without_messages(text):
    root = ast.parse(text)
    for node in ast.walk(root):
        if isinstance(node, ast.Assert):
            node.msg = None
    return ast.dump(root)

def inputs(folder, cache):
    original = read(folder / "registration.json")
    answers = read(folder / "private-answers.json")
    released = read(folder / "released-checks.json")
    tasks = tuple(task for task in load_suite("normal", cache) if task_key(task) in answers)
    assert len(tasks) == len(answers) == 10
    cohort = freeze_native_cohort(
        tasks, cache=cache, suite="normal", population="custom_development", image=IMAGE,
        extraction="unique_entrypoint_fence_v7",
        exception_policy="test_exception_is_failure_v1",
        label="QTestBench saved 10-task Normal roster",
        excluded={key: "outside published QTestBench scope" for key in suite_keys("normal") - answers.keys()},
    )
    assert cohort.source_digest == SOURCE
    judge = NativeJudge(cohort, tasks, cache=cache)
    slots = {}
    for task in tasks:
        key = task_key(task)
        captured = original["task_alignments"][key]
        check = released[key]
        assert task.digest == captured["pin_task_digest"]
        assert code_hash(check) == captured["published_test_sha256"]
        assert checker_without_messages(check) == checker_without_messages(task.upstream_test)
        _, base = judge.configuration(task)
        for answer_id, answer in sorted(answers[key].items(), key=lambda pair: pair[0] != "reference"):
            completion = answer["completion"]
            assert code_hash(completion) == answer["completion_sha256"]
            labels = tuple(answer["label_observations"])
            assert len(labels) == 1 and labels[0] in {"pass", "nonpass"}
            for arm in ARMS:
                case = f"{key}/{answer_id}/{arm}"
                payload = native_payload(task, completion, cohort.extraction)
                payload["exception_policy"] = cohort.exception_policy
                manifest = base
                if arm != "graybench_native":
                    payload.pop("extraction_error", None)
                    payload.update(
                        code=completion, public_prefix="", code_sha256=answer["completion_sha256"],
                        extraction_method="archived_raw_python",
                        test=check if arm == "released_checker_raw" else task.upstream_test,
                    )
                    manifest = {**base, "diagnostic_arm": arm, "checker_sha256": code_hash(payload["test"])}
                binding = {
                    "task_key": key,
                    "answer_id": answer_id,
                    "arm": arm,
                    "oracle_label": labels[0],
                    "completion_sha256": answer["completion_sha256"],
                    "payload_sha256": identity(payload),
                    "judge_digest": identity(manifest),
                }
                slots[case] = (binding, task, completion, payload, manifest)
    assert len(slots) == 627
    plan = {
        "purpose": PURPOSE,
        "provider_requests": 0,
        "publication_eligible": False,
        "source_digest": SOURCE,
        "input_registration_sha256": sha256((folder / "registration.json").read_bytes()).hexdigest(),
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "worker_sha256": sha256(WORKER.read_bytes()).hexdigest(),
        "arms": ARMS,
        "dataset": cohort.dataset_pin,
        "sandbox_image": IMAGE,
        "slots": {key: value[0] for key, value in slots.items()},
    }
    return slots, plan, judge

def verify(slots, plan, tape):
    outcomes = {}
    selection = {"plan_digest": identity(plan)}
    roster = {key: identity(slot[0]) for key, slot in slots.items()}
    def check(event):
        kind = event["kind"]
        if kind == "header":
            assert event["purpose"] == PURPOSE and event["selection"] == selection
            assert event["tasks"] == roster and event["source"] == source_manifest()
        elif kind == "result":
            key = event["task_key"]
            record, _, completion, payload, manifest = slots[key]
            evidence = event["evidence"]
            assert event["judge_digest"] == record["judge_digest"] and evidence["manifest"] == manifest
            assert evidence["completion_sha256"] == record["completion_sha256"]
            if "extraction_error" not in payload and "native_payload_sha256" in evidence:
                assert evidence["native_payload_sha256"] == record["payload_sha256"]
            validate_judgment_result(
                event["outcome"], evidence, event["judge_digest"],
                completion=completion, require_completion=True,
            )
            worker = evidence.get("worker_result", {})
            outcomes[key] = {
                "outcome": event["outcome"],
                "worker_phase": worker.get("phase"),
                "exception_type": worker.get("exception_type"),
            }
    scan = inspect_reference_scan(tape, check_event=check, max_event_bytes=MAX_EVENT_BYTES)
    assert scan["complete"] and tuple(outcomes) == tuple(slots)
    by_arm = {}
    for arm in ARMS:
        unique = [key for key, row in roster.items() if slots[key][0]["arm"] == arm]
        refs = Counter(outcomes[key]["outcome"] for key in unique if slots[key][0]["answer_id"] == "reference")
        pairs = Counter(
            f'{slots[key][0]["oracle_label"]} -> {outcomes[key]["outcome"]}'
            for key in unique if slots[key][0]["answer_id"] != "reference"
        )
        counts = Counter(outcomes[key]["outcome"] for key in unique)
        assert sum(refs.values()) == 10 and sum(pairs.values()) == 199
        by_arm[arm] = {
            "label_transitions": dict(pairs),
            "reference_outcomes": dict(refs),
            "all_outcomes": dict(counts),
            "scorable": counts.keys() <= SCORABLE and refs == {"pass": 10},
        }
    return {
        "state": "verified" if all(row["scorable"] for row in by_arm.values()) else "held",
        "release_eligible": False,
        "provider_requests": 0,
        "plan_digest": identity(plan),
        "evidence_sha256": scan["file_sha256"],
        "evidence_chain_head": scan["chain_head"],
        "judgments": len(outcomes),
        "arms": by_arm,
        "per_case": outcomes,
    }

def main():
    mode, folder, cache = sys.argv[1:]
    folder, cache = Path(folder), Path(cache)
    slots, plan, judge = inputs(folder, cache)
    opening = folder / "plan.json"
    tape = folder / "evidence.jsonl"
    if mode == "plan":
        write(opening, plan)
        return
    assert opening.read_bytes() == canonical(plan)
    if mode == "run":
        def evaluate(key):
            frozen, task, completion, payload, manifest = slots[key]
            if frozen["arm"] == "graybench_native":
                return judge.evaluate(task, completion)
            evidence = {
                "manifest": manifest,
                "completion_sha256": frozen["completion_sha256"],
                "extraction_method": payload["extraction_method"],
                "code_sha256": payload["code_sha256"],
            }
            return judge._execute(canonical(payload), frozen["judge_digest"], evidence)
        run_evidence_cases(
            [(key, identity(slot[0]), key) for key, slot in slots.items()],
            evaluate, tape, purpose=PURPOSE,
            selection={"plan_digest": identity(plan)}, expected_source_digest=SOURCE,
            max_event_bytes=MAX_EVENT_BYTES,
        )
        return
    assert mode == "verify"
    write(folder / "receipt.json", verify(slots, plan, tape))

if __name__ == "__main__":
    main()

