"""Replay frozen Quantum Leap Hard answers with and without IBM Runtime imports."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from audit_quantum_leap_hard_logs import MODEL, audit, read_inputs
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.native_assembly import native_payload
from graybench.native_cohort import freeze_native_cohort, task_key
from graybench.native_judge import NativeJudge
from graybench.qhe_population import offline_exclusions, offline_task_keys

ORIGINAL = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
ROUTES = ("original_image", "masked_image")
EXTRACTION = "unique_entrypoint_fence_v4"
EXCEPTIONS = "test_exception_is_failure_v1"
MASKED_ERROR = "No module named 'qiskit_ibm_runtime'"
CASES = {"ibm_runtime_missing": 38, "fake_backend_import_failure": 5}


def digest(raw):
    return sha256(raw).hexdigest()


def freeze(archive, cache, images):
    if images["original_image"] != ORIGINAL or images["masked_image"] == ORIGINAL:
        raise ValueError("The diagnostic must use the pinned image and its masked derivative")
    if not all(
        images[k]
        for k in (
            "runtime_config_unchanged",
            "distribution_versions_unchanged",
            "base_layers_unchanged",
        )
    ):
        raise ValueError("Image comparison changed an additional runtime property")
    before, after = images["original_imports"], images["masked_imports"]
    if after.get("qiskit_ibm_runtime") is not False or before != {
        **after,
        "qiskit_ibm_runtime": True,
    }:
        raise ValueError("Unexpected dependency availability in the image inspection")
    raw = read_inputs(archive)
    report = audit(archive)
    selected = [row for row in report["disagreements"] if row["published_log_class"] in CASES]
    if Counter(row["published_log_class"] for row in selected) != CASES:
        raise ValueError("Frozen discrepancy set differs from the published log audit")
    completions = json.loads(raw["published-problem-content.json"])["models"][MODEL]
    original_rows = [json.loads(line) for line in raw["comparison-judgments.jsonl"].splitlines()]
    pinned = {task_key(task): task for task in load_suite("hard", cache)}
    roster = tuple(pinned[key] for key in offline_task_keys("hard"))
    configurations = {
        name: freeze_native_cohort(
            roster,
            cache=cache,
            suite="hard",
            population="offline_143",
            image=images[name],
            extraction=EXTRACTION,
            exception_policy=EXCEPTIONS,
            label="Quantum Leap IBM Runtime availability replay " + name,
            excluded=offline_exclusions("hard"),
        )
        for name in ROUTES
    }
    items, programs = [], {}

    def bind(key, sample, reason, prior, published_log=None, identical=None):
        task = pinned[key]
        if sample is None:
            text = task.canonical_solution
            reference = "reference"
        else:
            saved = completions[task.public.task_id][sample]
            text = saved["code"]
            reference = str(sample)
        case = key + "/" + reference
        if case in programs:
            raise ValueError("The same answer is scheduled twice")
        payload = native_payload(task, text, EXTRACTION)
        payload["exception_policy"] = EXCEPTIONS
        programs[case] = (task, text)
        items.append(
            {
                "case": case,
                "task_key": key,
                "sample": sample,
                "selection": reason,
                "prior_outcome": prior,
                "published_log_sha256": published_log,
                "matched_published_task": identical,
                "completion_sha256": payload["completion_sha256"],
                "code_sha256": payload.get("code_sha256"),
                "native_payload_sha256": identity(payload),
            }
        )

    for row in selected:
        key, sample = row["task"], row["sample"]
        bind(
            key,
            sample,
            row["published_log_class"],
            row["graybench_outcome"],
            row["published_log_sha256"],
            row["same_prompt_entry_point_test_ignoring_assertion_messages"],
        )
        if items[-1]["completion_sha256"] != row["completion_sha256"]:
            raise ValueError("The saved completion differs from the published log audit")

    affected = {row["task"] for row in selected}
    for key in pinned:
        if key in affected:
            bind(key, None, "affected_task_reference", "reference", identical=None)

    used = set(affected)
    for label, expected in (("pass", True), ("fail", False)):
        picked = 0
        for row in original_rows:
            if (
                row["task"] in used
                or row["paper_pass"] is not expected
                or row["graybench_outcome"] != label
                or not row["same_prompt_entry_point_test_ignoring_assertion_messages"]
            ):
                continue
            bind(row["task"], row["sample"], "concordant_control", label, identical=True)
            if items[-1]["completion_sha256"] != row["code_sha256"]:
                raise ValueError("The saved control differs from the archived answer")
            used.add(row["task"])
            picked += 1
            if picked == 4:
                break
        if picked != 4:
            raise ValueError("Control selection was incomplete")
    return (
        {
            "schema": "graybench_quantum_leap_ibm_runtime_replay_plan_v1",
            "archive_input_sha256": report["input_sha256"],
            "published_revision": report["paper_artifact_commit"],
            "runner_sha256": digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
            "images": images,
            "cohorts": {name: cohort.digest for name, cohort in configurations.items()},
            "cases": items,
        },
        configurations,
        roster,
        programs,
    )


def collect(plan, configurations, roster, programs, cache, evidence, workers):
    judges = {
        name: NativeJudge(cohort, roster, cache=cache) for name, cohort in configurations.items()
    }

    def paired(case):
        task, answer = programs[case["case"]]
        rows = []
        for route in ROUTES:
            result = judges[route].evaluate(task, answer)
            observed = result.evidence
            if (observed["completion_sha256"], observed.get("code_sha256")) != (
                case["completion_sha256"],
                case["code_sha256"],
            ):
                raise ValueError("Native judge evaluated a different program")
            worker = observed.get("worker_result", {})
            rows.append(
                {
                    "case": case["case"],
                    "route": route,
                    "outcome": result.outcome,
                    "completion_sha256": observed["completion_sha256"],
                    "code_sha256": observed.get("code_sha256"),
                    "phase": worker.get("phase"),
                    "exception_type": worker.get("exception_type"),
                    "runtime_import_missing": (
                        worker.get("exception_type") == "ModuleNotFoundError"
                        and worker.get("detail") == MASKED_ERROR
                    ),
                    "worker_result_sha256": identity(worker),
                    "judgment_sha256": identity(observed),
                    "judge_manifest_sha256": result.judge_digest,
                }
            )
        return rows

    with evidence.open("xb") as out, ThreadPoolExecutor(max_workers=workers) as pool:
        for pair in pool.map(paired, plan["cases"]):
            for row in pair:
                out.write(canonical(row) + b"\n")
            out.flush()


def summarize(plan, raw):
    rows = {}
    for line in raw.splitlines():
        record = json.loads(line)
        key = (record["case"], record["route"])
        if key in rows:
            raise ValueError("Duplicate replay verdict")
        rows[key] = record
    if rows.keys() != {(case["case"], arm) for case in plan["cases"] for arm in ROUTES}:
        raise ValueError("Incomplete or unexpected paired verdict roster")
    groups = {}
    for case in plan["cases"]:
        group = groups.setdefault(case["selection"], Counter())
        first, second = (rows[case["case"], name] for name in ROUTES)
        for record in (first, second):
            if (record["completion_sha256"], record["code_sha256"]) != (
                case["completion_sha256"],
                case["code_sha256"],
            ):
                raise ValueError("Replay verdict is bound to a different program")
        group["cases"] += 1
        group["original_pass"] += first["outcome"] == "pass"
        group["masked_pass"] += second["outcome"] == "pass"
        group["masked_ibm_import_error"] += second["runtime_import_missing"]
        group["original_matches_prior"] += first["outcome"] == case["prior_outcome"]
        if case["matched_published_task"]:
            group["matched_published_task"] += 1
            group["matched_published_task_and_masked_ibm_error"] += second["runtime_import_missing"]
    return {
        "schema": "graybench_quantum_leap_ibm_runtime_replay_v1",
        "plan_sha256": identity(plan),
        "verdicts_sha256": digest(raw),
        "judgments": len(rows),
        "images": plan["images"],
        "groups": groups,
        "provider_requests": 0,
        "publication_eligible": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("plan", "run", "verify"))
    for name in ("archive", "cache", "images", "plan"):
        cli.add_argument(name, type=Path)
    cli.add_argument("evidence", nargs="?", type=Path)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    args = cli.parse_args()
    plan, cohorts, tasks, programs = freeze(
        args.archive, args.cache, json.loads(args.images.read_bytes())
    )
    encoded = canonical(plan)
    if args.action == "plan":
        with args.plan.open("xb") as stream:
            stream.write(encoded)
        print(json.dumps({"plan_sha256": digest(encoded), "cases": len(programs)}))
    else:
        if args.plan.read_bytes() != encoded or args.evidence is None:
            cli.error("Provide the byte-identical frozen plan and an evidence file")
        if args.action == "run":
            collect(plan, cohorts, tasks, programs, args.cache, args.evidence, args.workers)
        print(json.dumps(summarize(plan, args.evidence.read_bytes()), sort_keys=True, indent=2))
