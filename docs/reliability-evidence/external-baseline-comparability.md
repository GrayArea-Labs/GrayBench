# Published Qiskit HumanEval baselines and comparability

The [published baseline audit](published-baseline-audit.md) checks these sources
against a frozen GrayBench plan and records undisclosed conditions explicitly.

The [2024 Qiskit HumanEval paper](https://arxiv.org/pdf/2406.14712)
reports pass@1 under greedy decoding on **101 tasks**. Its table III partitions
that set into 54 basic, 45 intermediate and 2 difficult tasks. The paper's
table II reports these Qiskit HumanEval results:

| Model named in the paper | QHE pass@1 on its 101 tasks |
| --- | ---: |
| CodeLlama-34B-Python-HF | 26.73% |
| DeepSeek-Coder-33B-Base | 39.60% |
| StarCoder2-15B | 37.62% |
| CodeGemma-7B | 24.75% |
| Granite-8B-Code-Base | 28.71% |
| Granite-8B-Code-QK | 46.53% |

These are historical **paper results**, not GrayBench runs. In particular,
the paper does not report GPT-4o mini, Gemini 2.5 Flash, or Gemini 3.8 Flash.
The [current upstream repository](https://github.com/qiskit-community/qiskit-human-eval)
describes **151 problems** and two prompt versions: normal includes imports
and the function header, while hard supplies only the problem statement and
requires the function. GrayBench's pinned 151-task normal and hard suites
therefore have different denominators and potentially different prompt and
test bytes from the 101-task paper experiment. Its frozen Python 3.12 / Qiskit
2.4.2 environment is also not established as the paper's execution environment.

An apparent difference between a GrayBench percentage and one of these paper
percentages is **not evidence of a judging defect or model improvement** without
a matched task set, prompts, tests, model artifact, decoding configuration,
answer extraction rule, and dependency versions. The paper's greedy setting
also must not be inferred from a provider default when a hosted API cannot
confirm effective sampling controls. A reproduction should first recover the
exact 101 task IDs and experimental protocol, then run the same model artifact
under that historical condition. A current 151-task normal or hard result
should be labeled as a separate condition even if the model name matches.

The two-answer [hosted integration checks](hosted-generation-conformance-2026-09-27.md)
are development diagnostics and cannot be compared with these baselines.
GrayBench currently has no admitted, complete cohort score.

## IBM's later normal and hard reference table

[IBM's Qiskit Code Assistant documentation](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models)
(rechecked 2026-11-28) reports both Qiskit HumanEval percentages for these named
models:

| IBM-listed model | Normal | Hard |
| --- | ---: | ---: |
| mistral-small-3.2-24b-qiskit | 47.02% | 32.45% |
| Qwen2.5-Coder-14B-Qiskit | 49.01% | 25.17% |
| granite-3.3-8b-qiskit | 27.15% | 14.57% |
| granite-3.2-8b-qiskit | 24.50% | 9.93% |
| granite-8b-qiskit-rc-0.10 | 38.41% | 15.89% |
| granite-8b-qiskit | 44.37% | 17.88% |

IBM describes these datasets as approximately 150 tests and explicitly says
**each model was evaluated with its own Hugging Face system prompt**. The table
does not identify the exact dataset commit, evaluator image, per-task results,
or full decoding configuration. Those model-specific prompts are part of IBM's
reported condition and differ from GrayBench's no-system-prompt development
checks. These figures are useful external reference points for a future matched
reproduction, not expected values for a GrayBench run with other models or a
different prompt protocol. An output-only match in percentage would not verify
that the same tasks passed.

### IBM's quantum-verifiable rewards study

Dupuis et al. report both suites under greedy decoding. The rightmost
column is the paper's Hard condition with the imports withheld. The
paper also reports a separate sampled experiment with 64 completions
per task, temperature 1, and top-p 1. The table below records only the
greedy condition. [Paper, Table 2](https://arxiv.org/html/2508.20907v1#S4.T2)

| Model in the paper | Normal | Hard |
| --- | ---: | ---: |
| gpt-oss-20b | 27.15% | 15.89% |
| Mistral-Small-3.2-24B-Instruct-2506 | 32.45% | 12.58% |
| Qwen3-14B | 37.08% | 15.23% |
| Qwen2.5-Coder-14B-Instruct | 39.73% | 18.54% |
| Qwen3-Coder-30B-A3B-Instruct | 45.69% | 19.21% |
| Qwen3-Coder-480B-A35B-Instruct | 51.65% | 25.82% |
| Intern-S1 | 45.69% | 27.15% |
| Qwen2.5-Coder-14B-Qiskit-Instruct | 45.03% | 22.51% |
| Qwen2.5-Coder-14B-Qiskit-Instruct-SFT | 44.37% | 22.51% |
| Qwen2.5-Coder-14B-Qiskit-Instruct-DPO | 50.33% | 26.49% |
| Qwen2.5-Coder-14B-Qiskit-Instruct-SFT-GRPO | 46.35% | 26.49% |
| Qwen2.5-Coder-14B-Qiskit-Instruct-DPO-GRPO | 45.69% | 28.48% |

The Qiskit rows are the paper's training variants. Each needs a
checkpoint attestation before being matched to the model-card or GGUF
results elsewhere in this register. The paper cites the two benchmark
datasets and describes the prompt format. The exact dataset revisions,
roster and per-task judgments, extractor, model revisions, and evaluation
environment remain unresolved for Table 2. [Benchmark description and methods](https://arxiv.org/html/2508.20907v1#S4) · [Evaluation hardware and libraries](https://arxiv.org/html/2508.20907v1#A5)

The gpt-oss-20b row supplies a primary source for the published 27.15%
Normal and 15.89% Hard values already compared with GrayBench's 143-task
local runs. Qwen's public Qwen2.5-Coder-14B-Instruct weights identify
another model that can be exercised locally once an exact revision is
pinned. Its base instruction model and IBM's Qiskit-tuned Q4_K_M run
are distinct comparison conditions. [GrayBench comparison table](../COMPARISONS.md#reproductions-and-published-references) · [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct)

## ScienceEval's public 151-task condition

[ScienceEval's published table at commit `1683e498`](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-evaluation-results)
lists Qiskit HumanEval results including Gemini-2.5-Pro **52.98%**,
OpenAI-o3-High **47.02%**, and Qwen3-8B **23.18%**. These are ScienceEval
results, not GrayBench results. The table does not list GPT-4o mini or Gemini
2.5 Flash. Its [Qiskit HumanEval dataset](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/benchmarks/Qiskit_HumanEval/Qhumaneval.jsonl)
has 151 unique IDs 0–150 (SHA-256 of the downloaded JSONL:
`6e447d84713b4f0d335ceeb95bbbb4eaf809543ef9dbe7cb6463300d4841628d`).
Comparing decoded values of all six fields by `task_id` shows that **all 151
records exactly match** the upstream `0.1.0` JSON described below. Relative to
GrayBench's pinned current *normal* parquet, the dataset has 23 different
prompts, 19 different canonical solutions, 138 different test strings, 3
different entry points, and 1 different difficulty value; only 9 complete
records match. The hard suite has a different prompt format and no complete
record matches this dataset. This is a verified dataset-revision difference,
not merely a shared denominator.

ScienceEval's [runner](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/benchmarks/Qiskit_HumanEval/run.py)
adds an instruction to return only function code, extracts the last Python
fenced block, removes triple-quoted text, and discards lines beginning with
`import`, `from`, or `def` before passing a completion to `human-eval`.
Its [reproduction guidance](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-reproducing-evaluation-results)
sets temperature 0.6, top-p 0.95, and presence penalty 1.0 for its ScienceOne
base-model Qiskit run, with model-specific token caps. The
[Qiskit-specific README](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/benchmarks/Qiskit_HumanEval/README.md)
uses Python 3.12, but its [requirements](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/benchmarks/Qiskit_HumanEval/requirements.txt)
do not pin Qiskit or `human-eval`. No per-task outputs accompany that pinned
repository tree. Consequently the table is a useful historical reference, but
neither its score nor its per-task pass set can be treated as an exact control
for a current GrayBench normal or hard run. A matched reproduction would need
to freeze the old dataset, full request and extraction protocol, model
revision/endpoint, dependency environment, and raw generations.

## October 2026 quantum code generation study

Seefried et al. report both Qiskit HumanEval suites over 151 tasks and five
samples per task. Table 2 reports 64.0% Standard and 40.8% Hard pass@1 for
`gemini-3.6-flash`. Appendix A.1 describes an added Qiskit role and code-only
response instructions. The Qiskit HumanEval output-token limit is unspecified.
[Primary study, Table 2 and Appendix A](https://arxiv.org/html/2610.28678v1)

The [Normal record](baselines/quantum-leap-gemini-3-6-flash-normal.json)
and [Hard record](baselines/quantum-leap-gemini-3-6-flash-hard.json) support
the same baseline audit as the earlier papers. GrayBench's current
`gemini-3.8-flash` development plans use a different model, 143 tasks, and
three samples per task. The reported percentages are contextual references.

### Published scores on the offline task IDs

The 35 pinned public result files reproduce all 30 Standard and Hard pass@1
values in Table 2. Twenty-seven cells match one file. Granite Hard and both
Fable 5.1 cells match several files with identical per-task pass flags.
The offline columns recompute each published score using the 143 task IDs in
GrayBench’s frontier runs and all five recorded answers per retained task.
[Paper results](https://arxiv.org/html/2610.28678v1#S4.T2) ·
[Pinned released results](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/tree/1c4a349094524b15e99171fa57c10a05d09e3f71/data/results) ·
[Run identities and counts](artifacts/quantum-leap-offline-roster-2026-12-07.json)

| Published model | Standard, 151 | Standard, 143 | Hard, 151 | Hard, 143 |
| --- | ---: | ---: | ---: | ---: |
| GPT-6 Astra | 98.7% | 99.30% | 63.8% | 67.41% |
| Gemini 3.1 Pro Preview | 97.6% | 98.18% | 58.1% | 61.40% |
| Claude Fable 5.1 | 70.7% | 74.69% | 56.0% | 59.16% |
| Claude Opus 4.6 | 71.7% | 75.66% | 44.1% | 46.57% |
| Gemini 3.6 Flash | 64.0% | 67.55% | 40.8% | 43.08% |
| Gemini 3 Flash | 62.8% | 66.29% | 32.6% | 34.41% |
| GPT-5 | 46.5% | 49.09% | 24.1% | 25.45% |
| Muse-Glimmer-30B | 95.1% | 95.52% | 28.3% | 29.93% |
| Mistral-Qiskit | 67.2% | 70.91% | 23.4% | 24.76% |
| Qwen-Qiskit | 53.8% | 56.78% | 22.3% | 23.50% |
| Granite-Qiskit | 20.5% | 21.40% | 11.4% | 12.03% |
| Quantum RAG | 41.3% | 43.64% | 8.5% | 8.95% |
| Mistral-7B | 9.4% | 9.79% | 0.4% | 0.42% |
| Gemma-3-4B | 65.2% | 68.81% | 0.1% | 0.14% |
| LLaMA-3.1-8B | 5.7% | 6.01% | 0.1% | 0.14% |

The eight omitted Hard tasks account for 600 responses across the 15 models.
The released evaluator marked every one as non-passing. For example, GPT-6
Astra has 482 Hard passes in both columns. The denominator changes from
755 to 715. The 143-ID table controls for those omissions while retaining the
paper’s model versions, prompts, tests, runtime, and sampling. The task
alignment audit found exact prompt text and entry-point agreement for 127
Normal and 133 Hard offline IDs. The paper also added a generation wrapper.
[Task alignment](published-qhe-replication-2026-12-01.md#alignment-with-graybenchs-pinned-task-revisions) ·
[Prompt and decoding details](https://arxiv.org/html/2610.28678v1#A1.SS1)

To verify the receipt, run this from `engine/` with the locked environment.
The command caches public artifacts by Git blob identifier and checks each
file’s bytes before counting verdicts.

```sh
uv run --locked python ../docs/reliability-evidence/audit_quantum_leap_roster.py \
  CACHE ../docs/reliability-evidence/artifacts/quantum-leap-offline-roster-2026-12-07.json --check
```

## Marqov and Polystacks

The May 2026 leaderboard covers 151 standalone-code prompts and reports
execution and “semantic” counts. The table below preserves both fields
from the published release. The v1.1 columns are reconstructed from
the same model IDs in the saved answer archive. Counts are out of 151
per model.
[Published leaderboard](https://polystacks.dev/benchmarks) ·
[Pinned release results](https://github.com/marqov-dev/quantum-llm-benchmarks/blob/1085666b2536daab287d92e9e5c94142ad36e4b3/results/2026-05.json)

| Published model label | Execution passes | Published semantic passes | v1.1 unit-test passes | v1.1 unit-test nulls |
| --- | ---: | ---: | ---: | ---: |
| Claude Opus 4.7 | 111 | 108 | 150 | 1 |
| Claude Sonnet 4.6 | 108 | 102 | 150 | 1 |
| Claude Opus 4.6 | 96 | 94 | 147 | 4 |
| Qwen3 Coder 480B | 57 | 56 | 146 | 5 |
| Gemini 2.5 Pro | 56 | 55 | 125 | 26 |
| DeepSeek V4 Pro | 59 | 53 | 140 | 11 |
| DeepSeek V4 Flash | 48 | 45 | 143 | 8 |
| Qwen3 Coder Plus | 44 | 44 | 143 | 8 |
| Gemini 2.5 Flash | 43 | 43 | 138 | 13 |
| GPT OSS 120B | 36 | 35 | 146 | 5 |
| GPT OSS 20B | 27 | 27 | 119 | 32 |
| Gemma 4 12B | 28 | 27 | 115 | 36 |
| Codestral | 25 | 25 | 144 | 7 |
| Kimi K2.6 | 26 | 26 | 144 | 7 |
| Mistral Large | 19 | 19 | 75 | 76 |
| Llama 4 Scout | 12 | 11 | 142 | 9 |

The method describes the original semantic metric as execution-level
validation. Ten leaderboard rows have different execution and semantic
counts. The v1.1 archive has 18 full model files, including two local
aliases outside the leaderboard. Across those **2,718** entries it
records **2,448 passes, zero failures, and 270 nulls**. The tagged v1.1
files and the inspected main revision contain the same full-model records.
[Methodology](https://github.com/marqov-dev/quantum-llm-benchmarks/blob/1085666b2536daab287d92e9e5c94142ad36e4b3/METHODOLOGY.md) ·
[v1.1 archive](https://github.com/marqov-dev/quantum-llm-benchmarks/tree/v1.1/results/v11)

The original suite hash matches the recovered v1.0 dataset. All 151
instruction strings are identical in v1.1. The later dataset adds entry
points, tests, and reference solutions. None of those instructions is
byte-identical to the full pinned GrayBench Normal or Hard prompt.
The entry points match, and 142 of the 143 offline v1.1 tests match
GrayBench Normal byte for byte. Task 104 differs. Zero Hard tests match
byte for byte.
[Original dataset revision](https://github.com/marqov-dev/quantum-llm-benchmarks/blob/921787066f7659dc28f5aec796d5af20c0a47f6c/quantum_eval/_data/benchmarks/humaneval/humaneval.jsonl)

All 151 v1.1 test bodies define `check` and leave it uncalled at module
scope. The published runner appends the test body before its success
marker. In the pinned GrayBench image, that template accepted an authored
Task 0 function that returned four qubits when asked for three. Adding
only the `check` invocation rejected the wrong-width answer and still
accepted the correct control.
[Published test wrapper](https://github.com/marqov-dev/quantum-llm-benchmarks/blob/1085666b2536daab287d92e9e5c94142ad36e4b3/quantum_eval/validator.py#L545-L563)

The archive's `qwen-14b-qiskit:latest` file has 46 original semantic
passes and 134 later unit-test passes on the 142 matching offline tests.
The later run leaves eight answers unscored. GrayBench's Normal evaluator
replayed those saved answer strings under its own extraction and function
contract. It recorded one pass, one assertion failure, and 140 candidate
errors. Of the candidate errors, 138 were syntax errors and two were
import errors. This diagnostic measures compatibility of code generated
for Marqov's standalone-program prompts with the Native contract. The
archive labels the model by its Ollama alias. GrayBench's local Q4_K_M
baseline has its own weight and prompt receipts. The audit made zero
model requests.
[Archived Qwen results](https://github.com/marqov-dev/quantum-llm-benchmarks/blob/v1.1/results/v11/qwen-14b-qiskit_latest_humaneval.jsonl) ·
[Source hashes, sandbox evidence, and cross-platform verification](artifacts/polystacks-public-result-audit-2026-12-07.json)

### Paired checker invocation on archived answers

We froze a replay of all 143 offline Claude Opus 4.7 replies and the
other 75 offline replies that already define their named task entry point.
The selection rule covered all 2,574 offline rows across the 18 model
archives. The full Opus cohort has 142 published unit-test passes and one
null. The archived rescoring pipeline synthesizes a zero-argument wrapper
for 141 of those programs.

The two arms use the same archived response, extractor, wrapper, and
template in fresh containers. The second arm adds the call to the
published checker. The plan also tests one published reference program
for every offline task with its checker called. The isolated qualification
accepted the correct Task 0 circuit in both arms and rejected the wrong
qubit count only when the checker ran.

Windows and Linux independently built the same 579-arm plan from the
21 hash-verified source files. The replay uses Python 3.12.14 and Qiskit
2.4.2 in the pinned GrayBench image. It tests the checker call in that
runtime. Comparisons for the other models cover the selected entry-point
subsets. [Replay registration](artifacts/polystacks-invocation-replay-registration-2026-12-08.json)

To reproduce from the repository root, use a checkout of the pinned
Polystacks revision as `ARCHIVE`. Run the middle command on Linux with the
local pinned image available.

```sh
python docs/reliability-evidence/replay_polystacks_test_invocation.py ARCHIVE plan PLAN.json
python docs/reliability-evidence/replay_polystacks_test_invocation.py ARCHIVE run PLAN.json VERDICTS.jsonl
python docs/reliability-evidence/replay_polystacks_test_invocation.py ARCHIVE verify PLAN.json VERDICTS.jsonl
```

#### Completed replay

Linux executed all 579 arms. Windows rebuilt the plan from the archived
inputs, checked every verdict's case and payload binding, and reproduced
the result counts.

| Saved answers | Scheduled | Archived template passed | Explicit checker passed | Assertion failure | Execution error | Output limit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 4.7 offline cohort | 143 | 143 | 14 | 17 | 111 | 1 |
| Other models' entry-point subset | 75 | 35 | 12 | 16 | 47 | 0 |

The explicit checker accepted **138/143 published references**. On those
138 tasks, the archived template passed all Opus programs, and the
explicit checker passed 13. This experiment measures the effect of
invoking the checker on the archived assembly and runtime. The results
describe compatibility with that function contract and use zero new
model calls.
[Verified report](artifacts/polystacks-invocation-replay-verified-2026-12-08.json) ·
[Per-arm verdict evidence](artifacts/polystacks-invocation-replay-verdicts-2026-12-08.jsonl)

Repeating the 111 Opus execution errors reproduced each outcome and
standard-error hash. In 53 cases, the checker passed arguments to the
archived pipeline's zero-argument wrapper. Another 42 ended in
`NameError`. The other 16 had different or unclassified errors. The
report links each error class to its task ID and records whether the
stderr hash matched. The same diagnostic reproduced the five reference
failures.
[Error attribution](artifacts/polystacks-invocation-error-attribution-2026-12-08.json) ·
[Diagnostic runner](audit_polystacks_invocation_errors.py)

## Public-release drift check

The upstream repository's [first public release, `0.1.0`](https://github.com/qiskit-community/qiskit-human-eval/releases/tag/0.1.0),
was published on 2024-11-12, after the paper's June 2024 version. Its
[`dataset_qiskit_test_human_eval.json`](https://github.com/qiskit-community/qiskit-human-eval/blob/7c84727243d7851e3f5e9f90af66ebd5d6f054de/dataset/dataset_qiskit_test_human_eval.json)
contains 151 records with IDs 0–150. The Git blob is
`360ee1ee04d1b153b5bea99c71e9a11387be9235`; the decoded file's SHA-256 is
`496ce82372744e685ee7dd1891f58fb8e2b976b53a5a82208ae3a9994541938e`.
The exact decoded file is retained locally outside the PR as
`outputs/upstream-qhe-0.1.0.json`.

The [GitHub initial commit](https://github.com/qiskit-community/qiskit-human-eval/commit/c5a7d309a3561f12461ee56fd258887a9fff01e9)
on 2024-11-08 had no dataset file. The linked first public release commit on
2024-11-12 introduced the 151-record file. The
[Hugging Face dataset history](https://huggingface.co/datasets/Qiskit/qiskit_humaneval/commits/main)
starts on 2024-11-13 with only a card and attributes; its
[first parquet commit](https://huggingface.co/datasets/Qiskit/qiskit_humaneval/commit/025a2fb7e8192d12eba7951786929b7e73020749)
on 2024-11-15 has 151 records (parquet SHA-256
`e6ef2b6e576cc66a77ddd4ac6b9bb39bd3cfb5f50baad1bcd414931e2b28d64d`).
The [reproducible comparison](earliest_public_qhe_artifacts.py) found zero
decoded differences across all 151 task IDs and five non-ID fields between
that parquet and the first GitHub release. Its
[saved result](GrayBench-earliest-public-qhe-artifacts.json) has SHA-256
`831f89c07e752763694ab982b17aede54785ea584f1688941dd3ecf8ac421aea`.
These two official public histories do not supply the paper's 101-task file;
this does not prove that no private or separately archived copy exists.

We compared those 151 records by `task_id` against GrayBench's content-pinned
normal parquet (`a0066805f7a15cb48e9d0cface2210056185be6d`, SHA-256
`1fb8d49195a08c023cc93b489b5d2ae0c2118047a5306f6fd374e3b4e95a94e6`).
The field comparison used decoded JSON strings without trimming whitespace or
normalizing newlines:

| Field | Records with different strings |
| --- | ---: |
| Prompt | 23 |
| Canonical solution | 19 |
| Test | 138 |
| Entry point | 3 |
| Difficulty scale | 1 |

Only 9 complete records match in all five fields. To separate diagnostic-message
edits from Python structure, we also parsed both test strings with Python 3.12,
set every `ast.Assert.msg` to `None`, and compared attribute-free AST dumps.
That still leaves **22 structurally different tests**, at IDs 9, 34, 41, 68,
71, 84, 86, 93, 100, 102, 104, 112, 122, 125, 127, 129, 130, 131, 138,
145, 146 and 150. AST differences do not alone prove a changed acceptance set;
the exact-byte differences already establish that the first public release is
not the same test artifact as the pinned current suite. The 101-task paper set
predates even this first 151-task release, so neither 151-task artifact should
be used as its denominator without recovering the paper's exact task IDs and
test revision.

GrayBench's [current native calibration](artifacts/native-reference-current-2026-10-06-v2/README.md)
exercises only the 143 offline task IDs in each pinned suite; eight
external-service tasks are excluded. Its denominator therefore differs even
from a 151-task result on the same dataset revision. The separately versioned
protected value contracts also ask for different answer types and must be
reported as a distinct track. We will compare per-task results on matched IDs
and protocols before making any aggregate claim against an outside score; we
will not tune a judge merely to reproduce a published percentage.

## Additional evaluations of Qiskit HumanEval

### Campbell et al. StarCoder2 study

Table I reports five Qiskit HumanEval scores. The paper also uses a separate
author-built suite for Figure 3. [July 2025 paper, Section V](https://arxiv.org/html/2504.14557v2#S5)

| Model or evaluation condition | QHE score |
| --- | ---: |
| StarCoder2-7B | 17.9% |
| Qiskit-adapted StarCoder2-7B | 24.5% |
| Qiskit-adapted StarCoder2-7B with retrieval | 33.8% |
| Qiskit-adapted StarCoder2-7B with chain-of-thought prompting | 41.4% |
| IBM Granite-20B-CODE-QK | 46.5% |

Table I names the 7B model. Section V-A describes a 3B model as the main
model for evaluation. The Table I rows have no separate Hard scores or
identified task roster, dataset revision, exact checkpoint digests, or
per-task verdicts. StarCoder2-7B has public base weights. These figures
are contextual until the generation and checker settings can be matched.
[Paper and table](https://arxiv.org/html/2504.14557v2#S5) ·
[Public StarCoder2-7B checkpoint](https://huggingface.co/bigcode/starcoder2-7b)

The related Chen et al. federated-training study cites Campbell et al.
and specifies a 50-item quantum test suite. Its figures describe that
smaller suite.
[Chen et al., benchmark definition](https://arxiv.org/html/2506.00002v1#S3.SS2)

### Aalto retrieval study

Doğa Türkseven's Aalto thesis reports 151 tasks for each of the Normal and
Hard evaluations. Pass@1 uses greedy decoding. Pass@5 uses five samples at
temperature 0.2. Both have a 4,096-token limit. The retrieval condition
adds three retrieved passages. The runner normalizes imports before
executing the candidate with the tests. Exact task hashes, checkpoint
revisions, and per-task outcomes remain unverified. [Thesis, methodology and Tables 5–8](https://aaltodoc.aalto.fi/bitstreams/3dde92ec-ca5c-45b4-8a1d-30876b657c8f/download)

All cells are percentages. Each pair gives the no-retrieval result followed
by the retrieval result.

| Model | Normal pass@1 | Hard pass@1 | Normal pass@5 | Hard pass@5 |
| --- | ---: | ---: | ---: | ---: |
| CodeLlama-13B-Instruct | 15.89 / 11.92 | 5.30 / 12.58 | 19.87 / 17.22 | 9.93 / 17.22 |
| CodeLlama-34B-Instruct | 21.85 / 15.89 | 4.64 / 7.95 | 26.49 / 23.18 | 10.60 / 21.19 |
| DeepSeek-Coder-6.7B-Instruct | 22.52 / 23.18 | 15.23 / 13.25 | 29.80 / 30.46 | 20.53 / 18.54 |
| DeepSeek-Coder-33B-Instruct | 28.48 / 33.77 | 14.57 / 13.25 | 32.45 / 40.40 | 24.50 / 21.85 |
| StarCoder2-15B-Instruct | 29.14 / 19.80 | 15.89 / 14.57 | 30.46 / 31.79 | 17.88 / 23.84 |

### Quantum Assistant paper and public evaluation code

Braz and Leite's journal abstract reports **41.72% Normal and 30.46% Hard**
for the Qwen3-VL-8B rsLoRA rank-32 two-epoch model. Its Qwen2.5-Coder-14B-Qiskit
row is 40.40% and 25.83%. The authors' public repository gives different
figures for the same model labels. Keep these records tied to their
respective sources until the exact runs can be reconciled. The IBM Qwen row
does not identify GrayBench's separately evaluated Q4_K_M checkpoint.
[Journal abstract](https://doi.org/10.1016/j.eswa.2026.133931) · [Pinned repository table](https://github.com/samuellimabraz/quantum-assistant/blob/2db111f9f1f6d5a3d24cf8c5a45f8bdfe3e2a5f1/README.md#key-results)

| Public repository result | Normal pass@1 | Hard pass@1 |
| --- | ---: | ---: |
| Qwen3-VL-8B rsLoRA r32, two epochs | 66/151 (43.71%) | 43/151 (28.48%) |
| Qwen3-VL-8B rsLoRA r32, one epoch | 61/151 (40.40%) | 44/151 (29.14%) |
| Qwen3-VL-8B rsLoRA r64, one epoch | 58/151 (38.41%) | 34/151 (22.52%) |
| Qwen2.5-Coder-14B-Qiskit | 74/151 (49.01%) | 38/151 (25.17%) |
| Qwen3-VL-8B-Instruct | 49/151 (32.45%) | 18/151 (11.92%) |
| InternVL3.5-8B-MPO | 31/151 (20.53%) | 14/151 (9.27%) |
| Ministral-3-8B-Instruct-2512 | 27/151 (17.88%) | 17/151 (11.26%) |

The evaluation documents specify greedy vLLM generation, a 4,096-token
limit, and 60-second code execution. They describe a longer Qiskit system
prompt for the baseline and IBM rows and a shorter one for the fine-tuned
rows. The pinned extractor selects the first matching entry-point fence
and can fall back to the largest fence. GrayBench's frozen Native v7 rule
rejects competing entry-point fences. Exact dataset and generation
bindings for the discrepant journal and repository rows remain open.
[Evaluation tables and settings](https://github.com/samuellimabraz/quantum-assistant/blob/2db111f9f1f6d5a3d24cf8c5a45f8bdfe3e2a5f1/docs/evaluate.md#evaluation-framework) · [Pinned extractor](https://github.com/samuellimabraz/quantum-assistant/blob/2db111f9f1f6d5a3d24cf8c5a45f8bdfe3e2a5f1/src/evaluate/runners/qiskit_humaneval.py) · [Published model collection](https://huggingface.co/collections/samuellimabraz/quantum-assistant)

The journal abstract also reports **17.88% Normal and 9.93% Hard** for
Granite 3.3 8B Qiskit. Subtracting the abstract's reported improvements
from the fine-tuned scores implies **24.50% Normal and 14.57% Hard** for the
Qwen3-VL-8B-Instruct base, subject to rounding of the published figures.
The repository's differing figures appear in a December 2025 evaluation
revision. The released two-epoch model card repeats that earlier table.
Exact reconciliation requires the journal and repository task-level outcomes
and run settings.
[Journal abstract](https://www.sciencedirect.com/science/article/pii/S0957417426028381) · [December 2025 evaluation table](https://github.com/samuellimabraz/quantum-assistant/blob/6edae31df8425d40f8ab55f1dd3cbe093d00d6a7/docs/evaluate.md#results-summary) · [Pinned two-epoch model card](https://huggingface.co/samuellimabraz/Qwen3-VL-8B-rslora-r32-2/blob/061b138e4c906bfc0d9dc22555cdbce92688d875/README.md)

If the repository's 151-task suites contain GrayBench's exact 143-task
offline rosters, removing eight tasks bounds its Qwen2.5-Coder-14B-Qiskit
scores at **66–74/143 (46.15–51.75%) Normal** and **30–38/143
(20.98–26.57%) Hard**. GrayBench's Q4_K_M result is 59/143 Normal and
35/143 Hard. Under that roster assumption, the Normal result remains at
least seven passes (4.90 percentage points) below the repository result after accounting
for exclusions alone. The Hard result falls inside the bound. This
calculation leaves the effects of model weights, prompts, and scoring
unquantified.
[Pinned repository counts](https://github.com/samuellimabraz/quantum-assistant/blob/6edae31df8425d40f8ab55f1dd3cbe093d00d6a7/docs/evaluate.md#results-summary) · [GrayBench's exact quantized checkpoint](native-normal-replay-and-qwen-baseline-2026-12-03.md#ibm-qwen25-coder-14b-qiskit-q4_k_m)

### QCentroid zero-shot, retrieval, and repair runs

Novo et al. report these pass@1 percentages for 151 standard Qiskit
HumanEval tasks. The agent columns use benchmark-test error feedback
with up to one or five repair attempts. The paper reports five repetitions
to check variability and presents one evaluation's scores. The
parameter-specialized Granite reference is a historical result brought in
from prior work. Table 3 gives no separate Hard column or per-task
outcomes from which to recover the 143 offline scores.
[Paper, Sections 3–4 and Table 3](https://arxiv.org/html/2603.22184v1#S4.T3)

| Model | Zero-shot | Retrieval | One repair | Up to five repairs |
| --- | ---: | ---: | ---: | ---: |
| Granite specialization, historical | 46.5 | — | — | — |
| GPT-5.2 Codex | 60.3 | 64.2 | 70.2 | 80.1 |
| GPT-5.2 | 61.6 | 60.3 | 73.5 | 81.4 |
| GPT-5 | 60.3 | 64.2 | 72.2 | 80.8 |
| o3 | 53.6 | 57.0 | 69.5 | 79.5 |
| GPT-4o | 44.4 | 46.4 | 58.9 | 65.6 |
| GPT-4.1 | 47.0 | 51.7 | 64.9 | 74.2 |
| GPT-4.1 with GPT-5 repair | — | — | 70.2 | 79.5 |
| Claude Opus 4.6 | 68.9 | 70.9 | 80.8 | 85.4 |
| Claude Sonnet 4.6 | 69.5 | 64.9 | 79.5 | 81.5 |
| Claude Sonnet 4.5 | 61.6 | 57.6 | 62.9 | 76.2 |
| Claude Haiku 4.5 | 49.7 | 51.7 | 64.2 | 70.9 |
| Claude Haiku 3.5 | 42.4 | 41.7 | 45.0 | 56.9 |
| Gemini 3 Pro | 68.9 | 64.2 | 74.2 | 75.5 |
| Gemini 2.5 Pro | 54.3 | 54.3 | 60.6 | 65.6 |
| Gemini 3 Flash | 61.6 | 61.6 | 70.9 | 76.8 |
| Gemini 2.5 Flash | 45.1 | 49.1 | 55.7 | 66.2 |

### QiskitHumanEvalSim and execution-based answer selection

Menet et al. report the same eight excluded task IDs as GrayBench's pinned
offline partition. Their released loader excludes 43, 97, 98, 122, 129,
133, 134, and 146 from the same 151 ID positions. Linux and Windows verified
the archive at the pinned IBM commit. On the 143 offline tasks, **124**
base prompts and entry points match GrayBench Native Normal, and **10**
of those also have byte-identical raw tests. Across the full offline
cohort, 131 raw tests differ, including 14 whose syntax trees still
differ after assertion messages are removed.
[Roster audit](artifacts/published-qiskit-human-eval-sim-overlap-2026-12-07.json) ·
[Released datasets and loader](https://github.com/IBM/theory-of-coding-agents/tree/4368a76e0e60fbda5f1b699d01993a375819a6fd/datasets)

The released loader also wraps the prompt in a Python fence and converts
each checker into a pytest test. The released environment pins Python 3.11
and Qiskit 2.0.2. Table 2 reports means over five seeds after generating ten
candidate programs and ten test suites. Appendix D reports temperature
1.0, top-p 0.95, a 32,768-token limit, and up to nine retries for invalid
output. The pinned repository provides the configs with placeholder-only
results and logs. Per-sample outputs and verdicts for Table 2 remain
unavailable at that revision.
[Table 2 and Appendix D](https://arxiv.org/html/2602.06098v4) ·
[Released Qiskit environment](https://github.com/IBM/theory-of-coding-agents/blob/4368a76e0e60fbda5f1b699d01993a375819a6fd/environments/qiskit_human_eval.yaml)

| Selection method | Qwen3-235B-A22B-Instruct-2507 | GPT-OSS-120B | MiniMax-M2.1 |
| --- | ---: | ---: | ---: |
| Random selection | 52.73% | 41.96% | 43.78% |
| MBR-Exec hard | 54.97% | 47.69% | 45.73% |
| MBR-Exec soft | 54.97% | 47.13% | 46.71% |
| CodeT hard | 59.02% | 51.33% | 50.49% |
| CodeT soft | 62.24% | 54.13% | 53.85% |
| MaxPass hard | 61.40% | 48.53% | 51.75% |
| MaxPass soft | 63.22% | 54.13% | 54.13% |

The conference version reports initial and final results for ten rounds
of self-test feedback over five seeds. Its B4 comparison reports 60.56%
against 63.22% for MaxPass Soft on Qwen3-235B-A22B-Instruct.
[Tables S1, S3 and S7](https://arxiv.org/html/2602.06098v4#A3.SS3)

| Model | Initial | After ten rounds |
| --- | ---: | ---: |
| Qwen3-235B-A22B-Instruct-2507 | 53.00% | 56.22% |
| Qwen3-Next | 50.35% | 56.08% |
| Qwen3-Coder-Next | 43.50% | 52.31% |
| Qwen3.5-397B-A17B | 55.66% | 59.30% |

The same study reports 60.84% for Qwen3-235B with self-test feedback
followed by MaxPass Soft, and 72.31% with oracle-test feedback. SimX is a
separate prompt condition. Gemini 3 Pro added test-derived descriptions
and examples, changing 142 offline prompts. The published SimX files also
change the canonical answers and raw checks for Tasks 72, 74 and 81.
The three checks retain identical syntax trees after assertion messages
are removed. The paper reports a gain over the first round of 7.13
percentage points on SimX, compared with 3.21 on Sim.
[Section 5.4 and Appendix D.1.4](https://arxiv.org/html/2602.06098v4#S5.SS4) ·
[Released SimX dataset](https://github.com/IBM/theory-of-coding-agents/blob/4368a76e0e60fbda5f1b699d01993a375819a6fd/datasets/qiskit_human_eval_X.jsonl)

### Leona Nala agent with DeepSeek V4 Pro

Leona reports two 151-task Qiskit HumanEval runs through Nala's production
planning, generation, execution, and review workflow. A pass requires the
system to deliver code that passes the task test. The company also reports
the 106 tasks on which its sandbox accepted the reference solution.

| Nala run | Full suite | Reference-supported subset |
| --- | ---: | ---: |
| September 23, 2026 | 68/151 (45.03%) | 64/106 (60.38%) |
| September 25, 2026, after review changes | 85/151 (56.29%) | 75/106 (70.75%) |

Linux and Windows verified that the upstream commit Leona names matches
GrayBench's pinned prompts, entry points, reference answers, and tests on
all 151 tasks in each available suite. Leona publishes the scores above for
Qiskit HumanEval. Its sandbox rejected 45 reference answers, and the
product's delivery checks and internal review are part of the measured
condition. Leona reports one trial at each revision. The sandbox and
workflow differences limit comparisons to GrayBench's one-answer protocol.
[Leona's benchmark and controls](https://leonaqt.com/benchmarks) · [Pinned upstream data](https://github.com/qiskit-community/qiskit-human-eval/tree/c98ba538239fcfd554aa89627ee8026f4b5de450/dataset)

### IBM Mellea validation and repair

Mellea reports **84/302 (27.81%)** for a migration-lint repair condition
scored afterward with functional tests, and **152/302 (50.33%)** with
functional tests in the repair loop. Each total pools 151 Normal tasks
under each of two strategies, with a ten-attempt budget and the same
Mistral Small 3.2 24B Qiskit GGUF model label. We verified 152 saved
success flags in the second export. Of those, 120 passed on the first
attempt and 32 passed after repair. The checkpoint suffix in both exports
is `:latest`.
[Functional validation report](https://mellea.ai/blogs/qiskit-ivr-functional-validation/) · [Pinned result exports](https://github.com/ajbozarth/toolbox/tree/6889c1517c7cb1ebb1b8dafe6c34d8287648e45e/mellea/qiskit_code_validation/benchmarking)

The paired exports have identical prompt text on 129/151 tasks and
identical stored test text on 50/151 within each strategy. Differences
include assertion messages and other checker changes. The paired Native
replay plan freezes the 122 offline tasks whose prompts and entry points
match GrayBench in both exports, with two saved answers per phase and task.
The plan grades retained answers under a common evaluator to compare the
exports. The original study used different validation and repair workflows.
[Alignment and frozen replay receipt](artifacts/mellea-leona-public-comparison-2026-12-07.json)

The public baseline export marks **302/302** answers as successful under the
migration linter. The article's **84/302** counts functional passes
when the baseline answers were graded afterward. The archived baseline flags
therefore cannot verify that count. In the functional export, success means
both validators passed. Its flags give **65/122** for each strategy on the
matched cohort. The stored functional checkers for five tasks fail Python
syntax checks in both strategies, and all ten corresponding flags are false.
The checker text in the archive does not establish which bytes ran in the
original study.
[Author report](https://mellea.ai/blogs/qiskit-ivr-functional-validation/) · [Pinned result exports](https://github.com/ajbozarth/toolbox/tree/6889c1517c7cb1ebb1b8dafe6c34d8287648e45e/mellea/qiskit_code_validation/benchmarking)

The frozen Native replay ran all 488 retained answers on Linux. Windows
independently verified the answer hashes, plans, and recorded judgments.
The same 122 reference answers passed before and after the replay.

| Frozen Native outcome | Migration-lint archive | Functional-feedback archive |
| --- | ---: | ---: |
| Passed pinned tests | 44 | 70 |
| Failed assertions | 14 | 10 |
| Rejected at extraction | 162 | 154 |
| Candidate errors before checks | 2 | 2 |
| Candidate errors during checks | 16 | 7 |
| Held test-phase exceptions | 6 | 1 |
| Total retained answers | 244 | 244 |

The frozen exception policy withheld both pass fractions because seven
test-phase exceptions remained unattributed. The parser rejected 154 baseline
answers and 119 functional answers for ambiguous code fences. Mellea's
published analysis uses the first fenced block when the answer begins with
one. Applying that rule to the same saved text yielded compilable Python for
130 and 83 of those rejections, respectively. This compile-only check
establishes a parsing difference. It leaves the original replay judgments and
published scores intact, and provides no pass counts for the re-extracted
code. The generation and repair conditions also differ from GrayBench's
one-answer runs. The replay and parser audit made zero provider requests.
[Paired replay receipt](artifacts/mellea-native-replay-and-published-metric-alignment-2026-12-08.json) · [Mellea's archived parser](https://github.com/ajbozarth/toolbox/blob/6889c1517c7cb1ebb1b8dafe6c34d8287648e45e/mellea/qiskit_code_validation/benchmarking/check_analysis.py#L30)

The follow-up applied Mellea's first-fence extraction uniformly to all
488 saved answers before passing them to the same Native judge. Windows
independently verified the derived bytes and Linux's sealed verdicts. All
122 positive references passed before and after the follow-up.

| Archive | Passes with frozen Native extraction | Passes after Mellea extraction | Held verdicts after Mellea extraction |
| --- | ---: | ---: | ---: |
| Migration-lint baseline | 44 | 90 | 10 |
| Functional feedback | 70 | 133 | 2 |

Every changed verdict came from an answer whose bytes changed under
Mellea's rule. All 120 byte-identical answers kept their verdicts. On
the functional archive, the source and replay both passed 114 answers.
The replay passed 19 additional answers whose source flags were false
and recorded candidate errors for 16 whose source flags were true. Two
more judgments remained held. The similar pass totals conceal different
judgments on individual answers. Both pass fractions remain withheld
under the frozen exception policy. The replay made zero provider requests.
[Verified first-fence replay](artifacts/mellea-first-fence-native-verdicts-2026-12-08.json)

Mellea's October experiment uses **GPT-OSS-120B on 151 Hard tasks**.
The first answer passed both the functional tests and LintQ on
**24/151 (15.89%)**. Up to two repairs raised the joint pass rate to
**70/151 (46.36%)**. The article's failure breakdown implies test-only
counts of **38/151 (25.17%)** and **74/151 (49.01%)**, respectively.
Those counts retain the article's runtime and generation conditions.
[Mellea Hard results and setup](https://mellea.ai/blogs/qiskit-ivr-lintq/#results)

IBM's later CodeHelm example packages the LintQ validator and an executable
configuration. The example selects three tasks from upstream Normal and
uses an Ollama Mistral Qiskit model. It is a reproduction entry point for
the validation workflow. The October GPT-OSS-120B Hard example outputs
and verdicts are absent from the inspected release.
[CodeHelm example and configuration](https://github.com/IBM/CodeHelm/tree/c74a14df813af60e4ef8e3b414a89d71dde8ae66/examples/mellea_lintq)

### Adaptive Minds leaderboard entries

Table 2 of the June 2026 paper revision reports strict accuracy on 151
Qiskit HumanEval Hard tasks. Qwen2.5-7B-Instruct scored **10.6%**, the
Quantum v1 specialist **15.2%**, and the deployed router **15.0%**.
The paper records greedy decoding, `enable_thinking=False`, and a
single vLLM engine on an NVIDIA L40S. The Hard scorer implementation,
output cap, exact dataset and base revisions, and per-task outcomes
remain unresolved.
[Primary paper and evaluation setup](https://arxiv.org/html/2510.15416v2#S6.T2) · [Leaderboard entries](https://www.sota2.com/research/sota/quantum-code-generation-on-qiskit-humaneval-hard) · [Pinned author training guide](https://github.com/qpiai/adaptive-minds/blob/2199c0c2d485f079e13ca79409d76c929c81d5f1/training/README.md#paper-table-2--benchmark-mapping)

All four base weight shards match their September 2024 public upload.
The adapter tensor file matches its May 2026 public upload. For the
pinned base template, explicitly disabling thinking produced the
same prompt tokens for all 143 offline Hard tasks. This check made
zero model calls.
[Checkpoint and template evidence](artifacts/adaptive-minds-primary-paper-alignment-2026-12-08.json)

GrayBench registered a six-task paired Native Hard pilot from the current
143 offline tasks before generating either arm. The download verification
matched all 17 pinned files, including the full base weights and the
published adapter. Both arms use unquantized BF16 weights, the pinned
base chat template, greedy decoding, and the model card example's
512-token cap. Linux matched all 12 opening controls and Windows checked
the task and verdict bindings. The pilot compares the adapter effect under
this frozen GrayBench condition. The published strict-accuracy rows use a
different population and an unresolved scorer.
[Adapter snapshot](https://huggingface.co/pavan01729/adaptive-minds-loras/tree/9fd248f7d6afe30bce9fccbc915f8f582686b268/qwen2.5-7b/qwen25_quantum_v1_grpo) · [Matched pilot registration](artifacts/adaptive-minds-hard-paired-pilot-registration-2026-12-08.json)

The completed pilot passed **0/6** with the base model and **2/6** with
the Quantum v1 specialist. Both gains came from tasks on which the base
generated a candidate error. The other four tasks produced candidate
errors on both arms. Linux matched all 12 opening and all 12 closing
controls. Windows verified the saved generation, judgment, and runtime
identities. The six-task pilot tests the local setup. Comparison with
the paper's 151-task results requires the complete offline run and a
record of the remaining scorer and population differences.
[Verified pilot receipt](artifacts/adaptive-minds-hard-paired-pilot-verified-2026-12-08.json)

The full Native Hard reference run matched **286/286** expectations.
All 143 canonical answers passed and all 143 incorrect answers failed.
Windows independently verified the Linux outcome and evidence for each
task. This check used zero model requests.
[Full Hard control registration](artifacts/adaptive-minds-full-hard-reference-registration-2026-12-08.json) · [Verified opening controls](artifacts/adaptive-minds-full-hard-reference-verified-2026-12-08.json)

The full plan now binds all 143 rendered prompt token sequences.
They range from 56 to 207 tokens. The first four completed pilot pairs
matched those sequences for both arms. The recorded BF16 run placed
18 module groups on CPU and 14 on the RTX 5070. On those four pairs,
median response times were 466 seconds for the base and 100 seconds
for the specialist. Applying those medians to the full roster gives an
early estimate of **22.5 hours of local inference**. This estimate
depends on answer length and host load.
[Prompt binding and runtime observations](artifacts/adaptive-minds-full-hard-input-and-timing-2026-12-08.json)

The full local run started after those controls passed. Each of the 143
tasks gets a fresh generation in each arm. The run keeps the verified
pilot weights, rendered prompt tokens, BF16 device map, and greedy
512-token decoding settings. A recorded generation without a complete
answer receipt requires inspection before recovery. The full comparison
also requires 286 closing controls and independent verification of the
saved judgments. Linux reproduced two pilot verdicts through the full-run
grader, and Windows checked the result chain independently. The grader
and completion notification are registered to run after generation exits.
[Full paired registration](artifacts/adaptive-minds-full-hard-paired-registration-2026-12-08.json) · [Exact generator](generate_adaptive_minds_full.py) · [Grader](grade_adaptive_minds_full.py) · [Grading handoff](artifacts/adaptive-minds-full-hard-grading-handoff-2026-12-08.json)

While generation was active, the queued Windows verifier was bound to a
separate export of the exact engine revision and a copy of the pinned
Hard dataset. That snapshot reproduced the 143-task preflight and
verified the two existing sandbox smoke judgments even when the earlier
worktree and cache paths were unavailable. The original registration,
generator, grader, and running processes were preserved.
[Frozen verifier receipt](artifacts/adaptive-minds-full-hard-frozen-verifier-2026-12-08.json)

### Quantum API Drift version-fidelity results

Rasyidi and Faiz use 50 Qiskit HumanEval tasks, three samples per prompt,
and Python 3.10 with Qiskit 0.43.3, 1.3.0, and 2.0.0. The matched REST
configurations cap responses at 1,024 tokens. The Codex CLI row is a
separate reference configuration. Each column reports the paper's
pass@1 when the prompt and execution SDK version match.
[Methods and Table 8](https://arxiv.org/html/2607.04072v1)

The 50 released base descriptions exactly match the corresponding
GrayBench Hard prompts and share all 50 offline task IDs. The released
dataset wraps them in 150 version-specific prompts. All 50 checker
strings differ from the pinned upstream tests. The study's lightweight
execution checks measure SDK compatibility on this derivative condition.
[Published tasks and prompts](https://huggingface.co/datasets/arasyi/quantum-api-drift/tree/f419797/data) · [Roster audit](artifacts/published-qiskit-api-drift-overlap-2026-12-07.json)

| Model | Qiskit 0.43.3 | Qiskit 1.3.0 | Qiskit 2.0.0 |
| --- | ---: | ---: | ---: |
| Claude Opus 4.7 | 72.00% | 43.33% | 85.33% |
| GPT-5.3 Codex | 64.71% | 35.77% | 79.84% |
| GPT-5.4, Codex CLI reference | 67.33% | 25.33% | 82.00% |
| Grok 4.20 | 58.67% | 51.33% | 63.33% |
| GPT-5.4, API | 69.33% | 26.67% | 70.00% |
| Claude Sonnet 4.6 | 60.67% | 21.33% | 70.00% |
| Kimi K2 | 56.67% | 42.00% | 50.00% |
| Nemotron 3 Super | 48.67% | 35.57% | 49.33% |
| GPT-OSS 120B | 51.68% | 34.67% | 42.67% |
| Gemma 4 31B | 42.67% | 13.33% | 47.33% |
| Qwen3-Coder | 41.33% | 28.67% | 31.33% |
| Devstral 2 | 36.91% | 28.77% | 33.11% |
| GPT-5.4 nano | 36.00% | 22.67% | 40.00% |
| Qwen3 32B | 37.33% | 18.67% | 29.33% |
| GLM-4.7 Flash | 23.33% | 20.67% | 24.67% |
| Llama 3.3 | 35.33% | 4.00% | 12.67% |
| Llama 4 Scout | 13.33% | 2.00% | 6.67% |

### QTestBench test quality and released solutions

Terki et al. evaluate generated tests on ten Qiskit HumanEval tasks. In
the synthetic-negative condition, Gemini 3 Pro leads the five test
generators with a test-quality score of 0.34. The metric combines
executability, acceptance of oracle-correct solutions, and rejection of
oracle-wrong solutions. The paper's headline results measure test
quality. Its public archive separately includes generated solutions
and the authors' checker labels for those solutions.
[Study, Sections III-F and IV-B](https://arxiv.org/html/2610.13811v1#S4.SS2) ·
[Pinned public archive](https://github.com/eBrain4Everyone/QTestBench/tree/7b7063fa509dae1108180b69d8c29fe9d000ec4f/Qiskit_HumanEval_Framework/Framework_Qiskit_Human_Eval/full)

All ten archived task prompts, entry points, and assembled references
match GrayBench's pinned Native Normal records. All ten checker files
differ in bytes. Their Python syntax trees match after ignoring
assertion messages. Linux and Windows verified the released Git blob
identities and reproduced the same archive audit. The archives contain
199 source files and one missing Gemini 3 Pro slot on Task 34. The five
June 23 reports agree on all 199 labels and record 119 correct and 80
wrong solutions.

| Candidate generator | Correct among archived non-RAG slots | Correct among archived slots labeled RAG |
| --- | ---: | ---: |
| Claude Opus 4.6 | 21/30 | 6/10 |
| DeepSeek V3.2 | 13/30 | 4/10 |
| Gemini 3 Pro | 21/29 | 8/10 |
| GPT-5.4 | 21/30 | 8/10 |
| Qwen3-Coder | 13/30 | 4/10 |

These are counts of the authors' labels on the saved solution files.
The inspected solution generator adds code-only and completion
instructions. Its RAG flag adds stable-API guidance to the prompt.
The released files contain processed Python, so they cannot establish
the original provider response format. Their exact provider request
bytes and effective decoding remain unresolved.
[Solution generator](https://github.com/eBrain4Everyone/QTestBench/blob/7b7063fa509dae1108180b69d8c29fe9d000ec4f/Qiskit_HumanEval_Framework/generate_llm_solutions_qiskit_he.py)

The completed replay ran the exact saved modules under both checker
versions in the same GrayBench Native image. All 20 reference executions
passed. Both checkers returned identical verdicts on all 199 present
solutions and agreed with every published label. The 119 labeled correct
passed. Of the 80 labeled wrong, 15 failed an assertion and 65 produced
candidate errors. Sixty-four of those errors were recorded in the test
phase and one during candidate initialization. The one missing archive
slot remains a separate missing record.

Linux executed both checker arms. Windows verified the event chain and
matched each verdict to its frozen source module and archived label.
The replay used zero model calls. Its scope is the ten archived Normal
tasks and the released processed code, with the paper's generation
conditions preserved as recorded.
[Archive and replay-plan receipt](artifacts/qtestbench-public-overlap-2026-12-07.json) ·
[Completed replay verification](artifacts/qtestbench-native-replay-verified-2026-12-08.json)

#### Current Native extraction and assembly

The follow-up freezes the same 199 archived programs and ten references
on the current Native engine. The saved programs carry 119 consensus
pass labels and 80 consensus nonpasses across the five published
reports. The single missing archived slot remains outside the run.
Linux and Windows built identical replay plans.

| Condition | Candidate handling | Checker |
| --- | --- | --- |
| Published checker, raw | Execute the exact archived Python | QTestBench's released checker |
| Pinned checker, raw | Execute the exact archived Python | GrayBench's pinned Normal checker |
| Native pipeline | Run the v7 extraction and assembly path | GrayBench's pinned Normal checker |

The two raw conditions repeat the earlier experiment on the current
worker. The third tests whether ordinary GrayBench ingestion of the
same bytes changes any verdicts. All three use the pinned Qiskit 2.4.2
image and shared globals. Linux completed all 627 judgments and Windows
independently reproduced the verdict receipt. All 30 reference
executions passed. Every arm matched the published labels for all 199
saved programs, with 119 passes, 15 assertion failures, and 65 candidate
errors. The verdict, execution phase, and exception type matched for
every paired case across the three conditions. The replay made zero new
model calls.
[Frozen current-engine registration](artifacts/qtestbench-current-native-registration-2026-12-08.json)

The assembly audit found 198 complete archived modules with unchanged
Python syntax trees. Native runs the public Normal preamble before each
module. In 18 modules, the preamble contains a top-level import statement
absent from the submitted top-level code. The one remaining archived reply
was syntactically invalid both before and after prompt concatenation.

A separate 28-judgment diagnostic selects all 18 cases by the static
import rule and includes one reference for each of the ten tasks. It
runs the module without candidate-side preamble execution and supplies
the same public preamble to the checker in its own Python globals.
Both still execute in the same Native sandbox process. The selection
was frozen without using replay verdicts.
[Assembly audit and checker-only registration](artifacts/qtestbench-current-native-preamble-registration-2026-12-08.json) ·
[Static audit script](audit_qtestbench_preamble.py) ·
[Checker-only replay script](replay_qtestbench_checker_only.py)

The checker-only condition passed all ten references and matched the
published labels on all 18 selected answers. Both labeled passes passed.
Eight labeled nonpasses failed an assertion and eight raised candidate
errors during the test. Linux executed the 28 judgments and Windows
reproduced the verified receipt byte for byte. All 18 selected answers
and all ten references also kept the same outcome class as the current
Native pipeline. This result covers the ten archived tasks and the frozen
selection of 18 programs.
[Completed checker-only replay](artifacts/qtestbench-checker-only-preamble-verified-2026-12-08.json)
· [Verified current Native replay and paired checks](artifacts/qtestbench-current-native-verified-2026-12-08.json)

The [frozen replay runner](replay_qtestbench_current_native.py) takes a
study directory containing `registration.json`, `private-answers.json`,
and `released-checks.json`, plus the pinned dataset cache. The `plan`
command creates `plan.json`. The `run` command checks the plan before
executing any candidate. The `verify` command independently checks each
verdict against the same inputs and creates `receipt.json`.
