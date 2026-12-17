# Qiskit HumanEval replication audit

These December 1 development diagnostics compare published pass@1, replayed
answers and fresh answers. Quantum Leap published five samples for each of
151 tasks per suite. The replay uses the released candidate code and released
unit-test bytes in GrayBench’s pinned Native evaluator. The shared cohort
contains 143 tasks per suite after the eight external-service exclusions.
[Quantum Leap Table 2](https://arxiv.org/html/2610.28678v1#S4.T2) ·
[Released artifacts](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71)

## Alignment with GrayBench's pinned task revisions

The published export and GrayBench's pinned datasets have the same 151
task IDs per suite. The table describes the 143 offline IDs in each.
The matched columns require the exact public prompt text and entry point.

| Test source comparison | Normal | Hard | Normal, matched | Hard, matched |
| --- | ---: | ---: | ---: | ---: |
| Byte-identical | 13 | 13 | 11 | 11 |
| Python syntax trees match after clearing assertion messages | 117 | 115 | 108 | 111 |
| Other changes in the test syntax tree | 13 | 15 | 8 | 11 |
| Total | 143 | 143 | 127 | 133 |

The middle row classifies source differences. Assertion messages can change
what happens when a check fails. The auditor changes only its temporary
syntax trees. All runtime replays use the unmodified source of the selected
revision. For example, the two versions of Task 125 refer to the function
under test differently inside the checker. The revisions of Task 104 even
specify different entry points. The paper's generation wrapper and historical
runtime are additional comparison conditions.

Windows and Linux reproduced the same receipt from the published manifest and
the two pinned dataset digests. The receipt lists the changed task IDs and
covers both the full and offline rosters. [Alignment receipt](artifacts/published-qhe-replication-2026-12-01/task-alignment.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_published_task_alignment.py \
  REPLICATION_ARCHIVE PINNED_CACHE \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/task-alignment.json --check
```

### Test revision replay on matched prompts

All five released Gemini 3.6 Flash answers for each of the 19 matched tasks
in the last test category were graded with the exact pinned test bytes.
The other side of each comparison uses the earlier Native replay of the
same exported code and exact released test bytes. Both sides use the
same worker, evaluator image, function name and exception policy.

| Suite | Saved answers | Passes with released tests | Passes with pinned tests | Gained | Lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal | 40 | 22 | 28 | 6 | 0 |
| Hard | 55 | 29 | 29 | 5 | 5 |

Task 71's published test expects a circuit with three qubits. The pinned
test expects two. On Hard Task 9, the pinned test checks the returned
circuit's barriers, and all five saved answers failed that assertion.
The unchanged total for the Hard subset therefore masks ten individual
verdict changes. This experiment covers the specified source changes on
matching tasks. A separate replay below measures assertion messages.

The plan was written before execution and contains the exact input receipt
and payload hashes. Linux ran the 95 isolated judgments. Linux and Windows
reconstructed the plan and verified all the saved verdicts. The retained
plan and logs are under `REPLICATION_ARCHIVE/matched-test-revision-diagnostic/`.
The experiment made zero provider requests. [Replay receipt](artifacts/published-qhe-replication-2026-12-01/test-revision-replay.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_published_test_revision.py \
  verify REPLICATION_ARCHIVE PINNED_CACHE PINNED_NATIVE_WORKER REPLAY_DIRECTORY
```

### Assertion messages and the full matched cohort

The companion replay covered all 219 matched tasks whose test syntax
differed only in assertion messages. All 1,095 saved answer slots kept
their original Native pass or non-pass verdict. The two empty answers
were recorded without execution. One Hard answer timed out under the
same 120-second limit with both test revisions. The first attempt at the
pinned replay stopped when that timeout reached the orchestration script.
The resumed run validated the 1,094 completed receipts, repeated just the
timed-out slot, and recorded its timeout explicitly. This replay measures
the observed outcomes on these saved answers.
[Assertion-message receipt](artifacts/published-qhe-replication-2026-12-01/assertion-message-replay.json)

The complete matched comparison covers 127 Normal and 133 Hard tasks
with identical public task text and entry point. It combines the two
replays with the saved verdicts on the 22 tasks whose test bytes were
identical. In the two GrayBench columns, the answer bytes, evaluator image
and Native worker are fixed. The historical labels report the paper's own
evaluation of those answers.

| Suite | Historical labels | GrayBench with released tests | GrayBench with pinned tests |
| --- | ---: | ---: | ---: |
| Normal | 453/635 (71.34%) | 430/635 (67.72%) | 436/635 (68.66%) |
| Hard | 308/665 (46.32%) | 357/665 (53.68%) | 357/665 (53.68%) |

Among the matched Hard tasks, the 49 additional GrayBench passes are
already present with the released test bytes. The pinned revisions
change ten individual verdicts in equal directions. The comparison
holds the saved answer set fixed. Its denominator and run conditions
differ from the paper's full 151-task result.

Linux and Windows independently verified the paired receipts and
reproduced the full matched report byte for byte. No provider requests
were made. [Matched-cohort receipt](artifacts/published-qhe-replication-2026-12-01/matched-cohort.json)

Use `run` in place of `verify` on the Docker host with a new replay
directory to execute the selected cohort. With the same plan and a
stopped incomplete replay, `resume` checks the saved receipts before
judging the remaining slots.

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_published_test_revision.py \
  verify REPLICATION_ARCHIVE PINNED_CACHE PINNED_NATIVE_WORKER MESSAGE_REPLAY_DIRECTORY \
  --test-relation assertion_messages_only
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_published_matched_cohort.py \
  REPLICATION_ARCHIVE PINNED_CACHE PINNED_NATIVE_WORKER REPLAY_DIRECTORY MESSAGE_REPLAY_DIRECTORY \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/matched-cohort.json --check
```

## Gemini 3.6 Flash

| Pass@1 condition | Normal | Hard |
| --- | ---: | ---: |
| Published, all tasks | 483/755 (63.97%) | 308/755 (40.79%) |
| Published, shared task IDs | 483/715 (67.55%) | 308/715 (43.08%) |
| Same saved answers and released tests in GrayBench | 460/715 (64.34%) | 361/715 (50.49%) |
| Fresh answers, released tasks and tests in GrayBench | 542/715 (75.80%) | 440/715 (61.54%) |

| Step in the comparison | Normal change | Hard change |
| --- | ---: | ---: |
| Restrict published answers to shared task IDs | +3.58 pp | +2.28 pp |
| Score the saved answers in GrayBench | −3.22 pp | +7.41 pp |
| Score fresh responses in GrayBench | +11.47 pp | +11.05 pp |
| Fresh GrayBench minus full published score | +11.83 pp | +20.74 pp |

All 308 published Hard passes still passed in the released-test replay.
GrayBench passed 53 additional saved answers. The published logs for 38 of
those answers report a missing IBM Runtime module. Removing that module
reproduced the error on all 38 with identical answer and test payloads.
The remaining logs report five fake-backend import failures, five missing
QASM importers and five undefined entry points. [Published Hard verdicts](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/data/results/gemini-3.6-flash/qiskit_humaneval_hard/results_20260909_142431.json)

All five OpenQASM importer failures came from samples of task 94. The same
answers and tests passed again in the pinned image. In a derived image with
identical package inventories and an unusable importer, all five reproduced
the published missing-library error. The runtime verifier detected the broken
importer through its OpenQASM 3 round-trip check.
[OpenQASM dependency replay](artifacts/published-qhe-replication-2026-12-01/gemini-hard-qasm-dependency-replay.json)

Disabling IBM Runtime also reproduced the five logged fake-backend import
failures on tasks 19, 22 and 102 with identical candidate and test bytes.
Those candidates use the IBM Runtime fake-provider module with a legacy
Qiskit fallback. The exact missing imports occurred on the fallback path.
Together the dependency interventions reproduce 48 of the 53 saved-answer
disagreements. The complete historical image remains unverified.

The remaining five disagreements all came from task 125. Each released
answer defines `circ_to_gate` at module scope, and the released test calls
`check(circ_to_gate)` at module scope. All five pass the exact Native replay.
The historical logs say the function was undefined. The released artifacts
leave that historical execution path unresolved.
[Combined Hard discrepancy audit](artifacts/published-qhe-replication-2026-12-01/gemini-hard-disagreement-attribution.json)

The fresh run used the Gemini API and published prompt template. Its requests
specified temperature 0.8 and an 8,192-token cap. Google’s Gemini 3.6 Flash
documentation says that model ignores the temperature parameter, so the
request does not establish effective sampling. [Google model guide](https://aistudio.google.com/docs/whats-new-gemini-3.6#sampling-parameter-deprecation)

The receipts record 26 Normal
and 48 Hard responses that reached the token cap. The paper leaves the
Qiskit HumanEval cap unspecified, so the +11.05-point Hard change
measures the effect of switching answer sets with the judge held fixed.
The published answer export and hosted model metadata leave the cause
of that change unresolved. [Paper provenance](https://arxiv.org/html/2610.28678v1#A1.SS2)

### Why task 125 produces a missing-function error

On Hard task 125, the published logs report the same missing-function
error on 46 replies from 12 models. Every one of those exported replies
defines the required function at module scope. Inside the test, the first
call uses the supplied candidate argument and the second call looks up
the function by its global name. Task 125 is the only released checker
with that direct entry-point call in either suite.

I replayed those 46 candidates in the pinned image with identical
candidate and test bytes. The shared-namespace worker passed all 46.
Giving the test `exec` call distinct globals and locals mappings
reproduced the published error on all 46. GrayBench's supported
separate-globals mode gives the checker a single namespace of its own
and binds the submitted function in it. In a follow-up pilot, the
supported mode passed all five Gemini answers on Task 125. The split
`exec` diagnostic reproduced their errors and also broke three answers
that passed in the paper.
[Namespace pilot](published-baseline-audit.md#two-checker-namespace-conditions-on-the-masked-image) The five Gemini 3.6 Flash payload hashes match
the five task 125 records in the combined Hard discrepancy audit. Together
with the 48 dependency cases, this accounts for all 53 published error
signatures in controlled replays.

The historical Qiskit HumanEval runner and image remain unverified. The
released scoring_v2 workers are documented for QuantumBenchEval T2 and T6.
[Published replay scope](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/scoring_v2/README.md)

The [namespace auditor](audit_task125_namespace.py) freezes the two
worker identities, published test and 46 candidate payloads before
execution. Linux and Windows independently verified the same saved
receipts. Those receipts record 92 isolated executions and zero provider
requests. The offline verifier uses the frozen case order on either
platform.

[Verification receipt](artifacts/published-qhe-replication-2026-12-01/task125-namespace-verified.json)
· [Released Hard tasks and results](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71/data)

From the archived engine directory on the Docker host, set SOURCE to the
verified replication archive's `source` directory, WORKER to the pinned
Native worker, and OUT to a fresh directory. Use the plan hash printed by
the first command.

```sh
uv run --locked python ../docs/reliability-evidence/audit_task125_namespace.py plan SOURCE WORKER OUT
uv run --locked python ../docs/reliability-evidence/audit_task125_namespace.py run SOURCE WORKER OUT --plan-sha256 PLAN_SHA256
uv run --locked python ../docs/reliability-evidence/audit_task125_namespace.py verify SOURCE WORKER OUT --plan-sha256 PLAN_SHA256
```

### Why Normal scores differ on the same saved answers

On the 715 shared Normal samples, 380 passed both evaluations and 152
passed neither. Another 80 passed only in GrayBench and 103 passed only in
the paper. The net difference of 23 passes masks 183 verdict changes.

All 80 newly passing samples had the same published missing IBM Runtime
error. With candidate and test bytes held fixed, the same runtime-removal
image used for Hard reproduced that error before the tests on all 80.
All 103 published-only passes loaded in GrayBench and then failed during
test execution. The released records leave the historical test invocation
unverified. Linux ran the 80 dependency interventions and both Linux and
Windows verified the frozen plan and saved receipts. No model calls were
needed.
[Normal dependency replay](artifacts/published-qhe-replication-2026-12-01/gemini-normal-runtime-replay.json)

From the installed engine environment, verify the retained receipts with
the replication archive root and pinned Native worker.

```sh
python docs/reliability-evidence/replay_gemini_normal_runtime.py verify \
  REPLICATION_ARCHIVE PINNED_NATIVE_WORKER REPLAY_DIRECTORY
```


### Normal checker invocation replay

A second frozen experiment kept the candidate code, Normal test bytes and
worker inputs unchanged. Its only worker change omitted the explicit call
to `check(candidate)` after loading the Normal test. With IBM Runtime still
installed, all 103 published-only answers returned a pass under this
load-only diagnostic.

On all 715 shared samples, the combined intervention loaded the test
without calling its checker and used the image with IBM Runtime removed.
It reproduced **every published pass/fail label** on those saved
answers, including all 483 passes and 232 non-passes. This reproduces the
published labels under the two documented changes. The identity and
behavior of the historical runner remain unverified.

Linux executed the 818 isolated calls. Linux and Windows reconstructed
the frozen plan and verified every receipt. The experiment made zero
model requests. [Checker invocation receipt](artifacts/published-qhe-replication-2026-12-01/gemini-normal-invocation-replay.json)

```sh
python docs/reliability-evidence/replay_qhe_normal_invocation.py verify \
  REPLICATION_ARCHIVE PINNED_NATIVE_WORKER REPLAY_DIRECTORY
```

## Gemma, Haiku and GPT-OSS

- **Gemma 3 4B IT.** On shared Normal answers the published labels give
  492/715 passes while GrayBench gives 72/715. All 434 published-only
  passes reached the test phase and failed there. A 17-pair isolated
  diagnostic reproduced 15 sampled disagreements when the Normal check
  ran. Both positive controls passed with and without that invocation.
  This establishes a possible failure mode. The published evaluator’s
  invocation and environment for that historical run remain unresolved.
  Hard scored 0/715 against one published pass on the same task IDs.
  [Quantum Leap Table 2](https://arxiv.org/html/2610.28678v1#S4.T2)
- **Claude Haiku 4.5.** The same 143 Anthropic Message Batches responses
  scored 22/143 (15.38%) with the original parser and 56/143 (39.16%)
  with the pre-existing unique-entry-point parser. The latter still
  rejected 33 responses because multiple blocks defined the requested
  function. Another 52 reached the test phase and failed, and two failed
  during candidate loading. Novo et al. report 75/151 (49.7%) zero-shot.
  With eight exclusions, their unknown pass count on shared IDs can
  range from 67 to 75, leaving a gap of 11 to 19 passes after the parser
  change. [Novo et al. Table 3](https://arxiv.org/html/2603.22184#S4.T3)
- **GPT-OSS 20B.** The Ollama run scored 57/143 (39.86%) Normal and
  37/143 (25.87%) Hard. IBM reports 27.15% and 15.89% under greedy
  decoding. GrayBench’s released-task prompt wrapper, Ollama deployment
  and execution setup remain distinct experimental conditions.
  [IBM Table 2](https://arxiv.org/html/2508.20907#S4.T2)

The released tests also failed the supplied canonical solution on task 104
and accepted an incorrect control on that task in both suites. The audit
keeps the complete predeclared cohort in each result. Task validity and
independent review still govern release eligibility.

## Gemma Hard dependency check

The only published Gemma Hard pass was task 140, sample 0. The saved
answer imports PennyLane before reaching the test. The pinned GrayBench
image rejected it during loading because the package was unavailable.
Adding PennyLane 0.41.1 and its dependencies to a separate image let the
unchanged answer pass the unchanged test. The paired replay preserved the
worker, candidate and test digests and all installed package versions from
the base image. The complete historical environment and the effect on other
answers remain unverified.
[PennyLane release](https://pypi.org/project/pennylane/0.41.1/) ·
[Paired environment receipt](artifacts/published-qhe-replication-2026-12-01/gemma-hard-pennylane-sensitivity.json)

## Completed Gemma Normal follow-up

The fresh local Gemma 3 4B IT run passed **79 of 715** Normal answers (11.05%).
GrayBench passed **72 of 715** of the paper’s saved answers (10.07%) using the
same released tasks and tests. The paper recorded **492 of 715** passes on
those shared task IDs (68.81%) and **492 of 755** across its full roster
(65.17%). All 715 fresh answers recorded an ordinary stop and passed extraction.
Of the 636 nonpassing answers, 25 failed during candidate loading and 611
failed during the test phase. [Verified Normal receipt](artifacts/published-qhe-replication-2026-12-01/gemma-normal-verified.json)

The fresh-minus-saved difference in GrayBench is **+0.98 percentage points**.
The paired task bootstrap interval was −2.38 to +4.34 points using 10,000
resamples of the 143 task IDs. The observed gap is concentrated in comparing
the paper’s saved verdicts with their replay. The paper’s historical scoring
environment and invocation still need independent verification.
[Quantum Leap Table 2](https://arxiv.org/html/2610.28678v1#S4.T2)

The fresh run used the checkpoint revision named in the authors’ companion
Gemma metadata and a 4,096-token limit. The Qiskit HumanEval run metadata
leaves the historical checkpoint revision and output cap unspecified.
Hard is a separate run. [Paper provenance](https://arxiv.org/html/2610.28678v1#A1.SS2)

The completed invocation diagnostic replayed all 715 released Normal
answers on the same task IDs. The same sandbox worker loaded the same
candidate and Normal test source in both conditions. The intervention
omitted the explicit call to the checker after loading the test source.
With the call, 72 passed. With the call omitted, 663 loaded successfully.

All 434 published-only disagreements loaded successfully in the second
condition. So did 171 replies the paper labeled as failures. The result
shows how skipping the invocation could produce a large score increase.
The paper's historical invocation remains unverified. A separate audit
matched all 715 receipts to the frozen inputs and independently
recomputed both paired contrasts. The replay made zero provider requests.
[Invocation diagnostic](artifacts/published-qhe-replication-2026-12-01/gemma-normal-invocation-diagnostic.json) ·
[Receipt verification](artifacts/published-qhe-replication-2026-12-01/gemma-normal-invocation-verified.json)

Applying both changes from the Gemini experiment to the full shared Gemma
cohort reproduced every published label, with 492 passes and 223 non-passes.
All 171 answers that passed only in the earlier load-only replay carried
the same published missing IBM Runtime error. The joint replay uses the
same dependency-removal image and no-check worker as the Gemini experiment.
Linux executed 715 isolated calls, and Linux and Windows verified the
plan and receipts. No model API calls were made.
[Gemma joint replay](artifacts/published-qhe-replication-2026-12-01/gemma-normal-joint-invocation-replay.json)

The December 8 follow-up checked the public leaderboard branch and its
complete Git tree. The branch still points to the revision used in this
replay. Its `scoring_v2` code documents the QuanBench-117 replay, while
the preprint describes later release of the original experiment scripts.
The exact Gemma label match remains evidence for the diagnostic condition.
Historical attribution requires the original Qiskit HumanEval runner
and its environment. [Public source tree](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71) ·
[Preprint reproducibility statement](https://arxiv.org/html/2610.28678v1)

```sh
python docs/reliability-evidence/replay_qhe_normal_invocation.py verify \
  REPLICATION_ARCHIVE PINNED_NATIVE_WORKER REPLAY_DIRECTORY --archive-model gemma --joint-only
```

## Completed Gemma Hard follow-up

The fresh Gemma 3 4B IT run passed **9 of 715** Hard answers (1.26%)
across the 143 offline tasks. Four task IDs had at least one passing
sample. The paper recorded one pass on the same IDs (0.14%). The exact
replay of its saved answers scored zero in the pinned image. The separate
PennyLane check above reproduced its single published pass.

All fresh replies stopped normally and reached candidate execution. Of the
706 nonpassing answers, 549 failed during candidate loading and 157 failed
after reaching the test phase. The fresh-minus-saved replay difference
was +1.26 percentage points, with a paired task bootstrap interval of
+0.14 to +2.94 points. The fresh run pins the checkpoint and uses a
4,096-token limit. The historical Hard run leaves its output cap and
complete execution image unverified.
[Verified Hard receipt](artifacts/published-qhe-replication-2026-12-01/gemma-hard-verified.json)

The loading failures included 546 import errors and three syntax errors.
Three removed Qiskit imports account for 408 of the import errors. They were
the root package's `Aer` (288), `assemble` (67) and `execute` (53).
[Load error counts](artifacts/published-qhe-replication-2026-12-01/gemma-hard-load-errors.json) ·
[Qiskit 1.0 release notes](https://quantum.cloud.ibm.com/docs/en/api/qiskit/release-notes/1.0) ·
[Qiskit 2.0 release notes](https://quantum.cloud.ibm.com/docs/en/api/qiskit/release-notes/2.0)

## How the released tests and logs differ by suite

The static audit checked all 302 released test scripts and 22,650 recorded
answers from 15 models at the pinned Quantum Leap export revision.
Each Normal test defines `check(candidate)` and requires its evaluator to
invoke it. Each Hard script calls its check once at the top level with the
declared entry point.
[Released datasets](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71/data/benchmarks)

| Exported evidence | Normal | Hard |
| --- | ---: | ---: |
| Tests with a top-level check call | 0/151 | 151/151 |
| Answer logs with an explicit assertion or test execution error | 0/11,325 | 3,242/11,325 |
| Pass logs containing a single true value | 6,569 | 3,127 |

For Gemma Normal specifically, the export records 492 passes, 254 import
errors and nine syntax errors across the full roster. The pass logs store
only the boolean result. This pattern is consistent with an execution path
that loads the Normal test script and leaves its check uncalled. The
historical runner could invoke the check separately, and the released result
records leave that step unverified. The controlled invocation replay above
demonstrates the effect on selected cases.
[Released answer logs](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71/leaderboard/problem_content) ·
[Verified log audit](artifacts/published-qhe-replication-2026-12-01/published-test-logs.json)

Use the replication archive's `source/` directory, which contains the
pinned manifest, released tasks and answer exports. The verifier checks
the exact input bytes and recomputes the category counts without executing
candidate code or making model requests.

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_qhe_published_test_logs.py \
  REPLICATION_ARCHIVE/source \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/published-test-logs.json --check
```

## Haiku last-code-block replay

I applied the generic LiveCodeBench chat rule, which takes the text between
the final two lines containing triple backticks, to the same 143 Haiku
Normal replies. The test then used GrayBench's Normal assembly and the
same pinned Native worker, test bytes and evaluator image. It scored all
changed worker payloads once without contacting Anthropic.
[LiveCodeBench extraction rule](https://github.com/LiveCodeBench/LiveCodeBench/blob/28fef95ea8c9f7a547c8329f2cd3d32b92c1fa24/lcb_runner/utils/extraction_utils.py#L2-L15)

| Extraction rule | Passes on 143 saved replies |
| --- | ---: |
| GrayBench unique entry point | 56 (39.16%) |
| Last delimiter pair, followed by GrayBench Normal assembly | 31 (21.68%) |

The last-block rule recovered nine passes from replies with competing
definitions and lost 34 passes. These replies were collected with the
original Qiskit task prompt. LiveCodeBench asks for fenced code using its
own prompt. The replay measures the effect of transferring only its
extraction rule to this reply set.
[Verified replay receipt](artifacts/published-qhe-replication-2026-12-01/haiku-last-fence-verified.json)

The final block lacked a definition of the requested function in all 34
pass-to-nonpass transitions. Normal therefore assembled that block as a
suffix to the public stub. Thirty-one candidates failed before the tests and
three reached the tests and failed. Each of the nine recovered passes
selected a complete definition of the requested function. A fence position
rule is part of the evaluation protocol and can change the verdict on
unchanged answers.

The replay verifier reconstructs the selected text and digests of both
worker payloads for every task. It checks each changed judgment against its
exact payload and recomputes the paired pass counts from the retained archive.

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_haiku_last_fence.py \
  REPLICATION_ARCHIVE \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/haiku-last-fence-verified.json --check
```

### Position within competing definitions

The separate positional diagnostic retained the 110 unambiguous outcomes
and selected the first or last fenced block that defined the requested
function on the 33 ambiguous replies. Each block was selected before any
sandbox test ran. The original prompt, responses and test bytes stayed
fixed.

| Fallback on ambiguous replies | Passes among 33 ambiguous replies | Total on 143 tasks |
| --- | ---: | ---: |
| Reject ambiguity | 0 | 56 (39.16%) |
| First matching block | 18 | 74 (51.75%) |
| Last matching block | 15 | 71 (49.65%) |

Thirteen ambiguous replies passed under both positional rules. One
selected last block failed extraction because it contained another binding
of the entry point. Linux ran the other 65 isolated judgments and Linux
and Windows verified every receipt. No model calls were made.

Both totals fall in the range of 67 to 75 passes consistent with Novo
et al.'s full 151-task score. Their public paper does not identify the
per-task verdicts, exact model snapshot, or extraction rule. The close
percentages show sensitivity to the declared parser. The original
GrayBench verdicts stay recorded.
[Novo et al. Table 3](https://arxiv.org/html/2603.22184#S4.T3) ·
[Position replay receipt](artifacts/published-qhe-replication-2026-12-01/haiku-ambiguity-position-replay.json)

```sh
python docs/reliability-evidence/replay_haiku_positions.py verify \
  REPLICATION_ARCHIVE PINNED_NATIVE_WORKER REPLAY_DIRECTORY
```

## Extraction rejections and provider finish reasons

The offline verifier replayed the v4 and v5 parsers on 1,859 saved replies.
Both assembled the same source for 1,759 replies and rejected the same 100.
The report binds the saved requests, provider responses, extracted programs
and prior evaluator receipts. It records the provider finish reason separately
from extraction and test outcomes.

| Reply set | Saved replies | Rejected at extraction | Recorded finish on rejected replies |
| --- | ---: | ---: | --- |
| Gemini 3.6 Flash Normal | 715 | 14 | 14 output limit |
| Gemini 3.6 Flash Hard | 715 | 36 | 34 output limit, 2 ordinary stops |
| GPT-OSS 20B Normal | 143 | 7 | 7 output limit |
| GPT-OSS 20B Hard | 143 | 10 | 10 output limit |
| Haiku 4.5 Normal | 143 | 33 | 33 ordinary stops |

Both Gemini Hard ordinary-stop replies combined prose and an inline opening
fence. All 17 GPT-OSS rejections had thinking text and empty final answer
content. All 33 Haiku rejections contained competing visible definitions,
and the function ASTs differed in 32. The saved Gemini Hard receipts also
include one output-limit response that passed the tests. The finish reason
helps explain a failure and does not by itself determine correctness.

A second offline inspection checked the complete fenced programs. In the
one Haiku reply with identical function ASTs, the surrounding modules had
different ASTs. None of the 33 ambiguous replies contained interchangeable
byte-identical fenced programs. Of the 48 output-limited Gemini rejections,
41 had no recognized closed fence. Six had closed fences without a
parseable candidate containing the entry point. The remaining reply had two
such candidates. These counts use the v5 fence syntax and Python AST parsing.

The [verified receipt](artifacts/published-qhe-replication-2026-12-01/extraction-finish-audit.json)
can be rebuilt without provider calls or candidate execution.

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_extraction_finishes.py \
  REPLICATION_ARCHIVE \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/extraction-finish-audit.json --check
```

The two Gemini ordinary-stop fence rejections also received a separate
diagnostic. The generic LiveCodeBench last-delimiter rule selected a
syntactically valid program with the requested entry point in both
replies. Both failed the unchanged sandbox tests. Adding a newline
before the inline opening delimiter left an unmatched delimiter in one
reply and competing candidates in the other. The diagnostic made zero
provider requests.
[Inline fence diagnostic](artifacts/published-qhe-replication-2026-12-01/gemini-hard-inline-fence-diagnostic.json)

## SDK version sensitivity in archived Native replies

A separate replay selected 24 GPT-4o mini replies that failed to import
`Aer` from `qiskit` under Qiskit 2.4.2. On Qiskit 0.46.3, every reply
cleared that import. Six still failed during loading, ten failed after
reaching the tests and eight passed. The worker, candidate code and
test bytes stayed fixed across both runtime conditions.
[SDK version replay](artifacts/native-loading-sdk-replay-2026-12-01/README.md)

## Claude Fable 5.1 on matched Normal tasks

The published export contains five saved code answers for each of 127
offline Normal tasks whose public prompt text and entry point match the
GrayBench dataset. The paper recorded **494/635 passes (77.80%)** on those
answers. GrayBench’s pinned Native evaluator recorded **539/635 (84.88%)**.
Linux executed the saved code and Windows reproduced the report from the
archived evidence. This replay made zero model requests.
[Matched replay and test-source receipt](artifacts/published-fable-5-1-matched-normal-2026-12-07.json)

| Relationship between released and pinned tests | Answers | Published passes | GrayBench passes | Gained passes | Lost passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Identical test bytes | 55 | 45 | 45 | 5 | 5 |
| Only assertion messages differ in the parsed test source | 540 | 409 | 464 | 115 | 60 |
| Other changes in the parsed test source | 40 | 40 | 30 | 0 | 10 |

The matching counts in the first row conceal ten verdict changes. The five
published Task 96 answers logged a missing `qiskit_ibm_runtime` import, then
passed in GrayBench's pinned environment. The five Task 138 answers were
recorded as passes in the released outcomes. The pinned test rejected all
five for returning 100 density matrices where it expected 10. Those two
tasks have identical test bytes across the releases. The historical cause
of the Task 138 verdicts remains unresolved.

Task 138's prompt gives no list length. Its Native test requires exactly ten
matrices at three tolerances. A paired diagnostic reran all five saved
answers with the original test and with only the length check changed to
require a nonempty list. All five failed the original test, returning 98
or 100 matrices where ten were expected. With the diagnostic check, one
answer passed and four returned an empty list at a tested tolerance. The
diagnostic used the same pinned sandbox and made zero model requests. The
reported scores still use the original Native test.
[Cardinality diagnostic](artifacts/fable-5-1-task138-cardinality-diagnostic-2026-12-07.json) ·
[Task 138 oracle review](task137-138-density-oracle-review.md)

## Claude Fable 5.1 on matched Hard tasks

The published prompt and entry point match 133 of the 143 offline Hard
tasks. The paper recorded **409/665 passes (61.50%)** on the five saved
answers per matched task. GrayBench recorded **438/665 (65.86%)** on the
same answers, a difference of **4.36 percentage points**. The replay resumed
from its validated evidence prefix after the Linux host restarted. Windows
independently verified the complete evidence. The replay made zero model
requests.
[Matched Hard replay receipt](artifacts/published-fable-5-1-matched-hard-2026-12-07.json)

| Relationship between released and pinned tests | Answers | Published passes | GrayBench passes | Gained passes | Lost passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Identical test bytes | 55 | 33 | 33 | 0 | 0 |
| Only assertion messages differ in the parsed test source | 555 | 354 | 378 | 39 | 15 |
| Other changes in the parsed test source | 55 | 22 | 27 | 10 | 5 |

All 55 verdicts agreed on tasks with identical test bytes. Of the 69
disagreements, 54 occurred where the tests' parsed source differed only
in assertion message expressions. This comparison measures agreement on
saved answers and leaves the contribution of the historical SDK, code
assembly, and runner unresolved.

## Reproduce the audit

The [summary](artifacts/published-qhe-replication-2026-12-01/summary.json)
contains aggregated results and a digest of the consumed input receipts.
Use the retained `outputs/published-qhe-replication-20261201/` archive
from the benchmark workspace. Its public source manifest pins the
released task, answer and label files. The verifier reconstructs the
requests and exact judge payload hashes, pairs the verdicts by task and
sample, and recalculates the counts and score differences.

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_published_replication.py \
  REPLICATION_ARCHIVE \
  ../docs/reliability-evidence/artifacts/published-qhe-replication-2026-12-01/summary.json --check
```

The verifier reproduced the same summary bytes on Windows and isolated
Linux. This verifies the saved evidence and arithmetic. Independent execution
would require the original model responses and evaluator conditions.
The audit runs offline and has no API or credential dependencies. The
fresh Gemma run is outside the artifact’s frozen scope.
