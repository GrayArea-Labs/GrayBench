# Frontier Native Batch comparison

GrayBench requested one answer per task on each 143-task offline suite. The
protocol uses the pinned task prompts without an added system prompt or tools.
The `unique_entrypoint_fence_v7` extraction policy and the Native evaluator
image were fixed before generation. Each suite requires 286 expected control
verdicts before generation and another 286 after grading. Results on this
branch are development evidence.

## GPT-6.2 Astra Hard

**101/143 passed (70.63%).** OpenAI Responses Batch returned all 143 answers
under model ID `gpt-6.2-astra`, each with a completion status of `completed`.
GrayBench requested high reasoning effort and a 32,768-token output cap.
The provider-reported model metadata matched before and after the batch.
[OpenAI model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-astra)

The Native evaluator recorded 101 passes, 40 test failures, and two candidate
errors. Thirty-two test failures were assertion failures. All 42 non-passing
verdicts were recorded in the test phase. Both rounds of reference controls
passed. Windows reproduced the Linux report from the sealed ledger using the
same analysis source.
[Result, outcome counts, and ledger digests](artifacts/frontier-native-astra-hard-2026-12-07.json)

A fresh execution of every saved answer in the pinned Linux sandbox repeated
all 143 verdicts. The replay used the original extraction rule, evaluator,
and test bytes, with zero new model requests.
[Fresh execution receipt](artifacts/frontier-native-astra-hard-fresh-execution-2026-12-07.json)

The Quantum Leap paper’s earlier GPT-6 Astra scored 482/715 (67.41%) after
filtering its published verdicts to the same 143 Hard task IDs. The difference
is 3.22 percentage points. The paper used a different model revision, five
samples per task, an added generation prompt, and a historical evaluator.
[Published score audit](external-baseline-comparability.md#published-scores-on-the-offline-task-ids)

## GPT-6.2 Astra Normal

**122/143 passed (85.31%).** All 143 Responses Batch answers completed
under the same model ID and requested settings as Hard. Twenty-one
answers failed during testing, including 14 assertion failures. The
grader recorded zero candidate-format errors. The final reference
checks resumed from validated checkpoints after the Linux host
restarted. All 286 opening and 286 closing controls passed, and Windows
reproduced the sealed Linux report.
[Normal receipt](artifacts/frontier-native-astra-normal-2026-12-07.json)

A fresh sandbox execution of all 143 stored answers repeated all 122 passes
and 21 failures. Windows independently verified the replay using the
original sealed answers, extraction policy, evaluator image, and test
bytes. The replay made zero new model requests.
[Normal fresh execution receipt](artifacts/frontier-native-astra-normal-fresh-execution-2026-12-07.json)

## Claude Fable 5.2

| Suite | Pass@1 | Test failures | Candidate errors |
| --- | ---: | ---: | ---: |
| Normal | 131/143 (91.61%) | 11 | 1 |
| Hard | 111/143 (77.62%) | 23 | 9 |

Anthropic Message Batches returned all 286 answers under `claude-fable-5-2`
with `end_turn` status. GrayBench requested a 32,768-token cap and used
Anthropic’s adaptive thinking with its documented default high effort.
Both rounds of reference controls passed in each suite. The reports replayed
on Windows with the frozen analysis source. The registered request digests
matched the frozen setup for all 286 requests.
[Normal receipt](artifacts/frontier-native-fable-normal-2026-12-07.json) ·
[Hard receipt](artifacts/frontier-native-fable-hard-2026-12-07.json) ·
[Anthropic model documentation](https://platform.claude.com/docs/en/models/fable-5-2/migration-guide)

Fresh sandbox execution repeated all 143 verdicts in each suite. Windows
independently verified both replays from the sealed answers and frozen
evaluator. Both replays used zero provider requests.
[Fresh execution receipt](artifacts/frontier-native-fable-fresh-execution-2026-12-07.json)

Three Hard responses contained two Python blocks defining the required
entry point. The frozen extractor rejected each as ambiguous. Running the
two blocks from each response individually yielded one pass and one failure
on Task 2, two failures on Task 42, and two passes on Task 95. The Task 2
verdict depends on which block is selected. The diagnostic used the saved
answers and kept all three original judgments in the reported score.
[Extraction diagnostic](artifacts/frontier-native-fable-hard-extraction-audit-2026-12-07.json)

The published Quantum Assistant parser picks the first fence containing the
requested function. On these 143 saved Hard responses it selected compilable
code with one top-level entry point 143 times. For the 140 responses accepted
by v7, the selected code differed only by v7's final newline. For the three
ambiguous responses, the published rule selected the first entry-point
fence, whose previously recorded judgments were pass, fail, and pass.
Substituting those three judgments would give **113/143** instead of the
frozen **111/143**. This diagnostic reused the Native judgments and the
published parser's block-selection rule. Linux and Windows reproduced the
same result with zero provider requests and zero candidate executions.
[Parser sensitivity receipt](artifacts/frontier-native-fable-public-parser-audit-2026-12-07.json) · [Pinned published parser](https://github.com/samuellimabraz/quantum-assistant/blob/2db111f9f1f6d5a3d24cf8c5a45f8bdfe3e2a5f1/src/evaluate/runners/qiskit_humaneval.py)

The two Hard batches used identical user prompt text on all 143 tasks. Both
models passed 94 tasks. Astra alone passed seven, Fable alone passed 17, and
neither passed 25. These are observed counts for one answer per model per task.
The task-to-prompt digest map has SHA-256
`3c598040c967ae235cea973ed4c247f2b47f2b2e7d18d2865f6cd9ab96dd02e9`.

The two Normal batches also used identical user prompt text. Both models
passed 122 tasks, Fable alone passed nine, and neither passed 12.
The Normal task-to-prompt digest map has SHA-256
`3cb935a9279fe12dcf8c840ff567354972338c5a61d0a60423c49d41b6c16b28`.

## Uniform parser sensitivity across both frontier models

Linux and Windows applied the published Quantum Assistant fence selector
to all 572 archived Astra and Fable responses, then applied the same
GrayBench validation and Native assembly used for the original runs.
The two selection rules differed by one final newline on 569 responses.
All 569 compiled to identical Python code objects with the same public
prefix. The three material selection changes were the previously
documented Fable Hard responses on Tasks 2, 42, and 95. Their selected
code matched the saved block judgments.

| Saved run | Frozen GrayBench extraction | Published fence selection with GrayBench assembly |
| --- | ---: | ---: |
| Astra Normal | 122/143 | 122/143 |
| Astra Hard | 101/143 | 101/143 |
| Fable Normal | 131/143 | 131/143 |
| Fable Hard | 111/143 | 113/143 |

This comparison isolates the fence rule. It uses the same saved responses,
test bytes, and grading judgments, including the three saved block
judgments for the changed selections. It made zero provider requests or
candidate executions. The original benchmark reports retain their
frozen extraction condition.
[Uniform parser evidence](artifacts/frontier-native-uniform-parser-sensitivity-2026-12-08.json)

## Normal and Hard score gaps on matched task families

Both suites share 143 offline task families. On 141 of them, the public
requirement lines and the AST of the `check` function match. The two
exceptions are Task 9, which moves checker imports, and Task 41, which
changes conflicting Pauli wording. The gaps remain on the 141 matched
families.

| Model | Normal passes, all 143 | Hard passes, all 143 | Normal passes, matched 141 | Hard passes, matched 141 |
| --- | ---: | ---: | ---: | ---: |
| Astra | 122 | 101 | 120 | 101 |
| Fable | 131 | 111 | 129 | 110 |

On the matched subset, each model still has 19 more Normal passes.
The full checker modules still differ for 142 of 143 families after
excluding Hard's explicit checker call. They align after removing
imports for a static comparison. Import scope can affect execution.
This analysis preserves that distinction and does not isolate the
effects of generation scaffolding and runtime imports. Linux and
Windows reproduced the same counts with zero model calls.
[Matched families and source evidence](artifacts/frontier-native-normal-hard-source-gap-2026-12-08.json) · [Original source-pair audit](artifacts/qhe-pair-audit-2026-10-07/README.md)

## Native Normal public-prefix sensitivity

The original Normal prompt provides an import preamble. The Native
evaluator executes that exact public preamble before a standalone
definition. All 286 saved Normal answers from Astra and Fable used
this path. GrayBench registered a paired replay of those answers.
Both arms preserve the original response, extracted function,
entry point, pinned checker, and evaluator image. One arm executes
the original public preamble and the other omits that execution.

This experiment measures runtime dependence on the supplied preamble.
It preserves the original saved generations and grades both arms as a
separate diagnostic. No provider requests are needed.
[Paired replay registration](artifacts/native-normal-public-prefix-sensitivity-registration-2026-12-08.json)

Linux executed all **572 judgments** and matched the four preflight
controls. Windows independently checked the sealed response bindings
and both verdicts for each answer. With the original preamble, all
286 verdicts reproduced the archived outcomes.

| Model | Original Normal preamble | Preamble omitted |
| --- | ---: | ---: |
| Astra | 122/143 | 100/143 |
| Fable | 131/143 | 131/143 |

All 22 Astra passes lost under omission raised `NameError`. Eight
occurred while loading the candidate, one had a candidate traceback
frame during the test, and 13 occurred during the test without a
candidate frame. The Native worker shares globals between candidate
and checker in this condition, so removing the preamble removes bindings
from both. This ablation records that combined effect. The original
Normal scores retain the prompt preamble.
[Complete paired replay evidence](artifacts/native-normal-public-prefix-sensitivity-verified-2026-12-08.json)

A follow-up separated the candidate and checker globals for all 23
changed Astra replies. Both arms executed the same candidate code
without a candidate-side preamble. The only change was whether the
checker received the original preamble in its own globals. Restoring
those imports recovered exactly the **13 passes** whose first lost
verdicts had a test-phase `NameError` without a candidate traceback
frame. Nine other previously passing replies still raised a
candidate-side `NameError`. The remaining reply had already failed
with the original preamble.

This local diagnostic separates missing checker dependencies from
missing candidate dependencies on the affected answers. Linux
executed the 46 judgments, Windows verified both arms, and no new
model calls were made.
[Checker-only import verification](artifacts/native-normal-checker-only-preamble-2026-12-08.json)

## Installed-wheel response audit

Linux and Windows independently installed the same wheel built from the
complete `df39cd5` source archive. Using Python 3.12.14, both ran
`response-audit` on the four sealed Astra and Fable Native batches and
produced matching reports. The verification checked all 572 scheduled
answers against the previously verified generation and judgment identities.

All 572 responses recorded ordinary stops and nonempty final text.
Three Fable Hard responses stopped at extraction. The other 569 reached
the recorded test phase. The Astra records contain a provider-reported
reasoning-token count for all 286 responses. The Fable records leave
that count unknown. The original scores and per-answer outcomes were
verified against the archived result plans. No model calls or candidate
executions were needed for this audit.
[Installed wheel and batch audit receipt](artifacts/installed-wheel-frontier-response-audit-df39cd5-2026-12-08.json)

### Repeatability on saved frontier answers

The frozen test reused 105 archived responses on the 21 offline task
checkers in each suite flagged by the static sampling inventory. Each
answer was judged ten times. All 84 opening and closing reference
controls passed. Linux executed the replay and Windows verified every
judgment against the frozen inputs. The original model runs retain
their scores.

Astra Normal, Astra Hard, and Fable Hard agreed with their archived
verdicts on every replayed answer. Two Fable Normal answers varied.
Task 66 passed nine times and failed once. Task 110 passed nine times
and reached the execution timeout once. Both changes occurred in the
same round. If all untested outcomes are held fixed, that round would
have 129 passes instead of 131 across the 143-task Normal suite.
The observed range covers these repeated judgments under the pinned
runtime. It does not estimate suite-wide sampling uncertainty.

The preregistered archive also retains the earlier Carbon Hard
saved-answer condition. All 1,050 judgments used saved responses and
the experiment made zero provider requests.
[Preregistered plan](artifacts/native-frontier-checker-repeatability-registration-2026-12-08.json) ·
[Verified replay receipt](artifacts/native-frontier-checker-repeatability-result-2026-12-08.json) ·
[Replay and verifier](repeat_native_frontier_sampling.py)

## Gemini 4 Carbon Normal pilot

The six-task pilot passed all 12 opening controls. Its closing controls
rejected the known-correct answer for Task 66. The full 143-task roster
passed 286 opening checks, but the pilot failure withheld authorization to
submit the full batch. The registered full-run ledger has zero batch job
steps, creation captures, or model answers.

Task 66 checks sampled counts. A correct W state has an ideal rejection
probability of about 0.78% under the Native assertion's count bounds.
The failure occurred on a reference answer, so it cannot be attributed to
Gemini. The original checker and both gate outcomes are retained.
[Gate receipt](artifacts/frontier-native-carbon-normal-pilot-gate-2026-12-07.json) ·
[Task 66 probability calculation](task66-sampling-diagnostic.md#exact-conditional-false-rejection-probability)

## Gemini 4 Carbon Hard saved-answer replay

Google completed the original Hard batch with all 143 answers under
`gemini-4-carbon`. GrayBench's frozen capture limit was 16,777,216 bytes.
Google returned 22,281,974 bytes in the inline result, leaving the original
ledger without a terminal capture. A separate bounded read of the same job
recovered the result and matched all 143 response keys to the registered
requests. It made zero new generation calls.

The pinned Native evaluator passed **97/143 (67.83%)** in the saved-answer
replay. The 115 responses with `STOP` yielded 97 passes and 18 test failures.
All 28 responses with `MAX_TOKENS` had empty final answer text and produced
candidate-format errors.
GrayBench requested high thinking and a 32,768-token output cap. The replay
keeps all 143 tasks in the denominator.

Linux executed the saved answers and Windows independently verified the
replay evidence. The original batch passed its opening reference checks
and remains unsealed. The replay is development evidence under the frozen
evaluator and carries a separate evidence record.
[Recovery and replay receipt](artifacts/frontier-native-carbon-hard-retrieved-replay-2026-12-07.json)

The new Gemini terminal-count check was also replayed on the exact retained
body identified in the receipt. Gemini reported 143 requests and 143
successful completions. The check matched those counts to all 143 inline
response rows using only the saved body.

Future inline campaigns can freeze smaller shards with
`--max-items-per-job` and a larger capture ceiling with
`--max-response-bytes`, up to 64 MiB. Both settings belong to the batch
protocol, so the original registration retains its original limit.

An offline registration verified three shards of 48, 48 and 47 with a
32 MiB capture ceiling per shard. All 143 request bodies and digests
matched the original, as did the evaluator and planned reference controls.
The environment receipt recorded a new observation timestamp. This check
created no provider jobs.
[Transport preflight receipt](artifacts/frontier-native-carbon-hard-transport-preflight-2026-12-07.json)

### Hard verdicts by Gemini finish reason

All three Hard batches sent the same 143 user prompts and used the same
Native evaluator configuration. Google reported 32,765–32,771 thought tokens
for the 28 responses that reached the cap. Astra or Fable passed 20 of
these tasks, and both passed 11. [Google's usage fields](https://aistudio.google.com/api-reference/generate-content)

| Gemini finish reason | Tasks | Astra passes | Fable passes | Gemini replay passes |
| --- | ---: | ---: | ---: | ---: |
| `STOP` | 115 | 87 | 94 | 97 |
| `MAX_TOKENS` | 28 | 14 | 17 | 0 |
| Full roster | 143 | 101 | 111 | 97 |

The 115-task subset is determined by Gemini's finish reason. The reported
scores use the full roster. This diagnostic made zero model requests.
[Matched outcomes and token usage ranges](artifacts/frontier-native-hard-token-cap-diagnostic-2026-12-07.json)

The version 2 response audit used the provider's reported thought-token
counts to identify all 28 capped replies as reasoning-only. The earlier
audit identified their final text as empty. Windows and Linux reproduced
the updated classification from the same 143 archived responses. The
saved verdicts keep their original score and denominator.
[Archived response audit replay](artifacts/carbon-hard-reasoning-count-audit-2026-12-08.json)

#### Sensitivity to the 28 empty answers at the cap

The saved verdicts put Carbon at 97 passes, Astra at 101, and Fable at 111.
Holding every other verdict fixed, Carbon would need five of its 28 empty
answers to pass to exceed Astra, and 15 to exceed Fable. The resulting
arithmetic range is 97–125 passes out of 143 (67.83–87.41%). The upper end
assumes all 28 would pass. The two archived views agree on all three
observed totals. This calculation made zero new model requests.
[Finish-reason counts](artifacts/frontier-native-hard-token-cap-diagnostic-2026-12-07.json) ·
[Paired verdicts](artifacts/frontier-native-paired-sensitivity-2026-12-07.json)

A December 2026 Qiskit-to-CUDA-Q translation study observed a similar
output-budget failure mode. In its 2,048-token condition, 186 of 188 empty
turns used the full token allowance. Its conclusion about the effect of a
stopping rule changed when the authors raised the limit and tracked
truncation. Carbon's score remains the full-roster result for its registered
budget. Measuring the effect of the budget on GrayBench would require a
separately registered run on the same roster, with the cap as the changed
generation setting. [Appel, Section 5.2](https://arxiv.org/html/2612.04403v1#S5.SS2)

## Matched-task score differences

This exploratory analysis compares the same 143 public task families per
suite. The archived requests match on prompt text and the verdicts share
a Native evaluator. Each model contributed one saved answer per task.
The intervals resample task families in pairs. They describe variability
across these families conditional on the saved answers. The intervals
are unadjusted for multiple comparisons.

| Suite | First model | Second model | First-only / second-only passes | Difference in percentage points | 95% bootstrap interval |
| --- | --- | --- | ---: | ---: | ---: |
| Normal | Claude Fable 5.2 | GPT-6.2 Astra | 9 / 0 | +6.29 | [+2.80, +10.49] |
| Hard | Claude Fable 5.2 | GPT-6.2 Astra | 17 / 7 | +6.99 | [+0.70, +13.29] |
| Hard | Claude Fable 5.2 | Gemini 4 Carbon | 21 / 7 | +9.79 | [+2.80, +16.78] |
| Hard | GPT-6.2 Astra | Gemini 4 Carbon | 14 / 10 | +2.80 | [-3.50, +9.79] |

Both Gemini Hard rows use the saved-answer replay, with all 143 tasks
included. Linux reproduced the four Windows estimates from the paired
task rows. The calculation used zero API calls.
[Paired task rows and calculation receipt](artifacts/frontier-native-paired-sensitivity-2026-12-07.json)

### Exact paired sensitivity check

Linux and Windows reconstructed the discordant counts from the saved
task verdicts. A two-sided exact McNemar calculation and a Holm
adjustment over all four contrasts gave the following results.

| Suite | Contrast | Exact p | Holm-adjusted p |
| --- | --- | ---: | ---: |
| Normal | Fable vs Astra | 0.00391 | 0.01563 |
| Hard | Fable vs Astra | 0.06391 | 0.12783 |
| Hard | Fable vs Carbon | 0.01254 | 0.03762 |
| Hard | Astra vs Carbon | 0.54126 | 0.54126 |

The analysis treats each suite separately and uses one binary verdict
per model and task. It assumes independent, exchangeable discordance
directions within each test under the null. The saved public cohort
does not establish that assumption. This is a post hoc sensitivity
check, and the Carbon comparison includes the 28 empty answers
at its output cap. The observed scores and effect sizes retain their
original denominators and conditions.
[Exact paired evidence](artifacts/frontier-native-exact-sensitivity-2026-12-07.json) ·
[Statistical method](exact-binary-comparisons.md)


### Statistical sensitivity to fence selection

We extended the same selection comparison to Carbon's 143 saved Hard
answers. The alternate rule selected identically compiled code for all
115 nonempty answers and rejected the same 28 empty final answers.
Across 715 answers from the three models, 684 compiled identically, 28
were rejected by both rules, and the three Fable Hard selections
described above were the only other changes.

Linux and Windows reconstructed the original four paired results,
then repeated the same exact McNemar tests and Holm adjustment with
the alternate fence selection.

| Suite | Contrast | Frozen difference in pp | Alternate difference in pp | Frozen adjusted p | Alternate adjusted p |
| --- | --- | ---: | ---: | ---: | ---: |
| Normal | Fable vs Astra | +6.29 | +6.29 | 0.01563 | 0.01172 |
| Hard | Fable vs Astra | +6.99 | +8.39 | 0.12783 | 0.04531 |
| Hard | Fable vs Carbon | +9.79 | +11.19 | 0.03762 | 0.00998 |
| Hard | Astra vs Carbon | +2.80 | +2.80 | 0.54126 | 0.54126 |

The two additional Fable passes moved its Hard contrast with Astra
across 0.05 after adjustment. The Normal raw p-value stayed the same.
Its adjusted value changed because Holm uses the full family of
four comparisons. The sensitivity applies to these saved answers
and depends on the paired test assumptions above. The results
continue to use their original frozen conditions.
[Matched parser and statistics evidence](artifacts/frontier-native-parser-statistical-sensitivity-2026-12-08.json)

## Historical batch token use

These list-rate estimates apply the published batch prices to provider
usage records for the 143-answer Native runs. Output includes recorded
reasoning tokens. Amounts are before account discounts, credits, and taxes.
[OpenAI prices](https://developers.openai.com/api/docs/pricing) ·
[Anthropic prices](https://platform.claude.com/docs/en/about-claude/pricing#batch-processing) ·
[Gemini prices](https://aistudio.google.com/docs/pricing#gemini-4-carbon)

| Model | Suite | Input tokens | Output tokens | Estimated batch charge |
| --- | --- | ---: | ---: | ---: |
| GPT-6.2 Astra | Normal | 12,063 | 51,067 | $1.07 |
| Claude Fable 5.2 | Normal | 19,914 | 120,503 | $2.49 |
| GPT-6.2 Astra | Hard | 9,051 | 63,223 | $1.30 |
| Claude Fable 5.2 | Hard | 13,644 | 184,001 | $3.73 |
| Gemini 4 Carbon | Hard | 12,878 | 2,484,980 | $24.88 |

Linux independently checked the Windows totals against the retained batch
records. This analysis used zero new provider requests.
[Usage evidence](artifacts/frontier-native-batch-usage-estimates-2026-12-07.json)
