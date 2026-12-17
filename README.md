# GrayBench

GrayBench runs Qiskit HumanEval code-generation experiments in Normal and Hard.
The Python 3.12 engine records the model, requests, responses, evaluation
environment, and judgments so each run can be replayed and audited.
The qualified evaluator image pins Qiskit 2.4.2. The engine supports OpenAI,
Gemini, Anthropic, Ollama, and compatible Chat Completions endpoints.
[Provider and adapter configuration](engine/README.md#campaigns-and-provenance)

| Track | What it evaluates |
| --- | --- |
| Native | Uses the pinned Qiskit HumanEval prompt and original tests. Candidate code and tests share a sandboxed Python process, so candidate code can inspect the tests at runtime. |
| Protected | Keeps trusted tests outside the candidate container. Each selected condition freezes its public task contract and judgment rules. Revised contracts can differ from Native. |

Each standard offline run covers **143 of 151 tasks** in one suite. The eight
tasks per suite requiring external services stay in the exclusion report.
In the checked-in Protected plans, the public prompt differs from Native for
141 of the 143 offline tasks in each suite. Report each track and suite on its
own. Within a paired comparison, GrayBench checks that both models receive the
same task text. [Paired request audit](docs/reliability-evidence/paired-comparisons.md#auditing-the-prepared-requests)

In the December 2 qualification, both tracks matched a passing and a failing
authored control for every offline Normal and Hard task. Linux executed the
preflight, and Linux and Windows verified the sealed results.

The December 8 Protected review handoff binds all 286 offline task contracts.
It includes 14 controls for the updated QPY file judge. Windows reproduced
the 13 packet files from the archive. The Task 62 sandbox calibration has
its own receipt.
Independent review and validation on an independently authored holdout
remain open.
[December 2 qualification](docs/reliability-evidence/current-admission-review-packet.md#current-protected-preflight) ·
[Protected review handoff](docs/reliability-evidence/current-admission-review-packet.md#v3-qpy-review-handoff) ·
[Task 62 calibration](docs/reliability-evidence/current-admission-review-packet.md#task-62-output-limit-review-target) ·
[Reliability plan](docs/RELIABILITY_PLAN.md)

[Development results and published comparisons](docs/COMPARISONS.md)

For a first end-to-end run, follow the [one-task Ollama walkthrough](engine/README.md#one-task-ollama-run).
For the four 151-task development views, follow the [Extended 151 runbook](docs/reliability-evidence/qhe-151.md).

## Prepare a plan

With uv installed, run these commands from the repository root. The inventory step downloads
and verifies the two pinned datasets. It can reuse an existing dataset cache.

```sh
cd engine
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit python -m graybench.cli inventory ../data/datasets --download
```

The [example model](engine/examples/ollama-qwen3-8b.json) targets Qwen3 8B on
local Ollama. Planning works without a running model or API key. For another
model, provide its adapter, exact model ID, endpoint, and any declared settings
in a model spec. Use an environment variable name for hosted credentials and
keep the value outside the spec. [Provider configuration](engine/README.md#campaigns-and-provenance)

Use the [external adapter walkthrough](docs/reliability-evidence/external-adapter-model-metadata.md#install-an-adapter-and-plan-a-run)
for an API with its own JSON request and response format.

Replace `IMAGE_ID` and `PARSER_IMAGE_ID` with the immutable local image IDs,
including the `sha256:` prefix. The parser image is for the Protected QPY
condition. Build and verify both images from a clean checkout using
the [evaluator and parser recipe](engine/runtime/README.md).
Planning freezes those identities. Dispatch checks that the selected images are available.

```sh
uv run --locked --extra dataset --extra qiskit python -m graybench.cli native-plan examples/ollama-qwen3-8b.json ../data/datasets native-normal.json --name native-normal --label "Pinned normal offline" --suite normal --image IMAGE_ID --extraction unique_entrypoint_fence_v7 --exception-policy test_exception_is_failure_v1
uv run --locked --extra dataset --extra qiskit python -m graybench.cli native-plan examples/ollama-qwen3-8b.json ../data/datasets native-hard.json --name native-hard --label "Pinned hard offline" --suite hard --image IMAGE_ID --extraction unique_entrypoint_fence_v7 --exception-policy test_exception_is_failure_v1
```

Both chat plans send the original task text. The v7 extractor accepts a
complete, unambiguous definition of the requested function in plain text
or a code fence. For Normal, Native executes the original public preamble
before the returned module.
It also accepts an indented body and appends it to the pinned function
stub. Exceptions from the pinned test count as failures
under the selected policy. Exceptions with candidate code in the traceback
are recorded as candidate errors, even during the test phase. Report the
extraction and exception policies with the score.
[Native answer formats](docs/reliability-evidence/native-answer-format-conditions.md) ·
[Saved-answer replay and local Qwen comparison](docs/reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md) ·
[Native chat v7 preflight](docs/reliability-evidence/ollama-generation-conformance-2026-09-27.md#offline-roster-reference-check)

To keep upstream checker imports from replacing candidate imports, add
`--namespace-policy separate_globals_v1` to `native-plan` and use the same
option in `native-reference-scan`. This setting gives the checker its own
Python globals within the Native worker. It creates a distinct judge
identity. Use the same policy for both models in a comparison.

Linux and Windows froze 24 plans and matched all 1,716 prepared request
pairs across both policies, six adapters, and the two offline suites.
Each pair used the original public task and matched the request path,
body, and declared headers. Planning made zero provider calls.
[Request parity receipt](docs/reliability-evidence/artifacts/native-namespace-prepared-request-parity-934c9aa-2026-12-08.json)

Use `exact_prompt_suffix_v1` to reproduce a literal continuation
protocol, where the reply is appended verbatim to the pinned stub.

```sh
uv run --locked --extra dataset --extra qiskit python -m graybench.cli campaign-plan examples/ollama-qwen3-8b.json ../data/datasets protected-normal.json --name protected-normal --image IMAGE_ID --parser-image PARSER_IMAGE_ID --task-conditions examples/qhe-protected-development-conditions.json --offline-suite normal --protocol-version 3.3 --extraction unique_entrypoint_fence_v6
uv run --locked --extra dataset --extra qiskit python -m graybench.cli campaign-plan examples/ollama-qwen3-8b.json ../data/datasets protected-hard.json --name protected-hard --image IMAGE_ID --parser-image PARSER_IMAGE_ID --task-conditions examples/qhe-protected-development-conditions.json --offline-suite hard --protocol-version 3.3 --extraction unique_entrypoint_fence_v6
```

GrayBench retains the original response and the extraction outcome for both
tracks. The Protected examples use version 6 extraction, which preserves
literal backticks in valid Python and rejects competing fenced definitions.
[Version 6 verification](docs/reliability-evidence/current-admission-review-packet.md#checks-for-parser-v6)

Linux and Windows reproduced all four plans from the current installed
package and pinned dataset cache. The 572 prepared requests matched across
hosts, and both Protected plans set a 3 MiB output limit for Task 62.
Planning sent zero model requests.
[Installed planning verification](docs/reliability-evidence/artifacts/installed-readme-plan-verification-fff1c33-2026-12-08.json)

## Run and verify

1. Freeze a [checkpointed reference plan](docs/reliability-evidence/campaign-sentinels.md#resume-a-large-reference-check)
   with a correct and incorrect authored control per task. Create the ledger
   with `native-create --sentinel-plan` for Native or
   `campaign-create --sentinel-plan` for Protected. Use the run ID returned by
   creation in all subsequent commands.
2. Run `sentinel-check --phase before` against the frozen controls in local
   Docker. A successful check opens the dispatch gate.
3. Record provider metadata with `campaign-observe`, then run `campaign-run`.
   Dispatch may incur API charges. Use the same ledger and run ID to continue
   after a step limit or `predispatch_metadata_unavailable`. An uncertain
   generation delivery keeps the run incomplete and requires explicit closeout.
   [Dispatch and recovery](engine/README.md#campaigns-and-provenance)
4. After all judgments, run `sentinel-check --phase after`. Use `summary`
   for outcomes and coverage, `verify-ledger` to verify the event chain, and
   `ledger-bundle` with `ledger-bundle-verify` to export and replay evidence.
   [Ledger bundle verification](docs/reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md)
5. For comparisons, freeze paired plans before dispatch and use matched
   task scope, track, prompt conditions, and judgment protocol.
   [Paired comparison procedure](docs/reliability-evidence/paired-comparisons.md)

Historical V2 commands and pilot references are in the
[archived README](README-v2.md). See the [engine reference](engine/README.md)
for protocol versions, reports, and qualification evidence.
