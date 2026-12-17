# Integrated qualification of GrayBench PRs 4–8

The five PR heads listed in the receipt merged cleanly, in order, into a local
checkout from `d61085711ec80ebca16347ea76728ce35a40fdbb`. The resulting Git
tree was `87bd8af188539a3eaf57be3e1587590b5fbf7a6d`. Locked non-editable
installs on Linux and Windows produced the same tested engine digest. The
receipt binds the exact input revisions and evaluator images.
[Machine-readable qualification receipt](artifacts/pending-pr-integration-2026-12-03.json)

| Check | Observed result |
| --- | --- |
| Full Linux regression | 4,434 passed, 18 skipped, 6 expected failures, 0 failures |
| Native Normal and Hard | 286/286 expected reference verdicts per suite |
| Protected Normal and Hard | 286/286 expected reference verdicts per suite |
| Adapter request parity | 3,432 identical prepared requests after excluding the adapter-source digest |
| Historical IBM Qwen ledgers | 298 judgments verified with their original analysis source |
| Unsigned Protected review packet | 12 files reproduced on Linux and the manifest verified on Linux and Windows |

For each suite and track, the reference run used one expected pass and one
expected failure for each of the 143 offline tasks. Both platforms verified
the four completed ledger bundles. The Protected replacement runs used the
same frozen plans and controls as the interrupted attempts. A 30-minute
limit in the local test wrapper had stopped each original run after 265
completed controls. Both partial ledgers verified as unresolved. The
replacements stopped only between controls and reproduced all 530 earlier
verdicts before completing the remaining cases. The qualification made
zero model requests.

The Protected comparison preserved all 286 trusted input digests.
Twenty-four judge manifests matched exactly. The remaining 262 changed
only in the full engine source manifest recorded by their recipes. The
Native execution comparison matched all 286 configurations after
accounting for the cohort digest. Historical Qwen bundles verified under
their frozen engine and correctly required that engine for replay.

The focused Windows run passed 118 tests and skipped 11. Windows
Application Control blocked Qiskit's `_accelerate.pyd` in the other
four, and a direct import reproduced the same block with the same
extension bytes under the original and integrated installs. All four
passed on Linux. The changed Python files also passed Ruff checking and
format verification. The repository-wide check reported six existing
findings in unchanged files.

The private workspace archive retains the sealed ledgers, full test
outputs and unsigned review packet. These checks qualify the tested
integration for development. Independent review and independently
authored holdout validation remain open.

## Protected reviewer handoff

The refreshed packet reconciles the earlier targeted evidence across
all 286 offline cards. The audit matched the exact trusted input and
execution settings for all 262 recipe cards and the complete private
case roster for all 24 structured-value cards. Earlier control logs
retain their original source identities.

The integrated judge matched 42 fresh controls for Tasks 28, 51 and 96
across Normal and Hard. The unsigned reviewer notes link those controls
to 30 public requirements and all 10 new task-card findings. Linux and
Windows reproduced the 14 packet files, three review targets and focused
notes. Removing one finding link caused verification to fail.

The archived targets cover all recipe cards, all structured-value
cards and the six cards with new findings. The receipt binds the
portable private archive and its predecessor. Independent assessments
remain pending.
[Integrated handoff receipt](artifacts/integrated-protected-review-handoff-2026-12-03.json) ·
[Original targeted handoff](current-admission-review-packet.md#complete-targeted-control-handoff)

## Current combined review evidence

The review branch combines PRs 4–11 and the saved-answer correctness audit
from PR 8. The receipt binds the focused test runs and the portable Protected
reviewer packet to the same `engine` Git tree.

| Verified check | Result |
| --- | --- |
| Full Linux regression | 4,456 passed, 19 skipped, 6 expected failures, 0 failures |
| Focused Linux regression | 515 passed, 1 skipped |
| Focused Windows compatibility | 324 passed, 29 skipped |
| OpenAI Responses Batch through a local fixture | Native Normal and Protected Hard both completed and replayed |
| Protected reviewer packet on Windows | All 14 files and three review targets reproduced from the private archive |
| Frozen Protected review targets | 262 recipe cards, 24 structured-value cards, and six cards with new findings |

The packet binds 42 fresh control verdicts to 30 public requirements and 10
findings. The signed-holdout verification used a synthetic timestamp fixture
to check the query nonce and revocation evidence on Linux and Windows. The
private task inputs, oracle files, and unsigned notes are retained in the
local archive. Independent assessments and independently authored holdout
validation remain pending.

[Integrated reviewer receipt](artifacts/integrated-reviewer-receipt-2026-12-07.json) ·
[Saved-answer correctness audit](native-normal-replay-and-qwen-baseline-2026-12-03.md#saved-answer-correctness-audit)

The full regression used Python 3.12.14. The receipt binds the tested engine
tree to the integrated review branch and records the Linux and Windows logs
and JUnit digests. The two Batch fixture tests used recorded protocol data and
made zero hosted model requests. They verified scoring and offline replay
through both task tracks.
[Full regression receipt](artifacts/integrated-full-regression-2026-12-03.json)

## Consolidated review with both Protected judge fixes

The consolidated review branch combines the earlier integration with the
Task 1 and Task 114 return-handling fixes. Its engine tree is
`df9aee4c4f53aee50d904f1554ddddff26408dcd`. The targeted Windows suite
ran on Python 3.12.14 and recorded **404 passes, 96 skips, and zero failures**.
It covers the provider adapters, Batch workflow, extraction policies,
saved-answer replay, and Protected return-contract planning. Ninety-four
skips require evaluator images or Docker fixtures. The full Linux regression
for this same engine tree is underway.
[Windows test list and results](artifacts/consolidated-windows-2026-12-07.json)
