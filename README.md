<p align="center">
  <img src="assets/graybench-hero.png" alt="GrayBench: reproducible and tamper-resistant quantum code evaluation by Gray Area Labs" width="100%" />
</p>

<p align="center">
  <a href="https://www.python.org/downloads/release/python-3120/"><img src="https://img.shields.io/badge/Python-3.12-181818?style=flat-square&labelColor=0a0a0a" alt="Python 3.12" /></a>
  <a href="https://github.com/Qiskit/qiskit"><img src="https://img.shields.io/badge/Qiskit-2.4.2%20Pinned-181818?style=flat-square&labelColor=0a0a0a" alt="Qiskit 2.4.2 Pinned" /></a>
  <a href="engine/runtime/README.md"><img src="https://img.shields.io/badge/Sandbox-Docker%20Immutable-181818?style=flat-square&labelColor=0a0a0a" alt="Immutable Docker Sandbox" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-181818?style=flat-square&labelColor=0a0a0a" alt="License: MIT" /></a>
</p>

<p align="center">
  <a href="#results-and-citation">Results</a> ·
  <a href="#quickstart-run-an-experiment">Quickstart</a> ·
  <a href="#tracks">Tracks</a> ·
  <a href="#quickstart-prepare-a-plan">Full-suite plans</a> ·
  <a href="#evidence">Evidence</a> ·
  <a href="docs/guide/README.md">Engine guide</a>
</p>

GrayBench is Gray Area Labs' evaluation engine for the Qiskit HumanEval
code-generation benchmark, in its Normal and Hard suites. A run freezes the
model spec, the dataset hashes, the `sha256:` ID of the Docker evaluator
image and every prepared request before it sends one. The ledger then records
each raw response, extraction decision and judgment in a hash chain, so anyone
with the ledger can replay and verify the run.

The engine is under development and is not certified for model rankings.
[GrayBench 3.0.0a1](https://github.com/GrayArea-Labs/GrayBench/releases/tag/v3.0.0a1)
is its first packaged preview. The historical V2 implementation is archived in
[`archive/v2/`](archive/v2/README.md).

## Results and citation

[Explore the results](https://grayarealabs.com/benchmarks) or
[download the dataset on Hugging Face](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results).

The December 17, 2026 snapshot has 3,624 first attempts: six models, 151
tasks and four conditions (Native and Protected, each in Normal and Hard).
The [dataset card](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/blob/9910ba83815a03448b532277ce9ae47947008916/README.md)
lists the models and counts. Each condition has the 143 offline tasks and
eight revised service tasks. These are development results. Compare models
only within one track and difficulty, because Native and Protected use
different prompts and graders.

The [CSV](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/blob/main/results.csv)
has one row per attempt. `outcome` is the published verdict and `original` is
the verdict before review. The dataset includes the prompts in JSON and leaves
out model answers. `graybench report` writes the same columns for a new run.

If you use these results, cite the
[December snapshot](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/tree/9910ba83815a03448b532277ce9ae47947008916)
and credit [Qiskit HumanEval](https://github.com/qiskit-community/qiskit-human-eval)
for the tasks. The results are licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). For a new run, also
report the GrayBench commit, track, difficulty and model settings.

```bibtex
@misc{grayarealabs2026graybench,
  author = {{Gray Area Labs}},
  title = {{GrayBench} results},
  year = {2026},
  howpublished = {Hugging Face Datasets},
  note = {December 17 snapshot, revision 9910ba8},
  url = {https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/tree/9910ba83815a03448b532277ce9ae47947008916}
}
```

## What the engine checks

| Check | How |
| :--- | :--- |
| Protected judging | Trusted tests run outside the candidate container. A separate parser image reads QPY files, so candidate code cannot read the tests or forge a verdict. |
| Controls before and after | Each task has an authored passing answer and an authored failing answer. Both run in local Docker before the first request and after the last judgment. A failed control before blocks dispatch, and a failed control after leaves the run unscored. |
| Ledger | Every request, response, extraction and judgment is in a hash-chained SQLite ledger. `verify-ledger`, `ledger-bundle` and `ledger-bundle-verify` check it. |
| Paired comparisons | Two runs compared head to head must have byte-identical prepared prompts, task scope and judge policies ([paired request audit](docs/reliability-evidence/paired-comparisons.md#auditing-the-prepared-requests)). |
| Providers | OpenAI, Gemini, Anthropic, local Ollama, compatible Chat Completions endpoints and external adapters ([providers](docs/guide/providers.md)). |

```mermaid
flowchart LR
    A["1. Plan<br/>pinned datasets, model spec,<br/>sha256 Docker images"] --> B["2. Controls before<br/>passing and failing answers<br/>in local Docker"]
    B --> C["3. Observe and dispatch<br/>campaign-observe, campaign-run"]
    C --> D{"4. Judge<br/>Qiskit 2.4.2"}
    D -->|Native| E["Sandboxed Python worker<br/>original prompt and tests"]
    D -->|Protected| F["Trusted tests outside the container<br/>separate QPY parser image"]
    E --> G["5. Controls after,<br/>verify-ledger,<br/>ledger-bundle-verify"]
    F --> G
```

## Quickstart: run an experiment

Install [`uv`](https://docs.astral.sh/uv/), then run from `engine/`. The
inventory step downloads the two pinned datasets and checks their hashes.

```sh
cd engine
uv sync --locked --extra dataset --extra qiskit
gb() { uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"; }

gb inventory ../data/datasets --download
gb images build
gb doctor --check --cache ../data/datasets
gb run examples/ollama-native-task0.toml
gb run examples/ollama-native-task0.toml --confirm-spend
```

`images build` builds the evaluator and parser images and records their IDs
in `images.lock.json`. The first `run` freezes the plan, creates the ledger
and runs the controls. It then stops and prints what it would send. With
`--confirm-spend` it sends the requests, judges the answers, runs the closing
controls and exports a verified ledger bundle. Rerun the same command to
resume. Add `--dispatch batch` to send the experiment as a provider batch job.

The example sends Native Normal Task 0 to Qwen3 8B on local Ollama. The
[OpenAI example](engine/examples/openai-native-task0.toml) uses the
`OPENAI_API_KEY` environment variable. Model specs name the variable and never
hold the key. See [Run an experiment](docs/guide/run-an-experiment.md) for
every experiment file key.

## Tracks

| Track | How it judges | Prompt and reporting rules |
| :--- | :--- | :--- |
| Native | Runs the pinned Qiskit HumanEval prompt and original tests. Candidate code and tests share one sandboxed Python process, so candidate code can inspect the tests. `--namespace-policy separate_globals_v1` gives the checker its own globals. | Sends the original task text. The CLI default extractor is `unique_entrypoint_fence_v7`; `exact_prompt_suffix_v1` is the literal continuation condition. Report the extraction and exception policies with every score. |
| Protected | Keeps trusted tests outside the candidate container and reads QPY files in a separate parser image. Each condition freezes its public task contract and judgment rules. | The public prompt differs from Native for 141 of 143 offline tasks per suite in the checked-in plans. New plans use `unique_entrypoint_fence_v9`. Never combine Native and Protected scores. |

A standard offline run has 143 of the 151 tasks in each suite. The other eight
call IBM Quantum services, and the exclusion report lists them. The
[Extended 151 runbook](docs/reliability-evidence/qhe-151.md) covers the
151-task development views. [QHE](docs/benchmarks/qhe/README.md) lists the
populations, and [QHE conditions](docs/benchmarks/qhe/conditions.md) lists
every task condition.

## Quickstart: prepare a plan

These commands freeze full-suite plans without running them. Planning makes
no model or provider calls and needs no running model or API key. Replace
`IMAGE_ID` and `PARSER_IMAGE_ID` with the full `sha256:` IDs from
`gb images show`, or build them with the
[evaluator and parser recipe](engine/runtime/README.md).

Native plans:

```sh
for suite in normal hard; do
  gb native-plan examples/ollama-qwen3-8b.json ../data/datasets "native-$suite.json" \
    --name "native-$suite" --label "Pinned $suite offline" --suite "$suite" \
    --image IMAGE_ID --extraction unique_entrypoint_fence_v7 \
    --exception-policy test_exception_is_failure_v1
done
```

- `unique_entrypoint_fence_v7` accepts one unambiguous definition of the
  requested function, as plain text or in a code fence. It also accepts an
  indented body appended to the pinned stub. For Normal it runs the original
  public preamble first.
- `test_exception_is_failure_v1` counts an exception from a pinned test as a
  failure. An exception with candidate code in the traceback is a candidate
  error, even during the test phase.
- `--namespace-policy separate_globals_v1` keeps checker imports from
  replacing candidate imports. It is a separate judge identity, so use the
  same policy on both sides of a comparison.

<details>
<summary>Native evidence</summary>

- [Native answer formats](docs/reliability-evidence/native-answer-format-conditions.md)
- [Saved-answer replay and local Qwen comparison](docs/reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md)
- [Native chat v7 preflight](docs/reliability-evidence/ollama-generation-conformance-2026-09-27.md#offline-roster-reference-check)
- [Request parity receipt](docs/reliability-evidence/artifacts/native-namespace-prepared-request-parity-934c9aa-2026-12-08.json). Linux and Windows froze 24 plans and matched all 1,716 prepared request pairs across both namespace policies, six adapters and both offline suites, with no provider calls.

</details>

Protected plans:

```sh
for suite in normal hard; do
  gb campaign-plan examples/ollama-qwen3-8b.json ../data/datasets "protected-$suite.json" \
    --name "protected-$suite" --image IMAGE_ID --parser-image PARSER_IMAGE_ID \
    --task-conditions examples/qhe-protected-development-conditions.json \
    --offline-suite "$suite" --protocol-version 3.3 \
    --extraction unique_entrypoint_fence_v9
done
```

- `unique_entrypoint_fence_v9` keeps literal backticks in valid Python
  ([version 6 verification](docs/reliability-evidence/current-admission-review-packet.md#checks-for-parser-v6)).
  It rejects competing definitions outside one fence, accepts one empty
  trailing fence marker and accepts a wildcard import placed before the
  definition ([entry-point policy evidence](docs/reliability-evidence/extraction-protocol-v5-development.md#wildcard-imports-before-the-definition)).
- Linux and Windows reproduced all four plans, 572 prepared requests including
  the 3 MiB output limit for Task 62, with no model requests. That December 8
  check used `unique_entrypoint_fence_v6`
  ([installed planning verification](docs/reliability-evidence/artifacts/installed-readme-plan-verification-fff1c33-2026-12-08.json)).
  That receipt records separate Linux and Windows raw SHA-256 values because
  Windows wrote CRLF plan files then. Planning outputs now use LF on every OS,
  so their raw hashes no longer depend on line endings.

### Protected extractor history

A plan freezes its extractor, so replay a saved plan with the extractor it
records. The published and archived Protected evidence used these extractors:

| Evidence | Extractor | Record |
| :--- | :--- | :--- |
| December 17 Mistral Extended 151, Protected Normal and Hard | `unique_entrypoint_fence_v7` | [Protected Normal setup](docs/reliability-evidence/artifacts/mistral-extended-151-2026-12-17/protected-normal-setup.json), [Protected Hard setup](docs/reliability-evidence/artifacts/mistral-extended-151-2026-12-17/protected-hard-setup.json) |
| December 7 frontier Protected Normal saved replay | `unique_entrypoint_fence_v7` | [Saved replay](docs/reliability-evidence/artifacts/frontier-protected-astra-normal-saved-replay-2026-12-07.json) |
| December 7 Qwen3 8B Protected Hard saved replay | `unique_entrypoint_fence_v6` | [Saved replay](docs/reliability-evidence/artifacts/qwen-protected-hard-saved-replay-2026-12-07.json). The [extraction audit](docs/reliability-evidence/artifacts/qwen-protected-hard-complete-extraction-2026-12-07.json) also compares v7. |
| December 2 Protected preflight and December 8 README plan check | `unique_entrypoint_fence_v6` | [Preflight](docs/reliability-evidence/artifacts/protected-current-preflight-1328ce-2026-12-02.json), [plan check](docs/reliability-evidence/artifacts/installed-readme-plan-verification-fff1c33-2026-12-08.json) |

The December 17 snapshot also covers five other models. This repository does
not hold their setup files, so this table does not list their extractor.

### Run a plan by hand

`graybench run` performs these steps. Use them directly to inspect or recover
a run.

1. Freeze a [checkpointed control plan](docs/reliability-evidence/campaign-sentinels.md#resume-a-large-reference-check)
   with a passing and a failing authored answer for each task. Create the
   ledger with `native-create --sentinel-plan` or
   `campaign-create --sentinel-plan` and keep the returned run ID.
2. Run `sentinel-check --phase before`. A clean pass opens dispatch.
3. Record provider metadata with `campaign-observe`, then run `campaign-run`,
   which may bill the provider. Rerun it with the same ledger and run ID to
   resume after a step limit or `predispatch_metadata_unavailable`. An
   uncertain delivery needs an explicit closeout
   ([dispatch and recovery](docs/guide/campaigns.md)).
4. Run `sentinel-check --phase after`, then `summary` and `verify-ledger`.
   Export and replay the evidence with `ledger-bundle` and
   `ledger-bundle-verify`
   ([bundle verification](docs/reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md)).
5. For a comparison, freeze the paired plan before dispatch with matched task
   scope, track, prompt conditions and judge policies
   ([paired comparison procedure](docs/reliability-evidence/paired-comparisons.md)).

The [one-task Ollama walkthrough](docs/guide/ollama-walkthrough.md) runs these
commands on one task.

## Evidence

Independent review and validation on an independently authored holdout remain
open.

| Milestone | What was checked | Record |
| :--- | :--- | :--- |
| December 2 qualification | Both tracks matched a passing and a failing authored answer for every offline Normal and Hard task. Linux ran the preflight. Linux and Windows verified the sealed results. | [December 2 qualification](docs/reliability-evidence/current-admission-review-packet.md#current-protected-preflight) |
| December 8 Protected handoff | Binds all 286 offline task contracts and 14 controls for the updated QPY file judge. Windows reproduced all 13 packet files from the archive. | [Protected review handoff](docs/reliability-evidence/current-admission-review-packet.md#v3-qpy-review-handoff) |
| Task 62 output limit | Calibrates the 3 MiB output limit for Task 62 in Protected plans. | [Task 62 calibration](docs/reliability-evidence/current-admission-review-packet.md#task-62-output-limit-review-target) |
| Plan and comparisons | The reliability plan, oracle review findings and development comparisons. | [Reliability plan](docs/RELIABILITY_PLAN.md), [comparisons](docs/COMPARISONS.md) |

## Repository layout

| Path | Contents |
| :--- | :--- |
| [`engine/`](engine/README.md) | The Python 3.12 engine, its CLI and tests, the Docker runtime and parser recipes, and example specs. |
| [`docs/guide/`](docs/guide/README.md) | How to install, run, report and test. |
| [`docs/benchmarks/`](docs/benchmarks/qhe/README.md) | One folder per benchmark, with its suites, populations and task conditions. |
| [`docs/`](docs/) | Methodology, the reliability plan, oracle review findings and the [reliability evidence](docs/reliability-evidence/README.md). |
| [`archive/v2/`](archive/v2/README.md) | The archived V2 implementation, kept to reproduce the historical pilot. |

## Checks before merging

The GitHub Actions workflows are disabled, so run the checks locally. From
`engine/`:

```sh
uv sync --locked --extra qiskit --extra dataset --group qualification
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv run --no-sync python -m pytest -n auto -rs
```

Without the pinned dataset cache (`GRAYBENCH_TEST_CACHE`) and the evaluator
and parser images (`GRAYBENCH_TEST_IMAGE`, `GRAYBENCH_TEST_PARSER_IMAGE`),
over half of the engine tests skip. [CONTRIBUTING](CONTRIBUTING.md) describes
the test tiers, the archived V2 checks and the full regression runner.

## License

The engine is MIT licensed. The upstream Qiskit HumanEval datasets are
Apache-2.0. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md) for the dataset
terms and attribution.
