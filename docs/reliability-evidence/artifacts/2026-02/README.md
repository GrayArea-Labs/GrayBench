# February 2026 GrayBench Hard archive

These are the original public exports for the [historical Qwen comparison](../../native-normal-replay-and-qwen-baseline-2026-12-03.md#comparison-with-the-february-graybench-hard-runs). The February setup used different prompts, software and grading rules. Keep these runs separate from the [December results](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results).

The [snapshot](benchmark-snapshot.json) lists 16 runs. Each `run_id` is a key in the [task export](benchmark-tasks.json) under `runs`. Each run has 151 distinct task IDs. Counting the true `passed` values reproduces the total for each run.

## Original file checksums

Run `sha256sum benchmark-*.json` in this directory to compare the files with the original exports.

```text
69d1c5a4d564effb3c699e9f3ce50e51ef268d9ee7d322862892621ef60ba68c  benchmark-snapshot.json
bc40ee93f057a7d45df683e12f82b538a009ae481961b07f2ecebab41255baf0  benchmark-tasks.json
```
