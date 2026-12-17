"""Census named randomness calls and calculate pinned ideal-sampling rejection rates."""

import argparse
import ast
import hashlib
import json
import math
from pathlib import Path

from graybench.datasets import EXTERNAL_IDS, PINS, load_suite
from graybench.native_assembly import native_payload
from graybench.provenance import source_manifest

SAMPLERS = {"Sampler", "SamplerV2", "StatevectorSampler", "BackendSamplerV2"}
RANDOM_NAMES = {
    "random",
    "rand",
    "randint",
    "randn",
    "randrange",
    "choice",
    "default_rng",
    "dirichlet",
    "seed",
    "sample_counts",
    "sample_memory",
    "shuffle",
    "permutation",
}
PROBABILITY_BASES = {
    1: "Strict 40%-60% band for the first Bell histogram bin.",
    14: "Both Bell outcomes must appear in 100 sampled shots.",
    28: "Both bins of both Bell histogram series must round to 0.5.",
    47: "Both fair-coin counts of 2,000 shots must round to 0.5.",
    51: "The Hadamard-prepared receiver count must round to 0.5.",
    66: "Each of three W-state bins must contain 300 through 400 shots.",
}


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def indicators(program):
    functions = set()
    for node in ast.walk(ast.parse(program)):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        name = (
            function.id
            if isinstance(function, ast.Name)
            else getattr(function, "attr", "")
        )
        if name in SAMPLERS or name in RANDOM_NAMES or name.startswith("random_"):
            functions.add(ast.unparse(function))
    return sorted(functions)


def binomial(shots, accepted):
    values = tuple(k for k in range(shots + 1) if accepted(k))
    rejected = sum(math.comb(shots, k) for k in range(shots + 1) if not accepted(k))
    return {
        "shots": shots,
        "accepted_counts_inclusive": [values[0], values[-1]],
        "ideal_rejection_probability": rejected / 2**shots,
    }


def rounded(shots, k):
    return round(k / shots, 1) == round((shots - k) / shots, 1) == 0.5


def w_state():
    shots = 1024
    accepted = sum(
        math.comb(shots, first) * math.comb(shots - first, second)
        for first in range(300, 401)
        for second in range(300, 401)
        if 300 <= shots - first - second <= 400
    )
    return {
        "shots": shots,
        "accepted_each_count_inclusive": [300, 400],
        "ideal_rejection_probability": (3**shots - accepted) / 3**shots,
    }


def estimate_cases():
    histogram = binomial(1000, lambda k: rounded(1000, k))
    histogram["ideal_rejection_probability_either_of_two_independent_series"] = (
        1 - (1 - histogram["ideal_rejection_probability"]) ** 2
    )
    return {
        1: binomial(1000, lambda k: 0.4 < k / 1000 < 0.6),
        14: binomial(100, lambda k: 1 <= k <= 99),
        28: histogram,
        47: binomial(2000, lambda k: rounded(2000, k)),
        51: binomial(1024, lambda k: round(k / 1024, 1) == 0.5),
        66: w_state(),
    }


def collect(cache):
    records = []
    for suite in ("normal", "hard"):
        for task in load_suite(suite, cache):
            number = int(task.public.task_id.rsplit("/", 1)[1])
            payload = native_payload(
                task, task.canonical_solution, "unique_entrypoint_fence_v7"
            )
            code = payload.get("public_prefix", "") + payload.get("code", "")
            records.append(
                {
                    "task_key": f"{suite}/{task.public.task_id}",
                    "task_digest": task.digest,
                    "test_sha256": sha(task.upstream_test),
                    "canonical_completion_sha256": payload["completion_sha256"],
                    "offline": number not in EXTERNAL_IDS,
                    "test_indicators": indicators(task.upstream_test),
                    "canonical_indicators": indicators(code),
                    "canonical_extraction_error": payload.get("extraction_error"),
                }
            )
    return records


def verify_pinned_clauses(records, rates):
    families = {
        number: [
            row["test_sha256"]
            for row in records
            if row["task_key"].endswith(f"/{number}")
        ]
        for number in rates
    }
    assert len(records) == 302 and all(
        len(fingerprints) == 2 for fingerprints in families.values()
    )
    return {
        str(number): {
            "rule": PROBABILITY_BASES[number],
            "pinned_test_sha256s": families[number],
            **result,
        }
        for number, result in rates.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    records = collect(args.cache)
    offline = [row for row in records if row["offline"]]
    report = {
        "schema": "graybench_native_static_sampling_census_v1",
        "engine_source_digest": source_manifest()["digest"],
        "source_pins": PINS,
        "offline_tasks": len(offline),
        "offline_test_indicators": sum(bool(row["test_indicators"]) for row in offline),
        "offline_reference_indicators": sum(
            bool(row["canonical_indicators"]) for row in offline
        ),
        "ideal_distribution_calculations": verify_pinned_clauses(
            records, estimate_cases()
        ),
        "provider_requests": 0,
        "records": records,
    }
    raw = (
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()
    if args.check:
        assert args.output.read_bytes() == raw
    else:
        with args.output.open("xb") as handle:
            handle.write(raw)
    print("Census SHA-256", hashlib.sha256(raw).hexdigest())
    print("Scanned", len(records), "records,", len(offline), "offline")
    print(
        "Named indicators",
        report["offline_test_indicators"],
        "tests and",
        report["offline_reference_indicators"],
        "canonical solutions",
    )


if __name__ == "__main__":
    main()
