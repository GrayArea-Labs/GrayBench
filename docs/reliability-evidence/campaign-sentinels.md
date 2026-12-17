# Reference checks before and after a campaign

A guarded campaign freezes an ordered roster of authored controls before run
creation. Each control refers to a scheduled task and declares a known
expected verdict of `pass` or `fail`. At least one expects a pass. Both phases
exercise the same controls through the exact task judge, parser, runtime image
and resource settings frozen for candidate answers.

The plan holds completion digests. The control file stays on the evaluator
host. The control text is never included in a generation request. Completed
phase evidence includes the exact authored text and judge receipts, so a ledger
bundle that includes these records should be handled as private when the
controls are private.

## Run a guarded campaign

Use an existing native or protected development setup, or create a graph
campaign with `campaign-plan --protocol-version 3.3`. A control file is an
ordered JSON array. Every item supplies `case_id`, `task_key`, `expected`
and `completion`. For a protected hard Task 2 setup, these controls exercise
the Bell-state check with both a correct and an incorrect output.

```json
[
  {
    "case_id": "phi-plus",
    "task_key": "hard/qiskitHumanEval/2",
    "expected": "pass",
    "completion": "def bell_amplitudes():\n    r = 2 ** -0.5\n    return [[r,0],[0,0],[0,0],[r,0]]\n"
  },
  {
    "case_id": "product-state",
    "task_key": "hard/qiskitHumanEval/2",
    "expected": "fail",
    "completion": "def bell_amplitudes():\n    return [[1,0],[0,0],[0,0],[0,0]]\n"
  }
]
```

The same plan flag is available on `native-create` and `campaign-create`.

```sh
graybench sentinel-plan SETUP.json CACHE CONTROLS.json SENTINELS.json
graybench protected-create SETUP.json CACHE RUN.sqlite --sentinel-plan SENTINELS.json
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before
graybench campaign-run RUN.sqlite RUN_ID CACHE
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase after
graybench summary RUN.sqlite RUN_ID
graybench verify-ledger RUN.sqlite
```

Both sentinel commands operate without a provider transport. If the local
daemon or a frozen image is unavailable, checking stops before making a
phase claim. The first successful check allows dispatch. The final phase is
available once the ledger contains all scheduled judgments. Until it passes,
the summary withholds the score and per-task outcome counts while retaining
returned and judged coverage. A failed or interrupted phase keeps the guard
closed. The ledger preserves model responses and original judgments for audit.

Each phase writes an immutable claim before execution. Replay binds the claim
and receipts to the run, frozen roster and recorded host contract. It checks
that the first pass preceded dispatch and that the second phase followed the
full judgment roster. Bundles carry the same evidence and can replay offline.

## Require a check for every task

Use `--require-every-task` to freeze a version 2 sentinel plan. For every
task key in the setup, supply at least one expected pass and one expected
failure. The incorrect answer should exercise an actual requirement of the
task. Completions for one task must have distinct text. A complete
143-task offline suite needs at least 286 controls per phase, regardless of
how many model answers are scheduled per task.

```sh
graybench sentinel-plan SETUP.json CACHE CONTROLS.json SENTINELS.json \
  --require-every-task
graybench campaign-create SETUP.json CACHE RUN.sqlite --sentinel-plan SENTINELS.json
```

Creation and ledger replay validate the recorded method. Both phases
reconstruct the plan with that method and the same ordered controls.
The run summary reports the method and controlled-task count. The default
version 1 smoke-check method retains its existing plan format.

## Resume a large reference check

Use `--checkpointed` to freeze a version 4 plan with the same per-task
requirements. The ledger commits a claim before each control executes and a
receipt after it finishes. The last receipt and the synchronous phase result
commit together. Replay checks the order and identity of each claim and receipt.
Paired batches must use the same control method.

```sh
graybench sentinel-plan SETUP.json CACHE CONTROLS.json SENTINELS.json --checkpointed
graybench campaign-create SETUP.json CACHE RUN.sqlite --sentinel-plan SENTINELS.json
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before --max-controls 20
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before
```

After a planned stop between controls, run `sentinel-check` with the same phase,
control file, setup and host. It picks up at the next control. A claim without a
receipt leaves that phase unresolved. Resuming the phase returns
`unresolved_control`. The surviving evidence remains in the ledger and
dispatch or scoring stays blocked. A recorded failure stays in the phase
result. A completed phase on an
open run returns its saved result, even if the Docker
runtime is currently unavailable. Concurrent checks on the same ledger
report `sentinel_phase_busy` while a checker holds its `.sentinel-lock`
file next to the ledger. Keep the file in place while checks are running.
The lock releases when the checker exits, and bundles carry the ledger
evidence without the live lock file. The summary shows
the completed control count for each phase. Dispatch and scoring retain
their existing gates until the corresponding phase passes.

Version 3 records contain receipts and use their original replay rules.

## Monitor batch controls

Use the same engine environment that created the run. From a second terminal
in the engine directory, inspect the ledger without submitting a provider
job or starting another checker.

```sh
graybench batch report RUN.sqlite RUN_ID
graybench batch status RUN.sqlite RUN_ID
```

During a checkpointed phase, `controls.before` or `controls.after` can
read `unresolved` between the current control's claim and receipt.
Check whether the original command is still running on the evaluator
host. The same state can persist after an interruption, so confirm the
worker's identity and execution state before taking recovery action.
The lock filename stays on disk after its lock is released.

A shard marked `ready` has no submission claim. Dispatch still requires
the complete opening control phase and its other recorded gates.
The planned count is the number of control answers. One control can
exercise many layouts before its single receipt is recorded. The
[Task 62 BB84 judge](protected-task62-bb84-value.md#current-sandbox-qualification-plan)
checks 1,364 inputs for a valid full control.

To stop at a planned control boundary, start a phase with
`--max-steps`. Continue from that boundary with the same ledger, phase
and controls. An interruption after a claim leaves the phase unresolved
and preserves the existing evidence. Use a separate ledger for a
replacement run. If a provider submission was already claimed, resolve
it through the [batch recovery procedure](../../engine/README.md#run-a-provider-batch)
before making another submission.

## Verification with local HTTP and Docker

The four Normal and Hard rehearsals ran Native and Protected Value
campaigns against the rebuilt evaluator. Each used one pinned task and
two scripted responses from an authenticated loopback HTTP endpoint.
Native used the Ollama adapter and Protected Value used the Gemini adapter.

The initial dispatch was stopped before the first control. Each run
resumed its checkpointed preflight, then resumed generation after saving
the first response. The two answers were judged inside Docker. The report
withheld the score until both final controls passed, then recorded one
pass and one failure. The ledger bound both requests, compressed responses,
and judgments to the run. Each exported bundle replayed in the Linux
environment and separately on Windows without a provider connection.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `73ad75dbcc973a249f914e700e6f47c9c3451d3750b67b6f9abd251c3a5e7d39` |
| Evaluator manifest | `0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac` |
| Four loopback bundles | `bfd973b0e1c93cee328f2943a26876dda9e0f887829b0d4ad0dbe287e78e4427` |

## Verification

Version 3 tests reopen a partial ledger, verify its bundle, and resume after
both a Python interruption and abrupt process exit. They also check that a
second checker can identify a busy phase without blocking another ledger
write. Replay rejects receipts copied from another case and a result that
claims a complete phase with only a partial roster. Normal and Hard CLI
fixtures check the dispatch and score gates with both passing and failing
final phases. The fixture model responses come from a local test server.
Two additional Normal and Hard runs split each phase into two invocations
and ran both production judge workers as allowlisted local subprocesses.
Each suite completed four controls per phase, and both bundles replayed.
The focused regression passed 131 tests. The separate worker run passed
all four Normal and Hard cases across versions 2 and 3.

Twelve archived ledgers replayed with identical chain heads, row bindings,
guard states and receipt digests under both engine versions. They contain
eight version 1 fixture runs, two completed version 2 fixture runs, and
two pending version 2 full-suite plans.
The archived replay evidence has SHA-256
`5a39f2d9d10af2eab3975e9acc213bcf47b026d8d8127a16167b6bca20a59967`.

Both version 3 offline plans froze 286 controls for 143 tasks per suite.
All 286 request paths and bodies matched the prior plans. In each suite,
131 judge manifests changed only in their engine-source fingerprint.
The other judge manifests matched exactly. The runtime preflight stopped
on the unavailable frozen Docker image, before any control receipt or
provider transport was created. Both ledgers verified with the first
phase pending and zero generation attempts.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `11970aba1e25077ad7515db800632854c39b0548a86de645a7f04cf3c73293c5` |
| Version 3 full-plan rehearsal | `601abe01b4f15d3bcf3dbef087dddf6a337bf9245f2c66e618f27b01f4fc84f4` |

The version 2 planning fixtures froze 286 controls for each 143-task
offline suite and rejected incomplete and duplicate controls. Both
saved ledgers replayed with dispatch still awaiting the first phase.
These two fixtures check whole-suite planning and ledger integrity.

Separate normal and hard two-task fixtures ran four controls per phase
through the production value and graph workers in local subprocesses.
Both phases passed in each suite. Edits to the saved control inputs
failed before a phase claim. Between phases each fixture sent two
requests to a local test server. The four version 2 bundles replayed,
and the four saved version 1 ledgers retained their guard states and
receipt digests. The focused regression passed 63 tests. These checks
used zero live model calls and no Docker containers.

Four protected fixture campaigns covered normal and hard, with a passing
and a failing final phase in each suite. The CLI held dispatch until the
first controls passed, and each campaign made exactly one request to the
local fixture. The sentinel checks made no HTTP requests. Both failed final
phases withheld the summary score and outcome breakdown while the archived
judgment remained present. The native normal and hard setup checks froze
their pinned reference controls before dispatch.

All four bundles replayed offline. The local
`outputs/campaign-sentinel-loopback-20261128.json` receipt records the
exact engine source and both phase digests. Bundle manifest SHA-256 values
are listed below.

| Suite | Passed final phase | Failed final phase |
| --- | --- | --- |
| Normal | `254216ede75dbf3bfe95356e516b18d753e3f94c58205846923affdb99cb45cb` | `fd95bb045b2d1d5ca100e6b5144fe7861f4c311e2fe1f0a1de35770299e7d653` |
| Hard | `f23eadad99e23bd4d0eef568b9061ea8eaf0e8f784ceb5fcee8fbaa1155616e8` | `e00e1c996284f6d7cec49c4f0a4a85a548bf7bdd618852692f86cf0477d50476` |

The fixture used only authored code. It exercised production scheduling,
the ledger and the protected semantic checker with a local subprocess
runner. It made zero real model calls and used no Docker container.

## Scope

The guard screens the selected controls at two points and uses the campaign's
existing local evidence. Its pass does not establish complete oracle adequacy,
continuous hardware stability, trust against an operator who controls the
ledger, or publication eligibility. Independent runtime qualification and
task admission remain separate.
