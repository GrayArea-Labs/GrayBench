"""Replay all 715 shared Quantum Leap Hard answers with the released test bytes."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from audit_quantum_leap_hard_logs import MODEL, audit, read_inputs
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.native_assembly import check_test_shape, native_payload
from graybench.native_cohort import freeze_native_cohort, task_key
from graybench.native_judge import MAX_PAYLOAD_BYTES, NativeJudge
from graybench.qhe_population import offline_exclusions, offline_task_keys

HEALTHY = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
DATASET = "d6bacd0504e3bcc46384bcfa111dd72fb28e151ad0e22a56cb0f03285dc42bd5"
ARMS = ("healthy", "masked")
EXTRACTION = "unique_entrypoint_fence_v4"
EXCEPTIONS = "test_exception_is_failure_v1"
OBSERVED = {"pass", "fail", "candidate_error", "timeout", "infrastructure_error"}


def digest(data):
    return sha256(data).hexdigest()


def prepare(archive, cache, images):
    before = images["before"]
    expected = {**before, "qiskit_ibm_runtime": False, "qiskit_qasm3_import": False}
    if (
        images["healthy"] != HEALTHY
        or images["masked"] == HEALTHY
        or not all(before.values())
        or images["after"] != expected
        or not all(
            images[field] is True
            for field in ("same_runtime_config", "same_base_layers", "same_distribution_versions")
        )
    ):
        raise ValueError("Images differ from the declared dependency intervention")
    report = audit(archive)
    raw = read_inputs(archive)
    dataset = (archive / "published-dataset.json").read_bytes()
    if digest(dataset) != DATASET:
        raise ValueError("The published Hard dataset differs from the archived bytes")
    tasks = {task_key(row): row for row in load_suite("hard", cache)}
    roster = tuple(tasks[key] for key in offline_task_keys("hard"))
    paper = {row["task_id"]: row for row in json.loads(dataset)}
    completions = json.loads(raw["published-problem-content.json"])["models"][MODEL]
    original = {
        (row["task"], row["sample"]): row
        for row in map(json.loads, raw["comparison-judgments.jsonl"].splitlines())
    }
    cohorts = {
        arm: freeze_native_cohort(
            roster,
            cache=cache,
            suite="hard",
            population="offline_143",
            image=images[arm],
            extraction=EXTRACTION,
            exception_policy=EXCEPTIONS,
            label="Quantum Leap Hard released tests and runtime " + arm,
            excluded=offline_exclusions("hard"),
        )
        for arm in ARMS
    }
    payloads, cases = {}, []
    for task in roster:
        key = task_key(task)
        doc = paper[task.public.task_id]
        public = task.public.model_copy(
            update={"prompt": doc["prompt"], "entry_point": doc["entry_point"]}
        )
        released = task.model_copy(update={"public": public, "upstream_test": doc["test"]})
        check_test_shape(released)
        for index, row in enumerate(completions[task.public.task_id]):
            prior = original[key, index]
            payload = native_payload(released, row["code"], EXTRACTION)
            if prior["code_sha256"] != payload["completion_sha256"]:
                raise ValueError(f"Published answer differs for {key} sample {index}")
            payload["exception_policy"] = EXCEPTIONS
            wire = canonical(payload)
            if len(wire) > MAX_PAYLOAD_BYTES:
                raise ValueError("A published sample exceeds the frozen payload limit")
            stem = f"{int(key.rsplit('/', 1)[-1]):03d}-{index}"
            payloads[stem] = (wire, payload.get("extraction_error") is not None)
            cases.append(
                {
                    "id": stem,
                    "task": key,
                    "sample": index,
                    "completion_sha256": payload["completion_sha256"],
                    "program_sha256": payload.get("code_sha256"),
                    "payload_sha256": digest(wire),
                    "test_sha256": digest(doc["test"].encode()),
                    "published_outcome": row["passed"],
                    "prior_native_outcome": prior["graybench_outcome"],
                    "same_published_prompt": doc["prompt"].split() == task.public.prompt.split(),
                    "same_published_entry_point": public.entry_point == task.public.entry_point,
                }
            )
    if len(cases) != 715 or sum(c["published_outcome"] for c in cases) != 308:
        raise ValueError("The 715-answer offline cohort was not reproduced")
    plan = {
        "schema": "graybench_quantum_leap_hard_environment_plan_v1",
        "paper_revision": report["paper_artifact_commit"],
        "source_hashes": {**report["input_sha256"], "published-dataset.json": DATASET},
        "runner_sha256": digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
        "cohorts": {arm: cohorts[arm].digest for arm in ARMS},
        "engine_source_digest": cohorts["healthy"].source_digest,
        "settings": {
            "extraction": EXTRACTION,
            "exceptions": EXCEPTIONS,
            "namespace": "shared_globals_v1",
            "timeout_seconds": 120.0,
        },
        "images": images,
        "cases": cases,
        "planned_judgments": len(cases) * len(ARMS),
        "provider_requests": 0,
    }
    return plan, cohorts, roster, payloads


def read_case(folder, plan, plan_sha, case, arm, *, wire=None):
    path = folder / f"{case['id']}-{arm}.json"
    row = json.loads(path.read_bytes())
    expected = {
        "case": case["id"],
        "arm": arm,
        "plan_sha256": plan_sha,
        "image": plan["images"][arm],
        "payload_sha256": case["payload_sha256"],
    }
    if (
        any(row.get(key) != value for key, value in expected.items())
        or row["outcome"] not in OBSERVED
    ):
        raise ValueError(f"Changed case receipt: {path.name}")
    if row["worker_result_sha256"] != identity(row["worker"]):
        raise ValueError(f"Changed worker receipt: {path.name}")
    if row["worker"] and row["worker"]["status"] != row["outcome"]:
        raise ValueError(f"Changed worker outcome: {path.name}")
    if wire is not None and digest(wire) != row["payload_sha256"]:
        raise ValueError(f"Changed payload: {path.name}")
    return row


def run(plan, cohorts, roster, payloads, cache, folder, workers, cases):
    judges = {arm: NativeJudge(cohorts[arm], roster, cache=cache) for arm in ARMS}
    plan_sha = identity(plan)

    def evaluate(item):
        index, case = item
        wire, rejected = payloads[case["id"]]
        for arm in ARMS if index % 2 == 0 else ARMS[::-1]:
            path = folder / f"{case['id']}-{arm}.json"
            if path.exists():
                read_case(folder, plan, plan_sha, case, arm, wire=wire)
                continue
            condition = {
                "case": case["id"],
                "arm": arm,
                "plan_sha256": plan_sha,
                "image": plan["images"][arm],
                "payload_sha256": case["payload_sha256"],
            }
            if rejected:
                worker, evidence, outcome = (
                    {},
                    {"reason": "fixed_extraction_rejection"},
                    "candidate_error",
                )
            else:
                result = judges[arm]._execute(wire, identity(condition), {"replay": condition})
                evidence, outcome = result.evidence, result.outcome
                worker = evidence.get("worker_result", {})
            artifact = {
                **condition,
                "outcome": outcome,
                "worker": worker,
                "worker_result_sha256": identity(worker),
                "evidence_sha256": identity(evidence),
            }
            with path.open("xb") as stream:
                stream.write(canonical(artifact))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, _ in enumerate(pool.map(evaluate, enumerate(cases)), 1):
            if index % 50 == 0:
                print(f"{index}/{len(cases)} paired answer slots recorded.", flush=True)


def verify(plan, folder):
    plan_sha = identity(plan)
    required = {f"{case['id']}-{arm}.json" for case in plan["cases"] for arm in ARMS}
    if {p.name for p in folder.iterdir()} != required:
        raise ValueError("Both arms must preserve the full planned evidence roster")
    summary = {
        arm: {
            "outcomes": Counter(),
            "label_transitions": Counter(),
            "published_pass_matches": 0,
            "published_fail_matches": 0,
            "difference_reasons": Counter(),
        }
        for arm in ARMS
    }
    residue = []
    for case in plan["cases"]:
        for arm in ARMS:
            row = read_case(folder, plan, plan_sha, case, arm)
            outcome, paper = row["outcome"], case["published_outcome"]
            state = (
                "held"
                if outcome == "infrastructure_error"
                else ("pass" if outcome == "pass" else "nonpass")
            )
            stats = summary[arm]
            stats["outcomes"][outcome] += 1
            stats["label_transitions"][
                f"published_{'pass' if paper else 'nonpass'} -> {state}"
            ] += 1
            stats["published_pass_matches"] += paper and state == "pass"
            stats["published_fail_matches"] += not paper and state == "nonpass"
            if state != ("pass" if paper else "nonpass"):
                entry = {
                    "case": case["id"],
                    "task": case["task"],
                    "sample": case["sample"],
                    "arm": arm,
                    "paper_pass": paper,
                    "outcome": outcome,
                    "phase": row["worker"].get("phase"),
                    "exception": row["worker"].get("exception_type"),
                }
                residue.append(entry)
                stats["difference_reasons"][f"{entry['phase']}/{entry['exception']}"] += 1
    return {
        "schema": "graybench_quantum_leap_hard_environment_replay_v1",
        "plan_sha256": plan_sha,
        "receipt_set_sha256": identity(
            {name: digest((folder / name).read_bytes()) for name in sorted(required)}
        ),
        "answers": len(plan["cases"]),
        "published_passes": sum(case["published_outcome"] for case in plan["cases"]),
        "prior_native_passes": sum(
            case["prior_native_outcome"] == "pass" for case in plan["cases"]
        ),
        "judgments": len(required),
        "provider_requests": 0,
        "publication_eligible": False,
        "conditions": summary,
        "residual_cases": residue,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("plan", "run", "verify"))
    for name in ("archive", "cache", "images", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    args = cli.parse_args()
    plan, cohorts, roster, payloads = prepare(
        args.archive, args.cache, json.loads(args.images.read_bytes())
    )
    plan_path = args.output / "plan.json"
    folder = args.output / "cases"
    if args.action == "plan":
        args.output.mkdir()
        folder.mkdir()
        with plan_path.open("xb") as out:
            out.write(canonical(plan))
        print(json.dumps({"plan_sha256": identity(plan), "judgments": plan["planned_judgments"]}))
    else:
        if plan_path.read_bytes() != canonical(plan):
            raise ValueError("The frozen plan differs from the rebuilt inputs")
        if args.action == "run":
            run(plan, cohorts, roster, payloads, args.cache, folder, args.workers, plan["cases"])
        print(json.dumps(verify(plan, folder), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
