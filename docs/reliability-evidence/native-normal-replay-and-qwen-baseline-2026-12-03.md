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
