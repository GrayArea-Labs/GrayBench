"""Freeze and replay the original Bell-histogram reference without provider access."""

import argparse
import hashlib
import json
import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from graybench.identity import identity

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
SOURCE = "f79dbff25f433e00e88231bb66a5b100aa713fee63096030b9dfdd1009023cb7"
EXTRACTION = "unique_entrypoint_fence_v7"
SUITES = ("normal", "hard")
REPEATS = 300
BINS = {"balanced": 500, "inside-rounding-band": 451, "outside-rounding-band": 450}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(record):
    return json.dumps(
        record, sort_keys=True, ensure_ascii=True, allow_nan=False
    ).encode()


def write(path, record):
    with path.open("xb") as handle:
        handle.write(encode(record) + b"\n")


def histogram_witness(zeros):
    return (
        "from qiskit.visualization import plot_histogram\n\n"
        "def visualize_bell_states():\n"
        "    return plot_histogram([{'00': 500, '11': 500}, "
        f"{{'00': {zeros}, '11': {1000 - zeros}}}], "
        "legend=['Phi plus', 'Phi minus'])\n"
    )


def schedule():
    for case in BINS:
        yield tuple(f"{suite}/{case}" for suite in SUITES)
    for _ in range(REPEATS):
        yield tuple(f"{suite}/canonical" for suite in SUITES)


def prepare(cache):
    from graybench.datasets import load_suite
    from graybench.native_assembly import native_payload
    from graybench.native_cohort import freeze_native_cohort, task_key
    from graybench.native_judge import NativeJudge
    from graybench.provenance import source_manifest

    assert source_manifest()["digest"] == SOURCE
    runners, inputs = {}, {}
    for suite in SUITES:
        tasks = load_suite(suite, cache)
        (task,) = (
            task for task in tasks if task.public.task_id == "qiskitHumanEval/28"
        )
        cohort = freeze_native_cohort(
            (task,),
            cache=cache,
            suite=suite,
            population="custom_development",
            image=IMAGE,
            extraction=EXTRACTION,
            exception_policy="test_exception_is_failure_v1",
            label="task28-native-bell-histogram-calibration",
            excluded={
                task_key(other): "out_of_diagnostic_scope"
                for other in tasks
                if other != task
            },
        )
        judge = NativeJudge(cohort, (task,), cache=cache)
        completions = {name: histogram_witness(zeros) for name, zeros in BINS.items()}
        completions["canonical"] = task.canonical_solution
        for name, completion in completions.items():
            key = f"{suite}/{name}"
            payload = native_payload(task, completion, EXTRACTION)
            assert "extraction_error" not in payload
            runners[key] = (judge, task, completion)
            inputs[key] = {
                "task_key": task_key(task),
                "task_digest": task.digest,
                "upstream_test_sha256": sha(task.upstream_test.encode()),
                "completion_sha256": payload["completion_sha256"],
                "code_sha256": payload["code_sha256"],
                "judge_digest": identity(judge.configuration(task)[1]),
            }
    return runners, {
        "schema": "graybench_native_bell_histogram_repeat_v1",
        "source_digest": SOURCE,
        "image": IMAGE,
        "collector_sha256": sha(Path(__file__).read_bytes()),
        "extraction": EXTRACTION,
        "provider_requests": 0,
        "containers_in_parallel": 2,
        "pairs": [list(pair) for pair in schedule()],
        "inputs": inputs,
    }


def execute(item):
    judge, task, completion = item
    start = time.monotonic()
    result = judge.evaluate(task, completion)
    return asdict(result), round(time.monotonic() - start, 6)


def run(output, digest, runners, plan):
    previous = digest
    ordinal = 0
    with (
        (output / "trials.jsonl").open("xb") as handle,
        ThreadPoolExecutor(2) as workers,
    ):
        for pair in plan["pairs"]:
            results = list(workers.map(execute, (runners[key] for key in pair)))
            for key, (result, elapsed) in zip(pair, results, strict=True):
                ordinal += 1
                row = {
                    "ordinal": ordinal,
                    "key": key,
                    "previous_sha256": previous,
                    "duration_seconds": elapsed,
                    "verdict": result,
                }
                previous = sha(encode(row))
                handle.write(encode({**row, "sha256": previous}) + b"\n")
            handle.flush()
            for key, (result, _) in zip(pair, results, strict=True):
                case = key.split("/", 1)[1]
                if case in BINS:
                    expected = "fail" if case == "outside-rounding-band" else "pass"
                    assert result["outcome"] == expected, (
                        f"Boundary control disagreed for {key}"
                    )
            if ordinal == 6 or ordinal % 100 == 0:
                print(f"Recorded {ordinal} trials", flush=True)


def theoretical_probability():
    shots = 1000
    accepted = [
        k
        for k in range(shots + 1)
        if round(k / shots, 1) == round((shots - k) / shots, 1) == 0.5
    ]
    lo, hi = min(accepted), max(accepted)
    single_fail = (
        sum(math.comb(shots, k) for k in range(shots + 1) if not lo <= k <= hi)
        / 2**shots
    )
    return {
        "shots_per_series": shots,
        "accepted_zero_counts_inclusive": [lo, hi],
        "outside_range_one_ideal_series": single_fail,
        "outside_range_either_of_two_independent_ideal_series": 1
        - (1 - single_fail) ** 2,
    }


def verify(output, digest, plan):
    previous = digest
    counts = {key: Counter() for key in plan["inputs"]}
    nonpasses = []
    with (output / "trials.jsonl").open("rb") as handle:
        for ordinal, key in enumerate(
            (key for pair in plan["pairs"] for key in pair), 1
        ):
            line = handle.readline()
            assert line, f"Missing verdict {ordinal}"
            row = json.loads(line)
            current = row.pop("sha256")
            assert current == sha(encode(row)) and row["previous_sha256"] == previous
            assert (row["ordinal"], row["key"]) == (ordinal, key)
            verdict, pins = row["verdict"], plan["inputs"][key]
            evidence = verdict["evidence"]
            assert (
                verdict["judge_digest"]
                == pins["judge_digest"]
                == identity(evidence["manifest"])
            )
            assert evidence["completion_sha256"] == pins["completion_sha256"]
            assert evidence["code_sha256"] == pins["code_sha256"]
            outcome = verdict["outcome"]
            counts[key][outcome] += 1
            if outcome != "pass":
                nonpasses.append(
                    {
                        "ordinal": ordinal,
                        "key": key,
                        "outcome": outcome,
                        "worker": evidence.get("worker_result"),
                    }
                )
            previous = current
        assert not handle.readline(), "Unexpected additional trial"
    for suite in SUITES:
        for name in BINS:
            expected = "fail" if name == "outside-rounding-band" else "pass"
            assert counts[f"{suite}/{name}"] == {expected: 1}
    return {
        "plan_sha256": digest,
        "chain_head": previous,
        "provider_requests": 0,
        "canonical_trials_per_suite": REPEATS,
        "observed_outcomes": {key: dict(count) for key, count in counts.items()},
        "nonpasses": nonpasses,
        "theoretical_probability": theoretical_probability(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "run", "verify"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    plan_path = args.output / "plan.json"
    if args.command == "freeze":
        _, plan = prepare(args.cache)
        write(plan_path, plan)
        print(sha(plan_path.read_bytes()))
        return
    raw_plan = plan_path.read_bytes()
    digest = sha(raw_plan)
    assert digest == args.plan_sha256
    plan = json.loads(raw_plan)
    assert plan["collector_sha256"] == sha(Path(__file__).read_bytes())
    assert plan["pairs"] == [list(pair) for pair in schedule()]
    if args.command == "run":
        runners, rebuilt = prepare(args.cache)
        assert rebuilt == plan
        run(args.output, digest, runners, plan)
    receipt = verify(args.output, digest, plan)
    if args.command == "run":
        write(args.output / "verified.json", receipt)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
