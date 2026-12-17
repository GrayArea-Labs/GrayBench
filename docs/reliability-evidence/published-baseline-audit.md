# Auditing published Qiskit HumanEval baselines

`baseline-audit` records what a published score discloses and checks those
conditions against a frozen GrayBench setup. It uses the same task and request
validation as GrayBench's comparison planner. Run it from the engine revision
that created the plan so its source and adapter checks can succeed.

The records cover the original 101-task paper, the two Qwen2.5-Coder-14B-Qiskit
rows from IBM's normal and hard table, and ScienceEval's Gemini 2.5 Pro and
Qwen3-8B results. The ScienceEval records cite the separate public runner and
pin its public dataset by SHA-256. [QHE paper](https://arxiv.org/html/2406.14712v1) ·
[IBM table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models) ·
[ScienceEval table](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-evaluation-results)

The December 1 records add [Novo et al.'s zero-shot Haiku 4.5 result](baselines/novo-claude-haiku-4-5-normal.json),
the IBM greedy-decoding GPT-OSS 20B results for
[Normal](baselines/ibm-verifiable-rewards-gpt-oss-20b-normal.json) and
[Hard](baselines/ibm-verifiable-rewards-gpt-oss-20b-hard.json), and the Quantum
Leap Gemma 3 4B IT results for
[Normal](baselines/quantum-leap-gemma-3-4b-it-normal.json) and
[Hard](baselines/quantum-leap-gemma-3-4b-it-hard.json).
The per-study records keep unknown model revisions, generation settings and
evaluator identities explicit. The local offline cohort has 143 tasks per suite.
Exact matched comparisons require per-task outcomes for the 143 shared IDs.

The IBM Q4_K_M records pin the revision that added the published GGUF
scores and the checkpoint SHA-256. The task roster, evaluation runtime,
and effective decoding remain unknown. The Ollama alias from the local
plan is a separate label for the verified weights.
[Normal record](baselines/ibm-qwen-qiskit-q4-k-m-normal.json) ·
[Hard record](baselines/ibm-qwen-qiskit-q4-k-m-hard.json) ·
[Local run evidence](native-normal-replay-and-qwen-baseline-2026-12-03.md)

Linux and Windows produced identical audit reports from the actual full
Qwen campaign setups. The suite labels match. The published task count,
runtime, decoding and extraction are unknown in both reports.

| Q4_K_M plan | Baseline audit SHA-256 |
| --- | --- |
| Normal | `513670c89fe0702bbea462480a4e6269c88ea99e70dda6cc4b98ed573e76c237` |
| Hard | `d516800c55bc214530372c80ebb46a1765c75125e6f2232db0811f7c0cf0b502` |

The [December 1 replication audit](published-qhe-replication-2026-12-01.md)
traces the published-to-local score gaps using the same candidate answers,
task IDs and recorded judgment conditions where available.

## Run the audit

From `engine/` with the pinned dataset cache and a current frozen setup:

```sh
uv run --locked --extra dataset graybench baseline-audit \
  ../docs/reliability-evidence/baselines/qhe-paper-granite-8b-code-qk.json \
  SETUP.json CACHE PAPER-AUDIT.json

uv run --locked --extra dataset graybench baseline-audit \
  ../docs/reliability-evidence/baselines/scienceeval-gemini-2-5-pro.json \
  SETUP.json CACHE SCIENCEEVAL-AUDIT.json --reference-jsonl Qhumaneval.jsonl
```

Obtain `Qhumaneval.jsonl` from the URL in the baseline record. The command reads
the local file and checks its raw SHA-256 before parsing it. Files can cover a
subset of task IDs and must contain one QHE task per line with `task_id`,
`prompt`, `entry_point` and `test` strings. Omit the file to audit the
published conditions with the reference corpus marked `not_supplied`. The output is
canonical JSON and the CLI reports its SHA-256. Repeating the audit with the
same engine source and inputs produces identical bytes. The command requires a
new output file and performs no model calls, candidate execution or ledger writes.

## Qiskit's GitHub and Hugging Face task snapshots

The two Qiskit HumanEval JSON files at GitHub commit
`555f329651209e6eb108787cff30626a03a4cadf` each contain the same 151 task IDs as
GrayBench's corresponding pinned Hugging Face dataset. Matching offline IDs
leaves 143 tasks per suite. The following counts compare the source strings
for those IDs. [Qiskit GitHub dataset snapshot](https://github.com/qiskit-community/qiskit-human-eval/tree/555f329651209e6eb108787cff30626a03a4cadf/dataset)

| Offline suite | Prompt differences | Entry point differences | Test differences | Reference solution differences |
| --- | ---: | ---: | ---: | ---: |
| Normal | 9 | 0 | 3 | 1 |
| Hard | 12 | 0 | 3 | 1 |

The tests for Tasks 37, 67 and 111 differ in parsed Python structure in both
suites. Task 37 also has a different reference solution. GrayBench's dataset
loader and a direct Parquet read independently produced the same difference
sets. The audit preserves the GitHub and Hugging Face snapshots as distinct
conditions when checking whether reported scores are comparable.

The upstream dependency file and the observed GrayBench evaluator both use
Qiskit 2.4.2, Qiskit Aer 0.17.0 and Qiskit IBM Runtime 0.45.0. The full
dependency sets differ. The audit reports each upstream package constraint and
the installed version observed in the isolated Python 3.12.14 image.
[Upstream runtime requirements](https://github.com/qiskit-community/qiskit-human-eval/blob/555f329651209e6eb108787cff30626a03a4cadf/requirements.txt)

The field and package audit has SHA-256
`0633632993050299c7b3e2ba1766b2165fdbc9a1267dbb6c47307b6872c92349`.
The separate syntax comparison has SHA-256
`2e12c4cd27ccfbfddb4a656edae9b3b9130d25528c3aa4b746cd99dcad624485`.

An isolated Native replay held the prompt, entry point, extracted answer and
evaluator fixed while substituting each changed test. The pinned Task 37
reference passed its pinned test and failed the GitHub test in both suites.
The GitHub Task 37 reference passed both tests in both suites. The pinned
references for Tasks 67 and 111 passed both versions. All nine available
model answers were for Task 111, and each retained its recorded verdict
under both test versions. The replay used saved answers and authored
references, with no new model calls or changes to the campaign scores.
The run roster, verdict log and Task 37 cross-check have SHA-256 digests
`0c8b8177f6ab65141ffd99e6024f76086d56813e3285af697fd3b78a18a7249e`,
`867537f8fe36ea4869b04c895567a9e12cd7f784718fbafb55c967b100faa58f` and
`35c96473e8d03aa095db85ba82661071646bae80618e7f3b528cae40f3dbc78c`.

## Interpret the results

- `condition_checks` compares declared fields. `matches` means the compared
  values agree, `differs` means they disagree, and `unknown` means one or both
  sides lack a value in the same representation. Name equality covers the
  published and requested labels. Actual model weights, effective decoding
  and reasoning settings, and observed runtime require run evidence.
- `published_baseline.conditions` describes the reported score. Source notes
  can describe related material whose use in the scored run is unknown. Leave
  task count and keys null when the publisher supplies a dataset without showing
  which tasks contributed to the published score.
- `reference_corpus` joins task IDs within each planned suite and locates exact
  string differences. Planned prompt differences refer to the public task
  text before the provider renders its request. Pinned upstream test differences
  refer to the original dataset strings even for a plan that uses revised
  judgments. The report leaves the link between this corpus and the published
  score unverified.
- `graybench_plan` binds the setup bytes, the protocol, the task dataset and
  request roster. A native or protected plan can be audited before running it.
  The report classifies the published result as a contextual reference and
  carries no local score or score delta.

## Verified offline audits

On 2026-11-28, the CLI audited all four baseline records against native plans
with 143 tasks per suite. The paper's 101-task denominator differed from both
plans. The two IBM suite labels matched their corresponding plans. The exact
IBM score denominators and evaluator runtimes remain unknown.

The ScienceEval public file covers all 143 planned IDs in each native suite
and eight additional IDs. Exact string differences among the shared IDs were:

| Planned track and suite | Shared IDs | Public prompt | Entry point | Pinned upstream test |
| --- | ---: | ---: | ---: | ---: |
| Native normal | 143 | 21 | 3 | 133 |
| Native hard | 143 | 143 | 3 | 143 |
| Protected normal, tasks 2 and 20 | 2 | 2 | 2 | 2 |

A separate check read the two pinned Parquet files directly and reproduced
every native difference ID. It confirmed that both planned protected prompts
were compared against the external file. A rerun with a fresh copy of the
pinned ScienceEval file reproduced the native normal report byte for byte.
The conditions-only variant retained the source metadata with
`comparison_status: not_supplied`.

The targeted engine regression passed 105 tests with nine skips. The audit
reports and plans are retained in
`outputs/published-baseline-audit-20261128-verified/` in the calling workspace.
Its `verification.json` records every report hash. The two native ScienceEval
reports have SHA-256 values
`2349a6242ce2bae9b67685f45ca17a693fcdcd32dd3712e3624e759b93c62e9c` and
`811fbf11cdedd7eac8620408ecb6074422731bdc8204b41580a01f524ca8a2f9`
for normal and hard respectively.

## Qwen3 8B and Gemini development plans

The [Qwen3-8B reference](baselines/scienceeval-qwen3-8b.json) records
ScienceEval's published 23.18%. Its public
corpus and runner are pinned separately from the table entry. The table gives
no checkpoint, quantization, decoding configuration, per-task results, or
run record linking that score to the public corpus. The supplied reproduction
settings describe ScienceOne models. [ScienceEval results and settings](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-evaluation-results)

The audit used the frozen local Ollama `qwen3:8b` setups and the pinned
ScienceEval corpus. Every planned ID appears in the reference file, which
also contains eight additional IDs. The table counts exact string
differences among the 143 shared IDs.

| GrayBench condition | Public prompt | Entry point | Pinned upstream test |
| --- | ---: | ---: | ---: |
| Native Normal | 21 | 3 | 133 |
| Native Hard | 143 | 3 | 143 |
| Strengthened Normal | 141 | 8 | 133 |
| Strengthened Hard | 143 | 8 | 143 |

The strengthened rows compare the configured public prompts and entry points
with the reference corpus. Their test column compares the pinned upstream
strings. The strengthened judge recipes are bound separately by the setup.

Audits of the corresponding Gemini 3.8 Flash setups compare the same task
conditions against ScienceEval's separate Gemini 2.5 Pro record. The original
paper used 101 tasks. IBM reports using model-specific system prompts and
lists a different Qwen model. The audit classifies the published percentages
as contextual references and emits no local score delta. [QHE paper](https://arxiv.org/html/2406.14712v1) ·
[IBM table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models)

The four Qwen3-8B audits and the eight companion results are retained in the
calling workspace under
`outputs/gemini-qwen-development-20261128/published-baselines/`. The audits
used the frozen plans and made zero model calls. No model answers or
isolated judge results were available for these plans.

## Quantum Vibecoding saved-answer replay

The two published baseline files contain 151 Standard completions each.
Counting the recorded verdicts gives 94 passes for Gemini 3 Flash Preview
and 96 for Claude Opus 4.6. The files preserve completions after response
handling. The repository's Normal runner wraps the task prompt, adds a system
instruction, and normalizes body indentation. The historical provider request
and evaluator image identities are unavailable in the result files.
[Experiment](https://quantuminspire.vercel.app/blog/quantum-code-benchmark#raw-data) ·
[Pinned result files](https://github.com/JDerekLomas/quantuminspire/tree/08396a50516dc9ed0d4a329a061a7d717c1d36e4/benchmark_results) ·
[Pinned runner](https://github.com/JDerekLomas/quantuminspire/blob/08396a50516dc9ed0d4a329a061a7d717c1d36e4/scripts/benchmark_harness.py)

Both released datasets contain the same 151 task IDs as GrayBench. Of the
143 offline IDs per suite, 11 match the prompt, entry point, and test text
exactly. In Normal, prompts differ for 16 IDs, entry points for one, and
tests for 130. In Hard, the respective counts are 10, one, and 130.
[Released Normal tasks](https://github.com/JDerekLomas/quantuminspire/blob/08396a50516dc9ed0d4a329a061a7d717c1d36e4/qiskit_humaneval.json) ·
[Released Hard tasks](https://github.com/JDerekLomas/quantuminspire/blob/08396a50516dc9ed0d4a329a061a7d717c1d36e4/qiskit_humaneval_hard.json)

The replay used both saved completions for each of the 11 exactly matching
Normal tasks. Selection used the task fields and the offline roster. GrayBench's
pinned Native judge executed the saved answers with the active extraction policy
in the Qiskit 2.4.2 image. There were zero generation requests.

| Saved-answer model | Published passes on the matched tasks | GrayBench Native passes | Matching verdicts |
| --- | ---: | ---: | ---: |
| Gemini 3 Flash Preview | 8 / 11 | 8 / 11 | 11 / 11 |
| Claude Opus 4.6 | 7 / 11 | 9 / 11 | 9 / 11 |

For the two changed verdicts, the candidate syntax tree matched the one
assembled by the retained study runner. Task 94's published log reports a
missing QASM importer. GrayBench's image includes `qiskit-qasm3-import`
0.5.0. Task 138's published record reports a 60-second timeout. A separate
GrayBench check changed only the time limit. The same answer passed with a
60-second limit in 7.7 seconds and with a 120-second limit in 13.2 seconds.
These observations compare saved answers on the matched tasks. Reproducing
the full published experiment would require its historical runtime and
unreleased request records.

| Evidence | SHA-256 |
| --- | --- |
| Saved-answer replay plan | `9587de9c6e80753f88a79712f15a8127b1f7ac98bd397c56cb3c0ebf30907de5` |
| Windows-verified verdict log | `59f448f30d50ddd2ca897660002af9e5f9c15709d987bd5853fa9b5a0c954d52` |
| Timeout and image-dependency check | `7a76f2e3a01a8c64f51ca3743063e2cf38e3ee5814b94e107a4c9e7d9b512572` |

## Quantum Leap Hard dependency check

On the 11 offline Hard tasks with matching prompt text after whitespace
normalization, entry points, and test syntax trees, every pass/fail
disagreement for the saved Gemini 3.6 Flash and Claude Opus 4.6 answers
occurred on task 94. The paper recorded five failures per model. GrayBench
passed all ten saved answers. [Published study](https://arxiv.org/html/2610.28678v1)
· [Pinned release](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71)

In an isolated replay of those ten answers, all passed in the pinned image.
Removing only `qiskit-qasm3-import==0.5.0` made the same pinned test raise
`MissingOptionalLibraryError` on all ten. A correct authored control passed
in the pinned image, and an authored answer returning QASM for an empty
circuit failed the circuit-equivalence assertion. The experiment verifies
that the test requires the importer. The released Hard answer logs record
that same missing importer for all ten of these failures. The experiment
made zero model requests. [Released code and logs](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/leaderboard/problem_content/QiskitHumanEvalHard.json)

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `c85c6d0aa36c28ae302c79f9f2a444d2100d6ec6de736ae1047f9917a3e9a905` |
| Pinned image | `0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac` |
| Diagnostic image without the importer | `f708e2ee1c4dcc7948800090b15d7678b42801c5b4e6e19e41277a82a2000986` |
| Paired verdicts, including authored controls | `8c765253906415c0f18db3dea874c5b710515bcebc2064766e76598e40416ab1` |

## Gemini 3.6 Flash on the shared Hard tasks

The paper reports 308 passes among 755 saved responses over 151 tasks
(40.8% pass@1). The 143 offline tasks contain all 308 recorded passes
among 715 responses (43.1%). The GrayBench Native replay passed 362 of those
same 715 responses (50.6%), a difference of 7.6 percentage points under the
GrayBench environment and test revision. [Published study](https://arxiv.org/html/2610.28678v1#S4.T2)
· [Pinned release](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71)

The denominator includes the single timeout on task 140. The archived
answer initializes an empty list and loops until its length reaches ten
without changing the list. The exact frozen judge reproduced the timeout
after 120 seconds and produced the same judgment evidence hash. An authored
answer passed immediately before and after that replay. The comparison uses
the original 715 judgments and counts this candidate timeout as non-passing.
The execution receipts have SHA-256
`e8bb4a609e489877377e53dd4deda194a52e646c50e0590183f3c8c22f01e628`.

### What the per-answer logs show

The [log audit](audit_quantum_leap_hard_logs.py) joins all 715 offline
judgments to the released code and flags by task and sample index. It
checks the saved-answer hash and records the published log hash for each
of the 64 binary disagreements. The 59 GrayBench-only passes have these
published error messages. [Published result flags](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/data/results/gemini-3.6-flash/qiskit_humaneval_hard/results_20260909_142431.json) ·
[Released code and logs](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/leaderboard/problem_content/QiskitHumanEvalHard.json)

| Published log | GrayBench-only passes |
| --- | ---: |
| Missing `qiskit_ibm_runtime` | 38 |
| Fake backend import failure | 5 |
| Missing OpenQASM 3 importer | 5 |
| Undefined `circ_to_gate` | 5 |
| Assertion failure | 6 |

On the 122 shared tasks with matching prompts after whitespace
normalization, matching entry points and matching test syntax after
removing assertion messages, all 44 disagreements were GrayBench-only
passes with published import errors. This includes 35 missing IBM runtime
modules, four fake backend import failures and five missing QASM importers.
Both scores on that subset use the same 610 answers (284 paper passes and
328 GrayBench passes).

### Changing only the test bytes

A paired replay held the saved answer, extraction policy, GrayBench
prompt, entry point, image and execution limits fixed. The two arms used
the exact pinned and paper-released test bytes. There were 70 answers on
14 offline tasks whose tests differed in Python structure and whose
entry points matched. GrayBench rejected two of those answers at
extraction in both arms. The other 68 ran with both tests. A control set
of 65 answers on 13 tasks with identical test bytes ran in both arms.

The test swap changed 11 verdicts, all toward the paper's verdicts.
Task 9 gained five passes, task 71 lost five and task 112 lost one.
Task 112's tests pass different argument lists into the candidate.
Task 125's five answers passed both tests in GrayBench's environment.
The paper logs an undefined function for those five. The control set
had no changed verdicts. The pinned-test arm matched every archived
binary verdict in the replay.

The test swaps account for a net difference of one pass in this selected
subset. The import counts describe historical logs. The QASM case also
has a controlled single-dependency replay. This is a saved-answer
diagnostic and does not establish the paper's full historical runtime
or reproduce its generation configuration.

| Replay evidence | SHA-256 |
| --- | --- |
| Frozen two-arm plan | `90459894dfce98b27e7051d6bbf4976e12019e0ecb805444d2925bf66de3f5a4` |
| 266 execution receipts | `78b9e411adcf00b780e261c95c6bf4b234f9de9ec9cfcc6a1eaa750586941d4e` |
| Verified report | `ed9139ff2ffe24846a224efa626b72328cfb10d067bef23cc4461b2f0583932b` |

For offline verification, put the released result flags and Hard answer
archive in `INPUTS` as `published-run.json` and `published-problem-content.json`.
Add the retained Native replay as `comparison-judgments.jsonl`. The script
checks all three byte hashes before reading the records and requires a new
output path.

```sh
python3.12 docs/reliability-evidence/audit_quantum_leap_hard_logs.py INPUTS REPORT.json
```

A second Python 3.12 process reproduced the report byte for byte. Its
SHA-256 is `32df731ef8f80a10fb591a5bc1a881c63155733ad1f1f458910aed9135bcb2a7`.

### Controls for the corresponding Protected tasks

The [isolated audit](audit_published_test_differences.py) freezes the exact
Protected Normal and Hard judges for tasks 71 and 125. For task 71, a candidate
must use the declared two qubits and the specified operation slots. The test
includes a numerically equivalent CSX gate, a permuted wrapper, and a copy of
the sequence with a third wire. For task 125, correct forms include a Gate
subclass, a phase-equivalent definition, and a conversion that clears its input
after constructing the gate. The audit also includes a wrong gate that preserves
shape and a gate constructed after clearing the input. The samples are authored
controls. The pinned Native results retain the exact original test bytes.

All 58 isolated verdicts matched the frozen expectations. In each suite,
task 71 accepted five alternatives and rejected seven wrong answers,
including the three-qubit sequence. Task 125 accepted five alternatives
and rejected 12 wrong answers, including the shape-only gate and the gate
constructed after clearing its input. It accepted clearing the input
after constructing the correct gate. A fresh verifier reproduced the
summary from the complete verdict log.

From the archived engine, use the locked Python 3.12 environment, the two
frozen setups, their schema 2 coverage file, and a fresh existing output
directory. Run the linked script alongside `matrix_semantics_controls.py`.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDIT" plan \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT
uv run --locked --extra dataset --extra qiskit python "$AUDIT" run \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
uv run --locked --extra dataset --extra qiskit python "$AUDIT" verify \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
```

The [requirement map](task71-and125-recipe-requirements.json) uses the isolated
verdict log to bind 22 public clauses in unsigned notes for four recipe cards.
Task 125's known finding and the requirement coverage are available for
independent adjudication. The
[recipe signature procedure](signed-admission-reviews.md#bind-isolated-verdicts-to-individual-requirements)
checks the links again. Independent reviewer judgment remains required.

| Evidence | SHA-256 |
| --- | --- |
| Frozen plan | `17d80ad6cfb2384807bd708008abf118aa2b41ceffc882513342c434b2665d86` |
| Isolated verdicts | `5653eb71423c09f12ff17fcdbfca9de3ab9fe9ce3e4fb9d4c9201c72eca9ecbc` |
| Verified report | `e326a866d9428f99807b59931d2e4684e1c3014e8d7333ea575b6b6b31e1bf14` |
| Unsigned notes | `f33eca0df00e0e2c4feb3a75574f62ee34d3b40e3ae4074eb1a031e2735e8b99` |


### Controls for Protected tasks 9 and 112

The [circuit synthesis audit](audit_circuit_synthesis_controls.py) covers the
two other tasks whose Native verdicts changed in the test-byte swap. It binds
controls to the exact Protected Normal and Hard public prompts and judges in
the same frozen review packet used for tasks 71 and 125.

Task 9 accepted the functional Qiskit constructor and a hand-built circuit
using split rotations and an equivalent entangling decomposition. Its
negative controls exercised quantum and classical width, rotation axis,
parameter order, controlled-X order and partial barriers. Task 112 accepted
both dense Pauli actions and separately synthesized evolutions. Its negative
controls exercised term order, qubit order, identity-term global phase,
exponent sign, classical width and the required circuit return.

Each of the four cards accepted two alternatives and rejected six wrong
variants. All 32 isolated verdicts matched their frozen expectations. The
generated requirement map records 24 links from public clauses to outcomes in
unsigned reviewer notes. Rebuilding the notes produced the same bytes.
The replay used local Docker and made zero provider requests.
Independent review of requirement coverage and the task 9 finding remains open.

Run the following from the archived engine directory. Set `AUDIT` to the
linked script and keep it beside the task 71 and 125 audit and
`matrix_semantics_controls.py`. Use the exact frozen schema 2 coverage and
a fresh existing output directory.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDIT" plan \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT
uv run --locked --extra dataset --extra qiskit python "$AUDIT" run \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
uv run --locked --extra dataset --extra qiskit python "$AUDIT" verify \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
```

Select both variants of tasks 9 and 112 in the reviewer target. Supply
`OUT/requirements.json` and `OUT/controls.jsonl` to the
[recipe review procedure](signed-admission-reviews.md#bind-isolated-verdicts-to-individual-requirements).

| Evidence | SHA-256 |
| --- | --- |
| Frozen plan | `9bc4540a3c21ea9f55d0ad47d3d913bb4a5d3f1ce283e577f8e8129094168e64` |
| Isolated verdicts | `783052c0101a6c0bf9e9544d47c6523108417fc547b4b9e21a05e910ee17f829` |
| Unsigned reviewer notes | `bd63c330d23d3117e3611b6cada527a54ac240871bd5430a17bcfe828672df88` |
