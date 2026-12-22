# Private holdout intake

Run the intake before using new tasks in a model campaign. It checks a
private task file against the complete pinned Qiskit HumanEval Normal and
Hard corpus, any explicitly supplied development corpus, and other families
in the same private file. The two variants of one family form a pair.

## Inputs

Keep the split and any exposed development material outside the checkout.
The split is a JSON object with fields `schema_version` set to `"1"`, a
distinct `version` string, and a nonempty `families` array. Each family has
these fields.

| Field | Contents |
| --- | --- |
| `author` | The declared author identity used in the review record |
| `authored_on` | The documented authorship date in ISO format |
| `license` | The license identifier or applicable license reference |
| `authorship_evidence_sha256` | SHA-256 of the retained authorship and provenance evidence |
| `tasks` | Exactly one Normal and one Hard `JudgeTask` sharing family ID, task ID, and entry point |

Use the existing [JudgeTask record](../../engine/src/graybench/datasets.py)
with a [PublicTask](../../engine/src/graybench/contracts.py), reference
solution, checker code, and difficulty label. Normal uses the
`function_completion` format and stores the reference as a suffix to the
public prompt. Hard uses `standalone_function` and stores a complete
reference. Put private tests and seeds in the held-out artifact or retain
the exact companion files in the access-controlled evidence record. A
reference to external evidence is a declaration for reviewers to verify.

Each `--development` file is a JSON array of `JudgeTask` or `PublicTask`
records. Use public records for revised prompts whose historical reference
uses a different interface. The report counts how many records include a
Python reference, so readers can tell where code comparison was possible.
Include every available development or calibration corpus. Keep the
supplied files and their order when replaying the assessment.

## Screen and reproduce

From `engine/` with the pinned dataset cache already available:

```sh
uv run --locked --extra dataset graybench holdout-screen PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json \
  --development EXPOSED_TASKS.json
uv run --locked --extra dataset graybench holdout-screen PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json \
  --development EXPOSED_TASKS.json --check
```

The command records the input hashes, engine digest, comparison sources and
matching task identifiers. It parses Python references and checkers without
running them or calling any provider. A check rebuilds the exact report and
leaves the saved file untouched. Replay with the recorded engine source.

Normalize prompt words and compare sequences of three consecutive words.
For code, strip docstrings, compare exact parsed Python, then compare a
structure that keeps node order, literal types, imports and attribute
names while removing local names and literal values. Near-overlap flags
use 75% Jaccard similarity for prompt triples and 85% for five consecutive
Python structure tokens. The settings are frozen in the report. Identical
task IDs or family IDs are also flagged. Keep the report private because
its task identifiers and overlap records can reveal the composition of the
split.

Review every flag and record the disposition outside the generation path.
Different tasks can have similar implementations and semantic duplicates
can evade a lexical screen. The declaration, file hashes, and overlap check
leave independent authorship, licenses, access history, prior exposure,
oracle adequacy, and release approval for review. Keep the verified input
hash in the preregistered release evidence before any submissions. The
intake report keeps publication eligibility false. Timestamped evaluation
sets offer a precedent for recording task provenance. [LiveCodeBench paper](https://arxiv.org/abs/2403.07974)

## Verification

Windows and Linux built the same report from one deliberate renamed copy
of a public Qiskit family. Both versions flagged the original reference
structure. The screen checked all 302 pinned records and 286 public
prompts from the frozen Protected plans. It used zero provider calls and
executed no candidate code. This fixture belongs to development evidence.
[Verification receipt](artifacts/holdout-screen-smoke-2026-12-01.json)

## Freeze and review the screened split

Freeze a compact review target with the same inputs and engine used for the
screen. The command rebuilds the screening report and binds its exact bytes
and the private split digest. Keep the split, assessment notes and report in
the controlled review archive.

```sh
uv run --locked --extra dataset graybench holdout-review-target PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json \
  --development EXPOSED_TASKS.json
```

Each reviewer independently checks authorship, licenses, access and exposure
history, family separation and the suitability of the proposed benchmark.
Their JSON notes contain a nonempty `assessment` and an array
`overlap_dispositions`. An approval explains each `flagged_pairs` entry in
screen order. Each disposition contains `holdout_task`,
`comparison_corpus` and `comparison_task`, copied from its report entry,
plus `decision` and `rationale`. Use `distinct` for a justified
non-overlap and `overlap` for a duplicate. A rejection can leave the array
empty. The verifier requires distinct task and family identities for an
approval. It also requires one `distinct` disposition per flagged pair,
named in screen order. The `holdout-review-target-v2` target stores a
SHA-256 digest of the ordered pair names, so the target names no private
task. A `holdout-review-target-v1` target from an earlier engine still
verifies with its original notes, which contain only `decision` and
`rationale`.

```sh
uv run --locked graybench holdout-review-statement TARGET.json REVIEWER approve NOTES.json STATEMENT.json
ssh-keygen -Y sign -f REVIEWER_KEY -n graybench-holdout-review-v1@github.com STATEMENT.json
uv run --locked --extra dataset graybench holdout-review-verify PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json ALLOWED_SIGNERS \
  --development EXPOSED_TASKS.json \
  --review STATEMENT.json NOTES.json STATEMENT.json.sig \
  --review SECOND.json SECOND_NOTES.json SECOND.json.sig
```

The operator supplies a trusted reviewer policy. The verifier checks distinct
principals and public key fingerprints, excludes the declared authors from
the reviewer roles, and replays the split and screening report before accepting
any decision. Two valid approval signatures record the approvals under
that policy. Independence, release timing, oracle admission and readiness to
schedule the private cohort remain separate checks.
[OpenSSH detached signatures](https://man.openbsd.org/ssh-keygen)

To obtain external evidence of when the target existed, use its exact
bytes for a timestamp request and retain the original request, response,
and independently selected trust chain. An RFC 3161 request sends a digest
and nonce. The timing of actual comparison runs requires their separate
ledger and plan commitments. [Comparison timestamp procedure](comparison-preregistration.md)

Windows and Linux reproduced an identical target for the deliberately
renamed public fixture. A disposable Windows OpenSSH key recorded a
rejection, and verification rejected changed notes. A local test timestamp
authority verified the exact target and rejected a one-byte change. The
combined holdout, admission and ledger-signature regression passed all 30
tests on Windows. These checks used temporary keys and made zero model
requests. Independent review of an actual holdout remains open.
[Signed review verification](artifacts/holdout-review-smoke-2026-12-01.json)

## Qualify the checks in the Protected sandbox

For every Normal and Hard task, supply a working alternative and a
deliberately wrong implementation. Use a private JSON array with one row
per authored control. Each row contains `task_key` (for example,
`normal/private/task-01`), `name`, `expected` (`pass` or `fail`),
`rationale`, and `completion` (Python in the selected extraction format).
The planner adds the split's canonical reference as a passing control and
requires distinct assembled programs within each task. An authored failure
should return a usable but incorrect value that the checker's assertions
reject.

```sh
uv run --locked --extra dataset graybench holdout-preflight-plan PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json \
  --development EXPOSED_TASKS.json --image sha256:IMAGE_ID
uv run --locked --extra dataset graybench holdout-preflight PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json EVIDENCE.jsonl \
  --development EXPOSED_TASKS.json
uv run --locked --extra dataset graybench holdout-preflight-verify PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json EVIDENCE.jsonl \
  --development EXPOSED_TASKS.json
```

Planning and verification replay the exact screen and review target and
require the same private inputs. The plan binds the evaluator image, source,
resource limits, extraction policy, controls and expected verdicts. Docker
execution uses the local cached image and the Protected graph bridge. The
checker and candidate execute in separate containers. The commands make zero
provider requests.

The verifier requires a complete evidence chain, the expected verdict for
every control, and at least one returned candidate call for each verdict.
It reports `passed`, `control_mismatch`, or `incomplete`. A parsing error,
crash, unsupported value, sandbox failure, or zero-call check leaves the
qualification unmet. Use `--resume-from PARTIAL.jsonl` with a fresh output
path to preserve an interrupted chain and resume its remaining controls.
Keep plans, evidence and input files private. The raw evidence can contain
checker inputs, candidate values, and assertion details. Qualification covers
the supplied controls. Reviewer assessment of coverage and independent
release approval still apply.

The pinned Python 3.12.14 and Qiskit 2.4.2 image evaluated a synthetic
Normal and Hard pair. The reference and alternative passed for each task.
The incorrect circuit returned normally and failed the checker in both
suites. A second fixture's checker returned success without calling any
candidate. All six controls in that fixture failed qualification.

Windows and Linux agreed on the passing, zero-call, interrupted and resumed
evidence. Resume preserved the exact prefix and repeated only the unfinished
control and the remaining controls. Both verifiers rejected a transcript
that was removed and then rehashed into an otherwise consistent chain.
[Qualification receipt](artifacts/holdout-preflight-smoke-2026-12-01.json)

## Sign the qualified holdout

Freeze a separate admission target once all controls pass. The target binds
the exact screen, preflight plan, evidence file SHA-256 and final chain
digest. Replaying it checks the original private inputs and every sandbox
verdict. A partial run or a failed control cannot yield this target.

```sh
uv run --locked --extra dataset graybench holdout-admission-target PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json EVIDENCE.jsonl ADMISSION.json \
  --development EXPOSED_TASKS.json
```

Each reviewer checks the split and qualification. Their notes contain the
same `assessment` and `overlap_dispositions` as the screen review, plus an
`oracle_assessment` that addresses what the checker and controls establish
and any known gaps. The admission signature uses its own OpenSSH namespace.

```sh
uv run --locked graybench holdout-admission-statement ADMISSION.json REVIEWER approve NOTES.json STATEMENT.json
ssh-keygen -Y sign -f REVIEWER_KEY -n graybench-holdout-admission-v1@github.com STATEMENT.json
uv run --locked --extra dataset graybench holdout-admission-verify PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json EVIDENCE.jsonl ADMISSION.json ALLOWED_SIGNERS \
  --development EXPOSED_TASKS.json \
  --review STATEMENT.json NOTES.json STATEMENT.json.sig \
  --review SECOND.json SECOND_NOTES.json SECOND.json.sig
```

Use a trusted signer policy from the review operator. The verifier replays
the private inputs and checks each supplied statement and notes file.
It reports `admitted` with at least two approval signatures from distinct
trusted principals and keys. A supplied rejection takes precedence, and a
signer who is a declared task author is ineligible. Keep the policy, signed
statements and original evidence for replay. The proof covers admission of
the exact qualified cohort. Publication eligibility remains a separate
review.

Linux built the target after running all six controls for a synthetic pair
in the pinned sandbox. Windows replayed those judgments and rebuilt the
same target bytes. With disposable keys, two approvals admitted the
fixture, one stayed pending, and a supplied rejection took precedence.
Changed notes and a replacement evidence chain failed verification.
[Admission verification receipt](artifacts/holdout-admission-smoke-2026-12-01.json)

The current installed wheel repeated that qualification on a synthetic
Normal and Hard task pair. Linux ran all six controls and Windows
reconstructed the identical admission target from the sealed receipts.
The fixture stayed pending with one disposable signer and was admitted
with two. All 44 selected installed holdout and signed-review checks passed
on Windows, including the private-roster test with the pinned cache.
An independently authored split and reviewer assessments remain pending.
[Current installed qualification](artifacts/installed-holdout-admission-1328ce-2026-12-02.json)

## Plan, run and verify the admitted cohort

The holdout campaign uses the usual model spec and response ledger. The
planner freezes both variants of every family, the exact provider request
digests, and the qualified evaluator. It binds the signer policy bytes and
the verified reviewer signatures to the run. Only the public task prompt
and frozen model settings enter the generation request. The split, tests,
reference answers, controls and review files stay local.

```bash
inputs=(PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json CONTROLS.json PLAN.json EVIDENCE.jsonl ADMISSION.json ALLOWED_SIGNERS)
reviews=(--review STATEMENT.json NOTES.json STATEMENT.json.sig --review SECOND.json SECOND_NOTES.json SECOND.json.sig)
uv run --locked --extra dataset graybench holdout-campaign-plan "${inputs[@]}" MODEL.json SETUP.json --name HOLDOUT "${reviews[@]}"
uv run --locked --extra dataset graybench holdout-campaign-create "${inputs[@]}" SETUP.json RUN.sqlite "${reviews[@]}"
uv run --locked --extra dataset graybench holdout-campaign-run "${inputs[@]}" RUN.sqlite RUN_ID "${reviews[@]}"
uv run --locked --extra dataset graybench holdout-campaign-verify "${inputs[@]}" RUN.sqlite RUN_ID "${reviews[@]}"
```

Pass the same `--development` arguments used to screen the split to all
four commands. Plan and create run offline. Run and resume replay admission
before opening transport, require the frozen local evaluator, and record
the exact attempts and model observations. Add `--max-steps 1` to advance
one step. Report verification opens the ledger read-only and replays the
proof and stored judgments offline. It reports Normal and Hard separately.
Both suites must have scored outcomes before pass@1 is reported.

In the pinned sandbox, a synthetic pair produced a passing Normal answer
and a failing Hard answer. A recording local endpoint received two
generation requests matching the frozen public request bodies. Changing the
reviewer policy bytes stopped dispatch on resume. Restoring them completed
the ledger without repeating its first sample. Windows reproduced the
Linux report without contacting the endpoint. Independently authored
tasks, authentic reviews and preregistered timing remain necessary for a
release comparison.
[Campaign verification receipt](artifacts/holdout-campaign-smoke-2026-12-01.json)

## Compare two admitted model runs

Create the two campaign ledgers first. Freeze their comparison before either
has an attempt. GrayBench records the two run IDs in order and binds each
creation event and execution context. It requires the same admission,
tasks, judge, parser, retry policy and sample count. The comparison records
the two requests' controls and provider envelope differences.

```bash
pair=(LEFT.sqlite LEFT_RUN RIGHT.sqlite RIGHT_RUN COMPARISON.json)
uv run --locked --extra dataset graybench holdout-comparison-plan "${inputs[@]}" "${pair[@]}" \
  --seed 19 --configuration-comparison "Document the model and generation settings." "${reviews[@]}"
```

Use the [timestamp commitment workflow](comparison-preregistration.md) with
`COMPARISON.json` and the same ordered ledgers and runs before dispatch. The
commitment includes both execution context digests. Keep the trusted
authority's receipt with the plan. The timing verifier compares the
receipt's time and declared accuracy with the first recorded attempt.

After generation and judgment, use the same proof inputs and pair to create
and verify the report offline.

```bash
uv run --locked --extra dataset graybench holdout-compare "${inputs[@]}" "${pair[@]}" RESULTS.json "${reviews[@]}"
uv run --locked --extra dataset graybench holdout-compare-verify "${inputs[@]}" "${pair[@]}" RESULTS.json "${reviews[@]}"
```

Both suites remain unscored until both ledgers are complete. The report
shows each side's pass@1 and the paired difference for Normal and Hard.
It also reports the combined estimate with both variants kept together
per family. A single-family run leaves bootstrap intervals unavailable.
Report verification rebuilds the exact bytes. Keep the timing verification
separately with the report for independent review.

The synthetic comparison recorded four generation requests, each matching
its frozen public body. One fixture passed Normal and the other passed
Hard, yielding opposite suite effects and a zero combined difference.
A disposable timestamp authority signed the commitment before any
recorded attempts. Linux and Windows replayed the same report and timing.
The regression included existing family and exact-binary comparisons.
[Paired comparison verification receipt](artifacts/holdout-comparison-smoke-2026-12-01.json)

## Archive the comparison for independent replay

Export each ledger as a sealed snapshot after judging completes. Retain
both bundles, the original private inputs and signatures, the comparison
plan and report, and the timestamp query, response and trust policy in the
controlled archive. Keep the exact engine source, dependency files and
evaluator image available to reviewers.

```bash
uv run --locked graybench ledger-bundle LEFT.sqlite LEFT_BUNDLE
uv run --locked graybench ledger-bundle RIGHT.sqlite RIGHT_BUNDLE
release_inputs=(COMPARISON.json RESULTS.json LEFT_BUNDLE RIGHT_BUNDLE COMMITMENT.json RECEIPT.tsr TSA_TRUST.pem RELEASE.json)
uv run --locked --extra dataset python ../docs/reliability-evidence/build_holdout_release.py freeze \
  "${inputs[@]}" "${release_inputs[@]}" "${reviews[@]}" --query COMMITMENT.tsq
uv run --locked --extra dataset python ../docs/reliability-evidence/build_holdout_release.py verify \
  "${inputs[@]}" "${release_inputs[@]}" "${reviews[@]}" --query COMMITMENT.tsq
```

The tool replays admission, both sealed ledgers, the exact comparison report
and the timestamp. It uses the same verified database copies for scores and
timing. It requires both runs to be complete and the timestamp's stated
accuracy window to end before the first recorded attempt. Pass
the same `--development` arguments used to screen the split. Use
`--openssl PATH` if OpenSSL is outside the absolute PATH.

With `--query`, supply the original RFC 3161 query and a TSA trust
bundle containing the certificate revocation lists needed to verify the
chain at the signed time. The manifest binds the query SHA-256 and the
nonce and revocation verification result. Replay a query-bound manifest
with the same query and trust bundle. For archived manifests, use their
recorded verification tools and inputs.
[RFC 3161 timestamp requests](https://www.rfc-editor.org/rfc/rfc3161#section-2.4.1) ·
[OpenSSL timestamp verification](https://docs.openssl.org/3.5/man1/openssl-ts/#timestamp-response-verification)

The compact manifest records aggregate results, requested model identifiers,
and fingerprints for the evaluator, software and archived evidence. The
raw tasks, candidate answers, private checks and endpoint addresses stay
in the controlled archive. Verify recreates the exact manifest bytes. A
reviewer may sign those bytes and a second operator may verify the signature
against a separately provisioned signer list.

```bash
ssh-keygen -Y sign -f RELEASE_REVIEWER_KEY -n graybench-holdout-release-v1@github.com RELEASE.json
uv run --locked --extra dataset python ../docs/reliability-evidence/build_holdout_release.py verify \
  "${inputs[@]}" "${release_inputs[@]}" "${reviews[@]}" \
  --query COMMITMENT.tsq --approval RELEASE.json.sig RELEASE_SIGNERS RELEASE_REVIEWER
```

The manifest records technical evidence for review. Independent task
authorship, signer and timestamp trust, and publication decisions require
reviewer evidence and approval.

Windows and Linux reproduced the same manifest from the archived synthetic
pair. Both verified the disposable release signature and the retained
timestamp query. The verifier rejected a changed report, swapped ledgers,
a corrupted database, an altered publication claim and the wrong signer.
[Archive verification receipt](artifacts/holdout-release-smoke-2026-12-01.json)

On the integrated engine, Linux and Windows reproduced a query-bound
manifest from a new synthetic Normal and Hard comparison. Both rejected
an alternate nonce, a trust bundle without the revocation list, and
replay of the query-bound manifest with the query omitted. The
receipt-only workflow also replayed a separate synthetic manifest.
The four answer requests went to a local fixture endpoint.
[Query-bound fixture receipt](artifacts/holdout-query-release-fixture-2026-12-03.json)

The current engine repeated the full workflow on the existing synthetic
Normal and Hard pair. Linux ran six Protected controls in the pinned image
and reproduced the expected four passes and two failures. One disposable
approval left the fixture pending. Two advanced it to campaign creation.
The resumed comparison received exactly four authored fixture answers.
The recording loopback endpoint checked each request against the expected
public prompt and settings. The paired differences were +100 percentage
points for Normal, −100 for Hard, and zero with the pair kept together.

Windows verified the controls and replayed both archived ledgers, the
original timestamp query, and the disposable release signature offline.
Both platforms reproduced the same manifest digest. Linux rejected a query
with a different nonce and replay without the original query. The rehearsal
used zero hosted model calls and left publication eligibility false. Its
tasks, answers, reviewer keys and timestamp authority were synthetic.
[Current engine rehearsal receipt](artifacts/holdout-query-release-1d73640-2026-12-08.json)

When restricting a Windows verification subprocess's environment, preserve
`PROGRAMDATA` for the Windows-supplied OpenSSH verifier. On the tested
OpenSSH for Windows 9.5p2, its timed `ssh-keygen -Y verify -O verify-time=…`
failed when that variable was omitted. Restoring the variable verified the
same signed statement and release archive. Git for Windows OpenSSH 10.3p1
also replayed the archive successfully.
