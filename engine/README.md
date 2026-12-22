# GrayBench replacement engine

A Python 3.12 implementation of the [reliability plan](../docs/RELIABILITY_PLAN.md).
This engine is under development and is **not certified for model ranking**.
The archived V2 package in `archive/v2/` and its pilot results remain historical evidence.
Engine version 3 and graph protocol 4 are different version identifiers.

The [Task 6 basis preparation condition](../docs/reliability-evidence/task6-basis-preparation.md)
is selected with `qhe6-basis-preparation-graph-v1`. It declares widths 1–6 and
checks circuit width and the full prepared state. The original one-width
check remains in pinned QHE.

The source-bound [Task 11 state-action condition](../docs/reliability-evidence/task11-statevector-action-development.md)
is selected explicitly with `qhe11-statevector-action-graph-v1`. It checks varied
unitary input circuits against independently derived states and permits equivalent
phase and input mutation. The original fixed-example false pass remains archived;
this development condition still needs isolated qualification and independent admission.

The separate [Task 12 complete-operator condition](../docs/reliability-evidence/task12-explicit-operator.md)
resolves an ambiguous Bell-preparation prompt with an explicit full-matrix contract.
It uses logical numeric values without hidden array-ownership requirements and
publicly specifies phase alignment. All 56 authored semantic controls matched
their expected verdicts in the pinned Linux evaluator. Further runtime
qualification and independent admission remain open.

The separate [Task 41 subsystem condition](../docs/reliability-evidence/task41-explicit-subsystems.md)
resolves conflicting Pauli labels and a previously undisclosed qubit placement.
It checks the complete operator and dimensions under a public value contract;
the pinned sandbox accepted both tensor and basis-action constructions and
rejected wrong placements, signs and dimensions. Independent admission
remains pending.
[Current control evidence](../docs/reliability-evidence/artifacts/protected-explicit-input-controls-2026-12-02.json)

The separate [Task 66 symmetric-state condition](../docs/reliability-evidence/task66-symmetric-w.md)
is selected with `qhe66-symmetric-w-measurement-graph-v1`. It checks the complete
W-state density and terminal measurement map under a public contract. Its authored
host controls now all transfer and agree with direct judgments, including both
correct initialization constructions. See the [initialization transport evidence](../docs/reliability-evidence/initialize-transport.md).
Isolated qualification and independent admission remain pending.

The [Bell-shot diagnostic](../docs/reliability-evidence/bell-shot-diagnostics.md)
quantifies shot-count sensitivity and missing obligations in Tasks 1, 14, 15 and
31. It runs source-bound checks on trusted data, preserves original tasks, and
does not attest sampler execution or seeded runtime behavior.
The [host reference experiment](../docs/reliability-evidence/artifacts/bell-native-reference-2026-11-28/README.md)
separately records original reference executions and returned samples on the
pinned Windows runtime.

The [Task 14 protected sampling request](../docs/reliability-evidence/artifacts/task14-protected-sampling-2026-11-28/README.md)
uses `qhe14-bell-sampling-request-graph-v1`. It checks the submitted Bell
preparation and has the judge perform the requested level-1 transpilation and
100-shot Aer run. The revised public interface and host controls are a separate
development condition. Isolated qualification and independent admission remain
pending.
Select `qhe14-bell-sampling-request-graph-v2` to require the ordered shots in
the saved trusted judgment. The [v2 replay evidence](../docs/reliability-evidence/artifacts/task14-ordered-shot-evidence-2026-11-28/README.md)
checks the saved sequence and graph call against the frozen campaign.

New campaign plans also freeze a [judgment evidence policy](../docs/reliability-evidence/campaign-judgment-binding.md).
The runner, ledger writer and report verifier bind each verdict to its stored
answer and frozen task/judge cohort, and check declared trusted terminal captures.
An inconsistent returned verdict remains an unscored infrastructure error with
its rejected evidence preserved. Historical bare judgments stay visibly unbound;
this consistency check does not certify an oracle or authenticate a ledger owner.

[Saved-answer judging](../docs/reliability-evidence/saved-answer-judging.md)
applies a frozen destination judge to an archived run without making model
requests. It preserves original verdicts and records separate evidence and
verdict transitions.

[External export replay](../docs/reliability-evidence/saved-answer-judging.md#replay-an-external-export)
scores saved text from another harness with a frozen task roster and
the same local judge, without provider calls.

## Start here

The [repository walkthrough](../README.md) covers both tracks and suites.
A fresh locked install on Python 3.12.14 downloaded and verified all 302 pinned
records and created four 143-task development ledgers. Each ledger verified
with 286 frozen controls and zero attempts, responses, judgments, or control
receipts. Docker preflight stopped before control execution. The local
verification report SHA-256 is
`61c6e8c99aa4aaa9028c9893e00a2d31038d7c71b041df79df3c70223dfa5e80`.

A separate non-editable install of the newer engine at `98b88b9` used
the locked dependencies on Python 3.12.14 with Qiskit 2.4.2. The installed
Linux command reproduced 114 archived verdicts and ran eight fresh
sandbox controls, one accepted and one rejected in each track and suite.
It made zero model requests. Windows imported the same installed package
successfully. Application Control stopped the generated unsigned
`graybench.exe` launcher with error 4551 on that machine.
[Installed-engine verification](../docs/reliability-evidence/artifacts/clean-installed-engine-98b88b9-2026-12-01.json)

The engine at `6b7e3c3` was built as a wheel from the Git archive and installed
with locked dependencies in fresh Linux and Windows environments. On both,
`python -I -m graybench.cli` verified eight new sandbox verdicts, one accepted
and one rejected in each track and suite. Linux ran the sandbox controls.
Both installations also verified the sealed evidence for 572 Native controls.
The current wheel rejected the four historical external-answer bundles because
their engine or adapter identities differed. Those bundles retain the
verification bound to their original release. The checks made zero model
requests.
[Current installed-engine verification](../docs/reliability-evidence/artifacts/clean-installed-engine-1328ce-2026-12-02.json)

Run from this directory:

```sh
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit python -m graybench.cli doctor
uv run --locked --extra dataset --extra qiskit python -m graybench.cli inventory ../data/datasets --download
uv run --locked --extra dataset --extra qiskit python -m graybench.cli --help
```

`doctor --check --cache ../data/datasets --model-spec MODEL.json` also checks
that Docker answers, that both pinned datasets match their SHA-256 pins, that
every image in the image lock is present, and that the model's `credential_env`
is set. It reports only whether the key is set, never its value, and exits 1
when a check fails.

`inventory` imports the pinned 151 normal and 151 hard records and emits review
cards. Loading records or passing their reference tests does not admit them for
publication. The offline cohort excludes eight explicit service-dependent
families per suite, leaving 143 tasks each. See the
[complete graph reference scan](../docs/reliability-evidence/reference-scan-38db7fa.md).
`admission-inventory CACHE OUTPUT` writes a separate, content-addressed
protected-track review artifact with all 302 records pending. It keeps pinned
task ancestry, known findings, external-service status, and slots for revised
public contracts, positive and wrong-answer controls, and two independent
reviews. An empty structural checklist is not external verification;
`publication_eligible` remains false.

## Run an experiment

`graybench run` reads one experiment file and performs the low-level commands
documented in the sections below, in their documented order. It calls each
command in process with the same arguments an operator would type. It keeps
its progress in `graybench-run.json` in the run directory and logs each
command in `graybench-run-commands.jsonl`. A rerun checks the ledger and
continues from the first unfinished step.

Record the evaluator and parser images once per machine. `images build` runs
the two `docker build` commands from the [runtime guide](runtime/README.md)
and `verify_runtime.py`. It then writes both image IDs to `images.lock.json`
in the current directory. Set `GRAYBENCH_IMAGES_LOCK` or pass `--lock` to use
another file. The lock is local machine state, and Git ignores it. To record
an image you already built, use `images pin evaluator TAG_OR_ID`.

```sh
gb() {
  uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"
}

gb images build
gb images show
gb run examples/ollama-native-task0.toml
gb run examples/ollama-native-task0.toml --confirm-spend
gb status examples/ollama-native-task0.toml
```

The first `run` freezes the setup and controls, creates the ledger and runs
the before controls. It stops before the first provider request and prints
the adapter, model and number of samples it would dispatch. With
`--confirm-spend` it runs `campaign-observe` and `campaign-run`, then the
after controls. It saves `summary.json`, exports the ledger bundle, verifies
the bundle and records its manifest digest in the state file.

The [OpenAI example](examples/openai-native-task0.toml) declares the same
kind of run for OpenAI Chat Completions. Its [model spec](examples/openai-chat.json)
names the `OPENAI_API_KEY` environment variable. The same file runs as a
provider batch:

```sh
gb run examples/openai-native-task0.toml --dispatch batch --confirm-spend
gb run examples/openai-native-task0.toml --dispatch batch
gb run examples/openai-native-task0.toml --dispatch batch --wait --poll-interval 300
```

In batch mode the driver runs `batch create` and the before controls. For
each shard it verifies the uploaded input (OpenAI only), observes the model,
submits the job and polls it. Without `--wait` it returns `"state": "waiting"`
after submission, and a rerun polls again. Only submission needs
`--confirm-spend`. When every shard is terminal, the driver observes the model
again, collects, grades and runs the after controls. It then saves
`report.json`, exports the bundle and checks it with `batch replay`.

A run directory holds one run, so choose the dispatch mode before the first
`run` or change `run_dir`. On every rerun the driver plans the setup and
controls again into a temporary file. If either differs from the frozen copy
byte for byte, it stops with an "experiment changed" error.

The driver stops when a low-level command stops. Examples are a step limit
from `--max-steps`, a retry window, failed controls, a lost batch submission
and incomplete batch results. Its `next` field says what a rerun will do. To
recover, use the low-level commands below on the same ledger and run ID, then
rerun the experiment.

| Key | Meaning |
| :--- | :--- |
| `name`, `label` | Passed as `--name` and `--label`. `campaign-plan` takes no label. |
| `track` | `campaign`, `native` or `protected`. Selects `campaign-plan`, `native-plan` or `protected-plan`. |
| `model`, `cache`, `run_dir` | Model spec, dataset cache and run directory. Paths resolve relative to the experiment file. |
| `dispatch` | `live` (default) or `batch`. `--dispatch` overrides it. |
| `docker` | Docker command for controls and judging. The default is `docker`. |
| `[images]` | `evaluator`, an optional `parser` for the campaign track and an optional `lock` path. Each image is a lock name or a full `sha256:` ID. |
| `[sentinel]` | `controls` file and `method`: `checkpointed` (default), `every-task` or `smoke`. Without this table, a live run has no controls. |
| `[plan]` | Extra plan flags. `offline_suite = "normal"` becomes `--offline-suite normal`. A list repeats the flag, and `true` adds a bare flag. File flags resolve relative to the experiment file. |
| `[batch]` | Optional `max_items_per_job`, `max_input_bytes` and `max_response_bytes` for `batch create`. |

Unknown keys are errors. Live dispatch accepts every track and adapter, with
or without controls. Batch dispatch accepts all three tracks. It requires the
`openai-chat`, `openai-responses`, `gemini` or `anthropic-messages` adapter at
the provider's documented base URL, a `credential_env`, required model
discovery, and checkpointed controls. The driver checks these before it runs
any command.

## One-task Ollama run

`graybench run` performs these steps from an experiment file. See
[Run an experiment](#run-an-experiment). The commands below are the low-level
steps it performs, kept for recovery and inspection.

This walkthrough sends one answer request for Native Normal Task 0, then verifies
its ledger in a separate directory. Set `GRAYBENCH_SUITE=hard` before the first
block to exercise Hard. Use Bash from `engine/` after the locked install
and dataset inventory above. The [evaluator build guide](runtime/README.md) supplies
the image ID. The [model spec](examples/ollama-qwen3-8b.json) expects
`qwen3:8b` on Ollama at `http://localhost:11434`. If Ollama uses a different
endpoint, pass a local copy of the model spec with that URL to `native-plan`.

```sh
image_id=sha256:REPLACE_WITH_INSPECTED_IMAGE_ID
cache=../data/datasets
run_dir=$(mktemp -d)
suite=${GRAYBENCH_SUITE:-normal}
task_key="$suite/qiskitHumanEval/0"

gb() {
  uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"
}

gb native-plan examples/ollama-qwen3-8b.json "$cache" "$run_dir/setup.json" \
  --name ollama-smoke --label "One Native $suite task" --suite "$suite" \
  --population custom_development --task "$task_key" --repeats 1 \
  --image "$image_id" --extraction unique_entrypoint_fence_v7 \
  --exception-policy test_exception_is_failure_v1

cat > "$run_dir/controls.json" <<JSON
[
  {
    "case_id": "requested-width",
    "task_key": "$task_key",
    "expected": "pass",
    "completion": "from qiskit import QuantumCircuit\ndef create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n"
  },
  {
    "case_id": "zero-width",
    "task_key": "$task_key",
    "expected": "fail",
    "completion": "from qiskit import QuantumCircuit\ndef create_quantum_circuit(n_qubits):\n    return QuantumCircuit(0)\n"
  }
]
JSON

gb sentinel-plan "$run_dir/setup.json" "$cache" "$run_dir/controls.json" \
  "$run_dir/sentinels.json" --checkpointed
gb native-create "$run_dir/setup.json" "$cache" "$run_dir/run.sqlite" \
  --sentinel-plan "$run_dir/sentinels.json" > "$run_dir/run.json"
run_id=$(uv run --locked --extra dataset --extra qiskit python -c \
  'import json, sys; print(json.load(sys.stdin)["run_id"])' < "$run_dir/run.json")
printf 'Run %s is in %s\n' "$run_id" "$run_dir"
gb sentinel-check "$run_dir/run.sqlite" "$run_id" "$cache" "$run_dir/controls.json" --phase before
```

Continue when the first check prints `"state": "passed"`. The model receives
the pinned task prompt. Both control answers stay on the evaluation host.

```sh
gb campaign-run "$run_dir/run.sqlite" "$run_id" "$cache"
```

When the runner reports `sentinel_after_pending`, finish the reference check.
The bundle contains the full response, judgment and reference receipts.
Save the digest separately so a later replay can check against the original export.

```sh
gb sentinel-check "$run_dir/run.sqlite" "$run_id" "$cache" "$run_dir/controls.json" --phase after
gb summary "$run_dir/run.sqlite" "$run_id"
gb ledger-bundle "$run_dir/run.sqlite" "$run_dir/bundle" > "$run_dir/export.json"
bundle_digest=$(uv run --locked --extra dataset --extra qiskit python -c \
  'import json, sys; print(json.load(sys.stdin)["manifest_sha256"])' < "$run_dir/export.json")
gb ledger-bundle-verify "$run_dir/bundle" --expected-manifest-digest "$bundle_digest"
```

The summary reports the outcome and coverage for this one development task.
For a larger experiment, use the [full-suite and paired-run setup](../README.md).
[Walkthrough evidence](../docs/reliability-evidence/ollama-generation-conformance-2026-09-27.md#version-7-chat-walkthrough)

## Run a provider batch

`graybench run EXPERIMENT --dispatch batch` performs this sequence. See
[Run an experiment](#run-an-experiment). The commands below are the low-level
steps it performs, kept for recovery and inspection.

Use an OpenAI Chat Completions, OpenAI Responses, Gemini, or Claude Messages
campaign setup, its pinned dataset cache, and an authored pass and fail control
for every task. The `gb` commands below use the locked engine and Qiskit
dependencies from the workflow above.

```sh
gb sentinel-plan SETUP.json CACHE CONTROLS.json CONTROL_PLAN.json --checkpointed
gb batch create SETUP.json CACHE RUN.sqlite --sentinel-plan CONTROL_PLAN.json
gb batch control RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before
gb batch status RUN.sqlite RUN_ID
```

Use the [batch control monitoring and recovery procedure](../docs/reliability-evidence/campaign-sentinels.md#monitor-batch-controls)
to check a live preflight or identify an interrupted claim.

Use the `run_id` returned by `batch create`. For each listed shard, run
`batch prepare-input RUN.sqlite RUN_ID SHARD` for OpenAI to verify its uploaded
file. Run `batch observe RUN.sqlite RUN_ID SHARD --phase before` and confirm
the observation succeeded before `batch submit RUN.sqlite RUN_ID SHARD`. Read
accepted jobs with `batch poll RUN.sqlite RUN_ID SHARD`. If a submission response is lost, use
`batch recover RUN.sqlite RUN_ID SHARD JOB_ID` with an independently identified
job ID. The recovery command only reads the provider's job.

For OpenAI Responses, set the campaign adapter to `openai-responses` and the
base URL to `https://api.openai.com/v1`. GrayBench freezes `/v1/responses` in
the uploaded input and verifies that the provider job reports that endpoint.
The collected answers use the same phase handling as direct Responses calls.
[OpenAI Batch input and result formats](https://developers.openai.com/api/docs/guides/batch)

New Gemini inline registrations freeze a terminal-count policy. When Gemini
reports batch totals, GrayBench checks them against the registered shard
and the returned response and error rows. A contradiction holds collection
with the original receipts intact. When the provider omits the statistics,
the original checks on the keyed response roster still apply. Historical
registrations replay their frozen policy.
[Gemini Batch statistics](https://aistudio.google.com/api-reference/batch-api#Resource:GenerateContentBatch)
For a separately saved inline body, use the
[offline recovery export](../docs/reliability-evidence/saved-answer-judging.md#recover-retained-gemini-inline-answers).

Claude Message Batches use a workspace-scoped Anthropic API key. GrayBench
submits the frozen Messages inputs directly and matches the downloaded JSONL
to the full planned `custom_id` roster. After an uncertain submission, recovery
needs the job to end with downloadable results that match every planned ID and
the provider's final counts. The recovery command saves those results for
collection. Each shard gets one submission claim.

Once each shard reaches a terminal state, run
`batch observe RUN.sqlite RUN_ID SHARD --phase after`. The credential must be
able to read the provider's model metadata. Then collect and grade the verified
answers.

```sh
gb batch collect RUN.sqlite RUN_ID
gb batch grade RUN.sqlite RUN_ID CACHE
gb batch control RUN.sqlite RUN_ID CACHE CONTROLS.json --phase after
gb batch report RUN.sqlite RUN_ID
gb ledger-bundle RUN.sqlite BUNDLE
gb batch replay BUNDLE RUN_ID --manifest-sha256 SAVED_MANIFEST_SHA256
```

When automating this sequence, check that `batch grade` returns
`state: "finished"` with `last_step.state: "judgments_complete"` before
running the closing controls. If grading already finished, run the closing
controls against the same ledger with the frozen control file. The closing
controls, report, export, and replay use the saved answers and make no
provider requests.

Keep the export's manifest digest outside the bundle. A run with missing
answers, unresolved judgments, failed controls, or missing or changed provider
metadata remains unscored. Metadata observations record what the provider
reported before creation and after the terminal response. A complete report is
a development result until the comparison and publication gates pass.

### Compare matched batches

Choose two distinct 32-character lowercase hexadecimal run IDs. At registration,
give each run the other's ID via `--peer-run-id`. This keeps both runs closed to
dispatch until the pair is committed, even if the first write is interrupted.
The plan checks the exact public tasks, sample groups, judge controls, host
contract, and metadata policy. Keep the resulting plan for offline replay.
If the commitment is interrupted, rerun it with the same plan.

```sh
gb batch create LEFT_SETUP CACHE LEFT.sqlite --sentinel-plan LEFT_CONTROLS \
  --run-id LEFT_RUN --peer-run-id RIGHT_RUN
gb batch create RIGHT_SETUP CACHE RIGHT.sqlite --sentinel-plan RIGHT_CONTROLS \
  --run-id RIGHT_RUN --peer-run-id LEFT_RUN
gb batch pair-plan LEFT.sqlite LEFT_RUN RIGHT.sqlite RIGHT_RUN CACHE PAIR.json \
  --seed 52 --configuration-comparison "matched prompts and declared provider settings"
gb batch pair-commit PAIR.json LEFT.sqlite RIGHT.sqlite CACHE
```

After collecting, grading, checking, and sealing both runs, use the separately
saved bundle digests to produce the comparison. The comparison reads the
verified copies of both bundles.

```sh
gb batch compare PAIR.json LEFT_BUNDLE RIGHT_BUNDLE CACHE PAIRED_REPORT.json \
  --left-manifest-sha256 LEFT_SHA256 --right-manifest-sha256 RIGHT_SHA256
```

The report withholds scores when either side is unresolved. Its family
bootstrap describes variation across the observed task families. Publication
also requires external timestamp evidence and independent review.

For a signed plan, keep the original timestamp query and response. Use the
engine source recorded in the bundles and the pinned dataset cache. Obtain
the authority's trust roots, certificate revocation lists, and the two
manifest digests independently of the sealed bundles.

```sh
uv run --locked python ../docs/reliability-evidence/verify_batch_comparison_timestamp.py \
  PAIR.json LEFT_BUNDLE RIGHT_BUNDLE CACHE --query PAIR.tsq --receipt PAIR.tsr \
  --trusted-ca TSA_TRUST_AND_CRLS.pem \
  --left-manifest-sha256 LEFT_SHA256 --right-manifest-sha256 RIGHT_SHA256
```

This checks the signature, plan imprint, query nonce, and revocation status
at the signed time. It rebuilds the plan from the pinned tasks and sealed
registrations, matches it to the ledger commitments, and reports the ordering
against the earliest recorded upload or job creation claim.
An authority that omits timestamp accuracy leaves the ordering bound
unspecified. The verifier does not certify a score for publication.

## Oracle review

`oracle-review-inspect REVIEW.jsonl CACHE` checks a completed local authored
control run against the pinned task bytes. It verifies the event chain, case
identities, recorded expectations, source-manifest digest, and consistency of
the recorded judgments. Unexpected outcomes are listed rather than discarded.
Its `locally_verified` field means only internal consistency with pinned task
ancestry. A holder can rewrite an unsigned chain; the command cannot establish
semantic adequacy, reviewer identity, independence, or publication eligibility.
For the revised task-2 and task-20 value contracts, run the predeclared local
controls against an immutable Docker image:

```sh
uv run graybench protected-oracle-review CACHE REVIEW.jsonl --suite both --image sha256:IMAGE_DIGEST
uv run graybench oracle-review-inspect REVIEW.jsonl CACHE
```

The header freezes each source-bound protected judge manifest before any
candidate control executes. Inspection verifies every observed judgment against
that declaration. A failed or changed judge leaves an incomplete log. These
controls exercise numeric value semantics only, never native-object behavior.
The separate [task-62 BB84 value revision](../docs/reliability-evidence/protected-task62-bb84-value.md)
uses explicit selection and its own source-bound [control bundle](../docs/reliability-evidence/artifacts/task62-protected-value-2026-09-28/README.md):

```sh
uv run --locked graybench protected-oracle-review CACHE TASK62.jsonl --suite both --task 62 --image sha256:IMAGE_DIGEST
uv run --locked graybench oracle-review-inspect TASK62.jsonl CACHE
```

The task-62 result is a protected amplitude-value condition, not a native
`QuantumCircuit` score. It remains development-only and publication-ineligible.

The separate [task-116 evolution matrix-value condition](../docs/reliability-evidence/protected-task116-evolution-value.md)
supports explicit `--task 116` control selection in both suites and task-116
selection in protected plans. It checks complex matrix values while permitting
equivalent algorithms; it changes the original circuit-return contract and
does not attest native objects or synthesis routines. Its authored local
controls and mathematical calibration are development evidence. Isolated
qualification and independent admission remain pending.

The [Task 140 probability-value condition](../docs/reliability-evidence/protected-task140-probability-values.md)
validates probability mass and strictly greater Shannon entropy in bits.
Select Task 140 in a protected plan or use `protected-oracle-review --task 140`
to run its predeclared controls. The original normal and hard tests are
available through native reproduction.

The [one-qubit state dataset conditions](../docs/reliability-evidence/protected-one-qubit-value-datasets.md)
cover Tasks 136, 142 and 143 in both suites. They validate dimensions and
state normalization before checking entropy, purity or fidelity. Select
these tasks in protected plans or pass their IDs to
`protected-oracle-review`.

The [two-qubit density dataset conditions](../docs/reliability-evidence/protected-two-qubit-density-datasets.md)
cover Tasks 137, 138 and 144. Install the locked `qiskit` extra on the host
for their pinned NumPy metrics. Their public contracts declare output
length, state validity checks, threshold semantics and numerical resolution.

For protected value campaigns, use
`--case-execution fresh_container_per_case_v1` when freezing a separate
plan or running controls. It sends one call to each fresh worker and
retains verified case receipts. The aggregate timeout is configurable
when planning. See the [fresh case condition](../docs/reliability-evidence/fresh-protected-cases.md)
for resource settings, receipt replay and qualification status.

Inventories written now use schema 3: they freeze the known-finding registry
and its digest alongside the historical creator-source digest. Validation
re-reads exact pinned task bytes and checks every card against that frozen
registry. Historical schema-2 inventories remain readable against their
original findings, while schema 1 retains its original current-source check.
To carry review work forward after a new finding, use
`admission-refresh-findings OLD_INVENTORY CACHE NEW_INVENTORY`; it refuses to
erase a historical finding. A legacy JSON inventory that omits
`schema_version` remains schema 1. To inspect local authored controls against
the entire inventory, run:

```sh
uv run graybench admission-control-audit INVENTORY.json CACHE AUDIT.json REVIEW1.jsonl REVIEW2.jsonl
```

The exclusive, content-addressed audit lists all 302 task cards, including
those with no controls, and names each control's artifact, case, task, expected
and actual outcome, and judge digest. It does not fill requirement evidence or
review attestations, infer semantic adequacy, or admit tasks. The saved control
logs must be available separately to reverify the audit.
The [committed local evidence bundle](../docs/reliability-evidence/artifacts/admission-2026-09-28/README.md)
includes its inventory, three control logs, and exact schema-5 audit. With a
pinned dataset cache, `admission-bundle-verify BUNDLE CACHE` checks file hashes,
re-inspects every log, and recomputes the saved audit byte for byte. A matching
bundle is reproducible local evidence, not independent attestation.
The verifier reports separately how many declared-judge controls match the
inventory's engine source and how many come from a different engine source.
It also says whether the inventory source matches the engine running the
verification command. A bound historical control is preserved as evidence;
it is not a current-source control merely because its judge digest matches.
The summary separates authored wrong controls that passed, authored correct
controls that failed, and other mismatches such as timeouts.

[Signed task reviews](../docs/reliability-evidence/signed-admission-reviews.md)
bind a reviewer's decision and notes to selected task cards, the saved
admission audit and any verified private-call roster. Verification checks
the provided OpenSSH policy and preserves the publication gate.
The [current offline review packet](../docs/reliability-evidence/current-admission-review-packet.md)
uses the two full Protected plans to bind their public tasks and prepare an
unsigned private-call review target for the structured value conditions.
Report schema 5 verifies any recorded judge manifest against its digest and
requires a judge manifest predeclared in the log header, plus an exact
card-bound protected judge digest, before a control can support a requirement.
The judge identity includes the oracle and private cases, so an earlier oracle
cannot qualify merely because it shares a public contract. A matching
declaration is local, unsigned evidence, not independent attestation.
The [task-62 admission successor](../docs/reliability-evidence/artifacts/admission-task62-protected-2026-09-28/README.md)
adds two protected value cards and a fourth source-bound control log. It
retains unresolved native findings and independent-review blockers; its
58 controls on ten cards are still development evidence, not a ranking.
The later [one-source protected-control successor](../docs/reliability-evidence/artifacts/admission-current-controls-2026-09-28/README.md)
replays tasks 2, 20 and 62 under one engine source. Its verifier separates
42 inventory-source bound controls from the historical upstream observations;
it still admits no task and publishes no score.

## Execution conditions

| Selection | Behavior | Current limitation |
|---|---|---|
| `upstream` (default) | Historical protocol-3 value transport and exact pinned tests | Known object-identity verdict defects; retained for explicit historical conditions |
| `upstream-graph-v4` | Protected protocol-4 judge with complete graph snapshots | Incomplete SDK coverage and resource calibration; candidate snapshot substitution is not attested |
| `upstream-graph-delta-v1` | Same graph validation with changed-record transport | Reduces wire traffic; still cannot attest a candidate's native return object |
| Named semantic revision | Explicitly revised task contract/test, frozen before generation | Development-only; not an upstream score or complete task certification |
| `qhe-pinned-native-v1` | Candidate and original pinned test run in one isolated Python/Qiskit process | Preserves native semantics, but same-process candidate code can inspect or tamper with tests; development-only |

Each run uses its selected condition. See
[evaluation recipes](../docs/reliability-evidence/evaluation-recipes.md),
[gate revisions](../docs/reliability-evidence/gate-semantics-revisions.md), and
[the registry](src/graybench/evaluation_recipes.py) for exact names and family checks.

To freeze the checked-in development selection, supply a model specification,
the pinned dataset cache, and the two local judge image digests. This plans
all 143 offline tasks in one suite with zero model requests.
[Development condition map](examples/qhe-protected-development-conditions.json).
The [circuit synthesis conditions](../docs/reliability-evidence/circuit-synthesis-conditions.md)
explain the revised checks for preparation, ordered evolution, arithmetic and fidelity.
The [backend profile conditions](../docs/reliability-evidence/backend-profile-conditions.md)
explain the directed topology, target placement and Aer noise checks.
The [Bell and device figure conditions](../docs/reliability-evidence/bell-visualization-conditions.md)
explain the projected chart, Bell observable and calibration checks.

```sh
uv run --locked --extra dataset --extra qiskit graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name qhe-protected-development --image sha256:IMAGE_ID --parser-image sha256:PARSER_IMAGE_ID \
  --task-conditions examples/qhe-protected-development-conditions.json \
  --offline-suite normal --extraction unique_entrypoint_fence_v9
```

New Protected plans use `unique_entrypoint_fence_v9`. Published Protected
results record their own extractor. The December 17 Mistral Extended 151 runs
used `unique_entrypoint_fence_v7`. See the
[Protected extractor history](../README.md#protected-extractor-history).

The [task-50 circuit editing condition](../docs/reliability-evidence/task50-position-removal-development.md)
freezes the revised public requirement before generation, permits both copied
and modified input circuits, and tests every position across 25 authored inputs.
It uses graph protocol 4 and remains development-only pending isolated controls
and independent admission; it does not replace the pinned native test.

The [task-108 Choi condition](../docs/reliability-evidence/task108-protected-graph-design.md)
checks all three returned matrices across 19 input pairs, with independently
computed channel adjoints and compositions. Its public numerical rules and
resource bounds are frozen before requests. It retains full graph history,
uses delta transport, and remains development-only pending isolated controls
and independent admission. Select `qhe108-choi-values-graph-v1` explicitly.

The [task-117 unitary condition](../docs/reliability-evidence/task117-unitary-basis-development.md)
checks the supplied operator and expanded CX basis across 15 inputs, permits
global phase and equivalent decompositions, and does not require CX for identity.
Its 48 authored controls include an independent QR/Givens implementation. The
judge evaluates supplied definitions without synthesizing opaque two-qubit
matrix instructions. Select `qhe117-unitary-basis-graph-v1` explicitly; isolated
controls, resource calibration and independent admission remain pending.

The separate [task-117 v2 resource condition](../docs/reliability-evidence/task117-nesting-resource-condition.md)
keeps the same task and checker while freezing graph depth 128 to carry the
declared circuit nesting. V1 retains its historical depth ceiling of 32.
Select `qhe117-unitary-basis-graph-v2` explicitly; resource conditions have
different judge identities and cannot be combined in one score.

The [task-117 v3 layout condition](../docs/reliability-evidence/task117-layout-condition.md)
applies a returned transpiler layout as `Operator.from_circuit` does and
states that rule in the public contract. V1 and v2 score the raw wire order,
so default-level `transpile` answers fail there. The checked-in condition map
selects `qhe117-unitary-basis-graph-v3`.

The [source-bound matrix conditions](../docs/reliability-evidence/matrix-semantics-development.md)
cover Pauli evolution, diagonal action and circuit-to-Gate action under explicit
contracts. Select `qhe116-evolution-graph-v2`, `qhe120-diagonal-graph-v2` or
`qhe125-gate-action-graph-v1` separately. Canonical evolution's native matrix
storage still requires runtime qualification; these conditions remain development-only.

The graph bridge is implemented and opt-in. It uses separate persistent arenas in
candidate and trusted judge containers; the host relays bounded data without
constructing candidate-supplied Qiskit objects. Its retained references, cycles,
mutation and selected SDK cache/owner semantics repair the six preserved identity
fixtures from the value-only bridge. Candidate code still shares a process with
its graph snapshot encoder and can substitute the serialized value; the
[protected task-2 probe](../docs/reliability-evidence/protected-worker-encoder-integrity.md)
reproduces that false pass. Thus graph transport does not establish arbitrary
Python or Qiskit equivalence or native-object integrity. See
[protected graph scope](../docs/reliability-evidence/protected-graph-development.md),
[delta transport](../docs/reliability-evidence/graph-delta-transport-development.md),
and [live capture validation](../docs/reliability-evidence/graph-live-capture-development.md).

Protected-track candidates have no private tests or reference answers mounted.
Native-track candidates share a process with the pinned test; this limitation is
recorded in each judgment. Neither track mounts credentials or the Docker socket.
Runtime images must use immutable local `sha256:...` IDs. Protected candidate
processes freeze between calls. Bootstrap and active-wall-time accounting are
explicit; resource ceilings remain subject to calibration. Candidate output has
no verdict authority. Unsupported interfaces and judge infrastructure failures
remain unscored blockers. Basic exception type/argument transport is bounded;
arbitrary exception metadata is not supported.
The [runtime reproduction recipe](runtime/README.md) freezes Debian packages
and checks a rebuilt image against the historical evaluator's installed-package
fingerprint. Matching that fingerprint does not certify benchmark scores.
The [campaign reference checks](../docs/reliability-evidence/campaign-sentinels.md)
can require authored controls before dispatch and after judging before a
development score is shown.

## Campaigns and provenance

Adapters cover Ollama chat and raw completion, OpenAI Chat Completions, OpenAI Responses, Gemini,
Claude Messages and compatible Chat Completions endpoints. The compatible
route requires an explicit base URL, exact model ID and endpoint-specific
evidence for requested settings. It can
[declare a model revision observation](../docs/reliability-evidence/openai-compatible-development.md#observe-a-declared-model-revision).
Runs on compatible endpoints without model metadata require a frozen
development exception and remain publication-ineligible.
Additional native adapters use the `graybench.adapters` entry-point group.
An external adapter can freeze its per-model metadata request and provider-reported
revision using `metadata_identity`. See the
[external adapter metadata contract](../docs/reliability-evidence/external-adapter-model-metadata.md).

Use `"adapter": "ollama-completion"` for a local text continuation. It
sends the exact public task text as `prompt` to `/api/generate` with
`raw: true` and `stream: false`. The model specification supplies any
explicit decoding controls. This route accepts no separate system prompt.
GrayBench saves the response text as returned, with a separate record for
reasoning, finish reason, and usage. It observes the server and model
through the same Ollama metadata endpoints used for chat.
[Ollama generate API](https://docs.ollama.com/api/generate)

Ollama chat and completion can also freeze local runner settings such as
`num_gpu` and `num_thread` in the request. Ollama 0.40.21 supports CPU-only
execution with `num_gpu: 0`.
[Ollama 0.40.21 scheduler](https://github.com/ollama/ollama/blob/v0.40.21/server/sched.go)

For a Native Normal literal continuation, select this adapter with
`--extraction exact_prompt_suffix_v1`. The extraction rule appends the
returned text to the public prefix. The report freezes the adapter and
extraction as distinct protocol settings. Ollama chat uses `"adapter": "ollama"`.
[Raw completion qualification](../docs/reliability-evidence/artifacts/ollama-raw-completion-qualification-2026-12-08.json)

A live check used the cached `qwen3:8b` model through Ollama 0.40.21.
The CPU-only request used four threads and a 32-token cap. Linux
graded the saved suffix in the pinned Native sandbox. The answer
reached the cap and failed the task assertion. Windows verified the
sealed ledger. This is one development task's request-to-verdict evidence.
[Live completion receipt](../docs/reliability-evidence/artifacts/ollama-live-raw-completion-2026-12-08.json)

OpenAI Responses uses assistant messages marked `final_answer` when present
and falls back to unphased assistant messages. A response containing only
`commentary` has an empty answer. The original response remains in the
transport evidence. [OpenAI message phases](https://developers.openai.com/api/reference/resources/responses/methods/create)

For direct Claude API campaigns, set `adapter` to `anthropic-messages`,
`base_url` to `https://api.anthropic.com/v1`, `model` to the model ID returned
by Anthropic's Models API, and `credential_env` to your workspace key's
environment variable. Declare a positive `max_tokens` with supporting evidence
in `settings`, and use a public scope such as `anthropic/workspace/graybench`.
GrayBench freezes the `2026-10-21` API version in the request evidence and uses
the provider's text content blocks as the answer. The API version uses
provider-default sampling. The model snapshot, stop
reason, usage and full response are retained for replay. Use `batch create`
with the same model specification to run an Anthropic Message Batch.

Exact endpoint and model settings need evidence. An accepted request setting
is not proof the provider
honored it. No default helpful prompt, answer repair or hidden retry is added.
For a new API-backed campaign, the model specification must also declare a
public `credential_scope_id` such as `openai/project/graybench-evaluation`.
This is an operator label, not a credential or an independently authenticated
account ID. Use a provider/namespace/label form; a loaded key cannot occur
inside the label. Keep the key only in
`credential_env`. The transport records the
scope and a digest and length of the exact JSON bytes passed to HTTPX, while
recording only the names of authentication headers. New campaign plans freeze
one dispatch per sample; ambiguous 5xx responses stop the run without an
automatic replay. The default `RetryPolicy` still lists 500 to 504 so that
frozen protocols keep their digests. Transport records every 5xx response as
ambiguous, so under that default only a 429 rejection can be retried.
Historical manifests remain readable with their earlier
retry policy and without a scope label. New native and protected runs also
reject hand-edited retry policies at ledger creation. Older development tracks
retain their frozen retry conditions and cannot be reported as either new track.
When that environment variable is loaded, validation rejects its value in
public campaign setups, protocols, run contexts, prepared requests and paths,
model observations, deliveries and judgments before any ledger write or model
dispatch. Keep credentials out of public task inputs and adapter settings;
this check applies to the credential named by the model spec.
For response evidence, the transport separately hashes bounded encoded HTTP
entity bytes and decoded JSON bytes. It requests identity encoding and also
accepts bounded gzip and deflate responses. Already-decoded injected responses
cannot claim an encoded hash. See the
[response capture audit](../docs/reliability-evidence/response-entity-capture.md).
Successful provider responses and discovery metadata with duplicate JSON keys
remain recorded but are operationally ambiguous; they cannot become answers or
observed model identities. Capability-probe replay applies the same rule.
The transport also uses the supplied adapter instance for authentication and
discovery; see the [adapter consistency audit](../docs/reliability-evidence/adapter-instance-consistency.md).
New prepared requests freeze the non-secret headers GrayBench sends and the
names of supported credential fields. The transport checks HTTPX's built
request before network dispatch and records its non-secret headers; see the
[request-header audit](../docs/reliability-evidence/public-request-headers.md).
New requests and campaign protocols also bind a local adapter-code manifest;
see the [adapter provenance audit](../docs/reliability-evidence/adapter-code-provenance.md).

`campaign-plan` freezes selected tasks, requests, an explicit evaluation recipe
and `--extraction`. The default `raw_or_single_python_fence_v1` is retained.
Use [`--task-conditions`](../docs/reliability-evidence/mixed-task-conditions.md)
to freeze a judge and public revision for each task in a strengthened run.
The [complete offline development map](examples/qhe-protected-development-conditions.json)
configures all 143 offline tasks in each suite. Use the same map to plan and
verify each suite separately before requesting any answers.

```sh
for suite in normal hard; do
  uv run --locked --extra dataset --extra qiskit graybench campaign-plan MODEL.json CACHE "$suite-setup.json" \
    --name "$suite-offline" --image sha256:IMAGE_ID --parser-image sha256:PARSER_IMAGE_ID \
    --task-conditions examples/qhe-protected-development-conditions.json \
    --offline-suite "$suite" --extraction unique_entrypoint_fence_v9
  uv run --locked --extra dataset --extra qiskit graybench campaign-create "$suite-setup.json" CACHE "$suite.sqlite"
  uv run --locked graybench verify-ledger "$suite.sqlite"
done
```

Each ledger starts with 143 slots and records that suite's exact requests and
judges. Plan and ledger creation make zero model calls. Report Normal and Hard
results separately.
Release admission and Docker qualification remain pending.
[Offline coverage evidence](../docs/reliability-evidence/local-estimation-interference-conditions.md)

The separate `unique_entrypoint_fence_v2` development condition can select
the sole Python block defining the public entry point from a multi-block
answer; duplicate alternatives and malformed fences reject. The selected
method and exact judge policy are retained in judgment evidence and cohort
identity. This is a labeled formatting-sensitivity condition, not an
automatic retry or repair. See the [extraction policy evidence](../docs/reliability-evidence/extraction-protocol-v2-development.md).
The separately versioned `unique_entrypoint_fence_v3` also recognizes
zero-to-three-space-indented backtick fences; its ambiguity controls and
[development evidence](../docs/reliability-evidence/extraction-protocol-v3-development.md)
remain distinct from both earlier policies. A small
[hosted provider check](../docs/reliability-evidence/hosted-generation-conformance-2026-09-27.md)
records real OpenAI and Google attempts without a certified score.
`unique_entrypoint_fence_v4` adds one auditable line separator when an
indented normal-suite chat answer needs it. Select it with `--extraction`
before generation. [Chat boundary evidence](../docs/reliability-evidence/extraction-protocol-v4-development.md).
`unique_entrypoint_fence_v5` checks the assembled program for competing
bindings of the requested entry point. `unique_entrypoint_fence_v6` also
preserves triple backticks that are part of compilable raw Python or the
contents of a recognized Python fence. The policy is frozen with the plan.
A Normal body can still use the published function prefix.
`unique_entrypoint_fence_v7` also rejects competing bindings outside one
fence. `unique_entrypoint_fence_v8` accepts one empty trailing fence marker.
`unique_entrypoint_fence_v9` keeps the v8 rules and accepts a wildcard import
that comes before the last module-level definition of the entry point. See the
[entry-point policy evidence](../docs/reliability-evidence/extraction-protocol-v5-development.md#wildcard-imports-before-the-definition).
New Protected plans use v9. Native plans keep their v7 default.
Mixed campaigns use the same selected policy for graph and value conditions.
Standalone `protected-plan` and `protected-oracle-review` also accept
`--extraction`. [Protected value extraction evidence](../docs/reliability-evidence/protected-value-extraction.md).
The [Ollama provider check](../docs/reliability-evidence/ollama-generation-conformance-2026-09-27.md)
records a separately frozen local run with the same task family and release
limitations.
The [output budget ladder](../docs/reliability-evidence/output-budget-ladder.md)
freezes cap-only request changes and replays provider finish reasons across
development runs.
The [prompt factor study](../docs/reliability-evidence/prompt-factor-study.md)
checks runtime-version disclosure and code-only instructions independently
against the same task, model and judge settings.
Published 101-task Qiskit HumanEval results and why they cannot yet be compared
to this 151-task condition are recorded in the
[external baseline review](../docs/reliability-evidence/external-baseline-comparability.md).
`campaign-create` saves the validated setup without generating answers.
`campaign-step` performs at most one scheduled generation or protected judgment;
it may make a billable request. `campaign-observe` records provider metadata.

[`graybench run`](#run-an-experiment) performs the plan, create, observe and
run commands below for one experiment file. They remain the low-level steps
for recovery.

`campaign-run` drives a run created by `campaign-create`, `native-create`, or
`protected-create`. It restores the frozen track and setup from the ledger.
Before each step, it checks that Docker targets a local socket or named pipe
and that the exact pinned image is available, including any separate parser
image. Generations can be billable.

Worker launches require the cached image and use a separate empty
Docker client configuration. Candidate control, launch and cleanup
share the validated local endpoint. [Local Docker runtime policy](../docs/reliability-evidence/local-docker-runtime.md)

```sh
uv run --locked --extra dataset graybench campaign-run LEDGER.sqlite RUN_ID CACHE --max-steps 2
uv run --locked --extra dataset graybench campaign-run LEDGER.sqlite RUN_ID CACHE
```

Each step can dispatch one generation or record one judgment. Omit
`--max-steps` to allow the frozen maximum attempts and one judgment per
sample, plus a terminal check. The command returns JSON with its state,
the last step, and the verified ledger summary. A deferred step returns its
recorded retry time. A non-returned delivery, unresolved state, unsupported
or infrastructure verdict, or a step limit ends the invocation. Ordinary
wrong answers, candidate errors, and candidate timeouts count as scored
outcomes. Resume with the same ledger and run ID. A pending retry window
prevents further dispatch in this command until its recorded retry time.
Active campaigns require their original engine source and host contract.
An already complete campaign on the matching engine version returns its
verified summary without a provider or Docker connection. Use one active
runner per run ID. Ledger claims prevent duplicate sample attempts, while
concurrent step commands can advance other samples before an invocation
sees their stop condition.

Use one active evaluator job at a time for a timing-sensitive comparison,
including the before and after reference checks. Shared host load can change
wall-clock verdicts. Run Docker-heavy regressions separately and retain any
failed reference phase in its ledger.
[Timing and shared hosts](../docs/reliability-evidence/local-docker-runtime.md#timing-and-shared-hosts)

`abandonment-plan` and `abandon-run` provide an explicit terminal path for
incomplete runs after workers have stopped. They preserve the frozen snapshot
and all original evidence, block subsequent execution and keep scores withheld.
See [run abandonment](../docs/reliability-evidence/run-abandonment.md) for the
operator declaration, irreversible closure and historical verification limits.
`native-plan` freezes one pinned normal or hard suite, an immutable image,
exclusions, extraction policy, requests and judge limits. Its default
`offline_143` population excludes the eight known external-service tasks;
`custom_development` requires explicit `--task` keys and cannot be labeled a
143-task score. `native-create` saves the run without generation, and
`native-step` performs at most one generation or native judgment. A step may
make a billable model request. Run `campaign-observe` with the native ledger to
record provider metadata. For example:

```sh
uv run graybench native-plan MODEL_SPEC.json CACHE SETUP.json --name trial --label 'pinned normal offline' --suite normal --image sha256:IMAGE_ID
uv run graybench native-create SETUP.json CACHE LEDGER.sqlite
uv run graybench campaign-observe LEDGER.sqlite RUN_ID
uv run graybench native-step LEDGER.sqlite RUN_ID CACHE
uv run graybench summary LEDGER.sqlite RUN_ID
```

New Native CLI plans default to `unique_entrypoint_fence_v7` for both suites.
It accepts Python source, a Normal function-body suffix, or a fenced answer
with an unambiguous entry point. To reproduce the earlier CLI default, pass
`--extraction raw_or_single_python_fence_v1` explicitly. For a **normal-suite
exact prompt suffix** condition, add
`--extraction exact_prompt_suffix_v1` to `native-plan`. That condition
concatenates the public prompt and raw response without choosing a code block
or replacing the prefix. Valid top-level helpers and replacement definitions
remain possible when they form valid Python, as with ordinary code completion.
It is unavailable for hard tasks, whose
public contract requests a standalone function. Plans and reports expose the
policy, and comparisons reject different policies; see the
[answer-format evidence](../docs/reliability-evidence/native-answer-format-conditions.md).

Native plans also freeze an exception policy. The default
`conservative_unattributed_v1` preserves historical behavior: when a pinned
test raises a non-assertion exception after the candidate returns, the outcome
is `infrastructure_error` and the run remains unscored. Add
`--exception-policy test_exception_is_failure_v1` to count a completed
test-phase exception as a failed candidate answer. Candidate-code exceptions
remain `candidate_error`; Docker, timeout, missing-result and result-integrity
failures retain their separate outcomes. The selected policy is bound in the
cohort, protocol and judge manifest, shown in summaries, and cannot be mixed
in paired comparisons. Both conditions remain development-only. The
[286-case diagnostic](../docs/reliability-evidence/native-null-return-screen.md)
shows why the distinction matters; task admission must still establish oracle
adequacy and stability before either condition can support publication. The
[policy record](../docs/reliability-evidence/native-exception-policy.md)
defines both outcomes and their limits.

The Native judge allows 15 seconds for Docker to start the worker and
deliver the payload. It releases the answer after the worker reports
readiness. The grading deadline starts when the host observes the
execution marker, which the worker emits after decoding the payload
and before running candidate code or the checker.

The judge can recheck startup once if no answer bytes were released
and Docker confirms removal of the first container. The judgment
records both attempts against the same saved answer and test payload.
A startup failure after the release still holds the score. A deadline
exceeded after the execution marker counts as a candidate timeout.
The judge manifest records the two time limits and the recheck rule.

Native evaluation also freezes how the candidate and checker names are bound.
The default `shared_globals_v1` executes both pieces of code in the same
namespace. Add `--namespace-policy separate_globals_v1` to `native-plan` or
`native-reference-scan` to give the checker its own globals. Both pieces run
in one Python process and exchange the actual candidate function and Qiskit
objects. The checker receives the public Normal preamble and the pinned
test bytes. Separate globals prevent ordinary checker imports from replacing
candidate imports. The Protected track provides process-level isolation.
The namespace policy is part of the cohort, protocol, and judge identity.
Use one namespace policy per comparison.
[Namespace comparison evidence](../docs/reliability-evidence/v2-pilot-rejudging.md#completed-hard-replay-and-a-sampler-name-collision)

`native-reference-scan` runs pinned canonical answers through the same native
judge without making model requests or scores. It writes a new append-only,
source-bound evidence file; an existing path is never overwritten. By default
it scans the 143 offline tasks in one suite. Use repeated `--task` keys for a
declared subset, or `--include-external` to deliberately include the eight
service-dependent tasks. The extraction policy must be supplied explicitly.
Use `--exception-policy` to calibrate the same exception condition as a native
plan; omission selects the historical conservative condition.
Normal exact-suffix and hard standalone conditions
remain separate:

```sh
uv run graybench native-reference-scan CACHE NORMAL.jsonl --suite normal --image sha256:IMAGE_ID --extraction exact_prompt_suffix_v1
uv run graybench native-reference-scan CACHE HARD.jsonl --suite hard --image sha256:IMAGE_ID --extraction raw_or_single_python_fence_v1
uv run graybench reference-inspect NORMAL.jsonl
```

After an interruption, use `--resume-from` with the same source, suite,
task selection, evaluator image, and policies. Choose a new output file.
GrayBench verifies the original log and copies its evidence into the
continuation, then starts at the first unfinished task.

```sh
uv run graybench native-reference-scan CACHE CONTINUED.jsonl --suite normal --image sha256:IMAGE_ID --extraction exact_prompt_suffix_v1 --resume-from NORMAL.jsonl
uv run graybench reference-inspect CONTINUED.jsonl
```

One canonical pass establishes only that the pinned test can execute that
reference once in the specified image. It does not establish test stability,
oracle adequacy, or publication eligibility. See the
[native calibration evidence](../docs/reliability-evidence/native-reference-calibration.md).

The native report names exactly one suite, population and denominator. It never
combines normal and hard, and `publication_eligible` remains false until task
admission and independent reproduction are complete.

`protected-plan` supports separately versioned value contracts for task 2
(Bell amplitudes) and task 20 (GHZ amplitudes) as development examples. One or
both may be selected with repeated `--task` arguments in a single normal or
hard suite. It freezes the revised public contracts, private semantic cases, a
pinned image, exact provider requests, and an explicit exclusion for every
unscheduled task before generation. The candidate returns bounded numeric
values; the trusted host checks them without treating them as proof of native
Qiskit objects or construction steps. `protected-create` records the plan
without a model request, and `protected-step` performs at most one generation
or judgment. A generation step may be billable. For example:

New task-20 plans select the `task20-seven-qubit-ghz-amplitudes-all-layouts-v2`
oracle. It tests all 210 ordered layouts allowed by the public value contract.
The earlier three-layout v1 oracle remains separately identifiable for saved
development evidence; its score is not interchangeable with v2. See the
[versioned control replay](../docs/reliability-evidence/task20-all-layouts.md).

```sh
uv run graybench protected-plan MODEL_SPEC.json CACHE SETUP.json --name trial --label 'two value tasks' --suite normal --task normal/qiskitHumanEval/2 --task normal/qiskitHumanEval/20 --image sha256:IMAGE_ID
uv run graybench protected-create SETUP.json CACHE LEDGER.sqlite
uv run graybench campaign-observe LEDGER.sqlite RUN_ID
uv run graybench protected-step LEDGER.sqlite RUN_ID CACHE
uv run graybench summary LEDGER.sqlite RUN_ID
```

This example has a two-task `custom_development` denominator, not an unchanged
QHE or 143/151-task score. Selecting only one task gives a one-task denominator.
All 302 pinned source cards remain pending independent admission review; see
the [task-2](../docs/reliability-evidence/protected-task2-value-development.md)
and [task-20](../docs/reliability-evidence/protected-task20-value-development.md)
development evidence.

`protected-plan` freezes one output limit for all cases of an answer. Without
`--output-limit` it uses the value the checked-in condition map gives the
selected oracles: 3 MiB (3,145,728 bytes) when Task 62 is selected and 1 MiB
otherwise. A correct Task 62 answer can return 1,062,189 bytes across its 1,364
cases. Plans made before this option recorded 1 MiB and replay with it. To
match the condition map for Task 62, also select fresh case containers:

```sh
uv run graybench protected-plan MODEL_SPEC.json CACHE SETUP.json --name task62 --label 'BB84 sender values' --suite normal --task normal/qiskitHumanEval/62 --image sha256:IMAGE_ID --case-execution fresh_container_per_case_v3
```

Use each command's `--help` for required arguments. See
[model discovery](../docs/reliability-evidence/model-discovery.md) and
[evaluation recipes](../docs/reliability-evidence/evaluation-recipes.md).
For task 82's explicit `task82-file-semantic-v1` or `task82-file-semantic-v2`
recipe, `campaign-plan --parser-image sha256:...`
freezes a separate patched QPY parser runtime while candidate and oracle use
`--image`. This remains a development-only recipe; see the
[task 82 evidence](../docs/reliability-evidence/task82-semantic-track.md).

The append-only ledger binds schedules, requests, returned answers, judgments,
artifacts and event history. Source, environment, image and configuration
identities are recorded. Ambiguous dispatch or interrupted judgment blocks
automatic replay. Provider name and discovery checks detect specified metadata
changes; they cannot verify proprietary model weights. Development discovery is
required before campaign dispatch for adapters with metadata endpoints. An
adapter without one may use a frozen, reasoned `unverified_development` exception;
those runs retain a publication blocker. Live capability calibration remains
required for release.

Model specs may include an exact-model `capability_profile` with dated
documentation, request-probe digests, declared control support and token
limits. Its digest travels with new prepared requests. Reports distinguish
this operator evidence from effective settings, which remain unattested by a
successful request alone. See the
[capability evidence contract](../docs/reliability-evidence/provider-capability-evidence.md).
`capability-probe MODEL_SPEC OUTPUT` makes one non-benchmark provider request
and saves a non-secret record. All three plan commands accept repeated
`--capability-probe PATH` arguments and embed every cited accepted probe in
their setup. A bare digest cannot qualify a new campaign. The local record
verifies request acceptance and consistency, not effective decoding or provider
weight identity.

`verify-ledger` validates retained evidence. `summary` reports completeness and
score blockers before accuracy. `comparison-plan` and `compare` accept matched
historical, native, or protected-semantic setup files and retain paired task
families during resampling. They reject mixed tracks, suites, populations,
exclusions, judge conditions and incomplete source/request ancestry. Results
remain development-only and do not certify equivalent provider settings. See
[report integrity](../docs/reliability-evidence/summary-integrity.md),
[row bindings](../docs/reliability-evidence/event-row-bindings.md), and
[comparisons](../docs/reliability-evidence/paired-comparisons.md) and the
[dual-track comparison audit](../docs/reliability-evidence/dual-track-comparison.md).

Use `graybench response-audit LEDGER RUN_ID` to inspect response and judgment
stages on a retained direct or batch run. It verifies one ledger snapshot and
keeps all scheduled samples, including those without results. The report counts
provider finish signals separately from the recorded judge stage and verdict.
It uses the trusted worker phase where it was retained. Direct captures are
reparsed when the ledger records a bound HTTP response. Batch diagnostics
use the reconciled generation and its provider-row digests. Older generations
without a bound response capture identify their evidence as stored-only.
The report emits evidence digests and omits the answer and reasoning text.
Version 2 includes the provider-reported reasoning-token count for Gemini
and OpenAI. A positive count can identify a reasoning-only response even
when the provider returns no reasoning text. Missing or malformed counts
appear as `null`, and reported zero stays zero. The report summarizes
answer channels by finish class.
[Gemini usage fields](https://aistudio.google.com/api-reference/generate-content#Resource:GenerateContentResponse) ·
[OpenAI Responses usage](https://developers.openai.com/api/docs/guides/reasoning) ·
[OpenAI Chat usage](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

Use `graybench report LEDGER RUN_ID results.csv` to export one row per frozen
sample in the column order of the published
[results.csv](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results).
Pass `--format markdown` for a table of outcome counts by track, difficulty and
cohort, and `--cache` to fill the `function` column from the pinned tasks. The
`original` column equals `outcome` because a run has no review overlay, and
`cost_usd` stays blank because the engine does not price tokens.

Linux and Windows reproduced the same reports for four partial hosted
Native runs and two completed Protected fixture runs. All 241 stored
hosted replies recorded ordinary stops. The report identified two
extraction rejections and 101 candidate-loading errors among them.
[Portable replay evidence](../docs/reliability-evidence/artifacts/response-audit-2026-12-01/portable-replay.json)

A clean installation of the current wheel also reproduced the response
audit for all 572 saved Astra and Fable responses across both Native
suites. The report reconciled all verdicts with the prior replay plans
and identified three Fable Hard extraction rejections among responses
with nonempty final text.
[Installed-wheel response audit](../docs/reliability-evidence/artifacts/installed-wheel-frontier-response-audit-df39cd5-2026-12-08.json)

Use `baseline-audit BASELINE.json SETUP.json CACHE AUDIT.json` to check
published conditions against a frozen plan. It records matching fields,
differences and unknowns without requiring Docker or an API key. For a baseline
with a pinned public dataset, pass its bytes with `--reference-jsonl FILE` to
check the shared task IDs, planned prompts, entry points and pinned upstream
tests. See the [published baseline audit](../docs/reliability-evidence/published-baseline-audit.md).

Use `ledger-bundle LEDGER NEW_DIRECTORY` to export every run and saved
judgment in one ledger, including unfinished runs. The directory holds a
standalone database, readable JSON Lines reports, and a manifest. Use
`ledger-bundle-verify DIRECTORY --expected-manifest-digest SHA256` to replay
the reports with the recorded engine source. Save the digest separately if
you want a later verification to check against that baseline. Sharing the
directory shares the original requests, responses and evidence.
See the [bundle format and verification evidence](../docs/reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md).

New summaries include `generation_checkout` when the run recorded its
engine environment. New bundle manifests also include `analysis_checkout`
for the engine used to derive the exported reports. Both observations
record the engine source digest, available Git commit, and SHA-256 hashes
of the available engine `pyproject.toml` and `uv.lock`. The match flags
compare the Python file roster and Git blob IDs computed from the raw
source and dependency files against the commit tree. A null flag means
no tracked engine commit was observed. Use a commit with a matching
source flag to locate the recorded engine revision.

Bundle replay checks its recorded source digest against the current
engine and carries the original checkout observation. The verifier can
run without Git. A trusted signature or independently known manifest
digest authenticates the archived bytes. Installed package versions
remain recorded separately from the dependency file hashes.
[Git tree inspection](https://git-scm.com/docs/git-ls-tree)

A release signer can replay a bundle and sign an exact copy of the
exported `manifest.json` with OpenSSH on a separate signing host. Store
the copy and signature outside the four-file bundle directory.

```sh
ssh-keygen -Y sign -f SIGNING_KEY -n graybench-ledger-bundle-v1@github.com MANIFEST_COPY
uv run --locked graybench ledger-bundle-verify BUNDLE --signature MANIFEST_COPY.sig --allowed-signers TRUSTED_SIGNERS --signer RELEASE_SIGNER
```

Obtain `TRUSTED_SIGNERS` independently of the bundle. Its OpenSSH records
associate each permitted principal with a public key or signing authority.
The verifier checks the signature over the exact manifest bytes and
replays the ledger and reports before returning `signature_verification`.
The output includes the expected principal, namespace and SHA-256
digests of the signature and allowed signers policy. An independently
known `--expected-manifest-digest` can also pin a particular snapshot.
The signature authenticates that snapshot under the supplied policy.
Task admission and score publication use their own evidence.
[OpenSSH signing and allowed signers](https://man.openbsd.org/ssh-keygen.1)

Full replay requires the engine source digest recorded in the manifest.
For an older export, verify a stable copy of its manifest with OpenSSH.
Compute the SHA-256 of that same copy and pass it to the original
checkout's replay command as the external anchor.

`metrics-plan`, `metrics` and `metrics-verify` freeze and replay repeated-sample
reports, keeping pass@1 distinct from pass@k opportunity metrics. They require
enough planned samples for every k and withhold all scores for incomplete
cohorts. Global averages use equal task weights; descriptive family breakdowns
retain actual record counts. See
[repeated-sample metrics](../docs/reliability-evidence/repeated-sample-metrics.md)
for assumptions, exact arithmetic, separate-track behavior and input commands.
The opt-in `binary-comparison-plan`, `binary-study-plan`, `binary-study` and
`binary-study-verify` commands add exact conditional McNemar tests and planned
Holm correction. They require one sample and one task per independently declared
family, retain every planned contrast, withhold corrected results if any contrast
is incomplete, and replay reports from read-only ledgers. Repeats and related
normal/hard records require cluster-aware analysis. See
[exact binary comparisons](../docs/reliability-evidence/exact-binary-comparisons.md)
for assumptions, computational bounds and input formats. These reports do not
establish independence, preregistration timing or publication eligibility.
Ledger verification requires each stored artifact's exact canonical JSON bytes;
a duplicate-key or differently encoded blob cannot pass by hashing to the
same parsed value.
Hashes and SQLite append rules are not external authenticity guarantees.

If a protocol 3.3 attempt has a saved post-request model observation but its
timing check was interrupted, run
`graybench recover-post-check LEDGER.sqlite ATTEMPT_ID`. The command verifies
the ledger, appends one timing check using the current clock, and does not call
the model or repeat the answer. A late or
backward-clock check remains a timing violation and cannot yield a score.
Missing post observations and unresolved deliveries require separate
adjudication; this command cannot synthesize them.

## Reference and regression checks

```sh
uv run graybench reference-scan CACHE NEW_OUTPUT --image sha256:IMAGE_ID --offline --bridge-protocol 4
uv run graybench reference-inspect NEW_OUTPUT
uv run --locked --extra qiskit --extra dataset --group qualification python -m pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

Replace the uppercase placeholders. Add `--docker PATH` when Docker is not on PATH.

The qualification group supplies the pinned host-side Qiskit test
dependencies, including the OpenQASM 3 importer.

For an exact-source regression, prepare the complete checkout before
running pytest. The command verifies every archived file against the
selected Git commit, including the fixtures under `docs/`.
Choose a fresh directory for `QUALIFICATION`.

```sh
python ../docs/reliability-evidence/make_qualification_checkout.py .. COMMIT QUALIFICATION
cd QUALIFICATION/repo/engine
uv run --locked --extra qiskit --extra dataset --group qualification python -m pytest
```

Keep the generated `source.json` with the regression output. It records
the archive digest, commit, tree identities, and verified file counts.

The reference CLI selects full snapshots for protocol 4; delta reference probes
currently use the Python API described in the delta document. Output files are
reserved exclusively and are never overwritten. A pending invocation needs
adjudication, not an automatic rerun. Reference calibration is not LLM accuracy.

The [loopback campaign checks](../docs/reliability-evidence/loopback-campaign-verification.md)
exercise the built-in adapters through real HTTP, persisted setup reconstruction,
authored value judgment and ledger/report verification in normal and hard.
They use fixed local fixtures and synthetic credentials, and do not qualify
live providers or container isolation.

For protected regression tests, set `GRAYBENCH_TEST_IMAGE` to the inspected immutable
Python 3.12 evaluation image and `GRAYBENCH_TEST_PARSER_IMAGE` to the inspected QPY
parser image for QPY file-judge tests (and `GRAYBENCH_TEST_CACHE` for dataset-backed
tests), plus `GRAYBENCH_DOCKER` if `docker` is not on PATH. Without the image settings,
Docker tests skip. To download/verify the dataset cache, build or reuse the image
pair, verify both fingerprints, and run pytest with `-rs` in one command, see the
[local full-regression runner script](runtime/README.md#local-full-regression-runner-script)
(`scripts/run_full_regression.py`). On source-manifest digest
`ea0f22f9f5b30d12fe8f6cb8fa5b23dc1fa174c230489604e8580c302390655d`,
the complete pinned-image regression before adding four graph-integrity controls
had 1,130 passed, one experimental skip and two expected failures. An earlier
focused task-2 protected suite had 18 passed and six expected failures; its
offline suite had 912 passed and 225 protected skips. These historical expected
failures preserve [known encoder integrity defects](../docs/reliability-evidence/protected-worker-encoder-integrity.md),
not a release-ready score. They do not qualify the current source. Current
offline evidence is recorded in source-bound development bundles such as the
[evolution value calibration](../docs/reliability-evidence/artifacts/evolution-value-calibration-2026-10-07/README.md).
Green controls do not establish every benchmark requirement.

The most recent complete graph reference scan is historical: at `77f29ff`, it records **122 pass,
19 unsupported, one fail and one infrastructure error in normal**, and **123
pass, 19 unsupported and one infrastructure error in hard**. The extra hard
pass is task 63's unstable canonical answer, not a compatibility gain. See the
[complete comparison](../docs/reliability-evidence/reference-scan-77f29ff.md)
for source, task identities, exclusions, raw outcomes and unresolved cases.

## Remaining admission work

- Complete SDK/interface fidelity and uniform resource calibration, including long
  repeated-call workloads. No object-history dropping to manufacture a pass.
- Qualify every public requirement with valid alternatives and meaningful mutants.
  Use the [known upstream oracle findings](../docs/ORACLE_REVIEW_FINDINGS.md)
  to guide review of the declared offline conditions.
- Validate live provider capabilities, effective settings and model provenance;
  freeze assistance, budgets, sampling and recovery before a campaign.
- Complete fresh holdout design, independent reproduction, external release
  signing and requirement-by-requirement review. Preserve all earlier evidence.

The [private holdout intake](../docs/reliability-evidence/holdout-intake.md)
screens proposed tasks and preserves a replayable record for reviewers.

Green tests and passing canonical solutions do not make a benchmark fair or its
oracles adequate. Publication eligibility remains false until those gates pass.

## Measure streamed responses

Set `stream` to `true` as a documented model setting for the OpenAI Responses,
Anthropic Messages, or Ollama chat adapter. Use a synchronous campaign. The
provider Batch routes require non-streaming requests.

The ledger retains the HTTP entity, delivery outcome, provider token counts,
finish reason, and client monotonic timestamps for the received chunks. Replay
reconstructs the final provider response before the usual answer extraction and
grading. Interrupted streams remain incomplete deliveries. Request
authorization headers stay out of the ledger. The frozen `response_limit`
caps the encoded stream as it caps a plain response: 16 MiB by default and
64 MiB at most. Event framing adds bytes to every text delta, so freeze a
larger limit for long streamed answers.

First and last text timings measure arrival of visible text at the HTTP
client. They include network delivery and buffering. Provider token counts
can include hidden reasoning. Ollama also reports prompt and decode durations
in nanoseconds for server-side throughput.
