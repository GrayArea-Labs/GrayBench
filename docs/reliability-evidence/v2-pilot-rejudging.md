# Rejudge archived V2 answers

The replay tool reads the V2 run metadata and attempts exports. It keeps
those files intact and writes an independent Native diagnostic. The original
outcomes stay visible alongside new verdicts. Normal and Hard keep their own
pinned tasks and Native tests.

From `engine/`, supply the pinned task cache, both JSONL exports, and an
immutable local evaluator image ID.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/rejudge_v2_pilot.py plan CACHE RUN.jsonl ATTEMPTS.jsonl PLAN.json --image IMAGE_ID
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/rejudge_v2_pilot.py run CACHE RUN.jsonl ATTEMPTS.jsonl PLAN.json --evidence VERDICTS.jsonl
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/rejudge_v2_pilot.py verify CACHE RUN.jsonl ATTEMPTS.jsonl PLAN.json --evidence VERDICTS.jsonl
```

Planning reproduces the historical V2 dataset hash from the pinned parquet,
verifies the declared task and sample roster, and records the exact source
file hashes. OpenAI and Google replay slots require the captured request's
model, system instruction and user prompt to agree with the run and pinned
task. The original adapter's projection of the captured response must match
the stored completion. Each slot keeps its original outcome, request and
answer identities where available, and its replay status. The plan freezes
the same version 4 extraction policy for all eligible archives. Its
extraction diagnostic examines saved text without executing candidate code.

API errors and unreturned slots remain distinct. The Google recovery run
retains its own plan and identity. Older exports without a verified dataset
pin or schedule retain only their observed rows. The replay is limited to
the offline Native judge and its same-process test semantics.

The run verifies the frozen plan and checks local Docker before starting.
It writes a separate, exclusive verdict file. The verifier independently
checks the event chain, frozen sample order, completion, extraction and
judge identities, and reports per-sample verdict transitions. Keep the raw
verdict evidence private. Native stdout, stderr, and exception details can
contain answer or test text. The derived transition report carries only
sample keys and outcome labels. No provider credentials or requests are
required.

## Archive coverage

Ten pinned V2 exports retained all 1,288 declared slots. There are 1,001
archived answers eligible for replay, 146 API errors, and 141 unreturned
slots. The older Kimi export retains 151 observed rows without a current
dataset pin or a declared schedule. It contributes zero replay slots.
The environment-assisted runs retain their original prompt policy.

All 11 plans reproduced byte for byte. Of the 1,001 eligible answers, the
static extraction check accepted 992 and rejected nine. The loader rejected
a source archive with changed bytes and the verifier rejected altered
extraction metadata even after the evidence chain was recomputed.

On this host, an eligible OpenAI replay stopped at Docker preflight before
producing any verdict evidence. The access-failure archive stopped because
it had no eligible answers. Actual historical verdict differences still
require isolated execution. These plans and results remain development
evidence.

The focused regression passed 45 tests with two Docker-dependent skips.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `b624f586bec90c819463bd5640d12fccfb543f9fca33e3a78438789712f75703` |
| Archive planning verification | `9828ef8aef8ea984ae2c4d4843e60c36b957462423ee181f6bee3503bbd1dd33` |
| Focused regression JUnit | `5c71c6d231061ad68dbfb99fc5e2b45804b3f77f118374c7a93b9515ed407c20` |

## Current-source replay of the September archives

The Python 3.12 engine at `fff1c33` rebuilt all 11 plans from the same
export bytes and preserved every source slot and its historical verdict.
Windows verified the captured prompt, system instruction, model label, and
projected answer for 1,001 eligible slots. There were 146 API errors and
141 unreturned slots in the ten scheduled runs. The older Kimi export
still lacks a verified dataset pin and schedule.

Both v4 and v7 rejected the same nine eligible answers. All 992 others
assembled to byte-identical Python under both policies. This comparison
used the same current judge assembly on both sides and executed zero
candidate programs.

The full v4 replay is registered on Linux with the current pinned evaluator
image. It runs opening and closing references for each of three frozen
cohorts before any verdicts can support a comparison. The invalid Gemini
Normal run and its one-answer recovery retain separate plans. Runs with
environment-specific instructions retain their original policy and are
reported separately. The replay needs zero provider requests.
[Archive alignment and registered replay](artifacts/september-v2-native-replay-preflight-fff1c33-2026-12-08.json)

### Completed Hard replay and a sampler name collision

Linux judged all 429 saved answers in the three completed Hard archives.
Windows verified the original exports, regenerated the plans, and checked
each judgment. The pinned reference answers passed on all 143 tasks before
and after grading.

| Archived run | Prompt policy | Archived passes | Shared-globals replay passes | Held replay judgments |
| --- | --- | ---: | ---: | ---: |
| GPT-4o mini `169b51cc` | Official prompt | 14 | 19 | 4 |
| Gemini 3.6 Flash `d0c71f39` | Official prompt | 87 | 83 | 7 |
| GPT-4o mini `d5a1e4aa` | Environment instruction | 19 | 19 | 0 |

Each row has 143 saved answers. The exception policy held the first two
run-level scores because test-phase errors remained unattributed. In the
first GPT-4o mini archive, v4 recovered three passing programs from
answers previously marked as missing the requested function.

All four Gemini answers that lost a pass failed during testing with the
same missing-backend `ValueError`. The candidates import Aer's `Sampler`.
The tests import IBM Runtime's different `Sampler` under the same name.
The shared namespace replaces the candidate's binding before it is called.
The archived V2 evaluator source matches its recorded fingerprint and
used separate candidate and test namespaces.

With the current image, unchanged task tests, and identical payloads, all
four responses passed when only the namespace separation changed. The
same result held for the four programs extracted by V2. All 16
reference-control trials passed. Windows verified all 32 receipts.
Removing IBM Runtime from a separate diagnostic image produced
missing-module errors in the tests.

The separate-globals diagnostic has its own worker and plan identities.
A registered follow-up covers all 429 saved Hard answers, with opening
and closing reference checks on 143 tasks per phase. The diagnostic and
replays made zero provider requests.
[Hard replay and paired namespace evidence](artifacts/september-v2-hard-replay-and-namespace-audit-2026-12-08.json)

### Versioned Native namespace option

The Native planner and reference scan accept
`--namespace-policy separate_globals_v1`. The Native worker uses separate
candidate and checker globals inside the same interpreter. The checker
gets the pinned Normal public preamble even when the candidate is assembled
as a literal suffix. Plans and ledger summaries expose the selected
condition.

The production CLI prepared identical requests for both namespace conditions.
In Linux, the four historical Gemini answers passed with separate globals
and raised candidate errors with shared globals. All eight reference trials
on those tasks passed. A separate reference-scan invocation passed a pinned
task in each suite. Windows verified the exact staged engine source and
passed the focused compatibility regression.
[Production CLI and sandbox verification](artifacts/native-namespace-cli-qualification-2026-12-08.json)

The full separate-globals reference scans on 934c9aa accepted all
**143 Normal and 143 Hard canonical answers** in the pinned Linux
image. Windows independently verified every task and code digest,
checker manifest, and verdict chain. These are positive reference
checks. The full Linux regression is tracked separately.
[Full Native reference receipt](artifacts/native-namespace-full-references-934c9aa-2026-12-08.json)

The Linux regression at `934c9aa` finished with 276 failures and 35
errors. Its engine-only archive omitted repository fixtures. The JUnit
diagnostics recorded 225 cases with missing-file errors, 85 assertions about
missing fixtures, and one missing module under the reliability evidence tree. That run's
independent receipt preserves the full outcome. The two full canonical
reference scans have their own verified receipts.

Linux then verified all 1,853 tracked files of the complete `4e6a252`
checkout and passed four fixture checks representing those failure
categories. The full regression finished on Python 3.12.14 with **4,535
passes, 19 skips, six expected failures, and zero failures or errors**.
Windows verified the exact Git trees, archive hash, JUnit counts, and
logs. The receipt identifies the evaluator and parser image used at that
checkpoint.
[Fixture failure attribution](artifacts/linux-regression-repository-fixture-recovery-2026-12-08.json) ·
[Complete Linux regression](artifacts/linux-regression-complete-4e6a252-2026-12-08.json)

The focused regression at `2805a3f` used the complete archived checkout
and the same 199 test cases on both platforms. It covers the later
batch, response audit, reference scan, fixture verification, and
saved-answer changes. Linux passed 198 cases and skipped one. Windows
passed 173 and skipped 26. Both executed the same verified engine source.
[Current engine qualification](artifacts/engine-delta-qualification-2805a3f-2026-12-08.json)

### All September archive verdicts

Linux executed the complete set of **1,001** eligible saved answers.
Windows verified the frozen plans and judgments after correcting the field
used to read the reference chain digest. It checked the saved evidence
without rerunning candidate code.
All 574 reference executions across the three opening and closing control
groups passed.

| Model and source run | Suite | Prompt policy | Saved answers | Archived passes | Replay passes | Held replay verdicts |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| GPT-4o mini `46b1a390` | Normal | Official prompt | 143 | 40 | 41 | 2 |
| GPT-4o mini `2bd71a69` | Normal | Environment instruction | 143 | 42 | 42 | 0 |
| o3 `7e3bfe21` | Normal | Official prompt | 143 | 69 | 79 | 5 |
| Gemini 3.6 Flash `897c688f` | Normal | Official prompt | 142 | 109 | 106 | 5 |
| Gemini 3.6 Flash `cc783a0c` | Normal | Single-task recovery | 1 | 1 | 1 | 0 |
| GPT-4o mini `169b51cc` | Hard | Official prompt | 143 | 14 | 19 | 4 |
| GPT-4o mini `d5a1e4aa` | Hard | Environment instruction | 143 | 19 | 19 | 0 |
| Gemini 3.6 Flash `d0c71f39` | Hard | Official prompt | 143 | 87 | 83 | 7 |

The replay retains 23 held test-phase verdicts. The original Gemini Normal
run also retains its API error and invalid status. The single-task
recovery remains a separate record. These counts represent each
archived evaluation condition, including differences in prompt policy,
available dependencies, and execution scope.

### Full Hard namespace comparison

Windows independently verified the paired comparisons for all 429 saved
Hard answers. The same 143 positive references passed before and after
the separate-globals replay. Separating the checker globals restored the
four Gemini passes, bringing its recorded pass count to 87. Four
additional Gemini outcomes and two GPT-4o mini outcomes moved from
candidate error to test failure. Both GPT-4o mini pass totals stayed at
19. The diagnostic still records seven held Gemini judgments and four
held official-prompt GPT-4o mini judgments.
[Full archive verification and namespace transitions](artifacts/september-v2-full-native-replay-2026-12-08.json)
