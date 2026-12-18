# Mistral-Small-3.2-24B-Qiskit against IBM's published scores, 2026-12-17

This is a **development comparison**, not an admitted score. It checks
whether GrayBench reproduces IBM's published Qiskit HumanEval results for
`Qiskit/mistral-small-3.2-24b-qiskit`, and records every condition that
differs. No setting was chosen to move a score toward IBM's numbers.

## Published references

| Source | Normal | Hard |
| --- | ---: | ---: |
| [BF16 model card](https://huggingface.co/Qiskit/mistral-small-3.2-24b-qiskit) (posted 2026-02-03) | 47.02% (71/151) | 32.45% (49/151) |
| [GGUF model card](https://huggingface.co/Qiskit/mistral-small-3.2-24b-qiskit-GGUF) (Q4_K, posted 2026-02-10) | 37.75% (57/151) | 30.46% (46/151) |

The GGUF row is the matched reference: these runs used that exact Q4_K file.

## What IBM's numbers were measured on

IBM's scores predate more than 100 dataset commits in
[qiskit-human-eval](https://github.com/qiskit-community/qiskit-human-eval).
Fixes landed from 2026-02-16 onward (roughly 30 issue fixes, then canonical
solution repairs in August and prompt-contract repairs in October).

| Condition | IBM-era (Feb 2026) | GrayBench pin |
| --- | --- | --- |
| Normal dataset | `Qiskit/qiskit_humaneval@52ab52b36794` (2025-04-11) | `a0066805f7a1` (2026-09-01) |
| Hard dataset | `Qiskit/qiskit_humaneval_hard@f163138db431` (2025-09-02) | `315e167a479d` (2026-09-01) |
| Eval requirements | `qiskit==2.0.0` (repo commit `62e8f681`) | Qiskit 2.4.2 image |

Against the GrayBench pins, the IBM-era rows differ in prompt for 23 Normal and
11 Hard tasks, in tests for 138 and 135 tasks (mostly assertion messages), and
in entry point for 3 and 1. The newest upstream revisions
(`783ade4c` / `961b6d4b`, 2026-10-13) are later still and are not used here.

The public repository contains no generation or answer-extraction harness,
so IBM's extraction rule, decoding settings and runtime are unknown.
The model card says the model was *trained* with Qiskit 2.1; that is not an
evaluation specification.

## Generation

The model ran on Ollama 0.40.x with its built-in system prompt (19,264 chars,
identical to the BF16 `chat_template.jinja` default apart from whitespace),
the pinned task prompt as the sole user message, model-default temperature 0,
`num_ctx` 8192 and `num_predict` 1024. Every request carried the full
~4,450-token prompt. Three Hard answers reached the cap; all three were
repetition loops.

The 143 offline answers per suite came from GrayBench Native campaigns on a
RunPod A40. The 8 external-service answers per suite, and 31 answers
regenerated from IBM-era prompts, came from local Ollama with the same settings.

## Results

Each answer was extracted with GrayBench's extractor and run as
`program + test + check(entry_point)` in a fresh process, no network, 60 s.
The independent grader reproduces the GrayBench ledger outcomes on the pinned
revisions (Normal 68/143 with v7, Hard 39/143 with v8, Qiskit 2.4.2).

| Scoring condition | Normal | Hard |
| --- | ---: | ---: |
| GrayBench pin, offline 143, original campaign (v7) | 47.55% (68) | 26.57% (38) |
| GrayBench pin, offline 143, v8 re-judgment | 47.55% (68) | 27.27% (39) |
| GrayBench pin, all 151 (+8 live tasks, 1/8 each) | 45.70% (69) | 26.49% (40) |
| **IBM-era revision, all 151, Qiskit 2.0.0** | **41.72% (63)** | **25.83% (39)** |
| IBM-era revision, all 151, Qiskit 2.1.2 | 41.06% (62) | 25.83% (39) |
| IBM-era revision, all 151, Qiskit 2.4.2 | 42.38% (64) | 25.83% (39) |

IBM-era rows use v8 extraction for both suites; v7 differs by at most one
task. The 8 live tasks were judged on 2026-12-17 against `ibm_fez` and
`ibm_kingston`, not the backends available to IBM in February; `ibm_brisbane`
(Task 122) has since been retired.

Canonical solutions on the IBM-era revision pass 143/143 Hard and 135/143
Normal under Qiskit 2.0.0, so that environment faithfully runs IBM's tasks.

## Findings

- **Qiskit version is not the cause.** Hard scores 38/133 on unchanged-prompt
  tasks in all three environments.
- **The test revision is not the cause on Hard.** Unchanged-prompt Hard tasks
  score 38/133 on both old and current tests. On Normal the current tests pass
  one or two more answers.
- **IBM did not score Normal as a raw continuation.** `exact_prompt_suffix_v1`
  passes 0/143 because the model always rewrites the whole function in a fence.
- **Runtimes disagree under greedy decoding.** Regenerating six unchanged Hard
  tasks locally reproduced three RunPod answers byte for byte and changed the
  other three.

Against the matched GGUF reference, Normal is 6 tasks higher (+4.0 points) and
Hard is 7 tasks lower (−4.6 points). The binomial standard error at n = 151
is about 3.7 points. The gaps point in opposite directions, which a systematic
harness error would not produce, but repeat runs have not yet measured the
run-to-run spread, so the cause is not established.

## Extraction policy v8

`unique_entrypoint_fence_v8` accepts one empty trailing fence marker after a
closed Python fence, a pattern this model produced on 14 Hard answers. All v7
guards remain. It was added **after** inspecting these answers, so it is a
labeled formatting-sensitivity condition, not a correction to earlier runs.
It changes one Hard outcome (Task 86).

## Not established

- IBM's runtime, decoding parameters, token cap and extraction rule.
- Run-to-run variance; no repeat campaigns were made.
- Protected results in these runs; both Protected runs stopped on `unsupported`
  wire-codec judgments (Normal Task 101, a Hard task after 50 judgments) and are
  unscored. A later complete run on the Extended 151 track, including Protected,
  is in [mistral-extended-151-2026-12-17.md](mistral-extended-151-2026-12-17.md).

## Artifacts

[Per-task outcomes](artifacts/ibm-mistral-qiskit-comparison-2026-12-17/results.json)
(SHA-256 `13beb19339639ba63ee6bc52bb9fff2b36ccc2ca0d6e4d55a8dd80c2a1df28ed`)
lists every task's verdict per environment, revision and extraction policy.
Ledgers, raw answers and credentials are retained outside the repository.
