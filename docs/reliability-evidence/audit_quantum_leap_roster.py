"""Recompute Quantum Leap Table 2 pass@1 on the full and GrayBench task-ID rosters."""

import argparse
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha1, sha256
from pathlib import Path
from urllib.request import urlopen

from graybench.qhe_population import OFFLINE_SOURCE_DIGESTS, offline_task_keys

REPOSITORY = "QSCSoftwareEcosystem/quantum-leaderboard"
REVISION = "1c4a349094524b15e99171fa57c10a05d09e3f71"
SOURCE = "https://arxiv.org/html/2610.28678v1#S4.T2"
RELEASE_PATH = re.compile(
    r"data/results/(.+)/qiskit_humaneval_(standard|hard)/(results_\d{8}_\d{6}\.json)"
)
# Transcribed pass@1 percentages in the Standard and Hard columns of Table 2.
TABLE = {
    "qiskit/granite-8b-qiskit": ("20.5", "11.4"),
    "qwen2.5-coder-14b-qiskit": ("53.8", "22.3"),
    "mistral-small-3.2-24b-qiskit": ("67.2", "23.4"),
    "quantum-rag": ("41.3", "8.5"),
    "meta-llama/Llama-3.1-8B": ("5.7", "0.1"),
    "mistralai/Mistral-7B-Instruct-v0.3": ("9.4", "0.4"),
    "google/gemma-3-4b-it": ("65.2", "0.1"),
    "meta-models/Muse-Glimmer-30B": ("95.1", "28.3"),
    "gpt-5": ("46.5", "24.1"),
    "gemini-3-flash-preview": ("62.8", "32.6"),
    "gemini-3.6-flash": ("64.0", "40.8"),
    "claude-opus-4-6": ("71.7", "44.1"),
    "claude-fable-5-1": ("70.7", "56.0"),
    "gemini-3.1-pro-preview": ("97.6", "58.1"),
    "gpt-6-astra": ("98.7", "63.8"),
}
ROSTER_HASH = "02c8575f8959d4bcee9e092fe14c4b6b57196a66f96e7d71b83aecfc31fd58a6"


def sha(data):
    return sha256(data).hexdigest()


def percent(passes, samples, places):
    return str((Decimal(100) * passes / samples).quantize(Decimal(places), ROUND_HALF_UP))


def verify_frontier_roster(frontier_roster, offline):
    pinned = frontier_roster.read_bytes()
    assert sha(pinned) == ROSTER_HASH
    for campaign in json.loads(pinned)["campaigns"]:
        suite = campaign["suite"]
        assert tuple(campaign["task_keys"]) == offline_task_keys(suite)
        assert {key.split("/", 1)[1] for key in campaign["task_digests"]} == offline[suite]


def run(folder, frontier_roster=None):
    offline = {
        suite: {key.split("/", 1)[1] for key in offline_task_keys(suite)}
        for suite in ("normal", "hard")
    }
    if frontier_roster is not None:
        verify_frontier_roster(frontier_roster, offline)
    raw_dir = folder / "quantum-leap-pinned-runs"
    raw_dir.mkdir(exist_ok=True)
    tree_path = raw_dir / "tree.json"
    if not tree_path.exists():
        tree_path.write_bytes(
            subprocess.check_output(
                ["gh", "api", f"repos/{REPOSITORY}/git/trees/{REVISION}?recursive=1"]
            )
        )
    tree_bytes = tree_path.read_bytes()
    tree = json.loads(tree_bytes)
    assert tree["sha"] == REVISION and not tree["truncated"]
    entries = [row for row in tree["tree"] if RELEASE_PATH.fullmatch(row["path"])]
    all_ids = {f"qiskitHumanEval/{number}" for number in range(151)}
    assert set(offline) == {"normal", "hard"} and all(ids <= all_ids for ids in offline.values())

    def summarize(entry):
        model, split, _ = RELEASE_PATH.fullmatch(entry["path"]).groups()
        suite = "normal" if split == "standard" else "hard"
        blob = entry["sha"]
        cache = raw_dir / f"{blob}.json"
        if cache.exists():
            data = cache.read_bytes()
        else:
            with urlopen(
                f"https://raw.githubusercontent.com/{REPOSITORY}/{REVISION}/{entry['path']}",
                timeout=30,
            ) as response:
                data = response.read()
        git_blob = f"blob {len(data)}\0".encode() + data
        assert len(data) == entry["size"] and sha1(git_blob).hexdigest() == blob
        if not cache.exists():
            cache.write_bytes(data)
        result = json.loads(data)
        tasks = result["raw_task_results"]
        checks = {key: [row["passed"] for row in rows] for key, rows in tasks.items()}
        row = {
            "paper_table_model_id": model,
            "model_id_in_release": result["assistant"],
            "suite": suite,
            "timestamp_in_release": result["timestamp"],
            "source_path": entry["path"],
            "git_blob": blob,
            "sha256": sha(data),
            "recorded_task_count": len(tasks),
            "recorded_sample_count": sum(map(len, checks.values())),
            "config_in_release": result["config"],
        }
        if set(checks) != all_ids or any(len(x) != 5 for x in checks.values()):
            return dict(row, state="incomplete_roster")
        assert all(type(flag) is bool for flags in checks.values() for flag in flags)
        full = sum(sum(flags) for flags in checks.values())
        retained = sum(sum(checks[task]) for task in offline[suite])
        return dict(
            row,
            state="complete_roster",
            full_passes=full,
            offline_passes=retained,
            removed_passes=full - retained,
            per_task_pass_flags_sha256=sha(json.dumps(checks, sort_keys=True).encode()),
            full_percent_1dp=percent(full, 755, "0.1"),
            offline_percent_2dp=percent(retained, 715, "0.01"),
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        releases = sorted(pool.map(summarize, entries), key=lambda entry: entry["source_path"])
    assert set(TABLE) == {r["paper_table_model_id"] for r in releases}
    comparisons = []
    for model, (normal, hard) in TABLE.items():
        for suite, value in (("normal", normal), ("hard", hard)):
            candidates = [
                r for r in releases if r["paper_table_model_id"] == model and r["suite"] == suite
            ]
            matches = [r for r in candidates if r.get("full_percent_1dp") == value]
            state = {0: "unresolved", 1: "verified_from_release"}.get(
                len(matches), "ambiguous_release"
            )
            comparisons.append(
                {
                    "model_id": model,
                    "suite": suite,
                    "paper_percent": value,
                    "state": state,
                    "matching_run_paths": [r["source_path"] for r in matches],
                    "offline_pass_counts": sorted({r["offline_passes"] for r in matches}),
                    "distinct_matching_flag_sets": len(
                        {r["per_task_pass_flags_sha256"] for r in matches}
                    ),
                }
            )
    return {
        "schema": "graybench_quantum_leap_roster_comparison_v1",
        "release_revision": REVISION,
        "source_table": SOURCE,
        "graybench_offline_source_digests": OFFLINE_SOURCE_DIGESTS,
        "paper_samples_per_task": 5,
        "retained_task_count_per_suite": 143,
        "excluded_ids": {suite: sorted(all_ids - ids) for suite, ids in offline.items()},
        "comparisons": comparisons,
        "release_runs": releases,
        "new_model_requests": 0,
        "candidate_executions": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Directory for the pinned public inputs")
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--frontier-roster", type=Path, help="Optional frozen GrayBench run roster")
    parser.add_argument(
        "--check", action="store_true", help="Verify instead of writing the receipt"
    )
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    output = run(args.cache, args.frontier_roster)
    if args.check:
        if json.loads(args.receipt.read_bytes()) != output:
            parser.exit(1, "Published roster receipt differs\n")
    else:
        args.receipt.write_text(
            json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    cells = len(output["comparisons"])
    runs = len(output["release_runs"])
    print(f"{cells} model-suite cells, {runs} release files")
