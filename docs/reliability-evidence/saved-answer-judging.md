# Judge saved model answers again

For V2 JSONL exports, use the separate [archived pilot replay](v2-pilot-rejudging.md).

Use a new development setup to test how an extraction or judge change
affects an archived run. GrayBench reads the existing answers from
SQLite and sends their original text to the destination judge. The
source generation and judgment rows stay in the original ledger.
The new verdicts go into a separate JSONL evidence file.

Create `TARGET.json` with the supported campaign planner for the
destination judge. Use the same model endpoint, request settings, system
prompt, ordered task keys and sample count as the source run. You can
omit the credential labels in the destination model specification when
its capability evidence does not require them.
The old protocol still identifies the original model and credential
scope as recorded. The commands make zero model requests.

```sh
graybench saved-answer-plan ARCHIVE.sqlite RUN_ID TARGET.json CACHE PLAN.json
graybench saved-answer-run ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl
graybench saved-answer-verify ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl
```

The plan binds the complete sample roster, source protocol and chain
head, destination setup and engine source. It checks the destination
request path and body against every prepared attempt found in the source
ledger, including attempts that returned no answer. A never-attempted
slot has no saved request body to match. A changed public prompt or
request setting can invalidate the comparison even when task IDs match.

These commands also accept a Batch run ID and its sealed ledger. The Batch
plan binds the registration, recorded result import and original shard and
sample roster. It checks every registered request's path, body and public
headers. It rebuilds the import from its captured provider evidence in the
same read-only snapshot and requires that import to match the recorded rows.
Conflicting, missing or superseded result evidence stops replay. The plan
records any original judgments, including unresolved outcomes, so the report
can show verdict transitions with the new judge.

Use a stable source snapshot for all three commands. Any append to that
ledger changes its chain head and requires a new plan. SQLite opens the
source read-only and can touch coordination sidecar files in WAL mode.
For a sealed source directory, use the rollback-mode database from a
[ledger bundle](artifacts/ledger-bundles-2026-11-28/README.md).

The run checks the local Docker context and required image IDs before
claiming a result. The evidence file is created exclusively. Each
started and completed judgment is recorded separately and bound to the
saved completion and destination task judge. The evidence reader caps
individual records at 256 MiB for this workflow.

After an interrupted run has stopped, continue it with the same archive,
plan, setup, and engine checkout. Choose a new output file for the recovered
replay.

```sh
graybench saved-answer-run ARCHIVE.sqlite PLAN.json TARGET.json CACHE RECOVERED.jsonl --resume-from VERDICTS.jsonl
graybench saved-answer-verify ARCHIVE.sqlite PLAN.json TARGET.json CACHE RECOVERED.jsonl
```

Recovery verifies every recorded verdict against the archived answer and
frozen task judge. It copies the original evidence bytes and records the
interrupted claim before retrying that answer. Completed cases are reused.
A local lock refuses recovery while the previous writer is active. The
source file must have a single filesystem link so recovery can find that
writer's lock. A truncated record requires adjudication before recovery.

If a complete replay recorded an infrastructure error, use the
[infrastructure recovery helper](recover_saved_answer_infrastructure.py)
from `engine/`. Supply the frozen inputs and the original replay file.
The helper verifies the entire parent chain and selects the recorded
`infrastructure_error` cases. It binds the retry to the parent file hash,
saved answer, and original judge. Use a fresh path for `RETRY.jsonl`.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/recover_saved_answer_infrastructure.py run ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl RETRY.jsonl
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/recover_saved_answer_infrastructure.py verify ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl RETRY.jsonl
```

The helper makes zero provider requests. Verification reads the archives
offline. The retry receipt lists the recovered case verdicts, and the parent
replay retains its original score status and evidence bytes.

The documented helper replayed Astra Normal Task 62 on Linux. All 1,364
inputs passed, and Windows independently verified the new retry receipt.
The verification checks rejected a fully scored parent and a retry whose
parent hash differed despite a valid event chain.
[Recovery qualification](artifacts/saved-answer-infrastructure-recovery-2026-12-08.json)

Verification executes no saved code and requires no Docker daemon. It
checks the roster, result chain and captured verdicts. Missing returns,
interruption, and unscorable verdicts leave the saved-answer pass
fraction empty. Verdict transitions remain available for the evidence
that was recorded. These are development diagnostics using the original
answers, with publication eligibility always false.

## Verification

The planning command prepared four archived runs without changing their
database hashes. The GPT-4o mini, Gemini 3.8 Flash and Ollama Qwen3 runs
each retained two answers. The archived Gemini 2.5 Flash run retained
two planned slots and zero answers. The destination used the current
version 3 extractor and the same Task 0 public request. Docker
preflight stopped the GPT-4o mini run before it created verdict evidence.
The empty Gemini 2.5 archive stopped with zero answers to judge.

Normal and hard fixture tests verify that returned empty strings reach
the judge, unanswered slots stay unscored, and partial evidence retains
its pending sample. The verifier rejects a changed archive, a changed
request even if no response returned, and a rehashed verdict with the
wrong completion digest. The fixture verdicts are controlled test
outputs.

A separate fixture replayed two authored answers per suite through the
production graph worker and trusted checker in local processes. The
archived v1 extractor had rejected all four responses. The destination
v3 extractor selected the intended functions, and the checker accepted
the two correct circuits and rejected the two with the wrong qubit
count. The source hash was identical after rejudging. The CLI verified
the same verdict file offline. The focused regression passed 62 tests
with one skip. The fixture ran zero containers and made zero model
requests. [Hosted archive records](hosted-generation-conformance-2026-09-27.md) ·
[Ollama archive record](ollama-generation-conformance-2026-09-27.md)

## Replay an external export

Use `external-answer-plan` with a Native or Protected destination setup
when the source harness supplies answer text outside a GrayBench ledger.
Create the setup with the task set, repeats, parser and runtime you want
to replay. Its model configuration serves only to build the destination
setup. The model label in the report comes from the export.

The export is one UTF-8 JSON file with these fields. This example shows
one task and two sample slots.

```json
{
  "format": "graybench-external-answer-export-v1",
  "source": "Citation or identifying description of the original export",
  "model_label": "Model label from the exporter",
  "tasks": [
    {
      "task_key": "normal/qiskitHumanEval/0",
      "task_prompt": "Exact public task prompt from the original data",
      "completions": ["Original returned answer text", null]
    }
  ]
}
```

List tasks in the frozen setup order. Each task needs exactly the frozen
number of completions in sample order. Use `null` for a missing response
and `""` for a response that returned empty text. Copy the source prompt
without trimming whitespace. Copy the answer text as it was exported.
When an export contains extracted code only, describe that in `source`.
The destination parser receives the supplied text verbatim.

```sh
graybench external-answer-plan EXPORT.json SETUP.json CACHE PLAN.json
graybench external-answer-run EXPORT.json PLAN.json SETUP.json CACHE VERDICTS.jsonl --plan-digest PLAN_DIGEST
graybench external-answer-verify EXPORT.json PLAN.json SETUP.json CACHE VERDICTS.jsonl --plan-digest PLAN_DIGEST
```

Save the digest printed by planning before running the judge. The plan
binds the exact export bytes, every sample, the destination setup and
the engine. Run uses the destination's normal sandbox and image checks.
Verify reconstructs the bindings offline. After an interruption, run
again with a new verdict file and `--resume-from VERDICTS.jsonl`.

The report attributes model and source details to the exporter. A
matched public task prompt verifies which task the exported answer
belongs to. Provider-side prompts, model identity and decoding still
require separate evidence. The external pass fraction describes the
frozen replay cohort and is withheld for missing or unresolved samples.
These development scores use zero model requests.

### Sandbox verification

The December 1 check selected the 11 offline task IDs per suite whose
published prompt and test bytes both matched the pinned Qiskit
HumanEval data. It replayed all five exported Gemini 3.6 Flash
candidates for each of those tasks. The Native sandbox used Python
3.12.14 and Qiskit 2.4.2 with the v6 parser.

| Suite | Published verdicts on the matched cohort | External replay |
| --- | ---: | ---: |
| Normal | 44/55 | 41/55 |
| Hard | 27/55 | 32/55 |

The new command matched all 110 pass/fail labels from the previous
GrayBench sandbox replay on those samples. The five Hard differences
from the published labels all came from task 94. The
[dependency replay](published-qhe-replication-2026-12-01.md#gemini-36-flash)
reproduced the published error for those replies.

Two authored controls on Protected task 2 per suite exercised the
separate value judge. Both suites accepted the positive control and
failed the negative control. Windows verified all four Linux evidence
files offline. The [verification receipt](artifacts/external-answer-replay-2026-12-01.json)
binds the input export digests, setup, engine and evidence chains.
The retained files are under `outputs/portable-external-native-replay-20261201/`
in the benchmark workspace.

## Recover retained Gemini inline answers

Use `retrieve-inline` when a Gemini inline result exceeds the frozen batch
capture limit and the accepted job is still available. Set an explicit
response limit up to 64 MiB and give the command a new output directory.

```sh
python -m graybench.cli batch retrieve-inline SOURCE.sqlite RUN_ID 0 CAPTURE --max-response-bytes 33554432
python -m graybench.cli batch retrieve-inline SOURCE.sqlite RUN_ID 0 CAPTURE --check
python -m graybench.cli batch recover-inline SOURCE.sqlite RUN_ID EXPORT.json --capture 0 CAPTURE
```

The first command makes one authenticated GET to the job recorded for the
shard. It bounds the encoded and decoded response sizes, verifies a
successful terminal result against the frozen roster, and saves the exact
decoded JSON and a receipt in separate files. Keep both files private.
The original ledger and its response limit stay unchanged, and the read
submits zero generations. Both subsequent commands work offline without
the API credential. They check the saved HTTP evidence against the accepted
job and its verified ledger history. The original adapter identity stays
part of the run. The receipt separately identifies the built-in Gemini
adapter used for the new GET, so an older accepted job can still be read
after an engine update. The receipt is local evidence of the capture and
carries no third-party signature.

If a Gemini inline result was saved separately after a capture-limit failure,
bind that result to its accepted job and the frozen answer roster. Supply the
exact retained JSON body for each affected shard. GrayBench uses separately
recorded terminal captures for shards whose bodies are already in the ledger.
It checks the accepted job, terminal state, result keys, model names, and
reported counts before writing an external answer export.

```sh
python -m graybench.cli batch recover-inline SOURCE.sqlite RUN_ID EXPORT.json --response 0 RETAINED.json
python -m graybench.cli batch recover-inline SOURCE.sqlite RUN_ID EXPORT.json --response 0 RETAINED.json --check
```

Repeat `--response SHARD BODY.json` for each separately retained body or
`--capture SHARD CAPTURE` for each GrayBench retrieval. Use a stable read-only
source snapshot when producing and verifying the export. Save the printed proof
with the export. It records the source chain head, exact registration,
accepted jobs, file hashes, and the source of each body. The command opens the
original ledger read-only, makes
zero provider requests, and writes a new diagnostic export. Use
`external-answer-plan` to prepare its separate sandbox replay.

Linux and Windows reproduced the same recovery proof for all 143 answers
in the retained Gemini Carbon Hard response. The task prompts and answers
matched the earlier independently verified export. Freezing a fresh target
with the same Native settings also produced identical replay plans on
both platforms.
[Recovery verification](artifacts/gemini-inline-recovery-verification-2026-12-08.json)

We also exercised `retrieve-inline` on Linux and Windows with the archived
Carbon Hard response supplied by a mock HTTP transport. The 22,281,974-byte
body exceeded the original 16 MiB limit and fit a 32 MiB retrieval limit.
The export preserved all 143 saved prompts and replies, including empty
replies. The ledger remained unchanged and both platforms verified the
capture offline. The test made zero live provider requests.
[Retrieval verification](artifacts/gemini-inline-retrieval-verification-2026-12-08.json)

## Compare two saved-answer replays

Use the [paired comparison tool](compare_saved_answers.py) with the archived
engine that made both replay plans. It verifies the archived requests and
each verdict with that engine. The pair must use the same ordered task
roster, sample count, public inputs and frozen judge. The pair plan retains
the audited provider settings. The comparison is development evidence.

From the archived `engine/` directory, set `COMPARE` to the absolute path of the tool linked above.

```sh
uv run --locked --extra dataset --extra qiskit python "$COMPARE" plan \
  CACHE PAIR.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  --seed 52 --configuration-comparison "same public prompts and judge, provider defaults"
sha256sum PAIR.json

uv run --locked --extra dataset --extra qiskit python "$COMPARE" verify \
  CACHE PAIR.json REPORT.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  LEFT.sqlite LEFT.jsonl RIGHT.sqlite RIGHT.jsonl --plan-sha256 SAVED_PAIR_SHA256
```

Record the plan hash separately before analyzing the verdicts. The verifier
checks the supplied hash and reconstructs the plan, including the analysis
script's own hash. It withholds the paired score if either replay has missing
answers, incomplete verdicts or an unresolved outcome. A complete report gives
per-task results and a paired family-bootstrap interval conditional on the
observed answers. The command makes zero model requests.


## Verify the reference checks around a replay comparison

The [reference verifier](verify_replay_references.py) rebuilds the paired
score from both archives and verdict logs. It then verifies that two sealed
reference ledgers ran the same checkpointed controls for that exact task
roster, judge and runtime. For replays outside a live campaign ledger, the
reference checks use two distinct reference-only runs. Each uses the
`before` phase in its own ledger. Complete and seal the first run before
grading. Start the second run after both replays finish. Keep each run ID
and bundle manifest SHA-256 with the comparison plan hash.

From the archived engine directory, set `VERIFY_REFS` to the absolute path
of the linked verifier and keep it beside `compare_saved_answers.py`.

```sh
uv run --locked --extra dataset --extra qiskit python "$VERIFY_REFS" \
  CACHE PAIR.json REPORT.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  LEFT.sqlite LEFT.jsonl RIGHT.sqlite RIGHT.jsonl --plan-sha256 PAIR_SHA256 \
  --before BEFORE_BUNDLE BEFORE_RUN BEFORE_MANIFEST_SHA256 \
  --after AFTER_BUNDLE AFTER_RUN AFTER_MANIFEST_SHA256
```

The report records the verified bundle identities, verdict hashes and
complete comparison. Every recorded replay event must fall between the end
of the first reference run and the start of the second. Ordering uses local
ledger and replay timestamps. The report remains development evidence and
the verifier makes zero provider requests.

## Protected Normal startup diagnostics

The [startup audit](audit_saved_startup_exits.py) selects every recorded
early candidate exit from the sealed GPT-4o mini and Gemini 3.8 Flash
Protected Normal grading logs. The frozen plan binds the exact answer,
extracted code, original verdict event, and judge evidence for each item.
The audit replays the answers through the original Docker judge and reads
the failed worker's bounded diagnostic stream after the process exits.
It records the exception type and hash of the stream. For import failures,
it checks whether the extracted candidate code contains the reported
import at the traceback line. The audit makes zero provider requests.

All 202 replays reproduced the startup exit with exit code 1. The terminal
exceptions were:

| Model | Startup exits | Unavailable symbol | Unavailable module | Other Python exception |
| --- | ---: | ---: | ---: | ---: |
| GPT-4o mini | 200 | 134 | 20 | 46 |
| Gemini 3.8 Flash | 2 | 2 | 0 | 0 |

For GPT-4o mini, 78 first failures were imports of `qiskit.Aer` and 16
were lookups under `qiskit.providers.aer`. The 46 other exceptions included
22 `AttributeError` and 12 `TypeError` exits. The original GPT-4o mini
grading log separately recorded one answer rejected by extraction. This
diagnostic records startup behavior with the exact submitted code. Grading
after changing imports would be a different experiment.

An authored probe in the same image confirmed Qiskit 2.4.2, Aer 0.17.0
and IBM Runtime 0.45.0. It imported `Aer` and `AerSimulator` from
`qiskit_aer`. The legacy `qiskit.Aer`, `qiskit.execute`, and
`qiskit.providers.aer` paths were unavailable in that image.

The original comparison used the same public task text within each pair
and the same Qiskit 2.4.2 image. Of the 143 public tasks in each Protected
suite, 114 explicitly give the version as Qiskit 2.4.2. Neither frozen
Protected Normal provider request has a benchmark-wide system prompt.
Of the 154 GPT-4o mini import failures, 146 occurred on tasks that gave the
exact version. The notices and resulting pass rates belong to that frozen
condition.
[IBM’s Qiskit migration guide](https://quantum.cloud.ibm.com/docs/en/guides/qiskit-1.0-features)

Use the archived engine and the directory of frozen replay setups, plans
and verdict logs. The archive directory must contain both original batch
ledger exports. Keep the script next to `compare_saved_answers.py` and
use a fresh existing output directory.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDIT" plan \
  CACHE FROZEN_REPLAYS BATCH_ARCHIVES OUT
uv run --locked --extra dataset --extra qiskit python "$AUDIT" run \
  CACHE FROZEN_REPLAYS BATCH_ARCHIVES OUT --plan-sha256 PLAN_HASH
```

| Evidence | SHA-256 |
| --- | --- |
| Startup diagnostic plan | `c0fd21481179b259c366816062c336b28c9145ef5fcda3de19fc4393a412c7de` |
| Startup diagnostic receipts | `bf9dbab1284335efb5d46e1bc4500cf77fdc44a70a39cb24972238cfe6278d4e` |
| Startup diagnostic report | `7f8bfdb8beac7b48a3759576ff879c37393b9f783e1c9a94ed24ae1b118f27b5` |
| Protected Normal paired report with reference verification | `d35ac3415546f57879368af831951d675ad22c10cb5874f6aaa91126f5c18106` |

The paired report reproduced both original model scores from the two
archived batches and grading logs. The verifier checked all 286 reference
controls before the replays, all 286 afterward, and the ordering of both
grading logs between those reference runs. That comparison remains a
development result.

## Candidate exit evidence in new runs

New Protected graph and file judge manifests declare `docker-confirmed-exit-v1`.
When the host and Docker agree that the authorized worker exited, the
record preserves both exit codes, the memory-kill flag, and whether the
worker reached candidate readiness. It stores the last 8 KiB of captured
stderr with its digest and records whether the read completed or exceeded
the output limit. Review the excerpt as untrusted diagnostic text.

The graph verifier binds each record to the corresponding candidate-error
reply and sequence number. The file judge binds its record to candidate
or parser execution. The verifier checks the captured byte count, digest
and exit classification. The judge's calls and outcome still use the
original response protocol. Archived manifests without this capture policy
retain their original format. The 858 completed Protected Normal verdicts
from both models passed validation with the updated evidence reader.

Three saved answers were also re-executed with the updated judge. Their
public prompts and extracted code matched the archived evidence. Each
retained its candidate-error outcome and recorded the underlying import
exception in the new diagnostic. The verification report SHA-256 is
`b98c0f43c447112c3e8aae29dbddbd8fb30bd071be7439a15a5d439524487693`.


## Protected Normal comparison on Windows and Linux

The same two frozen answer archives, verdict logs and reference bundles
were verified on native Windows and isolated Linux on one workstation.
Every sample verdict, both pass rates, the paired confidence interval
and all 10,000 bootstrap draws agreed. Both verifications checked 286
controls before grading and 286 afterward.

The archived comparison hashes differ because the bootstrap report
included the Python compiler and build date. New comparison reports
record the Python release version in the `python` field. Run provenance
records the interpreter build and compiler. The comparison plan still
binds its exact analysis source.

Recomputing the bootstrap on both systems from the verified family
counts and frozen settings produced identical report bytes with Python
3.12.14.
| Evidence | SHA-256 |
| --- | --- |
| Archived Linux verification | `d35ac3415546f57879368af831951d675ad22c10cb5874f6aaa91126f5c18106` |
| Archived Windows verification | `d87f9199c275aefc8df32db753f3203ddd01b13e5535b064ad1773cb5569365f` |
| Recomputed cross-platform report | `833d9dc8a2aa95b13c3c1b48128d09f5fc9b11784fa99351e83ba5d160d8392d` |
| Bootstrap distribution | `3170cd2772d6bc96c182d72ce25f513e0502d826d54650e0576d4b5b7fb835ee` |

This verification used the saved evidence and made zero model requests.
