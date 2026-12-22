# GrayBench engine

A Python 3.12 implementation of the [reliability plan](../docs/RELIABILITY_PLAN.md).
The engine is under development and is **not certified for model ranking**.
The archived V2 package in `archive/v2/` and its pilot results remain historical evidence.
Engine version 3 and graph protocol 4 are different version identifiers.

## Install

Run from this directory:

```sh
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit python -m graybench.cli doctor --check --cache ../data/datasets
uv run --locked --extra dataset --extra qiskit python -m graybench.cli inventory ../data/datasets --download
```

`doctor --check` reports whether Docker answers, the pinned datasets match
their SHA-256 pins, the locked images exist and a model's credential variable
is set. It exits 1 when a check fails. See
[Install and check the engine](../docs/guide/install.md).

## Run an experiment

One experiment file declares the track, model, dataset cache, images and
controls. `graybench run` plans the run, creates the ledger, checks the
controls, sends the model requests, judges the answers and exports a verified
ledger bundle. It stops before the first billable request until you pass
`--confirm-spend`.

```sh
gb() {
  uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"
}

gb images build
gb run examples/ollama-native-task0.toml
gb run examples/ollama-native-task0.toml --confirm-spend
gb status examples/ollama-native-task0.toml
gb report RUN_DIR/run.sqlite RUN_ID results.csv
```

Add `--dispatch batch` to send the same experiment as a provider batch job.
See [Run an experiment](../docs/guide/run-an-experiment.md).

## Guide

| Page | Covers |
| :--- | :--- |
| [Install and check the engine](../docs/guide/install.md) | Locked install, `doctor --check`, dataset inventory. |
| [Run an experiment](../docs/guide/run-an-experiment.md) | `graybench run`, `status`, `images` and the experiment file keys. |
| [One-task Ollama run](../docs/guide/ollama-walkthrough.md) | The low-level commands for one Native task. |
| [Run a provider batch](../docs/guide/provider-batch.md) | Batch jobs, recovery and matched batch comparisons. |
| [Providers and transport](../docs/guide/providers.md) | Adapters, credentials, request evidence and streamed responses. |
| [Plan and run campaigns](../docs/guide/campaigns.md) | `campaign-plan`, extraction policies and `campaign-run`. |
| [Native track](../docs/guide/native-track.md) | `native-plan`, answer formats and reference scans. |
| [Protected track](../docs/guide/protected-track.md) | `protected-plan` and value contracts. |
| [Oracle review and task admission](../docs/guide/oracle-review.md) | Authored controls and admission inventories. |
| [Reports, comparisons and bundles](../docs/guide/reports-and-bundles.md) | Summaries, comparisons, exports and signing. |
| [Reference and regression checks](../docs/guide/regression.md) | Reference scans and the test suite. |

The Qiskit HumanEval task and execution conditions are in
[QHE conditions](../docs/benchmarks/qhe/conditions.md). The evaluator and
parser images are built from [runtime](runtime/README.md).

## Layout

| Path | Contents |
| :--- | :--- |
| `src/graybench/` | The engine package and the `graybench` CLI. |
| `examples/` | Experiment files, model specs, controls and condition maps. |
| `runtime/` | Evaluator image recipe and the regression runner. |
| `parser/` | QPY parser image recipe. |
| `native/` | Experimental registered native storage image. |
| `review/` | Diagnostic scripts for graph ownership reviews. |
| `scripts/` | Maintenance scripts, including `run_full_regression.py`. |
| `tests/` | The pytest suite. See [CONTRIBUTING](../CONTRIBUTING.md) for the test tiers. |
