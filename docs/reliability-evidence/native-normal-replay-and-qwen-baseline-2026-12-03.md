# Native Normal saved-answer replay and IBM Qwen baseline

December 3, 2026. Both experiments used the pinned Native evaluator image
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`
with Python 3.12.14 and Qiskit 2.4.2. The original task text and upstream
tests were used throughout. The experiments made zero hosted model requests.

## Saved Native Normal answers

The original OpenAI–Gemini Batch comparison has no score. The Gemini
before-generation check rejected the Task 66 positive control, and both
original journals contain zero submitted jobs, imported results, or
judgments. This task has a documented intermittent count-range assertion.
[Task 66 control diagnostic](task66-sampling-diagnostic.md)

The replacement archives contained 429 GPT-4o mini responses and 135 Gemini
3.8 Flash responses. Separate replay ledgers used the original request
and response digests, with either `exact_prompt_suffix_v1` or
`unique_entrypoint_fence_v7` frozen for both models. The source ledgers
and their verdicts were preserved.

| Model | Extraction rule | Returned / planned | Pass | Extraction | Imports | Execution | Correctness | Timeout |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT-4o mini 2024-07-18 | Literal suffix | 429/429 | 0 | 429 | 0 | 0 | 0 | 0 |
| GPT-4o mini 2024-07-18 | Chat v7 | 429/429 | 108 | 0 | 107 | 144 | 70 | 0 |
| Gemini 3.8 Flash | Literal suffix | 135/429 | 0 | 135 | 0 | 0 | 0 | 0 |
| Gemini 3.8 Flash | Chat v7 | 135/429 | 108 | 2 | 0 | 6 | 18 | 1 |

Extraction counts parser failures. Imports count import exceptions.
Execution includes candidate compilation, entry-point resolution, and
runtime errors. Correctness counts failures attributed to the upstream
test under `test_exception_is_failure_v1`. Neither replay had an
infrastructure error. The chat-v7 replay passed 34/135 GPT-4o mini
responses and 108/135 Gemini responses on the shared saved slots,
covering 45 tasks. Gemini's 294 unreturned slots leave the full-roster
paired score unavailable.

The per-slot record identifies the task, replicate, archived outcome, and
failure stage under each extraction rule for every planned response. It
also records the matching Linux and Windows verification identifiers.
[Per-answer replay record](artifacts/native-normal-saved-answer-stages-2026-12-07.json)

## IBM Qwen2.5-Coder-14B-Qiskit Q4_K_M

Ollama 0.40.19 served the GGUF at release revision
`6448d4fec9561f0fd45d90677eaba3633befb05b`. The weights matched IBM's
SHA-256 `c301051c97092b4fcfa957fa0a93805f25f36577b9cf22f003c6b3fd400e1b86`.
The run used the release template and system prompt, temperature 0,
top-k 1, seed 42, a 12,288-token context, a 2,048-token output cap,
the release stop sequence, and the same v7 extractor and Native evaluator
for both suites. [IBM release and scores](https://huggingface.co/Qiskit/Qwen2.5-Coder-14B-Qiskit-GGUF#benchmark-results-base-vs-gguf)

| Run | GrayBench pass | Before and after controls per phase | IBM published | Gap |
| --- | ---: | ---: | ---: | ---: |
| Paired Normal pilot | 2/6 | 12/12 | | |
| Paired Hard pilot | 1/6 | 12/12 | | |
| Full offline Normal | 59/143 (41.26%) | 286/286 | 35.10% | +6.16 pp |
| Full offline Hard | 35/143 (24.48%) | 286/286 | 26.49% | −2.01 pp |

The first Normal full-run ledger records a failed Task 51 positive control
before any generation. A separate run reused the same frozen setup and
control bytes and passed both phases. The original outcome remains available.
The follow-up found sensitivity to sampling and a missing-correction circuit
that the Native Task 51 test accepted.

Literal continuation assembly also rejected all 143 saved Qwen Normal
chat answers in a separate format check. Chat v7 extracted 140. The
full-run Normal failures were three extraction, four import, 56 execution,
20 correctness, and one timeout. Hard had 36 import, 55 execution, and
17 correctness failures. A separate dependency replay cleared the
missing transpiler import for 12 saved answers. All 12 still failed at
execution. The full-suite scores above use the original pinned image.

IBM's exact evaluation roster, test runtime, effective decoding,
answer extraction, output cap, and per-task outcomes are unresolved.
If the published rates came from one binary verdict per task on the same
151-task release, dropping eight tasks could yield 31.47–37.06% on
Normal and 22.38–27.97% on Hard. The Normal result is outside that
conditional roster-only range. The Hard result is inside it. A
matched reproduction requires IBM's evaluation configuration or per-task
answers and verdicts.

### SDK version replay pilot

The GGUF score commit adds the aggregate metrics to the model card. Its
bundled deployment parameters set temperature to zero and specify a stop
sequence. The original model card describes training with Qiskit 2.0. The
score release leaves the evaluation SDK and effective settings unresolved.
[GGUF score commit](https://huggingface.co/Qiskit/Qwen2.5-Coder-14B-Qiskit-GGUF/commit/6448d4fec9561f0fd45d90677eaba3633befb05b) ·
[Pinned deployment parameters](https://huggingface.co/Qiskit/Qwen2.5-Coder-14B-Qiskit-GGUF/blob/6448d4fec9561f0fd45d90677eaba3633befb05b/params) ·
[Original model card](https://huggingface.co/Qiskit/Qwen2.5-Coder-14B-Qiskit/blob/main/README.md)

We froze six task IDs per suite by hashing the task keys before reading their
archived outcomes. Two replay images kept all installed package versions equal
except Qiskit 2.4.2 versus 2.0.0. Both added the same SymEngine, SymPy and mpmath
wheels required by the older SDK. A third arm reused the original evaluator to
check for effects from those additions. All 72 reference checks matched. The
12 saved answers had the same verdict in all three arms. Windows verified the
Linux evidence. The pilot used zero provider requests and covers only these 12
answers. [SDK-version pilot receipt](artifacts/qwen-native-sdk-version-pilot-2026-12-08.json)

The full replay freezes all 143 saved answers in each suite. Each matched
SDK image gets the same answers, public tasks and checker. The gate requires
all 286 passing and failing reference checks per suite and image before that
suite's saved answers enter the analysis. The registration records the two
source bundles, the image digests and the complete schedule before execution.
[Full SDK replay registration](artifacts/qwen-full-sdk-replay-registration-2026-12-08.json)

#### Normal and Hard reference gates

Qiskit 2.4.2 matched all 286 Normal controls. Qiskit 2.0.0 matched 285.
The pinned Task 104 canonical solution returned 194 under Qiskit 2.0.0, and
the checker accepts values from 189 through 191. Five fresh rechecks returned
194 under Qiskit 2.0.0. The same assembled program passed all five rechecks
under Qiskit 2.4.2. Windows verified the two sealed evidence sets. The
registered gate held the Normal saved-answer comparison before grading. This
shows an SDK-dependent checker result for Task 104. IBM's evaluation SDK
remains unresolved. [Normal SDK control receipt](artifacts/qwen-sdk-normal-reference-hold-2026-12-08.json)

Hard had the same control outcome. The canonical Task 104 program passed
on 2.4.2 and returned 194 on 2.0.0 against the same range. Windows verified
all 1,144 control observations. Both registered full-suite comparisons
remain held. A separate runtime diagnostic freezes the 142 tasks per suite
whose passing and failing controls matched under both images. Its selection
uses the control outcomes and freezes the saved-answer hashes before replay.
[Full reference receipt and conditional replay plan](artifacts/qwen-native-full-sdk-control-hold-2026-12-08.json)

#### Saved answers on tasks eligible under both SDKs

Linux evaluated 284 saved answers under both images. The matched packages,
task bytes, and extracted programs isolate the installed SDK version in this
diagnostic. Windows reconstructed all 568 verdicts from the retained evidence.

| Eligible tasks | Qiskit 2.4.2 | Qiskit 2.0.0 | Changed verdicts |
| --- | ---: | ---: | ---: |
| Normal | 59/142 (41.55%) | 58/142 (40.85%) | 1 |
| Hard | 35/142 (24.65%) | 35/142 (24.65%) | 0 |

Normal Task 16 passed under 2.4.2. Under 2.0.0 the same program raised a
`TranspilerError` during the check. Hard Task 99 moved from a candidate
error in the original archive to a test failure in both replay images.
The paired SDK results apply to the control-qualified tasks. The full-suite
holds and original 143-task baseline each retain their own records.
[Verified paired SDK diagnostic](artifacts/qwen-native-common-control-sdk-replay-2026-12-08.json)

### Same Qwen answers under both judges

Tasks 0 and 82 have identical public records across the current Native and
Protected tracks in both suites. For these four tasks, the replay matched
the archived request path, body and public headers, including the original
system prompt. Both judges received the same saved Qwen answer and used
the same extraction rule. This diagnostic used zero new model requests.

| Task | Native | Protected |
| --- | --- | --- |
| Normal 0 | Pass | Candidate error |
| Normal 82 | Pass | Pass |
| Hard 0 | Pass | Pass |
| Hard 82 | Pass | Pass |

Normal Task 0 illustrates the effect of test coverage. The Native checker
called the answer with three qubits and passed it. Protected called the
same program with zero qubits, then one qubit. The one-qubit call raised
Qiskit's `CircuitError` for duplicate bit arguments. Protected Task 82
checked the submitted QPY file using the separate parser.

Linux executed all eight judgments. Windows verified their manifests,
answer and code bindings, and verdict evidence. The observations cover
these four archived answers.
[Matched-request replay receipt](artifacts/qwen-dual-track-shared-prompts-2026-12-08.json)

### Comparison with the February GrayBench Hard runs

The public February snapshot lists two Qiskit Qwen 2.5 runs at 39/151
(25.83%) each. The task-level export reproduced the reported totals for
all 16 runs in that snapshot. Filtering the two Qwen runs to the current
143 offline task IDs gave the same 38 passes in both runs (26.57%).
One pass per run came from the eight excluded IDs.
[Historical run snapshot](https://grayarealabs.com/static/data/benchmark-snapshot.json) ·
[Historical task results](https://grayarealabs.com/static/data/benchmark-tasks.json)

The current Native Hard run passed 35/143 (24.48%), 2.10 percentage points
below either historical run on those IDs. It shared 25 passes with the
historical runs, failed 13 tasks they passed, and passed 10 they failed.
The modern per-task verdicts matched the previously verified sealed ledger.
The historical export uses an unpinned Ollama model tag, Qiskit 2.3.0,
and a configured token cap of 64,000. Its task revision and quantization
digest are unknown. The comparison aligns IDs and verdicts. It cannot
isolate the effects of changed prompts, checker behavior, or generation.
[Matched-ID verification receipt](artifacts/historical-qwen-hard-shared-ids-2026-12-07.json)

#### Saved February replies and the earlier public dataset

The original SQLite database matches the SHA-256 published for the
February snapshot. It retains 302 raw replies and 302 extracted programs
across the two Hard runs. The runs gave the same verdict on all 151 IDs
even though only 60 reply pairs and 89 extracted program pairs were byte
identical. The audit opened the database read-only and left its hash
unchanged.

The archived entry points match all 151 records in the public Hard revision
available before both runs. The database lacks a dataset pin, so that
revision is a plausible historical source. Compared with today's pinned
revision, 133 of the 143 offline IDs have exactly the same prompt and entry
point. Only 11 also have byte-identical tests. The test ASTs for 122 of
those 133 match after removing assertion messages. This structural check
leaves the behavior of assertion messages unverified. Task 104 changed its
entry point from `backend_with_lowest_complexity` to
`backend_with_highest_complexity`.
[Public Hard revision history](https://huggingface.co/datasets/Qiskit/qiskit_humaneval_hard/commits/main) ·
[Archive and revision receipt](artifacts/february-qwen-archive-and-dataset-2026-12-08.json)

Across 284 reply slots with a matching entry point, today's chat v7
extractor produced the same program AST as the archived extractor in
279 slots. Two ASTs changed. In two slots neither program compiled. In
one slot only the archived program compiled. These are static comparisons
of saved answers. The paired replay evaluates their effect on verdicts.

The frozen sandbox replay uses one pinned Native evaluator for both checker
revisions. Each checker receives either the extracted program archived in
February or the program assembled by chat v7 from the same saved reply.
This holds code fixed when comparing checkers and holds the checker fixed
when comparing extraction. The cross-revision comparison covers the 133
exact prompt and entry-point matches. The 10 changed prompts run only
against the earlier public revision. An opening and closing positive and
negative control qualify each checker. The full replay is queued behind a
five-task pilot and requires all pilot controls to match. The registration
contains zero new model requests and zero sandbox verdicts.
[Frozen replay registration](artifacts/february-qwen-native-replay-registration-2026-12-08.json)

The first pilot stopped before running any saved answers. Its ten positive
controls passed. The ten deliberately unimplemented functions raised
`NotImplementedError` during the checker call, which Native records as
`candidate_error`. The pilot expected an assertion failure. The successor
requires that exact error and phase for the negative control. It
preserves the first pilot and all 1,656 registered case payloads,
checker versions, and evaluator configuration.
[Pilot correction and successor registration](artifacts/february-qwen-pilot-control-expectation-correction-2026-12-08.json)

The corrected five-task pilot matched all 40 opening and closing controls.
For the ten saved answers, the two extraction rules produced identical
verdict categories under each checker. One answer reached a different
execution stage and was recorded as a candidate error under both rules.
With the candidate program held fixed, the current checker changed both
Task 9 answers from pass to fail. Both February runs had produced the
same program, and it lacked the barrier required by the current checker.
The pilot used a deliberately selected subset.
[Independently verified paired pilot](artifacts/february-qwen-verified-paired-pilot-2026-12-08.json)

#### Full paired sandbox replay

Linux executed the four frozen conditions on the saved answers, and Windows
independently verified **1,100 candidate judgments**. For each extraction
rule, the cross-revision comparison included 266 saved answer slots from
133 exact prompt and entry-point matches. Both extraction rules produced
identical verdict categories within each checker revision. One answer per
revision reached a different execution stage and remained a candidate error.

Changing the checker with the Python program held fixed changed four
verdicts under each extraction rule. Both Task 9 answers changed from
pass to fail because the new checker requires a barrier. Both Task 71
answers changed from fail to pass after the required circuit width changed
from three qubits to two. The four changes cancel in the aggregate.

The historical Task 104 positive control failed at the opening gate.
The earlier checker requires a complexity of 194. In the pinned
Qiskit 2.4.2 image, the unchanged public reference returned 189 in three
successive executions. A diagnostic that substituted only Qiskit 2.3.0
returned 187 in three executions, with Python, NumPy, and Qiskit IBM Runtime
held fixed. The original February run records Qiskit 2.3.0, but its full
dependency set is unresolved. Both diagnostic conditions therefore leave
Task 104 and the full historical replay score held. No provider requests
were made.
[Full replay and Task 104 diagnostic](artifacts/february-qwen-full-paired-replay-2026-12-08.json) · [Qiskit 2.3.0 wheel](https://pypi.org/project/qiskit/2.3.0/#files)

## Protected Qwen pilot after the judge fixes

The same pinned Q4_K_M model returned seven answers per suite using the local
Ollama runtime. The pilot used the original six task IDs plus Task 114 to
check the return-type failure that stopped the earlier Normal run. The local
qualification combined the exact inputs from the Task 1 and Task 114 draft
pull requests. It ran without hosted API requests.
[Task 1 fix](https://github.com/greene80501/GrayBench/pull/12) ·
[Task 114 fix](https://github.com/greene80501/GrayBench/pull/13)

| Protected pilot | Passed | Test failures | Candidate errors |
| --- | ---: | ---: | ---: |
| Normal | 1/7 | 3 | 3 |
| Hard | 1/7 | 1 | 5 |

All 14 reference controls passed before and after each suite. Both pilots
judged all seven answers. The judge recorded the Normal Task 114 answer as a
failure and the Hard Task 1 answer as a candidate error. Both pilot campaigns
completed. Windows reproduced the Linux scores from their sealed ledgers.
These results use the Protected task contracts and the seven-task pilot
roster. The earlier full Native scores remain in the table above.
[Protected pilot verification receipt](artifacts/qwen-protected-requalified-pilots-2026-12-07.json)

### Protected Normal stopped at the Task 62 output limit

The continuation saved 105 of the 143 Qwen replies under the frozen
Protected Normal setup. Task 62 reached the cumulative 1 MiB candidate
output capture limit on its 1,206th case and recorded an infrastructure
error. The response and the interrupted judgment remain in the verified
ledger, which has an unresolved score.

A new local continuation starts from a byte-verified copy of all 105
saved answers and queues only the 38 missing generations. It uses the
same frozen requests and preserves the Task 62 verdict. A replay with
the revised Task 62 limit will have separate judge evidence.
[Capture stop and continuation receipt](artifacts/qwen-protected-normal-task62-capture-stop-2026-12-08.json)

## Legacy CLI extraction comparison

The former Native CLI default used `raw_or_single_python_fence_v1`. A
static audit compared it with `unique_entrypoint_fence_v7` on the same
850 saved answers, including both full IBM Qwen suites. The audit
reproduced the archived v7 extraction methods and candidate code hashes
and made zero model requests or candidate executions.

| Saved-answer cohort | Returned answers | Legacy compilable | Chat v7 compilable | Recorded v7 passes among newly compilable answers |
| --- | ---: | ---: | ---: | ---: |
| GPT-4o mini Native Normal | 429 | 367 | 426 | 11 |
| Gemini 3.8 Flash Native Normal | 135 | 122 | 133 | 9 |
| IBM Qwen Native Normal | 143 | 134 | 140 | 0 |
| IBM Qwen Native Hard | 143 | 131 | 132 | 0 |

Both rules produced byte-identical code for all 754 answers that compiled
under both. The 77 additional compilable programs came from earlier
extraction rejections. Twenty passed in the recorded v7 judgments.
Compilation measures whether a candidate can proceed to judging.
The original benchmark scores retain their recorded policies.
New `native-plan` invocations default to v7 in both suites and still
accept explicit legacy and literal-suffix selections.
[Assembly audit summary](artifacts/native-cli-extraction-audit-2026-12-03.json)

## Saved-answer correctness audit

A separate diagnostic checked 15 of Qwen's 59 recorded Native Normal
passes. It selected task IDs with documented test gaps and froze a check
of an explicit original prompt requirement for each. Fourteen answers
passed the selected checks after calibration. Task 0 failed on the valid
input `n_qubits=1` in two fresh sandboxes. The answer applies a wrap-around
CX whose control and target are the same at width one. The archived verdict
and the fresh upstream replay both passed. The initial Task 114 negative
control retained node 7 in the graph, so the check accepted it and
calibration was incomplete. A separate follow-up used a graph with node 7
missing. The corrected control failed and the saved Qwen answer passed.
[Audit receipt](artifacts/qwen-normal-contract-audit-2026-12-03/summary.json) ·
[Task 114 prior graph diagnostic](task114-graph-review.md)

The audit confirms one missed failure, a difference of one answer out of
143. That finding accounts for at most 0.70 percentage points of the
observed 6.16-point Normal gap if the paired conditions are comparable.
It cannot establish IBM's grading for the task. The Native score remains
the result under the pinned upstream tests. The other 44 Native passes
were outside this audit, and the selected checks cover finite inputs.
No model calls were made.

To rerun either phase, copy its frozen rules into a fresh audit directory as
`frozen-checks.json`. Run the driver in the archived Qwen engine environment
with the pinned image available in local Docker. `SOURCE` is the archived
full-Normal run directory containing `setup.json` and `bundle/`. `CACHE` is
the pinned dataset cache.

```sh
python -IB docs/reliability-evidence/audit_qwen_normal_contracts.py "$AUDIT" "$SOURCE" "$CACHE"
```

[Audit driver](audit_qwen_normal_contracts.py) ·
[Initial rules](artifacts/qwen-normal-contract-audit-2026-12-03/initial-checks.json) ·
[Follow-up rules](artifacts/qwen-normal-contract-audit-2026-12-03/follow-up-checks.json)

## Protected Hard exception and extraction audit

At a checkpoint with 137 recorded judgments, the local Qwen run had
three unresolved calls. Isolated execution of the saved programs
reproduced `AttributeError` on Tasks 31 and 47 and `QiskitError` on
Task 63. Each contract requires a return for its valid inputs. The
revised conditions recorded candidate errors using the same saved
answers, extracted code, and public prompts. For the batched Task 63
calls, argument validation remains part of the transport checks.

The audit also repeated compilation for 54 recorded startup syntax
errors. All 54 failed compilation under both the frozen extractor and
version 7. The diagnostic made zero model requests. These checks leave
the original ledger and judgments intact.

Linux and Windows independently matched all 286 offline public prompts
and related task inputs across the judge update. The six conditions
covering Tasks 31, 47, and 63 in Normal and Hard gained the required-return
policy. Their trusted test payloads matched field for field outside that
policy. Forty focused regression tests passed.
[Exception and extraction receipts](artifacts/qwen-protected-hard-judge-diagnostic-2026-12-07.json)

### Full saved-answer compilation audit

The Protected Hard run returned 143 answers. Under both the
frozen version 6 extractor and version 7, 79 answers compiled, 63 had
syntax errors, and one was rejected by the extractor. Every answer kept
the same compilation status. The two extractors selected identical code
for all 142 answers they accepted for compilation. This audit only
compiled the selected source in Python 3.12. It made zero model calls
and executed zero candidates. Windows independently reproduced all 143
per-task records from the immutable checkpoint.

An immutable SQLite backup captured the 143 answers and recorded judgments
while the original run continued its closing controls. The checkpoint
replay binds those exact answers to the revised judgments without new
generation. The original run retains its own ledger and closing controls.
[Full compilation audit and replay checkpoint](artifacts/qwen-protected-hard-complete-extraction-2026-12-07.json)

### Verified Qwen Protected Hard replay

The revised Protected Hard judge passed **22/143 (15.38%)** of the
saved answers. It recorded 13 test failures and 108 candidate errors.
All 140 original definitive verdicts repeated. The three previously
unsupported calls received candidate-error verdicts. Linux executed the
143 saved answers and Windows independently verified the complete result.
The replay made zero model requests.

This development result uses the Protected Hard task contracts. The
Native Hard result for the same quantized checkpoint is 35/143 (24.48%)
under the pinned upstream tests.

Linux and Windows verified that the sealed original ledger preserves all
143 answer and judgment pairs from the replay checkpoint. The original
run remains unscored. It recorded three unsupported judgments and one
closing infrastructure error among 286 controls. The expected-pass BB84
control on Hard Task 62 stopped at its 1,361st case receipt when worker
capture was incomplete. The original ledger retains that failure and the
replay retains its own result and judge version.
The host stopped the Docker client before the payload writer started.
The capture records unverified cleanup, which fails the startup recheck
gate. Seven startup recovery tests passed on Linux and Windows.
[Full Protected Hard replay receipt](artifacts/qwen-protected-hard-saved-replay-2026-12-07.json)

The private review archive includes the 143-answer SQLite checkpoint,
the frozen replay plan, verdicts, and verification instructions. A fresh
Windows extraction reproduced the verdict report. The public receipt
records the archive and manifest hashes.

The sealed original bundle also passed the standard bundle verifier on
Linux and Windows with the recorded historical engine. The verifier
reconstructed all 143 judgments and the unscored summary. It rejected a
separate control file with an edited score. The private original-run
archive preserves the historical engine with the exact bundle and
verification evidence.

### Verified Qwen Protected Normal replay

The original local Ollama collection was sealed with 143 answers. It
preserved the first 72 answers and generated the remaining 71 locally
across recovery runs. All 286 closing controls passed. The saved
collection recorded 44 passes, 27 test failures, 63 candidate errors,
eight unsupported judgments, and one infrastructure error. It remains
unscored.

The `fff1c33` Protected Normal judge matched all 286 current reference
controls before grading those same 143 saved answers. Linux executed the
replay, and Windows independently verified the original ledger and all
replay judgments. The counts are **44 passes, 28 test failures, 66
candidate errors, and five unsupported judgments**. The prior
infrastructure error became a test failure. Three previously unsupported
judgments became candidate errors. Every previously definitive judgment
kept its original outcome.

The five remaining unsupported judgments came from Tasks 9, 33, 48, 77,
and 81. During grading, each answer raised an exception that the frozen
graph protocol could not represent. That checkpoint withheld the score.
The replay made zero model requests and preserves the sealed source separately.
[Protected Normal replay receipt](artifacts/qwen-protected-normal-complete-replay-fff1c33-2026-12-08.json)

### Exception grading for the five held task families

Tasks 9, 33, 48, 77, and 81 require a value on every input exercised by
their protected checks. The Normal and Hard development plans now
use the existing return-required policy for those tasks. An ordinary
exception during the candidate call is a candidate error. A returned
value the wire protocol cannot represent remains unsupported.

The five task pairs keep their public contracts and trusted checks.
Their judge identities record the added policy. The old collection and
replay retain their original outcomes. A fresh replay requires current
reference controls for the revised judge and uses the same saved model
answers.

Linux passed 30 focused checks, including sandbox runs for all ten
task-and-suite combinations. Those runs checked a passing answer,
a candidate exception under each policy, and an unsupported return.
The Windows task-condition regression recorded 120 passes and 86 skips
without Docker integration.

The two-suite plan comparison matched all 286 prepared requests and
identified exactly ten changed judge manifests. The Qwen replay plan
also matched the path, body, and public headers for all 143 archived
requests. The adapter code digest changed and remains recorded on both
sides. Linux rebuilt the Windows replay plan byte for byte and
registered 286 new reference controls for that judge. Both registration
and comparison ran with zero model requests.
[Qualification receipt](artifacts/protected-required-return-five-families-2026-12-08.json)

In a focused replay at `2274dff`, all five previously unsupported Qwen
Normal answers received **candidate error** under the return-required
condition. Linux ran the saved answers, and Windows verified each result
against the sealed generation and registered judge. This check made zero
model requests.
[Five-answer replay receipt](artifacts/qwen-protected-normal-five-return-replay-2026-12-08.json)

### Complete Qwen Protected Normal score

Linux matched **286/286 reference controls** at `2274dff` before grading
all 143 archived answers. **44 passed (30.77%)**, 28 failed a test, and 71
received candidate errors. Windows reverified the sealed archive, frozen
plan, reference ledger, and replay verdicts. Comparing the exact same
143 archived answers with the `fff1c33` replay, only the five unsupported
judgments changed. They became candidate errors. The other 138 outcomes,
including all 44 passes, were identical.

This is a development score for the Protected Normal contract, based on
saved answers and zero new model requests. The original sealed collection
and the earlier held replay remain available as separate evidence.
[Complete Protected Normal replay receipt](artifacts/qwen-protected-normal-full-replay-2274dff-2026-12-08.json)

## Evidence receipt

Linux and Windows verified the archived replay reports and baseline
ledger bundles. The private archive holds the raw answers, per-task
verdicts, plans, and controls. These SHA-256 values identify its reports.

| Report | SHA-256 |
| --- | --- |
| Saved-answer replay | `fc5cec4689c0f67ffe616e3d76f9bc0c21ee637fe5223073471f4f212e7eeb2a` |
| Local Qwen baseline | `1794950ac23f3a3f7e82cd43a4f34e8b2a9d2774cb4363e47e79a5fe72f87f24` |
| Paired transpiler dependency replay | `d26f0d76c8aeed32ea22c67d74a60bbf219ce9a77e74f3b0b91a1c0c5c781282` |

These are development results. Native execution shares a process between
the candidate and upstream test code. Task admission, independent review,
and private holdout validation remain open.
