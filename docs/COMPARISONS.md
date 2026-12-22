# GrayBench results and published comparisons

The current GrayBench results use the Python 3.12 evaluator. A standard
offline suite covers 143 tasks. The denominator counts answers, including
multiple samples per task where recorded. The run receipts identify the
prompt, model revision, decoding settings, extractor, and evaluator.

[Machine-readable development results](reliability-evidence/artifacts/development-score-index-2026-12-08.json)
records planned, returned, judged, and passing answers separately.
Each row identifies its track, suite, run condition, evidence, and status.
Partial replays report the observed fraction with the original planned
denominator visible. Held runs and registrations without a verified
result have empty score fields. All rows are development evidence.

The [index builder](reliability-evidence/build_development_score_index.py)
recomputes the counts from the public receipts. It normalizes file line
endings to LF before hashing them so Windows and Linux checkouts agree.
From the repository root, verify the checked-in index with Python 3.12.

```sh
python docs/reliability-evidence/build_development_score_index.py docs/reliability-evidence/artifacts/development-score-index-2026-12-08.json --check
```

## Result corrections

Report a suspected scoring defect with the source receipt, affected
protocol and task IDs, and a reproducer. Keep the original run archive
and receipt available. Record the disposition in the
[correction catalog](reliability-evidence/artifacts/development-score-corrections.json).

The index binds each notice to the receipt's hash and the full model
roster for the affected condition. A held notice explains an unscored
run. A withdrawal removes its affected scores from the current results.
A supersession links a complete, matched-roster replacement and
preserves the original rows in `historical_results`. The catalog
currently records six notices covering seven held rows.

For a supersession, reproduce and verify the correction on the full
affected cohort before entering the replacement. For a saved-answer
correction, verify the original requests, task IDs, and returned answers
through the frozen replay plan. Regenerate the index and update the
affected comparison table together. [Saved-answer verification](reliability-evidence/saved-answer-judging.md)

## GrayBench development results

| Model | Native Normal | Native Hard | Evidence |
| --- | ---: | ---: | --- |
| GPT‑6.2 Astra | 122/143 (85.31%) | 101/143 (70.63%) | [Frontier batches](reliability-evidence/frontier-native-batch-2026-12-07.md#gpt-62-astra-normal) |
| Claude Fable 5.2 | 131/143 (91.61%) | 111/143 (77.62%) | [Frontier batches](reliability-evidence/frontier-native-batch-2026-12-07.md#claude-fable-52) |
| Gemini 4 Carbon | [Held after pilot control failure](reliability-evidence/frontier-native-batch-2026-12-07.md#gemini-4-carbon-normal-pilot) | 97/143 (67.83%), saved-answer replay | [Recovery and finish reasons](reliability-evidence/frontier-native-batch-2026-12-07.md#gemini-4-carbon-hard-saved-answer-replay) |
| GPT‑4o mini, 2024-07-18 | Separate saved-answer investigation | 45/429 (10.49%) | [Hard paired run](#native-hard-paired-development-results) · [Normal archive](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#saved-native-normal-answers) |
| Gemini 3.8 Flash | Separate saved-answer investigation | 282/429 (65.73%) | [Hard paired run](#native-hard-paired-development-results) · [Normal archive](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#saved-native-normal-answers) |
| IBM Qwen2.5-Coder-14B-Qiskit Q4_K_M | 59/143 (41.26%) | 35/143 (24.48%) | [Pinned local checkpoint and IBM comparison](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#ibm-qwen25-coder-14b-qiskit-q4_k_m) |

The pinned Qwen checkpoint also passed 1/7 tasks in each Protected pilot.
Those pilots use the Protected public contracts and their own evaluator.
[Protected pilot controls](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#protected-qwen-pilot-after-the-judge-fixes)

The full Qwen **Protected Hard** saved-answer replay passed **22/143
(15.38%)** using the revised Protected judge. Windows independently
verified the Linux replay, which made zero model calls.
[Protected Hard replay](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#verified-qwen-protected-hard-replay)

The full Qwen **Protected Normal** saved-answer replay passed **44/143
(30.77%)**. The revised return-required judge scored all 143 answers,
with 28 test failures and 71 candidate errors. Linux matched all 286
reference controls and Windows verified the replay. The replay used zero
new model calls.
[Protected Normal replay](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#complete-qwen-protected-normal-score)

## Protected frontier pilots and registration

| Model | Protected Normal pilot | Protected Hard pilot |
| --- | ---: | ---: |
| GPT-6.2 Astra | 6/6 | 6/6 |
| Claude Fable 5.2 | 5/6 | 5/6 |
| Gemini 4 Carbon | 4/6 | 4/6 |

These pilots used the same six task IDs per suite across all three models.
Every pilot request matched its counterpart in the registered full suite.
All 144 opening and closing controls passed, and Windows reproduced all
six sealed reports. The scores describe the six-task pilots.
[Protected pilot method and results](reliability-evidence/frontier-protected-pilot-2026-12-07.md)

Gemini 4 Carbon, GPT-6.2 Astra, and Claude Fable 5.2 have local registrations
on the same 143 Protected public tasks per suite. The six registrations
freeze one answer per task, a common evaluator and extractor, and batch
shards of 48, 48, and 47. The Carbon-Astra comparison is committed before
dispatch. Windows reproduced all six request rosters and both pair plans.
The registration record predates opening reference checks and provider
submission. [Protected registration evidence](reliability-evidence/artifacts/frontier-protected-frozen-registrations-2026-12-07.json)

GPT-6.2 Astra passed **138/143 tasks (96.50%)** in the full Protected Normal
saved-answer replay. Linux executed the saved answers under the revised
Task 131 condition and Windows independently verified the verdict report.
The original batch remains unscored under its frozen setup.
[Complete Protected Normal replay](reliability-evidence/frontier-protected-pilot-2026-12-07.md#completed-astra-normal-replay)

In the later matched Protected Normal development comparison, GPT-6.2
Astra and Claude Fable 5.2 each passed **138/143 tasks (96.50%)** on the
same judge. They both passed 134 tasks, each passed four unique tasks,
and both missed one task. The paired comparison used saved Astra answers
and a fresh Fable batch. [Matched Protected Normal results](reliability-evidence/frontier-protected-pilot-2026-12-07.md#verified-astra-and-fable-protected-normal-comparison)

Claude Fable 5.2 passed **134/143 tasks (93.71%)** in the full Protected
Hard saved-answer replay after the graph codec gained support for the
four-control X gate. Linux and Windows verified the replay report, and
the original batch retains its scoring hold. The replay made zero model
requests. [Complete Protected Hard replay](reliability-evidence/frontier-protected-pilot-2026-12-07.md#fable-hard-scoring-hold-and-four-control-x-compatibility)

The later matched Protected Hard replay put GPT-6.2 Astra and Claude
Fable 5.2 at **134/143 (93.71%)** each. The corrected judge matched all
286 reference outcomes. Linux and Windows verified both full replays and
the original Astra batch retains its scoring hold. [Matched Protected Hard results](reliability-evidence/frontier-protected-pilot-2026-12-07.md#verified-astra-and-fable-protected-hard-comparison)

Replaying both fixed answer sets on the opposite judge confirmed that each
passed more often on its original track. The Protected judge held four
Native-origin responses as unsupported. [Cross-track diagnostic](reliability-evidence/frontier-protected-pilot-2026-12-07.md#verified-cross-track-results)

## Reproductions and published references

| Model and comparison population | Published Normal / Hard | GrayBench Normal / Hard | Evidence |
| --- | --- | --- | --- |
| IBM Qwen2.5-Coder-14B-Qiskit Q4_K_M, exact weights | 35.10% / 26.49% | 41.26% / 24.48%, fresh local generations | [Checkpoint and comparability limits](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#ibm-qwen25-coder-14b-qiskit-q4_k_m) |
| Gemini 3.6 Flash, published answers on 143 shared IDs per suite | 483/715 (67.55%) / 308/715 (43.08%) | 460/715 (64.34%) / 361/715 (50.49%) using saved answers. Fresh generations scored 542/715 (75.80%) / 440/715 (61.54%). | [Prompt, SDK and dependency audit](reliability-evidence/published-qhe-replication-2026-12-01.md#gemini-36-flash) |
| Gemma 3 4B IT, published answers on 143 shared IDs per suite | 492/715 (68.81%) / 1/715 (0.14%) | 72/715 (10.07%) / 0/715 using saved answers. Fresh generations scored 79/715 (11.05%) / 9/715 (1.26%). | [Normal replay](reliability-evidence/published-qhe-replication-2026-12-01.md#completed-gemma-normal-follow-up) · [Hard replay](reliability-evidence/published-qhe-replication-2026-12-01.md#completed-gemma-hard-follow-up) |
| Claude Fable 5.1, saved answers with matching prompts and entry points | 494/635 (77.80%) / 409/665 (61.50%) | 539/635 (84.88%) / 438/665 (65.86%), same saved answers | [Normal replay](reliability-evidence/published-qhe-replication-2026-12-01.md#claude-fable-51-on-matched-normal-tasks) · [Hard replay](reliability-evidence/published-qhe-replication-2026-12-01.md#claude-fable-51-on-matched-hard-tasks) |
| Claude Haiku 4.5, published zero-shot Normal and GrayBench offline Normal | 75/151 (49.7%) / — | 56/143 (39.16%) with the unique-entry-point rule / — | [Parser and roster audit](reliability-evidence/published-qhe-replication-2026-12-01.md#gemma-haiku-and-gpt-oss) |
| GPT-OSS 20B, IBM paper and GrayBench offline runs | 27.15% / 15.89% | 57/143 (39.86%) / 37/143 (25.87%), fresh local generations | [Published greedy condition](reliability-evidence/external-baseline-comparability.md#ibms-quantum-verifiable-rewards-study) · [Prompt and runtime differences](reliability-evidence/published-qhe-replication-2026-12-01.md#gemma-haiku-and-gpt-oss) |

In a separate check of the published Gemini 3.6 Flash Hard answers,
masking IBM Runtime reproduced the published import errors on **43 saved
answers** that passed with the dependency available. The replay held the
answer bytes, extractor and pinned Native tests fixed.
[Paired dependency replay](reliability-evidence/published-baseline-audit.md#changing-only-ibm-runtime-availability)

The full saved-answer replay with the released Hard tests and both
dependency omissions passed **313/715 (43.78%)**, compared with the
paper's **308/715 (43.08%)** on those same task IDs. Shared globals and
the supported separate-globals setting agreed on all 715 outcomes.
All five differences from the paper came from Task 125.
[Full-roster replay](reliability-evidence/published-baseline-audit.md#completed-full-roster-replay)

In the same release, all 75 archived Hard answers for Task 125 were
recorded as nonpasses. Forty-six answers across 12 models showed the
same missing-function error. All 46 defined the requested function and
passed the single-task sandbox replay with the released checker.
[Cross-model Task 125 audit](reliability-evidence/published-baseline-audit.md#task-125-across-the-released-model-roster)

The [published baseline registry](reliability-evidence/external-baseline-comparability.md)
records more published models, including results filtered to the offline
task IDs where per-task labels were available. Shared IDs can still have
different prompt or test bytes.

The six-task Adaptive Minds Native Hard pilot passed **0/6** with
Qwen2.5-7B-Instruct and **2/6** with the Quantum v1 specialist. The paper's
published Hard scores are **10.6%** and **15.2%** on 151 tasks. The pilot
establishes the local paired setup before the complete 143-task offline
comparison. [Settings, pilot, and published scorer limits](reliability-evidence/external-baseline-comparability.md#adaptive-minds-leaderboard-entries)

The two earlier GrayBench Qwen 2.5 runs each passed 38/143 of the current
offline Hard task IDs. The current run passed 35/143 and disagreed on 23
individual verdicts despite the similar totals.
[February matched-ID comparison](reliability-evidence/native-normal-replay-and-qwen-baseline-2026-12-03.md#comparison-with-the-february-graybench-hard-runs)

The [Marqov and Polystacks audit](reliability-evidence/external-baseline-comparability.md#marqov-and-polystacks)
adds 16 published model rows, archived unit-test results, and an isolated
reproduction of the runner's uncalled test function.
In a paired replay of 143 archived Claude Opus 4.7 answers, the original
template passed all 143 in the pinned runtime. Invoking the checker
passed 14. The study also records the checker outcomes for 143 published
reference programs and 75 answers from the other archives.
[Completed replay](reliability-evidence/external-baseline-comparability.md#completed-replay)

GrayBench reproduced all **199 published QTestBench solution labels**
across ten matched Native Normal tasks. The two checker versions agreed
on every outcome, including 119 passes.
[QTestBench replay](reliability-evidence/external-baseline-comparability.md#qtestbench-test-quality-and-released-solutions)

[Additional primary-study and leaderboard results](reliability-evidence/external-baseline-comparability.md#additional-evaluations-of-qiskit-humaneval)
cover retrieval, test-feedback repair, open-weight answer selection, and
vision-language fine-tuning. The records retain each study's generation
budget, task population, and unresolved run details.

Linux and Windows also recomputed seven TU Delft Quantum Vibecoding
Standard runs from the published records. A paired Normal replay of
254 archived answers found that switching from the study checker to the
pinned GrayBench checker added one pass per model, both on Task 71.
The study checker run in GrayBench already yielded 92/127 passes for
Claude Opus 4.6 and 90/127 for Gemini 3 Flash Preview, compared with
87/127 and 86/127 in the published labels on those same tasks.
[Study totals and alignment](reliability-evidence/published-baseline-audit.md#all-released-runs-and-checker-alignment) · [Completed paired replay](reliability-evidence/published-baseline-audit.md#completed-paired-replay)

## Current IBM model table

| Model | QHE normal (%) | QHE hard (%) |
|---|---:|---:|
| mistral-small-3.2-24b-qiskit | 47.02 | 32.45 |
| mistral-small-3.2-24b-qiskit-GGUF (Q4_K) | 37.75 | 30.46 |
| Qwen2.5-Coder-14B-Qiskit | 49.01 | 25.17 |
| granite-3.3-8b-qiskit | 27.15 | 14.57 |
| granite-3.2-8b-qiskit | 24.50 | 9.93 |

[IBM's official table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models) states these models used their respective system prompts. Matching model weights alone is insufficient: dataset revision, prompt template, runtime, decoding, token cap and task coverage must also match. IBM's table labels Qiskit versions used for **training**; do not misrepresent those as complete evaluation-environment specifications.

The GGUF row comes from the [GGUF model card](https://huggingface.co/Qiskit/mistral-small-3.2-24b-qiskit-GGUF). Both Mistral rows were posted in February 2026, before the upstream dataset fixes that began on 2026-02-16, so they were measured on older task revisions than GrayBench pins (Normal `52ab52b36794`, Hard `f163138db431`). The [Mistral comparison](reliability-evidence/ibm-mistral-qiskit-comparison-2026-12-17.md) replays the GGUF model on both revisions.

## Original paper: a different dataset size

| Model | QHE normal pass@1 (%) |
|---|---:|
| CodeLlama-34b-Python-hf | 26.73 |
| deepseek-coder-33b-base | 39.60 |
| starcoder2-15b | 37.62 |
| codegemma-7b | 24.75 |
| granite-8b-code-base | 28.71 |
| granite-8b-code-qk | 46.53 |

[The original QHE paper, v1](https://arxiv.org/html/2406.14712v1) reports greedy decoding on **101 tasks**. Comparing those percentages directly against the current 151-task suite, or a credential-free subset, is invalid. This is one concrete explanation for apparently conflicting benchmark numbers.

The paper's printed BB84 example for task 63 expects `"11"`; the currently
pinned normal and hard records expect `"1"`. The latter records also fail their
own canonical solution in 39 of 40 independent protected replays. This is a
specific task-level warning against treating a shared task ID as a frozen test,
not evidence that either historical score can be repaired by changing the
expected string. See the [paper's example](https://arxiv.org/pdf/2406.14712)
and [local protected repeat](reliability-evidence/reference-scan-77f29ff.md).

## QSpark: mixed 101-task and 151-task figures

The [QSpark paper](https://arxiv.org/pdf/2507.12642) reports QHE pass@1 under
greedy decoding for its ORPO model as 56.29% (85/151) and GRPO model as 49.00%
(74/151). It explicitly says its evaluation used 151 public tasks and a custom
script because the original evaluator was unavailable. The paper's same table
copies the older baseline percentages, including Granite-8B-Code-QK's 46.53%,
from the original **101-task** paper. Its difficulty table likewise places
78/68/5-task results beside older 54/45/2-task results. Therefore the table's
cross-model percentage differences do not identify a controlled model effect.

QSpark reports that even its canonical references passed only 134/151 under its
runtime (69/78 basic, 63/68 intermediate, 2/5 advanced), and notes version
sensitivity. Our pinned normal and hard files each contain 151 tasks, but their
recorded difficulty labels are 79 basic, 67 intermediate and 5 difficult.
The currently pinned normal file is SHA-256
`1fb8d49195a08c023cc93b489b5d2ae0c2118047a5306f6fd374e3b4e95a94e6`;
the hard file is SHA-256
`3809e1faa0d9bd3b2a366f2c25b36084705602d91318f30acffbd7e0b76df8c9`.
We have not established that QSpark used either exact file or a matching runtime,
request format and scoring path. Its 134/151 reference count cannot be directly
compared to our protected bridge's pass/unsupported/failure partition.

At [public QSPARK commit 48295f8](https://github.com/TMUDeV/QSPARK/blob/48295f8dfd38007b171fe038bde8ce570f7e4833/qiskit_benchmark_evaluation.py),
the named evaluation script reads saved completions, looks for a top-level
`QuantumCircuit`, and reports compile rate, simulation rate, fidelity and depth.
It does not invoke each QHE task's unit test or compute the paper's pass@1 table.
That inspected script cannot by itself reproduce the paper's percentages; this
does not establish that the authors did not use another script for those figures.

## SC25 poster on Qiskit instruction tuning

Chen, Zhang, and Guan report these pass@1 results in Table 1 of their
SC25 poster summary. Their poster describes a 151-task Qiskit HumanEval
benchmark. The illustrated Qwen prompts share imports, a function header,
and a docstring. [Proceedings entry](https://sc25.supercomputing.org/proceedings/posters/poster_pages/post260.html) ·
[Table 1 and example](https://sc25.supercomputing.org/proceedings/posters/poster_files/post260s2-file3.pdf#page=2) ·
[Dataset description](https://sc25.supercomputing.org/proceedings/posters/poster_files/post260s2-file2.pdf)

| Model as reported | Qiskit HumanEval pass@1 |
| --- | ---: |
| Qwen2.5-Math-7B | 15% |
| qiskit-Qwen2.5-Math-7B | 23% |
| AutoCoder_QW_7B | 11% |
| qiskit-AutoCoder_QW_7B | 18% |

The source gives one Qiskit HumanEval column. The suite label, dataset
revision, exact evaluated task IDs, decoding settings, test runtime, and
per-task outcomes remain unresolved. Both base checkpoints have public
releases. The poster leaves the exact revisions and the study-specific
fine-tuned weights unresolved. [Qwen base checkpoint](https://huggingface.co/Qwen/Qwen2.5-Math-7B) ·
[AutoCoder base checkpoint](https://huggingface.co/Bin12345/AutoCoder_QW_7B)

## Historical September archive replay

Linux regraded 1,001 saved answers from the original GrayBench runs.
Windows verified the frozen evidence. The comparison lists eight archive
conditions across Normal and Hard, shows the original and replay pass
counts, and marks held verdicts. A paired Hard replay measures the effect
of separating candidate and checker globals.
[September results and namespace audit](reliability-evidence/v2-pilot-rejudging.md#all-september-archive-verdicts)

## Historical GrayBench Kimi run

The repository's `docs/reliability-evidence/artifacts/kimiK25/e86b3315_*` export reports 58/151 passes (38.41%) on the hard suite. Its 34 empty completions all have `finish_reason="length"`. Its configuration records a 4,096-token cap and nominal temperature 0/top-p 1, whereas the adapter's Kimi K2.5 request uses temperature 1/top-p .95. This discrepancy prevents the stored run configuration alone from reproducing the generation settings. The old runner also retried empty completions and retained only the final attempt's accounting.

These are observations from the stored run and source code. They do not establish what its score would be with another cap or runtime, or justify retroactively treating reasoning text as a final answer. New Moonshot calls are excluded from the user's current scope.

The historical export has ten prompts that differ from the current dataset. Restricting the direct comparison to the 133 unchanged, offline-eligible prompts gives **54/133 (40.60%)** both under the stored old outcomes and under final saved-answer rescoring. Task 9 changes from pass to assertion failure; task 71 changes from assertion failure to pass. Reused task IDs must not conceal changed questions. The broader 143-answer replay is retained only as a diagnostic; its 54 passes are not a matched-prompt benchmark score. Rescoring changes extraction, runtime and tests together and does not isolate a single cause. No new Moonshot calls were made.

## Additional published API-model references

[ScienceOne-AI's ScienceEval repository](https://github.com/ScienceOne-AI/ScienceEval) reports Qiskit HumanEval results of 52.98% for Gemini 2.5 Pro and 47.02% for OpenAI o3 High. Its documented QHE command uses temperature 0.6, top-p 0.95 and presence penalty 1.0. Those settings differ from this shared-prompt protocol; these are additional published comparisons, not matched replications. They do not provide a GPT-4o mini or Gemini 3.6 Flash score to compare directly. Its [QHE runner](https://github.com/ScienceOne-AI/ScienceEval/blob/main/benchmarks/Qiskit_HumanEval/run.py) additionally supplies a code-only instruction, strips import/function-definition lines and triple-quoted strings, and can retry empty completions up to ten times. We do not adopt these transformations merely to match its scores.


Direct comparison of ScienceEval's committed dataset at `f90e004468a1b18fcb71f4d5200f5accf057e723` with our pinned normal dataset finds 23 different prompts, 19 different references and three different entry points. Although 138 test ASTs differ, most differences are assertion messages; 22 still differ after ignoring those messages. Task 104 changes from choosing the lowest-complexity backend to the highest; tasks 84 and 86 change from pulse exercises to different circuit/transpiler tasks. Identical dataset size and reused task IDs therefore do not establish identical questions. See the [exact dataset revision](https://github.com/ScienceOne-AI/ScienceEval/blob/f90e004468a1b18fcb71f4d5200f5accf057e723/benchmarks/Qiskit_HumanEval/Qhumaneval.jsonl). This comparison identifies the committed file, not proof of the precise dataset used for every published table row.

## Comparison plan

1. Freeze a Docker image, reference preflight, task IDs and generation protocol before any paid evaluation.
2. Smoke-test the selected exact OpenAI snapshot and Google model for transport/account compatibility, without publishing the tiny sample as a benchmark score.
3. Run both suites on the same validated tasks, preserve every attempt, and show coverage, failures, truncations and uncertainty.
4. Reproduce at least one published open-weight Qiskit model only if its exact weights, chat template and evaluation setup are available. Keep native-template reproduction separate from a shared-prompt comparison.
5. Attribute disagreements to a verified setting or report them as unresolved. Never change tests merely to make percentages agree.

Sources accessed 2026-09-13. A broad HumanEval score advertised on a model card is a different benchmark from Qiskit HumanEval and is not a valid QHE reference.

## Reproducibility recheck, 2026-09-19

The [IBM table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models)
still reports the four normal/hard pairs above and model-specific system prompts.
Its installation examples are not complete benchmark run manifests. In particular,
the Mistral model listing describes Qiskit 2.1 training while the table names 2.2;
neither establishes the precise evaluator dependency lock.

Pinned primary model cards inspected:

- [Mistral, revision 0c541958](https://huggingface.co/Qiskit/mistral-small-3.2-24b-qiskit/blob/0c541958022de04bd7c200b14a4b7a58977ae751/README.md).
- [Qwen, revision 9dbc517d](https://huggingface.co/Qiskit/Qwen2.5-Coder-14B-Qiskit/blob/9dbc517d40b6baa7c20bfa0d7ca1a988c99fba2a/README.md).

Their inference examples use a 512-token generation cap. This is not evidence that
the published evaluation used that cap. Exact dataset revisions, evaluation
dependency locks, decoding settings and per-task outputs remain unverified for
these table rows. Native-template replication and shared-prompt comparison remain
separate experiments; no local score has been certified against either reference.

## Native Hard paired development results

The comparison graded three answers for each of the same 143 offline tasks.
Both models used the same public prompts, extractor and Qiskit 2.4.2 image,
with provider defaults and no system prompt. Both sets of before and after
reference checks passed. The scores count all 429 returned answers for each
model.

| Model | Pass | Test fail | Candidate error | Timeout | Pass@1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gpt-4o-mini-2024-07-18` | 45 | 84 | 298 | 2 | 10.5% |
| `gemini-3.8-flash` | 282 | 110 | 37 | 0 | 65.7% |

All 429 Gemini responses reported the model as `gemini-3.8-flash`.
Google's model metadata separately reported `models/gemini-3.8-flash` and
`version: "3.0"` before and after each of the two batch shards. All 429
OpenAI responses and all four OpenAI metadata captures reported
`gpt-4o-mini-2024-07-18`. Linux and Windows independently replayed the
sealed ledgers with the recorded analysis source, reproduced the
282/429 and 45/429 verdict totals, and emitted byte-identical evidence.
These identifiers come from the providers. The archives establish the
observed labels and version field, with no independent weights attestation.
[Archived provider identity receipt](reliability-evidence/artifacts/native-hard-paired-provider-model-evidence-2026-12-08.json)

The saved evidence records four extraction failures for GPT-4o mini and ten
for Gemini. GPT-4o mini recorded 211 import errors during candidate execution.
Of those, 122 tried to import `Aer` from `qiskit` and 20 referenced
`qiskit.providers.aer`. Both routes were removed in Qiskit 1.0. A separate
import probe in the exact image confirmed that Aer 0.17.0 is installed and
available from `qiskit_aer`. [Qiskit 1.0 release notes](https://quantum.cloud.ibm.com/docs/en/api/qiskit/release-notes/1.0)

The local paired report has SHA-256
`a99b0391cad76696e1ebe96385561cacf0977acc1fc50e3a4867a0f9c0439412`.
This measures performance with the pinned runtime and the upstream prompts.
The audit read the archived verdicts and ran an authored import probe. It made zero provider requests.

Windows and Linux reproduced the **55.24 percentage-point** lead for Gemini
from the registered comparison and both saved replay summaries. Gemini
passed more answers on 93 tasks, GPT-4o mini on two, and they tied on 48.
Resampling the 143 paired task families with the saved answers gave a 95%
interval of **47.32 to 62.94 percentage points**. The interval describes
variation across task families conditional on the saved answers. Independence
of the three batch answers per task was unverified, so the report withholds a
separate interval for variation from repeated generation on that fixed roster.

If every one of GPT-4o mini's 211 archived import errors counted as a pass
and all other verdicts stayed fixed, its total would be 256/429 (59.67%),
still 26 passes below Gemini. This upper bound uses the recorded error
categories and assumes every affected answer would pass. The recomputation
executed no candidates and made zero provider requests.
[Paired archive verification and import-error bound](reliability-evidence/artifacts/native-hard-matched-paired-uncertainty-2026-12-08.json)
