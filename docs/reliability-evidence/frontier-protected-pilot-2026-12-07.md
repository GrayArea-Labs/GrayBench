# Frontier Protected pilots

GrayBench graded one batch answer per model on six Qiskit HumanEval Normal
tasks and six Hard tasks using the Protected evaluator. Both suites used
task IDs 0, 1, 2, 20, 66, and 104. Each of the 36 submitted requests matched
the corresponding request in its model's registered 143-task run.
The prompts came from the public Protected task contracts. The requests
used no added system prompt or tools.

| Model | Normal | Hard | Estimated Normal batch cost | Estimated Hard batch cost |
| --- | ---: | ---: | ---: | ---: |
| GPT-6.2 Astra | 6/6 | 6/6 | $0.12 | $0.17 |
| Claude Fable 5.2 | 5/6 | 5/6 | $0.49 | $0.76 |
| Gemini 4 Carbon | 4/6 | 4/6 | $0.92 | $0.98 |

For each model and suite, all 12 opening and all 12 closing controls
passed. Provider metadata matched before and after each batch. Windows
independently reproduced all six sealed Linux reports. The scores cover
the six selected tasks per suite and are development evidence. The cost
estimates use the providers' batch rates and include reasoning tokens.

Fable had one test failure on Task 104 in each suite. Gemini hit its
32,768-token output cap with an empty final answer on Tasks 1 and 104 in
each suite. Those four Gemini answers count as candidate-format errors.
The six requests that make up each pilot retain the settings frozen for
the full run.

## Normal verification

The collection script initially stopped before closing controls because it
checked the wrong field in the successful grading result. The original
sealed bundles retain the pending-control state. The continuation ran the
closing controls against the same ledgers and created new sealed bundles
with the same registrations, provider metadata, and recorded judgments.
The continuation and independent verification made zero provider requests.

[Normal pilot controls, outcomes, usage, and bundle digests](artifacts/frontier-protected-normal-pilot-2026-12-07.json)

## Hard verification

The Hard pilot started after the independently verified Normal pilot.
Each Hard model also passed its own opening controls before dispatch. The
Hard cycle collected one batch per model, recorded all six verdicts, then
ran all closing controls and sealed each ledger. Windows verified each
bundle's file hashes and reproduced the Linux report without making
provider requests.

[Hard pilot controls, outcomes, usage, and bundle digests](artifacts/frontier-protected-hard-pilot-2026-12-07.json)

## Astra full Normal batch and Task 131 replay

All 143 answers were captured after the 286 opening controls passed. The
original Protected run stopped after 127 judgments at Task 131. Its sealed
report has no suite score.

The saved answer raised an `AttributeError` on the first valid backend name in
the pinned sandbox. The original graph worker could not encode the exception.
The revised recipe retains the task's requirement to return backend information
for valid names and raise `ValueError` for unknown names. It reports unexpected
candidate exceptions as execution errors. Returned values still use the same
graph limits and checks.

Replaying the exact Task 131 answer changed the verdict from unsupported to
candidate error with identical completion, extracted code, and public task
digests. The replay plan verified the path, request body, and public headers
for all 143 archived requests. It retains the original ledger and requires
zero model calls.
[Task 131 replay receipt](artifacts/frontier-protected-astra-task131-replay-2026-12-07.json)

### Completed Astra Normal replay

The revised Protected judge passed **138/143 (96.50%)** of Astra's saved
answers. Four failed the tests and one raised a candidate error. The
replay reproduced all 126 original definitive judgments, recorded the
Task 131 exception, and passed the 16 previously unjudged answers.
Linux executed the saved answers and verified the complete evidence.
Windows independently reproduced its verdict report. Both checks used
zero model requests.

This is a development replay on the revised Protected condition. The
original run's closing controls remain pending in its sealed record.
[Complete Astra replay receipt](artifacts/frontier-protected-astra-normal-saved-replay-2026-12-07.json)

In a separate reference run, the revised judge reproduced all 286
expected outcomes across the 143 Normal tasks. Linux executed the
known-correct and known-incorrect controls. Windows verified the
receipts and ledger independently. The judge digest matches both the
Astra replay and Gemini Carbon's frozen replay setup.

The private review archive contains the original SQLite ledger, frozen
replay plan, verdicts, and instructions for the pinned engine. A fresh
extraction reproduced the verified report. The public receipt records the
archive and manifest hashes.

### Astra Native and Protected Normal verdicts

Across the same 143 task IDs, Astra passed 119 on both tracks, 19 on
Protected only, and three on Native only. Two failed to pass either track.
All 19 Native failures in the Protected-only group occurred during native
testing. The three Native-only passes failed a Protected check for
instruction count, return type, or device-node coverage.

Both batches requested the same model and generation settings. Their
provider-reported metadata agreed, and the request bodies outside the task
text matched. The task text differed on 141 IDs, and the answer bytes
differed on all 143. Both answers passed each of the two unchanged prompts.
The prompt, generated answer, and judge vary together across the two tracks,
so their individual effects on the score difference remain unresolved.

Linux and Windows reproduced this audit from the sealed ledgers and replay
evidence with zero model requests and zero candidate executions.
[Per-task cross-track audit](artifacts/frontier-astra-normal-cross-track-audit-2026-12-07.json)

### Cross-track saved-answer replay

The follow-up replays all 143 Native-origin responses on the revised
Protected judge and all 143 Protected-origin responses on the archived
Native judge. Each original ledger and same-track verdict tape must verify
before the replay reads any answers. The receiving judge retains its
original task data, extraction, constraints, tests, and runtime image.
The replay supplies the exact saved response for the matching task ID,
with no prompt rewriting, answer repair, or new model requests.

Each replay records the response hash, task judge, outcome, and the
extracted-code hash when available. Compare verdicts within each response
set to see how the complete judging pipeline changes the result for that
fixed answer. The diagnostic includes differences in extraction and task
contract. Identifying the effect of prompt wording alone would require a
separate matched generation experiment. Keep the original track scores
and report these cross-track cells as answer compatibility diagnostics.
[Frozen replay registration](artifacts/frontier-astra-normal-cross-track-registration-2026-12-08.json)

Run [the replay script](replay_astra_cross_track.py) with the pinned Python
environment and each judge's original engine source. Its `export` command
takes the original track, setup, dataset cache, private output file, audit
receipt, sealed ledger, same-track replay plan, and same-track verdict tape.
Use each receiving judge's source for `run` and `verify`. Those commands
take the receiving track, setup, cache, output verdict tape, Native
export, and Protected export. The `verify` command also takes a receipt
output path. Keep the answer exports and full verdict tapes private.

#### Verified cross-track results

Linux executed both cross-track arms and Windows independently reproduced
both 143-task verdict receipts byte for byte. The replay used zero new
model calls.

| Saved answer source | Native judge | Protected judge |
| --- | --- | --- |
| Native prompt | 122 pass, 21 fail | 75 pass, 21 fail, 43 candidate errors, 4 unsupported |
| Protected prompt | 88 pass, 47 fail, 8 candidate errors | 138 pass, 4 fail, 1 candidate error |

The four unsupported outcomes hold the upper-right cell unscored.
Tasks 119 and 35 reached types outside the Protected graph transport's
supported set, `CDKMRippleCarryAdder` and `LocalRuntimeJob` respectively.
Tasks 17 and 148 reached unsupported exception metadata or classes.
The four outcomes remain separate from candidate errors and test failures.

On each fixed-answer arm, both judges recorded an extracted-code hash on
130 tasks. The hashes agreed on all 130 for Native-origin answers and
129 for Protected-origin answers. Each answer set passed more often on
its own judge. The evidence shows substantial dependence on the receiving
contract and judge even where extraction agrees. Prompt wording, sampling
variability, and individual judge rules remain entangled in the original
16-pass difference.
[Verified compatibility results](artifacts/frontier-astra-normal-cross-track-results-2026-12-08.json)

## Matched Normal replay preflight

The saved-answer setups for Astra and Gemini Carbon use the same 143
public tasks, extractor, judge, candidate image, and parser image. Both
apply the Task 131 revision. GrayBench fixed Gemini's replay setup while
its original batch was still in progress. The replay waits for that
run's sealed archive and requires all 143 saved answers and matching
original requests before judging. It uses zero new model calls.

Windows independently checked the two frozen setups against the full
dataset and obtained the same 143 public-task identities and judge
digest. A replay comparison requires complete, scorable evidence for
both models.
[Matched replay preflight](artifacts/frontier-protected-normal-matched-replay-preflight-2026-12-07.json)

## Matched Astra and Fable Hard registration

The current Protected evaluator has registered full Hard runs for GPT-6.2
Astra and Claude Fable 5.2 and a full Normal run for Fable. Each run has
143 tasks and freezes three batches of 48, 48, and 47 requests. The Hard
pair shares its public task contracts, extractor, evaluator image, parser
image, and judge. The pair comparison was committed in both ledgers before
dispatch.

All 429 prepared requests match the earlier frozen requests. The updated
adapter source digest changes their provenance identities. The paths,
bodies, declared headers, and all other request fields agree. Windows
independently rebuilt the 429 request digests from the pinned dataset.
Each run requires 286 opening and 286 closing controls before a score
can be recorded. Registration made zero provider requests.
[Registration receipt](artifacts/openai-anthropic-protected-registration-2026-12-08.json)

### Matched Normal replay preparation

The saved Astra Normal answers are registered for grading against the
same Protected evaluator as the current Fable Normal run. Both setups
match on the judge and the content hashes of all 143 public tasks.
Windows rebuilt the replay plan from the sealed Astra batch ledger and
matched the Linux plan byte for byte. The replay waits for Fable Normal's
opening controls to pass. It uses the original Astra answer text and
requires zero new Astra calls.

The archived Astra answers predate the comparison. Any resulting
comparison is a development result based on the two fixed answer sets.
The earlier Astra score remains tied to its original judge version.
[Matched Normal replay registration](artifacts/astra-fable-normal-matched-replay-registration-2026-12-08.json)

### Frozen request settings

Linux checked all 572 saved or registered requests against the pinned
public tasks. Windows independently rebuilt the request bodies and matched
their hashes. Each suite has the same 143 task text hashes across Astra
and Fable. The request bodies supply the task text as the only user input.
They leave system instructions, tools, and sampling overrides unset.

| Model | API | Requested output cap | Reasoning option sent |
| --- | --- | ---: | --- |
| GPT-6.2 Astra | OpenAI Responses | 32,768 tokens | `effort: high` |
| Claude Fable 5.2 | Anthropic Messages | 32,768 tokens | Provider default |

The comparison applies to those recorded configurations. The two APIs
receive the same numeric cap through their respective request fields.
The audit did not call either provider.
[Frozen request settings receipt](artifacts/astra-fable-frozen-request-settings-2026-12-08.json)

### Opening controls and Fable batch delivery

The Astra Hard and Fable Normal ledgers each matched all 286 expected
opening outcomes on December 8. Each suite's correct controls passed 143
times and its incorrect controls failed 143 times. The verifier checked
every outcome against its frozen case and reconstructed the registered
48, 48, and 47 request shards. Astra Hard had no provider submission at
this checkpoint.

Anthropic returned all 143 scheduled Fable Normal responses with model ID
`claude-fable-5-2`. Offline reconciliation rebuilt the committed result
import `e71f76f06b9f4b86f6b29618cae04af42c8d27554b189cfe3024246ab854fc45`
for roster `52e0cfc87827c527d852bcd3f579f87e12cb0bcac58bf27a4b8eac626627004d`.
The provider reported `end_turn` for 140 responses and `max_tokens` for
three. The frozen import retains all 143 responses for grading. The
responses record 61,872 input and 497,719 output tokens, with zero cache
creation or read tokens.

Fable Hard also matched all 286 expected opening controls. Anthropic
accepted the frozen 48, 48, and 47 request shards and returned all 143
responses as `claude-fable-5-2`. Offline reconciliation matched import
`c95f8de58ea46f76dff18cc7d38e25ac9f8c643e70c4e8fa2141ec5166562ad1`
for roster `a759b87321e9b27fa876217b5e9df85b903cece8801e811617d7a5a27a575a8e`.
Six responses hit `max_tokens` and 137 ended with `end_turn`. The
responses record 59,067 input and 691,980 output tokens, with zero cache
creation or read tokens.

A complete import establishes delivery. A reportable score also requires
resolved judgments, closing controls, and verified evaluator and provider
identities. The Astra Normal replay uses the same judge and the original
saved Astra answers.

### Verified Astra replay on the matched Normal judge

Astra passed **138 of 143 tasks (96.50%)** in the saved-answer replay
under the judge shared with the current Fable Normal run. Four answers
failed their checks and one ended in a candidate error. The replay judged
every saved answer and made zero provider requests. Windows reconstructed
the Linux score and verdict transitions from the same sealed evidence.
This is a distinct development replay. The matched comparison requires
the completed Fable report.
[Verified replay receipt](artifacts/astra-fable-matched-normal-astra-replay-2026-12-08.json)

### Fable Hard scoring hold and four-control X compatibility

The original Fable Hard batch remains unscored. The Protected judge
recorded `unsupported` on Task 147 when it encountered Qiskit’s built-in
`C4XGate`. The batch grader stopped there and left Tasks 148, 149, and 150
unjudged. Linux and Windows verified the sealed original batch report.

The graph codec now recognizes the Qiskit 2.4.2 four-control X singleton
through its existing public anchor registry. It also recognizes the exact
mutable `C4XGate` class through the existing controlled-instruction codec.
In fresh processes, both the default gate and a labeled gate with open
controls preserved their operator and circuit binding. Those two regression
cases failed on the original implementation. The corrected source passed
103 graph regression cases on Linux and 103 on Windows.
[Qiskit gate library](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_library)

The full regression collected 4,631 cases on each platform using Python
3.12.14 and Qiskit 2.4.2. Linux recorded 4,606 passes, 19 skips, and six
expected failures with the pinned evaluator and parser images. Windows
recorded 4,165 passes and 466 skips. Both runs completed with zero unexpected
failures or errors. The receipt binds the same engine source revision to
both JUnit reports and logs.
[Cross-platform regression receipt](artifacts/protected-c4x-cross-platform-regression-2026-12-08.json)

Using the corrected judge in separate candidate and judge containers,
the four saved answers for Tasks 147–150 passed. Task 147 completed all
eight input cases. This diagnostic covers four tasks. A separate
saved-answer replay freezes all 143 imports and the updated judge,
with identical replay plans reconstructed on Linux and Windows. Neither
the diagnostic nor the replay requests a new generation.
[Four-task diagnostic receipt](artifacts/fable-hard-c4x-tail-diagnostic-2026-12-08.json)

The full saved-answer replay graded all 143 Fable Hard answers and passed
**134/143 (93.71%)**. Linux and Windows independently verified the replay
report. All 139 previously resolved pass, fail, and candidate-error
verdicts agreed with the original judge. Task 147 and the three tasks the
original grader never reached all passed. The original batch retains its
unscored status. This development replay used zero model requests.

Six responses hit the frozen output cap. Five yielded empty answers and
one failed the extractor's fence check. Among the 137 responses that ended
normally, 134 passed, two failed their task checks, and one raised a
candidate exception. All 143 answers remain in the denominator.
[Verified Hard replay receipt](artifacts/fable-hard-c4x-full-replay-2026-12-08.json)

A separate reference run on the corrected Hard judge matched all 286
expected outcomes across the full suite. Linux and Windows verified the
sealed evidence for 143 correct and 143 incorrect controls. The reference
run made zero provider requests.
[Corrected Hard reference receipt](artifacts/fable-hard-c4x-reference-controls-2026-12-08.json)

### Verified Astra and Fable Protected Normal comparison

GPT-6.2 Astra and Claude Fable 5.2 each passed **138/143 tasks (96.50%)**
on the same Protected Normal judge. Both passed 134 tasks. Each passed
four tasks that the other missed, and both missed one task. The paired
task-family bootstrap placed the Astra-minus-Fable difference at 0.00
percentage points, with a 95% interval from −3.50 to +4.20 points, conditional
on the two fixed answer sets.

The Fable batch matched all 572 expected opening and closing outcomes.
Linux and Windows verified its sealed report. Four Fable answers had
candidate errors, including the three that reached the output cap, and
one failed a task check. The Astra side uses the 143 saved answers that
predate the matched comparison. The two configurations are recorded in
[Frozen request settings](#frozen-request-settings).
[Fable Normal receipt](artifacts/fable-protected-normal-verified-2026-12-08.json)
· [Paired comparison receipt](artifacts/astra-fable-protected-normal-comparison-2026-12-08.json)

### Normal compatibility with the corrected graph codec

Both Normal answer sets were replayed under the engine containing the
four-control X fix. The plans bind the same requests and 286 saved answers,
the same evaluator and parser images, and the corrected judge. Fable
reproduced all 143 verdicts on the first replay. Astra reproduced 142
verdicts and recorded an infrastructure interruption on Task 62 before
one of its workers became ready. The completed Astra replay retains its
unscored report and original evidence.

A separate retry bound the interrupted case to its original evidence,
archived answer, and corrected judge. It passed all 1,364 Task 62 inputs
under the same limits. Linux and Windows verified the original replays
and the retry. With that one recovered verdict, all **286 task verdicts**
match the earlier Normal comparison and both pass counts remain 138/143.
The compatibility check made zero new model requests.
[Cross-version compatibility receipt](artifacts/astra-fable-protected-normal-c4x-compatibility-2026-12-08.json)

### Astra Hard registration on the corrected judge

The new Astra Hard registration uses the same 143 public tasks, corrected
judge, and runtime as the verified Fable Hard replay. All 143 OpenAI request
bodies, paths, and declared headers match the earlier unsent Astra Hard
registration. Linux and Windows independently rebuilt the same 48, 48,
and 47 request shards and the 286 opening controls.

The receipt binds the already completed Fable Hard replay before Astra
dispatch. The comparison is retrospective with respect to Fable’s saved
answers. Registration made zero provider requests.
[Corrected Astra Hard registration](artifacts/astra-hard-c4x-matched-registration-2026-12-08.json)

The corrected Astra Hard registration matched all 286 expected opening
outcomes, including 143 correct and 143 incorrect controls. Linux and
Windows verified the sealed evidence against the registered roster and
judge. The ledger records zero provider jobs.
[Verified Astra Hard opening controls](artifacts/astra-hard-c4x-verified-opening-2026-12-08.json)

The sealed ledger also reproduced the OpenAI upload inputs offline. Linux
and Windows generated byte-identical JSONL and multipart uploads for the
48, 48, and 47 request shards. All 143 rows matched their registered IDs,
bodies, and `/v1/responses` endpoint. The receipt binds the upload hashes to
the sealed opening-control ledger, which recorded zero provider jobs.
[Verified upload inputs](artifacts/astra-hard-c4x-verified-upload-payloads-2026-12-08.json)

### Astra Hard submission and Task 16 scoring hold

OpenAI completed all three Astra Hard jobs on December 9. The runner
authenticated the upload readbacks and imported all 143 answers. The
original grader scored 16 tasks and stopped on Task 16 when a candidate
exception could not be represented by the graph protocol. Linux and
Windows verified the sealed, unscored original batch. A separate
diagnostic on that judge evaluated all 143 saved answers and found one
unresolved verdict, on Task 16.

Task 16 requires a compiled circuit on each of six valid inputs. The
development conditions now select the existing required-return policy
for this recipe in both suites. Tests preserve the original public
request and still hold unsupported returned objects. Under the revised
judge, the saved Astra answer raised before returning a circuit and
received a candidate error. The saved Fable answer passed all six inputs.
[Original batch and targeted diagnostic](artifacts/astra-hard-task16-hold-2026-12-09.json)

### Verified Astra and Fable Protected Hard comparison

GPT-6.2 Astra and Claude Fable 5.2 each passed **134/143 tasks (93.71%)**
when their saved answers were replayed on the same corrected judge. They
both passed 128 tasks, each passed six that the other missed, and both
missed three. The observed difference was zero percentage points. The
95% paired task-family interval was −4.90 to +4.90 points, conditional on
these two answer sets.

The corrected judge matched all 286 expected reference outcomes. Linux
and Windows verified both complete replay reports and the reference
archive. The only verdict change from the previous judge was Astra's
Task 16, which moved from unsupported to candidate error. The original
batch remains unscored. The corrected comparison used all 286 saved
answers and made zero new model requests.
[Verified Hard comparison and control receipt](artifacts/astra-fable-protected-hard-verified-2026-12-09.json)
