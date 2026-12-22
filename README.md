<p align="center">
  <img src="assets/graybench-hero.png" alt="GrayBench — Reproducible & Tamper-Resistant Quantum Code Evaluation by Gray Area Labs" width="100%" />
</p>

<p align="center">
  <a href="https://www.python.org/downloads/release/python-3120/"><img src="https://img.shields.io/badge/Python-3.12-181818?style=flat-square&labelColor=0a0a0a" alt="Python 3.12" /></a>
  <a href="https://github.com/Qiskit/qiskit"><img src="https://img.shields.io/badge/Qiskit-2.4.2%20Pinned-181818?style=flat-square&labelColor=0a0a0a" alt="Qiskit 2.4.2 Pinned" /></a>
  <a href="engine/runtime/README.md"><img src="https://img.shields.io/badge/Sandbox-Docker%20Immutable-181818?style=flat-square&labelColor=0a0a0a" alt="Immutable Docker Sandbox" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-181818?style=flat-square&labelColor=0a0a0a" alt="License: MIT" /></a>
</p>

<p align="center">
  <strong>Reproducible, tamper-resistant evaluation engine for Qiskit HumanEval (Normal &amp; Hard).</strong><br />
  Pinned Qiskit 2.4.2 Docker sandboxes · Out-of-container Protected judging · Sentinel preflight controls · Verifiable audit ledgers
</p>

<p align="center">
  <a href="#results-and-citation">Results and citation</a> ·
  <a href="#quickstart-prepare-a-plan">Quickstart</a> ·
  <a href="#evaluation-tracks-native-vs-protected">Tracks</a> ·
  <a href="#run-and-verify-lifecycle">Run &amp; Verify</a> ·
  <a href="#qualification--reliability-evidence">Reliability Evidence</a> ·
  <a href="docs/COMPARISONS.md">Published Comparisons</a> ·
  <a href="engine/README.md">Engine Reference</a>
</p>

---

## Results and citation

**Engine preview** · [GrayBench 3.0.0a1](https://github.com/GrayArea-Labs/GrayBench/releases/tag/v3.0.0a1) is the first packaged preview of the Python 3.12 engine in [`engine/`](engine/). It is under development and is not certified for model rankings. The historical V2 implementation is archived in [`archive/v2/`](archive/v2/README.md).

[Explore the results](https://grayarealabs.com/benchmarks) or [download the dataset on Hugging Face](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results).

The December 17, 2026 release covers six models, 151 tasks and four conditions for a total of 3,624 attempts. Each condition includes 143 offline tasks and eight revised service tasks. Compare models within the same track and difficulty. Native and Protected use different prompts and graders.

The [CSV](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/blob/main/results.csv) has one row per attempt. Use `outcome` for the published verdict and `original` for the verdict before review. The dataset includes prompts in JSON and excludes model answers.

If you use these results, cite the [December snapshot](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/tree/9910ba83815a03448b532277ce9ae47947008916) and credit [Qiskit HumanEval](https://github.com/qiskit-community/qiskit-human-eval) for the underlying tasks. The results are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). For a new run, also report the GrayBench commit, track, difficulty and model settings.

```bibtex
@misc{grayarealabs2026graybench,
  author = {{Gray Area Labs}},
  title = {{GrayBench} results},
  year = {2026},
  howpublished = {Hugging Face Datasets},
  note = {December 17 release, revision 9910ba8},
  url = {https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results/tree/9910ba83815a03448b532277ce9ae47947008916}
}
```

## What Is GrayBench?

**GrayBench** is Gray Area Labs' Python 3.12 evaluation engine for **Qiskit HumanEval** code-generation experiments across both **Normal** and **Hard** suites. Every campaign freezes the exact model spec, dataset hashes, immutable Docker evaluator image (`sha256:`), prepared requests, raw responses, extraction outcomes, and judgments inside an auditable event ledger—so any run can be **independently replayed, verified, and compared** without guesswork.

### Why GrayBench?

| Pillar | What It Guarantees |
| :--- | :--- |
| **Tamper-Resistant Protected Judging** | Keeps trusted unit tests **outside** the candidate container and isolates QPY parsing in its own immutable parser image—closing verdict-forgery and runtime test-inspection exploits. |
| **Sentinel Gate (Before & After)** | Runs authored passing and failing controls for each offline task in local Docker before dispatch and after judging. These checks can detect changes that affect the controls. |
| **Verifiable Event Ledger** | Records every request, response, extraction decision, and judgment in a hash-checked ledger (`verify-ledger`, `ledger-bundle`, `ledger-bundle-verify`). |
| **Paired Comparison Parity** | Audits that head-to-head models receive byte-identical prepared prompts, task scope, and judgment policies ([Paired request audit](docs/reliability-evidence/paired-comparisons.md#auditing-the-prepared-requests)). |
| **Multi-Provider Native Support** | Supports **OpenAI**, **Google Gemini**, **Anthropic**, local **Ollama**, compatible Chat Completions endpoints, and custom external adapters ([Provider configuration](engine/README.md#campaigns-and-provenance)). |

---

## Architecture & Evaluation Pipeline

```mermaid
flowchart LR
    A["1. Inventory & Plan<br/>Pinned datasets + model spec<br/>+ immutable sha256 Docker images"] --> B["2. Sentinel Gate (Before)<br/>Passing & failing authored controls<br/>in local Docker"]
    B --> C["3. Observe & Dispatch<br/>campaign-observe → campaign-run<br/>(OpenAI · Anthropic · Gemini · Ollama)"]
    C --> D{"4. Isolated Judge<br/>(Qiskit 2.4.2)"}
    D -->|Native| E["Sandboxed Python worker<br/>Original prompt & tests"]
    D -->|Protected| F["Out-of-container trusted tests<br/>+ separate QPY parser image"]
    E --> G["5. Sentinel Gate (After)<br/>verify-ledger &<br/>ledger-bundle-verify"]
    F --> G
```

---

## Evaluation Tracks: Native vs. Protected

| Track | Scope & Isolation | Public Prompt & Reporting Rules |
| :--- | :--- | :--- |
| **Native** | Uses the pinned Qiskit HumanEval prompt and original tests. Candidate code and tests share a sandboxed Python process (candidate code can inspect tests at runtime). Supports `--namespace-policy separate_globals_v1` to isolate checker globals. | Sends original task text. Uses `unique_entrypoint_fence_v7` (or literal `exact_prompt_suffix_v1`) and `test_exception_is_failure_v1`. Always report extraction & exception policies with the score. |
| **Protected** | Keeps trusted tests **outside** the candidate container, with a dedicated immutable parser image for QPY verification. Each condition freezes its public task contract and judgment rules. | Public prompt differs from Native for **141 of 143** offline tasks per suite in the checked-in plans. New plans use `unique_entrypoint_fence_v9`. Published results record their own extractor ([Protected extractor history](#protected-extractor-history)). **Never mix Native and Protected scores.** |

> **Offline Suite Coverage:** Each standard offline run evaluates **143 of 151 tasks** per suite. The 8 tasks per suite requiring external IBM Quantum services stay explicitly listed in the exclusion report. For the four 151-task development views, see the [Extended 151 runbook](docs/reliability-evidence/qhe-151.md). For a fast first run, start with the [one-task Ollama walkthrough](engine/README.md#one-task-ollama-run).

---

## Quickstart: Prepare a Plan

With [`uv`](https://docs.astral.sh/uv/) installed, run from the repository root. The inventory step downloads and verifies the two pinned datasets (reusing any existing cache):

```sh
cd engine
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit python -m graybench.cli inventory ../data/datasets --download
```

The [example model spec](engine/examples/ollama-qwen3-8b.json) targets Qwen3 8B on local Ollama. **Planning makes zero model or provider calls** and works without a running model or API key. For hosted providers, reference an environment variable name in your model spec and keep secrets out of source control ([Provider configuration](engine/README.md#campaigns-and-provenance) · [External adapter walkthrough](docs/reliability-evidence/external-adapter-model-metadata.md#install-an-adapter-and-plan-a-run)).

Build and verify the immutable evaluator and parser images from a clean checkout using the [evaluator and parser recipe](engine/runtime/README.md), then substitute their full `sha256:` image IDs below:

### Option A — Native Plans (Normal & Hard)

```sh
uv run --locked --extra dataset --extra qiskit python -m graybench.cli native-plan \
  examples/ollama-qwen3-8b.json ../data/datasets native-normal.json \
  --name native-normal --label "Pinned normal offline" --suite normal \
  --image IMAGE_ID --extraction unique_entrypoint_fence_v7 \
  --exception-policy test_exception_is_failure_v1

uv run --locked --extra dataset --extra qiskit python -m graybench.cli native-plan \
  examples/ollama-qwen3-8b.json ../data/datasets native-hard.json \
  --name native-hard --label "Pinned hard offline" --suite hard \
  --image IMAGE_ID --extraction unique_entrypoint_fence_v7 \
  --exception-policy test_exception_is_failure_v1
```

* **Extractor (`v7`):** Accepts a complete, unambiguous definition of the requested function in plain text or a code fence (and indented bodies appended to the pinned stub; for Normal, executes the original public preamble first). Use `exact_prompt_suffix_v1` for literal continuation protocols.
* **Exception policy:** Exceptions from pinned tests count as failures; exceptions with candidate code in the traceback are recorded as candidate errors even during the test phase.
* **Checker isolation:** Add `--namespace-policy separate_globals_v1` to `native-plan` and `native-reference-scan` to keep upstream checker imports from replacing candidate imports (creates a distinct judge identity—match it across paired comparisons).

<details>
<summary>Native references &amp; verification receipts</summary>

* [Native answer formats](docs/reliability-evidence/native-answer-format-conditions.md)
* [Saved-answer replay and local Qwen comparison](docs/reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md)
* [Native chat v7 preflight](docs/reliability-evidence/ollama-generation-conformance-2026-09-27.md#offline-roster-reference-check)
* [Request parity receipt](docs/reliability-evidence/artifacts/native-namespace-prepared-request-parity-934c9aa-2026-12-08.json) *(Linux &amp; Windows froze 24 plans and matched all 1,716 prepared request pairs across both policies, six adapters, and both offline suites with zero provider calls)*

</details>

### Option B — Protected Plans (Normal & Hard)

```sh
uv run --locked --extra dataset --extra qiskit python -m graybench.cli campaign-plan \
  examples/ollama-qwen3-8b.json ../data/datasets protected-normal.json \
  --name protected-normal --image IMAGE_ID --parser-image PARSER_IMAGE_ID \
  --task-conditions examples/qhe-protected-development-conditions.json \
  --offline-suite normal --protocol-version 3.3 \
  --extraction unique_entrypoint_fence_v9

uv run --locked --extra dataset --extra qiskit python -m graybench.cli campaign-plan \
  examples/ollama-qwen3-8b.json ../data/datasets protected-hard.json \
  --name protected-hard --image IMAGE_ID --parser-image PARSER_IMAGE_ID \
  --task-conditions examples/qhe-protected-development-conditions.json \
  --offline-suite hard --protocol-version 3.3 \
  --extraction unique_entrypoint_fence_v9
```

* **Extractor (`v9`):** Preserves literal backticks in valid Python ([Version 6 verification](docs/reliability-evidence/current-admission-review-packet.md#checks-for-parser-v6)), rejects competing bindings outside one fence, accepts one empty trailing fence marker, and accepts a wildcard import placed before the definition ([entry-point policy evidence](docs/reliability-evidence/extraction-protocol-v5-development.md#wildcard-imports-before-the-definition)).
* **Cross-platform parity:** Linux and Windows reproduced all 4 plans (572 prepared requests matched, including the 3 MiB output limit for Task 62) with zero model requests. That December 8 check used `unique_entrypoint_fence_v6` ([Installed planning verification](docs/reliability-evidence/artifacts/installed-readme-plan-verification-fff1c33-2026-12-08.json)).

#### Protected extractor history

New Protected plans use `unique_entrypoint_fence_v9`. A plan freezes its extractor, so replay a saved plan with the extractor it records. The published and archived Protected evidence used these extractors:

| Evidence | Extractor | Record |
| :--- | :--- | :--- |
| December 17 Mistral Extended 151, Protected Normal and Hard | `unique_entrypoint_fence_v7` | [Protected Normal setup](docs/reliability-evidence/artifacts/mistral-extended-151-2026-12-17/protected-normal-setup.json), [Protected Hard setup](docs/reliability-evidence/artifacts/mistral-extended-151-2026-12-17/protected-hard-setup.json) |
| December 7 frontier Protected Normal saved replay | `unique_entrypoint_fence_v7` | [Saved replay](docs/reliability-evidence/artifacts/frontier-protected-astra-normal-saved-replay-2026-12-07.json) |
| December 7 Qwen3 8B Protected Hard saved replay | `unique_entrypoint_fence_v6` | [Saved replay](docs/reliability-evidence/artifacts/qwen-protected-hard-saved-replay-2026-12-07.json). The [extraction audit](docs/reliability-evidence/artifacts/qwen-protected-hard-complete-extraction-2026-12-07.json) also compares v7. |
| December 2 Protected preflight and December 8 README plan check | `unique_entrypoint_fence_v6` | [Preflight](docs/reliability-evidence/artifacts/protected-current-preflight-1328ce-2026-12-02.json), [plan check](docs/reliability-evidence/artifacts/installed-readme-plan-verification-fff1c33-2026-12-08.json) |

The December 17 release also covers five other models. This repository does not hold their setup files, so this table does not list their extractor.

---

## Run and Verify Lifecycle

`graybench run EXPERIMENT.toml` performs these steps from one experiment file, for live API dispatch or a provider batch ([Run an experiment](engine/README.md#run-an-experiment)). The steps below are the low-level commands it runs.

1. **Freeze Controls & Create Ledger:** Freeze a [checkpointed reference plan](docs/reliability-evidence/campaign-sentinels.md#resume-a-large-reference-check) with a passing and failing authored control per task. Create the ledger with `native-create --sentinel-plan` (Native) or `campaign-create --sentinel-plan` (Protected) and keep the returned run ID.
2. **Pre-Dispatch Sentinel Check:** Run `sentinel-check --phase before` against the frozen controls in local Docker. A clean pass opens the dispatch gate.
3. **Observe & Dispatch:** Record provider metadata with `campaign-observe`, then execute `campaign-run` *(dispatch may incur API charges)*. Reuse the same ledger and run ID to resume after step limits or `predispatch_metadata_unavailable`; uncertain generation deliveries require explicit closeout ([Dispatch and recovery](engine/README.md#campaigns-and-provenance)).
4. **Post-Run Audit & Evidence Bundle:** Run `sentinel-check --phase after`, inspect outcomes with `summary`, verify the hash chain with `verify-ledger`, and export/replay evidence using `ledger-bundle` + `ledger-bundle-verify` ([Ledger bundle verification](docs/reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md)).
5. **Paired Comparisons:** Freeze paired plans before dispatch with matched task scope, track, prompt conditions, and judgment protocol ([Paired comparison procedure](docs/reliability-evidence/paired-comparisons.md)).

---

## Qualification & Reliability Evidence

> **Status Note:** Independent review and validation on an independently authored holdout remain open.

| Milestone | Scope & Verification | Receipt / Docs |
| :--- | :--- | :--- |
| **Dec 2 Qualification** | Both tracks matched a passing &amp; failing authored control for every offline Normal and Hard task. Linux executed preflight; Linux &amp; Windows verified sealed results. | [December 2 qualification](docs/reliability-evidence/current-admission-review-packet.md#current-protected-preflight) |
| **Dec 8 Protected Handoff** | Binds all **286 offline task contracts** + 14 controls for the updated QPY file judge; Windows reproduced all 13 packet files from the archive. | [Protected review handoff](docs/reliability-evidence/current-admission-review-packet.md#v3-qpy-review-handoff) |
| **Task 62 Sandbox Calibration** | Dedicated output-limit calibration receipt (3 MiB limit for Task 62 in Protected plans). | [Task 62 calibration](docs/reliability-evidence/current-admission-review-packet.md#task-62-output-limit-review-target) |
| **Reliability & Comparisons** | Full reliability roadmap, oracle review findings, and published development comparisons. | [Reliability plan](docs/RELIABILITY_PLAN.md) · [Comparisons](docs/COMPARISONS.md) |

---

## Repository Structure

| Path | Description |
| :--- | :--- |
| [`engine/`](engine/README.md) | Active Python 3.12 evaluation engine, CLI, Docker runtime/parser recipes, and example model/condition specs. |
| [`docs/`](docs/) | Methodology, benchmark specification, oracle review findings, reliability plan, and signed verification artifacts. |
| [`archive/v2/`](archive/v2/README.md) | Archived V2 implementation, its tests, lock files and reference environment, kept to reproduce the historical pilot. |

### Local checks while CI is disabled

> **CI status:** Both GitHub Actions workflows (`Replacement engine foundation` and `Archived V2 regression checks`) are currently `disabled_manually` following the September 27, 2026 organization billing/payment failure. Re-enabling them first requires resolving billing or spending limits in the `GrayArea-Labs` organization settings and then explicitly enabling the workflows.

Until CI is re-enabled, run these checks locally before merging:

```sh
# Active V3 engine (from engine/)
cd engine
uv sync --locked --extra qiskit --extra dataset --group qualification
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv run --no-sync python -m pytest -rs
```

```sh
# Archived V2 package (from archive/v2)
cd archive/v2
uv sync --locked --extra dev
uv run --no-sync pytest -rs
uv run --no-sync black --check graybench tests
uv run --no-sync ruff check graybench tests --select E9,F63,F7,F82
```

Without the pinned dataset cache (`GRAYBENCH_TEST_CACHE`) and immutable evaluator and parser Docker images (`GRAYBENCH_TEST_IMAGE`, `GRAYBENCH_TEST_PARSER_IMAGE`), over half of the engine tests skip (`-rs` prints the skip reasons). See [engine/runtime/README.md](engine/runtime/README.md) for building and verifying those images.

---

## License

MIT licensed application; upstream Qiskit HumanEval datasets are Apache-2.0. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md) for upstream dataset terms and attribution.
