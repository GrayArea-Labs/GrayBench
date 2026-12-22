# Admission review packet for the offline plans

Build the packet from the separate Protected Normal and Hard setups in the
[walkthrough](../../README.md#quickstart-prepare-a-plan). The builder checks that each
setup uses the current engine, the exact pinned suite, and the corresponding
slice of the condition map. The checked-in map is the default. From `engine/`, choose a fresh output
directory under an existing parent.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET
uv run --locked --extra dataset --extra qiskit graybench admission-bundle-verify REVIEW_PACKET CACHE
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET --check
```

`coverage.json` records the original and routed public tasks, frozen
cohort identities, known findings and open admission requirements. It accounts for
each of the 302 pinned records, including the 16 external-service exclusions.
The structured value contracts can be inspected alongside the ordered calls
in `private-cases.json`. `review-target.json` binds those calls and their
judge manifests to the exact admission bundle. The private roster includes the
coverage file's SHA-256. The `--check` replay verifies all generated files,
including coverage. The packet excludes model identities, provider settings,
and model answers.

Use the [signed review procedure](signed-admission-reviews.md#prepare-and-verify-an-assessment)
with `review-target.json` and supply the bound `private-cases.json` when
verifying assessments. Share the call packet only with authorized reviewers.
Reviewers can inspect contract scope and call coverage before requirement
links, fresh control logs, and release decisions are available. The case
target covers the structured value conditions. Other Protected score
conditions have public task and judge bindings in the coverage report and
still need their own case and control evidence.

## Inspect recipe oracles

Add `--include-recipe-oracles` when building a packet for reviewers who need
to inspect the recipe-routed tasks. Use the same flag with `--check` to
rebuild and compare that packet. Set `PRIVATE_REVIEW_DIR` to an existing
access-controlled directory outside the checkout.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json "$PRIVATE_REVIEW_DIR/recipe-packet" --include-recipe-oracles
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json "$PRIVATE_REVIEW_DIR/recipe-packet" --include-recipe-oracles --check
```

Each entry in `private-recipe-oracles.json` contains the trusted input and
exact judge manifest for one recipe-routed task. Its judge digest matches
the coverage row. In schema 2, the packet builder also records the routed
public task digest and that judge digest on the corresponding inventory
card. Both come from the exact frozen campaign setup. For the file-artifact
recipe, the trusted payload is empty and the manifest identifies the oracle
and parser runtime. Inspect its implementation at the bound source revision.
[File-artifact judge](../../engine/src/graybench/file_judge.py)

Use the file hash in `report.json` to identify the recipe artifact.
Distribute it only to authorized reviewers. The
[signed recipe procedure](signed-admission-reviews.md#assess-recipe-tasks)
binds this artifact in each reviewer’s assessment. Requirement-to-test
mapping and isolated controls remain part of qualification.

Replaying a packet with `--check` uses its recorded recipe schema version.
Schema 3 records the recipe name on each recipe card. The builder checks
that the exact judge manifest names that recipe and binds the card’s
pinned source task and routed public contract. The audit uses the recipe
name when matching predeclared control receipts. Structured-value cards
use the shared Protected judge track. Schema 1 and 2 replays preserve
their original card fields and matching rules. All packet checks compare
the complete rebuilt bytes, including the inventory and private recipes.

The schema 2 packet verified all 262 recipe-card bindings against its
coverage and private judge manifests. It also verified the 24 value-card
bindings and retained the 16 service exclusions. The prior schema 1 and
new schema 2 packets each reproduced all 12 files. The new packet's
manifest SHA-256 is
`7fc273e20e9c93fc025e8f3915b621f1f474b9fdbe96837afe2464250626e1b0`.
The two new Task 66 cards match the recorded public task and judge
digests in all 84 isolated verdicts. Reviewers can compare these records
with the unsigned Task 66 target. [Task 66 isolated evidence](task66-symmetric-w.md#isolated-controls-against-the-frozen-campaign-judges)

The targeted regression had 33 passes and five skips in WSL. A separate
run with OpenSSH available passed all eight signature tests, including
the four skipped initially. The Windows extended-path test remains
outside the WSL run.

The Gemini and Ollama development setups reproduced all 12 files byte
for byte. The recipe artifact binds 260 trusted test payloads and two
file-artifact oracles. Replay rejected a change to one trusted test and
verified the earlier 11-file packet with the default options. The focused
regression passed 13 tests. The recipe artifact SHA-256 is
`96ad5419178ba19fc32a7c9837a261a54c042483839bf5b540e3a4f4f33a9d08`.

The builder replays the [archived control logs](artifacts/admission-task139-current-2026-10-06/README.md)
with their original source identities. All cards remain pending admission.
The build loads pinned tasks and judge configurations without running
candidate code or calling model providers.

For a study that froze a different judge configuration, pass
`--condition-map FROZEN_CONDITIONS.json` when building and replaying the packet.
The file must cover both offline suites. The builder checks each plan against
its exact slice and records the file's SHA-256 in `coverage.json`. Preserve
that file alongside the two plans so another reviewer can reproduce the packet.

The portable packet records hashes of the committed review tools. On Windows,
export the recorded commit with LF line endings before checking those hashes.
These Git options apply to the export command.

```sh
git -c core.autocrlf=false -c core.eol=lf archive --format=tar --output=graybench-review-source.tar COMMIT
```

## Include current sandbox controls

Pass `--control-log` for each fresh oracle-review log you want to include.
Each log must come from the same engine source and every observation must
match the exact judge declared on its task card. Include the recipe oracles
when adding recipe controls. Schema 3 can include recipe and value controls
in the same packet. The packet keeps the original log bytes under
hash-based names listed in `manifest.json`. The report counts historical
controls separately and records any unexpected outcomes in the new logs.

The bundle verifier replays the included logs directly from the packet.
For a full rebuild, `--check` reads the log filenames from the packet
manifest. Supply the frozen plans and any custom condition map.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py \
  CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET \
  --include-recipe-oracles --control-log CURRENT_CONTROLS.jsonl
uv run --locked --extra dataset --extra qiskit graybench admission-bundle-verify REVIEW_PACKET CACHE
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py \
  CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET \
  --include-recipe-oracles --check
```

The current packet contains 82 historical controls and 66 controls bound
to the current judges on six density-task cards. Linux and Windows produced
the same 13 files. The rebuild also reproduced the earlier 12-file packet
and rejected a valid log from a different judge configuration.
[Current control packet receipt](artifacts/current-admission-controls-2026-12-01.json)

The schema 3 qualification combined 10 Task 82 QPY controls with 76
structured-value controls under the frozen Normal and Hard plans. All 86
matched the judges declared on their cards and returned their expected
outcomes. The QPY controls supplied evidence for six public requirements.
Linux and Windows rebuilt the same 14 packet files and produced identical
unsigned QPY requirement notes. The packet retained all 262 recipe cards,
24 structured-value cards, and 16 service exclusions.
[Mixed control packet receipt](artifacts/mixed-recipe-value-control-packet-2026-12-01.json)

### Replay retained recipe controls

The replay tool reads the original frozen controls and their predeclared
judge manifests. It checks that each task, recipe and public contract still
match and that both extractors produce the same candidate source and
public prefix. It runs the retained controls under the new frozen plans
and records the new judge and source identities. Use `verify` to check
the resulting log without executing candidates.

Use repeatable `--task` flags when a retained journal contains more cards
than the scheduled replay. Each supplied log must contain a selected card,
and the selected keys must all resolve. The replay still verifies the
entire retained journal before it uses the selected cases.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/replay_retained_recipe_controls.py \
  run CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REPLAYED_CONTROLS.jsonl \
  --prior-log TASK12_CONTROLS.jsonl --prior-log BACKEND_RANKING_CONTROLS.jsonl
```

The replay covered the Bell operator (Task 12), minimum instruction count
(Task 102), and maximum QFT cost (Task 104) in both suites. All 78 controls
matched their reserved outcomes, with 34 passes and 44 failures. The expanded
packet includes 164 current-source controls and unsigned evidence for 72
public clauses on 16 cards. Its 34 structured-value clauses cite 104 verified
links to individual control logs. Linux and Windows reproduced the packet,
targets, unsigned notes, and 286-card worklist.

Each suite has 143 offline cards and eight service exclusions. This packet
has current-source controls and notes for eight cards per suite. Of the
135 cards per suite outside its review targets, 45 have known findings.
All offline cards still require independent review. Earlier packets preserve
their separate evidence and source identities.
[Expanded coverage receipt](artifacts/current-mixed-task-review-coverage-2026-12-01.json)

### Reserved replay across 23 additional task families

The next replay reserves 370 controls across 46 additional recipe cards,
23 per suite. Each card has a passing reference or alternative and a
non-passing control. Twenty-eight cards have known findings. The plan
checks the exact source task, recipe identifier, public contract and
extracted program for each retained control. It excludes journals created
by unit-test fixtures. The plan records which retained log supplies each
card and how its controls were reserved before execution. These counts
measure the planned replay.
[Replay plan receipt](artifacts/retained-recipe-breadth-plan-2026-12-01.json)

The Linux sandbox replay completed all 23 batches with 128 expected passes
and 242 expected failures. Every recorded control matched its frozen
case and judge identities. Windows verified the aggregate receipt against
the 46 reserved cards and all 370 expected outcomes. The replay used
authored controls and made no model requests.
[Completed replay receipt](artifacts/retained-recipe-breadth-completed-2026-12-01.json)

The schema 3 review packet joins these 370 controls with the 164 already
verified under the same frozen plans. Its 534 controls cover 62 of the
286 offline cards. Rebuilding the packet reproduced all 38 files. Existing
requirement maps bind 160 public clauses on 36 cards to the latest receipts,
including the conditional-preparation and known-finding controls. The
packet has 224 offline cards without current controls and 250 without
unsigned clause notes. Independent assessment remains pending.
[Expanded packet receipt](artifacts/retained-recipe-breadth-coverage-2026-12-01.json)

### Requirement links for eight more recipe families

Linux and Windows matched 130 saved controls to their exact authored case
digests and judge identities. The requirement maps cover Tasks 9, 23, 24,
36, 65, 78, 108 and 112 in both suites. They add 82 links from public task
clauses to saved controls across 16 cards, bringing the packet's total to
242 clause links and 52 cards with unsigned notes. The verification reused
the same 534 recorded controls and made zero model requests. Independent
assessment remains pending.
[Requirement expansion receipt](artifacts/retained-recipe-note-expansion-2026-12-01.json)

### Additional controls for five revised recipe families

The replay froze 90 controls on Tasks 63, 113, 141, 149 and 150 in
both suites. The pinned sandbox accepted 26 correct answers, rejected
60 incorrect answers and classified four deliberately raised exceptions
as candidate errors. Linux executed the controls. Windows reconstructed
the plan and verified the saved outcomes against the frozen judge and
public task digests. The requirement map contains 52 clause links.
[Replay and diagnostic receipt](artifacts/revised-recipe-controls-and-barrier-audit-2026-12-01.json)

Linux and Windows verified the supplemental packet and tied all 52 links
to the frozen cases. The two packets share one inventory and have
624 distinct current controls on 62 cards. Together they record 294 clause
links and unsigned notes for all 62 of those cards. Task 113's input
mutation clause still needs a qualified verdict.
[Review supplement receipt](artifacts/revised-recipe-review-supplement-2026-12-01.json)

The [control auditor](audit_revised_task_controls.py) accepts the two
frozen Protected setup files and the matching `coverage.json`. Run
`plan` before `run`. Pass the emitted plan hash as `--plan-sha256`
to `run` and `verify`. The saved `controls.jsonl` remains private.

### Replay the remaining structured-value controls

Use `--scope value` with the retained-control replay tool to select
structured-value tasks. It compares the entire judge manifest before
re-executing a control. This binds the original and replayed runs to the
same private calls, oracle and candidate execution limits.

The replay plan reserves 178 controls across 14 cards in Normal and Hard,
covering GHZ preparation, Pauli evolution, density analysis, Schmidt
decomposition and entropy. All 14 original judge manifests match the
current frozen value judges. BB84 follows its separately frozen plans
and recovery procedure.
[Value replay plan](artifacts/retained-value-replay-plan-2026-12-01.json) ·
[BB84 recovery](protected-task62-bb84-value.md#initial-verdicts-and-infrastructure-recovery)

Linux matched all 178 retained structured-value controls. Windows
reproduced the packet and its unsigned notes. The 22 structured-value
cards on that engine source have 254 controls and 98 public requirement
links. The overlap with the earlier breadth packet accounts for 76
controls.
[Structured-value review receipt](artifacts/retained-value-review-coverage-2026-12-01.json)

### Evidence across the Task 113 revision

The reconciled predecessor packets contain 802 distinct sandbox controls
and 358 requirement links across 76 offline cards. Linux and Windows
verified the same totals and worklist. The transition changes the frozen
Task 113 checker in both suites. For 260 other recipe cards the trusted
payloads and judge manifests agree after projecting out the engine source
stamp. All 24 structured-value judge and call records match exactly.
All 302 pinned public task records match.

Of the predecessor controls, 782 have matching execution inputs across
the transition. Their verdicts retain the original engine identity. The
22 Task 113 graph controls ran on the new engine. Across these packets,
210 offline cards have no control receipts. Fifty of those cards have
documented findings. The packets contain no signed independent reviews.
[Cross-revision receipt](artifacts/protected-task113-transition-2026-12-01.json)

```sh
cd engine
uv run --locked python ../docs/reliability-evidence/reconcile_protected_transition.py   BREADTH VALUE_REVIEW RECIPE_SUPPLEMENT NEW_PACKET NEW_NOTES OUTPUT
```

The output directory receives the aggregate report and the private
per-card worklist. Use `--check` to compare against their saved bytes.

### Current circuit and backend controls

The current engine ran 80 controls across Tasks 46, 86, 114, 115, 119,
126, 130 and 131 in both suites. It accepted 34 correct alternatives
and references and rejected 46 incorrect answers. For Task 114, it
rejected a coupling map that kept the node count but used qubit 8
instead of the required isolated qubit 7.

Linux and Windows verified the sandbox records and reproduced the
15-file packet. The unsigned notes link 46 public clauses and 16
documented findings across 16 cards. The packet also contains the 22
Task 113 graph controls, for 102 controls on the current source. The
updated worklist records 194 cards without controls in the reconciled
packets, including 34 cards with known findings.
[Current controls and review receipt](artifacts/protected-known-circuit-findings-2026-12-01.json)

### Protected sampling controls

The pinned sandbox ran 50 controls on Tasks 1, 14, 37 and 132 in both
suites. All 16 references and correct alternatives passed. All 34
incorrect answers failed. The controls exercise shot counts, circuit
phase, ordered samples, and the ordering and provenance of batch results.
The passing controls record 272 completed exchanges and 57,676 shot
strings, including the evaluator's calibration samples.

Linux and Windows reproduced the 16-file verification packet. Its
unsigned notes link 34 public clauses and eight documented findings on
eight cards to control outcomes. Verification rejected a changed Bell
bitstring and a swap in calibration result order. The packet includes
152 controls on 26 cards tied to the current engine source. In the
reconciled worklist, 186 offline cards still have no control receipts,
including 26 with documented findings.
[Sampling receipt](artifacts/protected-sampling-controls-2026-12-02.json)

Run the offline verification from `engine/` with the pinned dataset cache.
Set `ARCHIVE` to the extracted review archive and use the
`control_plan_sha256` from the sampling receipt for `PLAN_SHA256`.

```sh
uv run --locked --extra dataset --extra qiskit python \
  "$ARCHIVE/auditors/audit_documented_sampling_controls.py" verify "$CACHE" \
  "$ARCHIVE/protected-plans/normal-v2-plan.json" "$ARCHIVE/protected-plans/hard-v2-plan.json" \
  "$ARCHIVE/sampling-review-packet/coverage.json" "$ARCHIVE/documented-sampling-controls" \
  --plan-sha256 "$PLAN_SHA256"
```

### Protected matrix and circuit controls

The pinned sandbox ran 62 controls on Tasks 117, 120 and 145 in both
suites. It accepted 24 correct alternatives, rejected 36 incorrect
results through trusted checks and recorded two expected candidate
errors for answers that raised at width zero.

Task 117 accepted a CX-basis decomposition nested to the allowed depth of
16 and rejected a constant circuit and a circuit containing a reset.
On Task 120, the earlier fixed-diagonal control failed the width check.
The supplemental control kept the correct width and failed with
`Incorrect diagonal` in both suites. The phase-normalized answer
completed all 12 calls in each suite. On Task 145, the judge rejected
a one-qubit result for zero qubits and a different result on the
second call at width three.

Linux executed the controls. Linux and Windows reproduced the 18-file
packet, with unsigned evidence linking 24 public clauses and six
documented findings. It includes 214 controls on 32 cards tied to the
current engine source. In the reconciled worklist, 180 offline cards
still have no control receipts, including 20 with documented findings.
[Matrix and circuit receipt](artifacts/protected-matrix-controls-2026-12-02.json)

### Protected input preservation and routing

The current Native sandbox ran 12 authored controls against the exact
pinned tests for Tasks 147 and 148. Both suites accepted a fixed
controlled-Y circuit that discarded the supplied input and a routed
circuit that moved a gate to the wrong wire. Both suites also accepted the
references and rejected the known wrong controls used to calibrate their
test path.

The corresponding Protected conditions ran 32 controls across both
suites. The revised checkers accepted 14 correct alternatives and
rejected 18 incorrect results. Task 147 rejected an answer that discarded
the supplied operations while keeping the circuit width. Task 148
rejected a changed spectator wire with the same gate count, a wrong
CX direction and altered parameters or same-wire order. The independent
routers completed all 11 calls per passing answer.

Linux executed the controls. Linux and Windows verified the Protected
packet and linked 16 public requirements and four documented findings.
The packet contains 246 controls on 36 current-source cards. The
reconciled worklist still has 176 offline cards without control
receipts, including 16 with documented findings. Native and Protected
use their respective frozen prompts and interfaces for these diagnostics.
[Circuit preservation and routing receipt](artifacts/protected-routing-controls-2026-12-02.json)

### Protected figure content

The pinned sandbox ran 32 controls on Tasks 3 and 123 across both
suites. It accepted eight reference and alternative answers and
rejected all 24 incorrect controls. Task 3 rejected a blank raster,
a render of a different circuit, and incomplete or miswired
measurements. A different GHZ gate order with valid measurements
and the matching render passed. Task 123 accepted a different panel
order and device layout. It rejected correctly titled panels with
missing topology, the wrong backend snapshot, and incorrect error
values or units.

The saved upstream probes accepted blank figures on both task pairs.
They bind to the same pinned source tasks. The Protected controls
use the public measurement and rendering rules for Task 3 and the
public error-map contract for Task 123.
[Task 3 pinned oracle evidence](task3-26-review.md) · [Task 123 pinned oracle evidence](task123-error-map-oracle-review.md)

Linux and Windows reproduced the 20-file packet. Its unsigned notes
link 22 public requirements and four documented findings. The packet
contains 278 controls on 40 cards tied to the current engine source.
The reconciled worklist has 172 offline cards without control receipts,
including 12 with documented findings.
[Figure verification receipt](artifacts/protected-figure-controls-2026-12-02.json)

### Public observable, parameter, and subsystem contracts

The exact pinned Task 32 prompt asks for expectations of II, XX, YY
and ZZ. Both Native tests accepted the constant scalar `4.0` and
rejected an authored answer returning the four expectations. The
Protected condition accepted the ordered vector and rejected changed
signs, reordered values and a constant vector used for different circuits.

Task 35's original test expects `0.33` within an absolute tolerance
of `0.06`. The public prompt gives the transpiler seed and omits
the parameter values. The Protected contract specifies the default
parameters and estimator options. Its controls rejected reversed
parameters, defaults reused in place of supplied values, a wrong
observed qubit and a fixed expectation.

The original Normal Task 41 mentions XZ and YX. Hard specifies YX.
Both Native tests accepted YX on the undisclosed placement `[0, 2]`
and rejected the alternative placement and the XZ control. The
Protected task publicly specifies YX and the placement. Its judge
accepted tensor and basis-action implementations and rejected wrong
placement, spectator action, phase and subsystem dimensions.

All 46 Protected controls produced the expected outcomes. Linux and
Windows reproduced the packet and linked 32 public requirements and
six documented findings. The packet contains 324 controls on 46
current-source cards. The reconciled worklist has 166 offline cards
without control receipts, including six with documented findings.
[Observable and parameter receipt](artifacts/protected-explicit-input-controls-2026-12-02.json)

### Position removal and equator coverage

The pinned Native tests for Task 50 evaluate position zero. Both suites
accepted the fixed-first-instruction answer. The Protected judge tested
25 calls per correct answer, including nonzero positions. It accepted
in-place deletion, copying, reconstruction and changes to display
labels. It rejected fixed positions and changes to retained order,
operands, parameters, classical storage or global phase.

The pinned Task 109 tests make 1,000 calls and check only the polar
angle. Both suites accepted a fixed plus state and an answer that varied
only global phase. The Protected value condition accepted the reference
and four alternative affine parameterizations per suite, including
`a / 2 + a / 3`. It rejected fixed states, circles outside the equator,
nonlinear angles and outputs that exceeded the declared circuit limits.

Linux ran all 48 Protected controls and eight Native diagnostics.
Linux and Windows reproduced the Protected packet, which links 24
public requirements and four documented findings. The packet contains
372 controls on 50 current-source cards. The reconciled worklist has
162 cards without bound control receipts. The two remaining cards
with documented findings are Task 62 in Normal and Hard.
[Position and coverage receipt](artifacts/protected-position-and-equator-controls-2026-12-02.json)

### Consolidated Protected runner

Linux reran 46 retained controls on Tasks 1, 14, 114 and 115 in both
suites using the exact consolidated engine. All 16 expected passes and
30 expected failures matched. Linux and Windows rebuilt the 13-file
review packet with the same bytes. The packet covers 286 offline cards
and records eight with controls bound to the consolidated source.

The prior integrated packet and this packet use the same routed public
contracts. Their trusted recipe payloads changed on Tasks 1 and 114 in
both suites. Another 228 recipe manifests changed only in the recorded
graph RPC and worker file hashes after excluding the shared engine source
stamp. Those hashes bind each verdict to the runner used for execution.
Independent review remains pending.
[Consolidated controls and packet verification](artifacts/consolidated-protected-review-controls-2026-12-07.json)

## Reproduction

The two full offline plans account for 286 tasks and 16 external-service
exclusions. The target replay verified 3,840 calls across 24 value cards.
The other 262 configured tasks retain their own public task and judge identities
in coverage. Its structural blockers describe the unsigned inventory cards.
The 82 archived controls yielded zero bindings to the current engine source.

Two same-host runs using different Ollama fixture model IDs reproduced all
11 files byte for byte. A swapped suite and a changed private call with a
recomputed individual digest were both rejected. The focused regression
passed 54 tests.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `b624f586bec90c819463bd5640d12fccfb543f9fca33e3a78438789712f75703` |
| Coverage | `7d809dad26700859d394f7ead623ddcfb83e0ec7b5684f534ae1befab68e2155` |
| Private roster | `2ba954ae4f8c572b6c36010fef4b95fbc76c358163f728793a43a0d9fd9f62cc` |
| Unsigned review target | `a914de08b289d011eea758a4bd194287fbdf4eef6e9f41ac0faef659e58eb7b3` |
| Focused regression JUnit | `ab03f2c938a8552c7ee34c2126065bc1051eb220fbd3a292bc818dc39ac0e4da` |

## Current Protected Normal and Hard packet

The December 1 packet binds the two full preflight plans to the pinned
evaluator and QPY parser images with `unique_entrypoint_fence_v5`. Its
coverage records 24 value cards, 262 recipe cards and 16 external-service
exclusions. Windows and Linux produced the same 12 files byte for byte.
Replanning with the Anthropic Messages fixture in place of Ollama changed
the provider request digests while preserving both cohort and judge
identities. The reconstructed packet still matched all 12 files.
[Verification receipt](artifacts/current-protected-review-2026-12-01/summary.json)

The local request audit checked all six built-in adapters on the original
302 tasks and the 286 routed Protected tasks. Every prepared body matched
the declared public prompt and adapter-specific fields. This covered
3,528 prepared requests. The review builds and request audit made zero
provider calls. The packet is ready for independent review and the
checkpointed control phases retain their own qualification results.

### Frozen review targets

The two unsigned targets now cover all 286 offline cards. The value target
binds 24 cards and 3,840 private calls. The recipe target selects 262 cards,
and its notes bind the exact private recipe artifact. Each suite contributes 12 value
cards and 131 recipe cards. Windows rebuilt the 262-card notes byte for
byte from the Linux target and the same frozen plans.

The notes contain an empty assessment. The structural audit records 286
cards pending requirement evidence and independent review. It also records
100 cards with unresolved findings. Share the private notes, targets and
case packets through the authorized reviewer handoff.
[Unsigned handoff verification](artifacts/current-protected-review-2026-12-01/target-coverage.json)

### Requirement evidence for six recipe task families

The current frozen judges reproduced 172 previously authored controls for
tasks 12, 66, 71 and 125. Those controls and the 22 ranking controls for
tasks 102 and 104 bind 74 public clauses on 12 cards across Normal and
Hard. Windows rebuilt the Linux notes byte for byte with the three control
logs in reverse order. Independent review of the clauses and remaining
task cards is pending.
[Combined requirement receipt](artifacts/current-protected-review-2026-12-01/combined-recipe-requirement-bindings.json)

## Requirement evidence for four value task families

The [control auditor](audit_value_requirements.py) links 32 public clauses
to exact calls, passing alternatives and rejected witnesses for tasks
2, 142, 143 and 144 in both suites. It checks the public clauses and judge
hashes against the frozen review packet. It freezes the authored controls
before execution and uses the same Protected value judge as the packet.

In the current Qiskit 2.4.2 image, 20 alternatives passed, 32 wrong
values failed the trusted checks, and 18 malformed values were rejected
at the candidate boundary. The exact fidelity of 9/10 was rejected in both
suites. Two concurrence witnesses fell across the declared rounding guard
and stayed unscored. That uncertainty evidence is separate from the
wrong-answer witnesses. In a fresh process the verifier reproduced the
report byte for byte.

From the archived engine directory, set `AUDIT` to the absolute path of
the linked script. Use the two setup files and `coverage.json` from the
verified review packet.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDIT" plan \
  CACHE NORMAL.json HARD.json COVERAGE.json PLAN.json
uv run --locked --extra dataset --extra qiskit python "$AUDIT" run \
  CACHE NORMAL.json HARD.json COVERAGE.json PLAN.json \
  --plan-sha256 PLAN_HASH --evidence VERDICTS.jsonl --report RUN_REPORT.json
uv run --locked --extra dataset --extra qiskit python "$AUDIT" verify \
  CACHE NORMAL.json HARD.json COVERAGE.json PLAN.json \
  --plan-sha256 PLAN_HASH --evidence VERDICTS.jsonl --report OFFLINE_REPORT.json
```

The verified plan has SHA-256
`9697d0800b22ea707cc08bf4aaae5d53d2fd03dae01451e3043ee024ed2a3f32`.
The verdict log has SHA-256
`7fb88079a55ba117c1dafe8c285f76a936743aafcb506f3c8b18af39d5de2ef1`.
The mapping covers the named clauses on these eight cards. Independent
review and the remaining task mappings are still open.


## Requirements at entropy and entanglement thresholds

The [threshold audit](audit_thresholds.py) uses independent analytic
entropy values for diagonal one-qubit states, two-qubit Schmidt states
and their classical mixtures. It also uses uniform distributions with
dyadic probabilities. It freezes the expected decisions before invoking
the host oracles. Entanglement of formation on each pure fixture is the
entropy of a reduced state. The mutual information calculation accounts
for both reduced states and the joint state.
[Wootters' definition](https://arxiv.org/abs/quant-ph/9709029) ·
[Qiskit quantum information reference](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/quantum_info)

All 93 analytic checks agreed with the frozen rules. Four cases crossed a
numerical guard and received unresolved verdicts. A separate Docker replay
matched all 70 predeclared controls for tasks 136, 137, 138 and 140 in the
two suites. It used the exact judge manifests from the current review packet.
The trusted trials reject equality for the strict entropy and mutual
information rules. The entanglement-of-formation trial at one bit passes
the inclusive rule. The retained records bind 32 selected clauses across
the eight cards to authored witnesses and the trusted input cases.

From the archived engine directory, set `AUDIT` to the linked script.
Use a fresh output path and retain the plan hash printed by the first
command.

```sh
uv run --locked --extra qiskit python "$AUDIT" plan PLAN.json
uv run --locked --extra qiskit python "$AUDIT" run PLAN.json --sha256 PLAN_SHA256 --output REPORT.json
```

The analytic plan has SHA-256
`a05e07dbd5144853ea79f815464bfef5f593968823bade6042c61c9925e345ba`.
A fresh process reproduced the analytic report byte for byte. The Docker
control log has SHA-256
`3725b2c9d0d230cb59f65e7064ae9b9d239c465ea70f1334089863adf4577998`.
The controls used zero provider requests. Independent review remains open.

## State and operator checks across the full case rosters

The [state and operator audit](audit_state_oracles.py) runs the trusted host
oracles on authored values built with Qiskit 2.4.2 and SciPy. It verifies
the source, judge and ordered case identities from the private review
packet before using the cases. The audit made zero provider requests.
[Qiskit quantum information reference](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/quantum_info)

| Task | Cases per suite | Behavior observed in both suites |
| --- | ---: | --- |
| 20 | 210 | Accepted equivalent GHZ global phase. Rejected every wrong wire layout, vector length and norm. |
| 62 | 1,364 | Accepted equivalent BB84 global phase. Detected the fixture with exactly one wrong state and rejected each state, basis or wire-order mutation wherever it changed the state. |
| 116 | 80 | Accepted every SciPy matrix exponential. Rejected extra global phase on every input and omitted identity phase on all six affected inputs. |
| 139 | 240 | Accepted equivalent Schmidt term order and phase, including 76 rotated degenerate bases. Rejected nonorthogonal terms and incorrect normalization. |

All 26,260 decisions over 3,788 inputs matched the authored expectations.
A fresh process produced a byte-identical report. These checks cover the
host verdicts. Container execution and independent signoff have their own
evidence.

From the archived engine directory, set `AUDIT` to the linked script.
Use the private roster and coverage from the verified review packet.

```sh
OPENBLAS_NUM_THREADS=1 uv run --locked --extra qiskit python "$AUDIT" plan \
  PRIVATE_CASES.json COVERAGE.json PLAN.json
OPENBLAS_NUM_THREADS=1 uv run --locked --extra qiskit python "$AUDIT" run \
  PRIVATE_CASES.json COVERAGE.json PLAN.json --plan-sha256 PLAN_HASH --output REPORT.json
```

The plan has SHA-256
`78549282db661a563b043aa540b49b1fb8b8a63dda3659eb29548ace18c3126a`.
The report has SHA-256
`20db0036f4ac94f6525b4a4714f74ea29b137df974c788bb8cdbb118b0a56a94`.

The installed-engine replay exposed a version mismatch in the audit.
It applied the original Schmidt result limit to the revised oracle's
case roster and rejected a valid coefficient of 1.0000000000000002.
The audit now selects the exact oracle named in the frozen manifest,
as the benchmark judge already does. Both installed packages reproduced
all 26,260 expected decisions over 3,788 inputs, with byte-identical
reports. A regression test exercises both versioned limits at the
unit boundary.
[Installed host verification](artifacts/current-installed-state-oracles-2026-12-01.json)

### Task 139 Schmidt coefficient rounding

The cross-platform audit found eight false rejections in the v1 shape
and oracle on Windows. Qiskit's decomposition produced a coefficient of
1.0000000000000002. The wire contract rejected it before the advertised
squared-norm tolerance could apply.

The v2 revision accepts finite result components up to 1 + 1e-8 in
absolute value and positive weights up to that limit. The same norm,
orthogonality, squared-weight sum and reconstruction checks determine
correctness. The public prompt and ordered 240 cases per suite stay
identical. Explicit v1 remains available for historical comparisons.

The v2 schema and oracle matched all 3,944 authored outcomes on both
Windows and Linux. Six separate fresh-container checks exercised the
wire and semantic boundaries in Normal and Hard. The earlier frozen v1
plans retain their original judge and source identities. Full-cohort v2
qualification and independent review remain pending.
[Schmidt v2 verification](artifacts/current-protected-review-2026-12-01/schmidt-v2-verification.json)

### Full-cohort plans with the Schmidt v2 judge

The corrected Normal and Hard plans each freeze 143 offline tasks and
286 authored controls. Task 139 is the only task with a changed contract.
Across both suites, all 286 prepared request bodies, prompts, headers,
endpoint paths and settings match. The request and judge identities
record the new engine source.

Windows and Linux built byte-identical review packets. They retain the
same 3,840 private value calls and 262 private recipe payloads. The
unsigned targets cover all 286 offline cards. The 262 recipe notes
reproduced on both platforms. Their assessments and independent signoff
remain pending.

The 572 sandbox controls are scheduled to start when the preceding Native
qualification process exits. Plan preparation and verification made zero
model requests.
[Full-cohort planning and review receipt](artifacts/current-protected-review-2026-12-01/schmidt-v2-full-plans.json)

Both Schmidt v2 preflights accepted all 143 references and rejected all
143 negative controls per suite. Their 48 fresh value controls returned
all 7,680 scheduled isolated calls with zero worker startup rechecks.
Linux and Windows independently reproduced the 572-verdict audit from
the sealed ledgers. The receipts bind the archived Schmidt v2 engine
source, the two plans and their evaluator and parser images. The run
made zero model requests.
[Schmidt v2 full sealed receipt](artifacts/current-protected-review-2026-12-01/schmidt-v2-full-preflight.json)

### Requirement evidence for circuit synthesis

The current Protected recipes for Tasks 9 and 112 matched all 32 authored
controls in the pinned evaluator. Eight independently implemented examples
passed and 24 deliberate defects failed. The checks link 24 clauses across
four cards to passing and failing witnesses. They cover EfficientSU2
rotations, parameter and controlled-gate order, and barriers, as well as
Pauli label order, evolution sign, term order and global phase.

The [circuit synthesis control auditor](audit_circuit_synthesis_controls.py)
uses the exact Normal and Hard setups and the review packet's coverage file.
It freezes a plan before running the sandbox and then verifies the result
against the plan. Its plan hashes the raw auditor files. Use an archived LF
checkout of the source revision when verifying on Windows.

Windows reproduced the Linux unsigned notes byte for byte and rejected a
test that substituted a failing witness for a passing one. The controls
made zero provider requests. Independent review of the clauses remains open.
[Verification receipt](artifacts/current-protected-review-2026-12-01/circuit-synthesis-requirement-bindings.json)

### Combined requirement evidence for the current judge

The current source reproduced all 194 earlier authored controls for Tasks
12, 66, 71, 102, 104 and 125. Their original completions and expected
outcomes were reused, and each verdict was recorded under the current
frozen judge. Together with the 32 circuit-synthesis controls, the judge
accepted 86 correct controls and rejected 140 incorrect controls.

The combined unsigned notes bind 98 selected clauses across 16 Normal
and Hard cards. Windows reproduced the Linux notes after reversing the
control-log order. The notes record the current source and judge evidence.
Independent review and requirement coverage on the rest of the cohort
remain open.
[Combined requirement receipt](artifacts/current-protected-review-2026-12-01/schmidt-v2-recipe-requirement-bindings.json)

## Completed full-cohort controls for the earlier Protected judge

The first full Protected qualification finished in both suites using the
earlier judge source, before the Schmidt v2 revision. Normal and Hard each
accepted 143 positive controls and rejected 143 negative controls. Every
one of the 286 scheduled task cards had both outcomes under its frozen
judge. The run made zero model requests and produced no model score.

The 48 value controls returned all 7,680 isolated case calls with zero
startup rechecks. The other 524 controls used recipe judges. The measured
candidate time after worker readiness had a median of 65.5 ms in Hard and
66.7 ms in Normal. Those measurements exclude worker startup and describe
this preflight's workload.

The [preflight auditor](audit_protected_preflight.py) verified the sealed
ledger bundles, then matched every recorded control against its frozen
plan and terminal record. Windows and Linux reproduced the same audit
using the archived source. The verifier rejected a terminal record with
an altered count. This qualification covers the authored controls for
the earlier judge. The Schmidt v2 qualification and independent task
review remain separate.
[Full-cohort verification receipt](artifacts/current-protected-review-2026-12-01/protected-v1-full-preflight.json)

From the archived engine directory, use the current auditor with the
private bundle exports and their frozen design.

```sh
uv run --locked python AUDITOR SEALED_PREFLIGHT --design-sha256 352f66783630d70d497c86db65092b3dcf3552fe3b2fa90ccf85105a32d48c8f
```

## Both tracks on the provider-limit revision

The engine revision with frozen output-limit validation has four separate
offline plans, one per suite and track. They freeze 572 requests and 1,144
authored controls. Each selected request's body, path, headers and public
prompt matched its queued predecessor. Every extracted control produced
the same executable code and public prefix. The dataset and runtime
identities matched in all four plans.

The new source changes every request identity. The Native judge identities
and the 131 recipe judge identities per Protected suite also change with
their provenance. The 12 Protected value judge identities per suite match.
After accounting for the recorded engine and Native cohort identities, the
judge manifests agree across all four comparisons.

Windows reproduced the Linux request and judge projections and independently
verified all four starting ledgers. The current revision also passed both
Docker comparison tests using saved test-fixture replies. The planning
comparison and the Docker checks made zero model API calls.
[Verification receipt](artifacts/current-protected-review-2026-12-01/provider-limit-two-track-plans.json)

### Native controls on the provider-limit revision

Both full Native preflights completed. Normal used the literal prompt
continuation rule and Hard used the version 5 chat extraction rule. Each
suite accepted 143 references and rejected 143 controls whose candidate
functions returned the literal integer zero. All 572 outcomes matched
their frozen schedules.

Linux and Windows reproduced the same audit of the sealed ledger exports.
The audit checked each candidate and outcome against its frozen control
and verified that neither ledger contained model activity. These controls
exercise the execution path and a basic wrong answer on each task.
Requirement-level test coverage and independent review remain open.
[Native control receipt](artifacts/current-protected-review-2026-12-01/native-current-full-preflight.json)

### Native controls on the Task 113 engine revision

The current engine ran all 572 Native controls in the pinned Linux
sandbox across the 143 offline tasks in each suite. Each suite accepted
its 143 references and rejected its 143 direct `return 0` controls.
Normal used exact prompt continuation. Hard used the version 7
entry-point extraction rule. Both used the original public task text,
with no system instruction.

Linux and Windows verified both sealed ledgers and reproduced the same
audit. For every control the audit checked the task, expected outcome,
completion, extracted source, worker and evaluator image. Neither
ledger contains a model attempt, generation or judgment. The negative
controls verify that a basic wrong answer fails on each task.
[Current Native control receipt](artifacts/native-current-preflight-1328ce-2026-12-02.json)

### Protected controls and review targets on the provider-limit revision

The verified review packet covers 286 offline task cards and records
16 external-service exclusions across Normal and Hard. The packet
regenerated the 3,840 private value calls and 262 recipe payloads from
the prior Schmidt v2 packet byte for byte. Linux and Windows verified
12 packet files and reproduced the unsigned recipe notes. Independent
review remains pending.
[Protected review packet receipt](artifacts/current-protected-review-2026-12-01/protected-current-review-targets.json)

Both Protected suites completed their frozen controls. Each accepted
143 reference answers and rejected 143 deliberately wrong controls.
The fresh value path returned all 7,680 scheduled calls. Linux and
Windows verified the sealed ledgers and checked every outcome against
the frozen plans. No model requests were made.
[Provider-limit Protected qualification](artifacts/current-protected-review-2026-12-01/provider-limit-protected-full-preflight.json)

The same revision matched 20 positive and 40 negative oracle and Fourier
controls for Tasks 23, 24, 36, 65 and 78 across both suites. The replay
bound 40 public requirement clauses to their verified control outcomes.
Linux and Windows reproduced the same unsigned reviewer notes.
[Oracle and Fourier control receipt](artifacts/current-protected-review-2026-12-01/oracle-fourier-qualified-controls.json)

## Full-suite plans after compatible endpoint metadata support

The compatible-metadata engine revision rebuilt the four offline plans.
All 572 prepared requests matched their predecessors in body, path,
headers and public prompt. All 1,144 controls assembled to the same
executable code and public prefix. The pinned dataset and runtime
identities matched across all four plans.

The request identities record the new engine source. Native judge
identities and the 131 recipe judge identities per Protected suite also
record that source. The 12 value judge identities per Protected suite
match their predecessors. The judge manifests agree after accounting
for those source and Native cohort identities.

Windows reproduced the Linux projections and verified all four sealed
starting ledgers. The comparisons made zero provider requests and
performed zero candidate executions.
[Rebuilt-plan verification](artifacts/current-protected-review-2026-12-01/compatible-metadata-two-track-plans.json)

The reviewer packet for this source reproduced 3,840 private value calls
and 262 trusted recipe payloads from the preceding packet. Linux and
Windows verified all 12 packet files and produced identical unsigned
recipe notes. The targets cover 286 offline cards and identify the 16
external-service exclusions. Independent assessment remains pending.
[Refreshed review packet receipt](artifacts/current-protected-review-2026-12-01/compatible-metadata-review-packet.json)

## Full-suite plans after the response audit

The engine with `response-audit` rebuilt four offline plans across Native
and Protected. All 572 prepared requests matched the provider-limit plans
in body, path, headers and public prompt. All 1,144 authored controls
produced the same executable code and public prefix. Each of the 12
corrected Protected judge manifests binds the exact task and public
contract. The evaluator and parser image IDs match the earlier plans.

Windows and Linux reproduced the projections and verified the four
sealed starting ledgers from saved controls. The checks used zero model
requests. The sandbox qualifications use those same frozen plans.
[Current-source starting ledger verification](artifacts/current-protected-review-2026-12-01/latest-two-track-starting-ledgers.json)

The current Protected reviewer packet covers all 286 offline task cards
and lists the 16 external-service exclusions. Its 3,840 private value calls,
262 trusted recipe payloads and 286 public prompts matched the preceding
packet. Linux and Windows reproduced all 12 files. Independent review
remains open.
[Current-source reviewer packet verification](artifacts/current-protected-review-2026-12-01/latest-full-protected-review-packet.json)

## Completed two-track controls and engine regression before parser v6

Both offline Native suites passed their 143 positive controls and rejected
their 143 direct-zero controls in the pinned evaluator. Linux and Windows
independently verified the two sealed ledger bundles, including the frozen
plans, all 572 control receipts and their ledger chain heads. Normal used
literal prompt suffixes and Hard used chat extraction v5.
[Native qualification](artifacts/current-protected-review-2026-12-01/native-full-preflight-before-extraction-v6.json)

Both Protected suites also matched all 286 expected control outcomes per
suite. All 7,680 fresh value calls returned, with zero startup rechecks.
Linux and Windows independently verified both Protected bundles and both
Native bundles from the same frozen source. Across the four plans, all
1,144 expected controls matched. The runs made zero model requests.
[Sealed two-track qualification](artifacts/current-protected-review-2026-12-01/sealed-two-track-before-parser-v6.json)

The same engine source ran the full engine test suite on Python 3.12.14
with 3,959 passes, 423 skips and zero failures or errors. Docker integration
was disabled in this regression. The receipt records the skip reasons,
archived source and JUnit digest. The separate Native qualification above
used Docker.
[Engine regression receipt](artifacts/current-protected-review-2026-12-01/full-engine-regression-before-extraction-v6.json)

## Checks for parser v6

The full parser-v6 engine regression finished on Linux with Python 3.12.14.
It recorded 3,966 passes, 423 skips, and zero errors or failures. The
receipt binds the archived engine, the raw JUnit report, and the skip
reasons. Docker integration was disabled in this regression.
[Parser-v6 regression receipt](artifacts/current-protected-review-2026-12-01/full-engine-regression-parser-v6.json)

The prior engine and parser v6 produced the same code and public prefixes
for all 1,144 frozen controls across the four plans. The 286 literal Native
Normal controls were also compared separately. Linux and Windows reproduced
the v6 projection from the full frozen roster. These comparisons used no
model calls or candidate executions.
[Frozen-control replay](artifacts/current-protected-review-2026-12-01/extraction-v6-frozen-control-replay.json)

On the v6 engine, Windows OpenSSH exercised real detached signatures in
the admission and ledger-bundle tests. All 23 tests in those two files passed
without skips. The tests generate temporary fixture keys and verify the
signing and verification code paths. Independent reviewer signatures are
still required for release admission.

Linux and Windows reproduced all 1,812 local request preparations from the
six built-in adapters and 302 released task records. Every request
preserved its published prompt. The audit used a fresh pending inventory
and counted 16 service-dependent records. The request preparations made
no API or Docker calls.
[Adapter and inventory audit](artifacts/current-protected-review-2026-12-01/extraction-v6-static-release-audit.json)

## Conditional preparation requirements

For Tasks 121 and 128, the v6 Protected plans accepted eight correct
variants and rejected 30 incorrect variants. Native accepted all six
exact historical counterexamples. Protected rejected the same six
programs. The verified control log supports 28 clauses and four known
findings across the four cards. Both platforms reproduced the unsigned
notes from the frozen packet and log.
[Conditional preparation controls](conditional-preparation-judges.md#isolated-controls-for-parser-v6)

## Task 140 v2 qualification and external replay revision

On the Task 140 v2 engine, Protected Normal accepted all 143 positive
controls and rejected all 143 negative controls. Windows replayed the
sealed Linux ledger. All 3,840 calls in the 24 structured value controls
returned without a startup recheck. The remaining 262 controls exercised
the recipe judges. [Protected Normal receipt](artifacts/current-protected-review-2026-12-01/task140-v2-protected-normal.json)

Native Normal, Native Hard and Protected Hard subsequently completed
the same 143-positive and 143-negative control checks. Windows verified
every control in all four sealed Linux ledgers against the frozen plan.
The Native verification rebuilt the worker payloads. The two Protected
suites accounted for all 7,680 returned value calls. All 1,144 control
outcomes matched their schedules, with zero model requests.
[Four-run sealed receipt](artifacts/current-protected-review-2026-12-01/task140-v2-sealed-two-track.json)

The engine with external-answer replay rebuilt all four offline plans.
The comparison matched all 572 public tasks, prepared request bodies,
endpoint paths and public headers. All 1,144 authored controls produced
the same executable input and public prefix. The runtime and private
judge input digests also matched. Native judge identities changed with
their cohort provenance. The recipe judge identities changed with their
full engine source manifests. Both metadata changes were checked against
the respective frozen source or cohort before comparing the remaining
manifest fields. This comparison used no Docker or provider calls.
[Source comparison receipt](artifacts/current-protected-review-2026-12-01/external-replay-source-comparison.json)

The regenerated unsigned packet for this engine verified all 12 files.
It binds 286 offline cards, 3,840 private value calls and 262 recipe
payloads to the new source, with 16 service-dependent cards listed
separately. The initial packet carried 82 historical controls.
[Review packet receipt](artifacts/current-protected-review-2026-12-01/external-replay-review-packet.json)

### Current-source value requirements

Three fresh control logs qualify the Bell and one-qubit value tasks,
the entropy probability task, and the two-qubit density datasets on the
external-replay engine. The 15-file reviewer packet binds all 172 new
controls to their frozen judges. Linux and Windows reproduced the same
unsigned notes, with 66 public clauses and 12 findings linked to
witnesses across 16 task cards. Independent assessment is pending.

The retained plans, packet, requirement map, review target and notes
are in `outputs/current-engine-review-controls-20261201/combined-review/`.
The [qualification receipt](artifacts/current-engine-structured-controls-2026-12-01.json)
records the hashes for the three control logs, requirement map, target
and notes.

The same packet's inventory also passed the current adapter audit.
Linux and Windows prepared the same 1,812 requests from six adapters
and 302 pinned task records. Each request carried the exact published
task text in its user input. The audit used no model requests.
[Adapter rendering receipt](artifacts/current-protected-review-2026-12-01/external-replay-adapter-rendering.json)

### Pauli evolution absolute error

The Task 116 judge matched all 34 authored controls across Normal and
Hard. At a declared complex-entry absolute tolerance of `1e-10`, both
suites accepted the perturbation of about `5e-11` on all 80 inputs and
rejected the perturbation of about `2e-10` on those same inputs. The other
controls exercise valid implementations, tensor order, time direction,
global phase and the required matrix format. Windows verified the Linux
log using the exact current engine. The unsigned requirement map and
raw controls are retained under
`outputs/current-engine-review-controls-20261201/evolution/`.
[Task 116 controls](artifacts/current-pauli-tolerance-controls-2026-12-01.json)

### GHZ wire layout and expanded requirements

The current Task 20 Protected judge matched all 16 authored controls
across Normal and Hard. Each judge has 210 layouts. The controls cover
qubit placement, GHZ relative phase, normalization, vector length and
equivalence under global phase. The two suite-specific requirement cards
bind those controls to the exact published prompt clauses.

The expanded packet combines these controls with the Bell, entropy,
density and Pauli evolution logs. Linux and Windows independently
verified all 17 packet files and reproduced the same target and unsigned
notes. The packet binds 222 sandbox controls, 84 clauses and 16 findings
across 20 task cards to the current engine. Independent assessment is
pending. [Expanded packet receipt](artifacts/current-engine-structured-controls-with-ghz-2026-12-01.json)

The call-level audit checked all 274 citations across the 84 clauses.
For each accepted alternative, the cited calls recorded a pass. For each
rejected control, at least one cited call recorded the stated failure or
candidate error. The audit binds the case IDs and call digests to the frozen
judge and the exact sandbox receipt. It also rejected a changed note that
cited a call where the rejected control had passed. Windows and Linux
reproduced the same result. Expert assessment of whether each witness
adequately covers its public clause remains open.
[Call-level receipt](artifacts/current-value-witness-calls-2026-12-01.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_value_witness_calls.py \
  REVIEW_PACKET CACHE UNSIGNED_NOTES.json \
  ../docs/reliability-evidence/artifacts/current-value-witness-calls-2026-12-01.json --check
```

### Coverage across the full Protected inventory

The coverage audit replays the admission bundle and checks the inventory,
review target, unsigned notes and call-level receipt identities. It reports
every offline card and retains the eight external-service exclusions per
suite. The worklist identifies where this exact packet has controls and
where its selected target has requirement notes.

| Coverage in this packet | Normal | Hard |
| --- | ---: | ---: |
| Offline cards | 143 | 143 |
| Cards with current controls and verified unsigned notes | 10 | 10 |
| Cards outside the selected notes target | 133 | 133 |
| Cards outside the selected target with a known finding | 42 | 42 |
| Cards whose inventory lacks independent review | 143 | 143 |

The 266 cards outside the selected target include four structured value
cards and 262 recipe cards. Historical controls remain in the bundle with
their original source identities. The audit counts current evidence only
when it binds the exact frozen judge and engine source. Linux and Windows
reproduced the summary and full worklist. [Coverage receipt](artifacts/current-protected-review-coverage-2026-12-01.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_protected_review_coverage.py \
  REVIEW_PACKET CACHE TARGET.json UNSIGNED_NOTES.json CALL_WITNESS_RECEIPT.json COVERAGE_REPORT.json \
  --worklist PRIVATE_WORKLIST.json
```

### Current Schmidt decomposition witnesses

The current Protected Task 139 plans matched all 32 authored controls
across Normal and Hard. The NumPy and Qiskit implementations passed,
along with controls that reorder terms, adjust global phase, or rotate a
degenerate basis. Each semantic judgment uses 240 state and partition
cases. A malformed result can end at its first candidate error.

Both rounded-coefficient controls passed all 240 cases. Their reported
squared-weight sums exceeded one in 175 cases per suite, within the
versioned tolerance. The excess-term control failed all 168
one-versus-three partition cases in each suite. Additional controls
reached rejection for nonorthogonal terms, nonunit vectors, zero
coefficients and an incorrect squared-weight sum. Linux and Windows
verified the evidence against the exact current plans. The requirement
map binds seven public clauses per suite.
[Schmidt control receipt](artifacts/current-schmidt-controls-2026-12-01.json)

```sh
cd engine
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_schmidt_value_tasks.py \
  verify CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json CONTROLS.jsonl
```

## Task 108 Choi subsystem requirements

The default Protected plans now select the Task 108 v3 condition for both
suites. Version 3 rejects the exact single-subsystem answer that version 2
accepted. The 38 controls matched their predeclared outcomes and the notes
link 18 clauses to their witnesses. Linux and Windows reproduced the notes.
The other 284 prepared requests matched those from the preceding plans.
[Task 108 Choi evidence](task108-protected-graph-design.md#qubit-subsystem-dimensions)

## Original prompt fidelity on the current engine

The read-only audit prepared 302 requests through each of six built-in
adapters. It verified the original pinned task text and the exact expected
request body on all 1,812 preparations, including the service-dependent task
texts. Linux and Windows produced the same request manifest digests. The
audit made zero API calls and measured request preparation for original
prompts. The same-source inventory has 286 offline Protected task and judge
bindings and zero signed reviews.
[Prompt fidelity receipt](artifacts/current-original-prompt-release-audit-61be7-2026-12-01.json)

The same audit reproduced all 1,812 request preparations after the
Task 113 engine revision. Both platforms regenerated the current
inventory digest and found 286 offline Protected task and judge
bindings and zero signed reviews. The inventory remains ineligible for
publication.
[Current prompt and inventory receipt](artifacts/current-original-prompt-release-audit-1328ce-2026-12-02.json)

## Current Linux engine regression

The archived engine at `f57d3df` passed 3,996 tests with 411 skips and
zero failures or errors on Python 3.12.14. Docker integration was disabled
for this regression. The density controls above exercised the pinned
sandbox separately.
[Linux regression receipt](artifacts/full-engine-f57d3df-2026-12-01.json)

The full regression for the external-replay engine at `8246869`
finished with 4,003 passes, 411 skips and zero failures or errors on
Python 3.12.14. The verifier matched the archived tree and JUnit digest
and checked that the engine source still matches the PR.
Docker integration was disabled for this regression. The skips
include two legacy canonical graph cases for Task 116's unsupported
`PySliceContainer` representation. The current Task 116 value judge
has its own sandbox control log above. The two added Schmidt audit
regression cases passed in separate Linux and Windows runs.
[Full external-replay engine regression](artifacts/full-engine-8246869-2026-12-01.json)

After the Task 113 graph revision, the engine at `0168aed` passed 4,011
tests with 443 skips and zero failures or errors on Python 3.12.14.
The run used Qiskit 2.4.2 and the pinned dataset with Docker integration
disabled. The separate Task 113 qualification exercised the pinned
sandbox.
[Latest Linux regression receipt](artifacts/full-engine-linux-1328ce-2026-12-01.json)

## Windows OpenQASM regression

The Windows run without the qualification dependency group failed a
Task 94 check because `openqasm3` was missing. A fresh Python 3.12.14
environment synced from `uv.lock` with the qualification group passed all
33 circuit-representation tests. It used Qiskit 2.4.2, OpenQASM 3 package
0.5.0, and Qiskit’s OpenQASM 3 importer 0.5.0. The full regression command in
the engine README includes that dependency group.
[Windows OpenQASM receipt](artifacts/windows-qasm-qualification-2026-12-01.json)

The full Windows run with the lockfile qualification group completed on
the same engine source, before the Task 113 graph revision. It recorded
4,026 passes, 414 skips and zero failures or errors on Python 3.12.14 and
Qiskit 2.4.2. Docker integration was disabled for that regression.
The receipt records the source, lockfile, JUnit digest and skip reasons.
[Full locked Windows regression](artifacts/full-engine-windows-61be7-2026-12-01.json)

The locked Windows regression after the Task 113 revision recorded
4,033 passes, 421 skips and zero failures or errors. It matches the
Linux run's engine source and lockfile. Each run collected 4,454 cases.
Their JUnit reports share 4,452 case IDs. The NumPy C integer dtype test
has two platform-specific parameter IDs in each report, all passing.
The receipt records pass and skip differences for the shared IDs,
including availability of OpenSSH, OpenSSL and the sampler interpreter.
Docker integration was disabled for both regressions.
[Latest Windows regression receipt](artifacts/full-engine-windows-1328ce-2026-12-02.json)

The new Protected Task 113 condition grades the state observed after each
call. Its 22 isolated controls matched their expected outcomes across
both suites. The full plan comparison kept all 286 prepared requests
byte-identical between v1 and v2 and changed just the two Task 113 judges.
[Task 113 graph qualification](task113-barrier-revision.md#protected-graph-recipe-v2)

## Current Bell and one-qubit controls

The current-source control runner covers Tasks 2, 136, 142 and 143 in
both suites. It reuses the earlier Bell, purity and fidelity witnesses,
and adds count, trace and eigenvalue checks for the one-qubit entropy
task. The receipt identifies the calls that rejected the fixed entropy
answer and records the exact purity and fidelity comparisons.

From `engine/`, run the controls in the pinned evaluator, then produce
the requirement map from those receipts.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_compact_value_tasks.py \
  run CACHE CONTROLS.jsonl
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_compact_value_tasks.py \
  verify CACHE CONTROLS.jsonl --write-requirements REQUIREMENTS.json
```

Include the control log in the review packet and use the
[value review workflow](signed-admission-reviews.md#assess-value-tasks)
with the eight selected cards.

The corrected Bell probe uses the frozen public function name and reaches
the normalization assertion. The fixed entropy answer passes at
`0.01` and fails at `0.001` and `1e-12` in both suites. All 76 current
controls matched their predeclared outcomes. Windows rebuilt the 14-file
packet and reproduced the Linux notes for 34 clauses and six known
findings. Independent assessment remains open.
[Current Bell and one-qubit receipt](artifacts/compact-value-controls-current-2026-12-01.json)

## Current Protected preflight

The December 2 engine completed the frozen offline Protected Normal and Hard
plans with `unique_entrypoint_fence_v6`. Each suite matched 143 passing and
143 failing authored controls, one of each for every offline task. Across
both suites, 524 controls used recipe judges and 48 used fresh value calls.
All 7,680 isolated value calls returned without a startup recheck.

Linux executed the controls. Linux and the separately installed Windows
wheel verified the sealed ledgers against the design, plan and expected
outcomes. The ledgers contain zero model requests or model judgments.
Requirement-level evidence and independent signed review are maintained
in the admission packet.
[Protected preflight receipt](artifacts/protected-current-preflight-1328ce-2026-12-02.json) ·
[Native preflight receipt](artifacts/native-current-preflight-1328ce-2026-12-02.json) ·
[Signed review workflow](signed-admission-reviews.md)

The current installed wheel passed 95 selected Linux checks with the
immutable evaluator and parser images. These verify the runtime
fingerprints, a Bell-state calculation, the OpenQASM 3 importer and
rejection of a broken importer. They also exercise Native assembly,
Protected result handling, QPY limits, timeouts and cleanup. Windows
verified the Linux JUnit receipt and matched the selected test source
files by hash. No model requests were made.
[Installed Docker qualification](artifacts/installed-docker-qualification-1328ce-2026-12-02.json)

## Protected rotation checks

The frozen recipes for Tasks 7, 8, 13 and 38 matched 62 authored verdicts
across Normal and Hard. They accepted 20 valid controls and rejected 42
deliberately wrong answers. The checks exercise symbolic parameter identity,
zero and negative angles, numerical tolerance, the complete one-qubit
operator, and the ordering and direction of controlled rotations. Task 7
accepted an eight-level wrapper and rejected a nine-level wrapper. Task 13
accepted a dense unitary and an Euler decomposition, then rejected an
operator that preserves the action on the zero state while changing the
action on the one state.

Four cases in the initial trial used an invalid gate conversion for a
circuit containing a barrier. The corrected plan uses an instruction
wrapper. The receipt preserves both plan identities and records 42 selected
requirement links across eight task cards. Linux ran the sandbox controls
and Windows reproduced the verdicts and unsigned notes. The reconciled
worklist has 154 offline cards without targeted control receipts.
[Control runner](audit_rotation_controls.py) ·
[Rotation verification receipt](artifacts/protected-rotation-controls-1328ce-2026-12-02.json)

## Retained gate and quantum value controls

The current Protected judge replayed 102 authored candidates from four
retained worker archives. It accepted 46 valid controls and rejected 56
deliberately wrong answers across 46 Normal and Hard cards. The archive
selection checked the historical plan and report hashes, candidate bytes,
source task identity and recorded verdict before generating the current
control plan.

The 56 requirement links include gate counts, complete operator action,
direct output basis, control and spectator placement, and logical quantum
values. Windows rebuilt the archive selection byte for byte and reproduced
the sealed verdicts and unsigned notes. All checks made zero model requests.
The reconciled worklist has 108 cards without targeted control receipts.
[Archive replay runner](audit_retained_gate_value_controls.py) ·
[Gate and value verification receipt](artifacts/protected-retained-gate-value-1328ce-2026-12-02.json)

Build the allowed candidate selection with the runner's `stage ARCHIVE_ROOT
OUTPUT` command. Name the output `retained-gate-value-controls.json` and
place it beside a copy of the runner and its support scripts. The `plan`,
`run` and `verify` commands use the two frozen setups, coverage file and
pinned dataset cache.

## Retained circuit and protocol controls

The current sandbox replayed 212 controls from the retained worker archives.
It matched 210 historical verdicts and linked those passing and failing
pairs to 104 public requirements. The checks cover backend compilation,
sampling, instruction counts, dynamic measurements, QASM conversion,
state preparation and reversible truth tables. Windows rebuilt both
candidate selections and reproduced the verdicts and unsigned notes.

The two differing verdicts came from the same Kyoto graph-state alternative
in Normal and Hard. Its large floating-point angle is about
`7.38e-6` from the nearest Clifford phase, outside the current public
`1e-10` tolerance. Separate controls passed with a phase distance near
`5e-11` and failed with a phase distance near `5e-9` in both suites.
The receipt retains the historical disagreements and binds the boundary
controls to the two Kyoto cards.

The reconciled worklist now has targeted controls on 210 cards from the
current source and 74 from earlier judges with verified matching execution
inputs. Task 62 in Normal and Hard remains open. These checks exercised
selected requirements on each card. Independent signed assessment is
pending for the entire offline cohort. All controls used zero model requests.
[Circuit and protocol runner](audit_retained_circuit_protocol_controls.py) ·
[Basis and serialization runner](audit_retained_basis_serialization_controls.py) ·
[Kyoto phase runner](audit_kyoto_phase_controls.py) ·
[Verification receipt](artifacts/protected-retained-protocol-review-1328ce-2026-12-02.json)

## Consolidated reviewer handoff

The base packet binds both frozen plans to 15 current-source control logs.
It retains 752 observations, including the two recorded Kyoto disagreements.
The unsigned notes link 416 public clauses and 50 documented findings to
verified controls. The worklist preserves earlier-source coverage for 74
cards with matching execution inputs and shows Task 62 in both suites as
pending. [Earlier-source reconciliation](artifacts/protected-task113-transition-2026-12-01.json)

The handoff has frozen review targets for all 262 recipe cards, all 24
structured-value cards and the 210 recipe cards with current controls. Linux
and Windows reproduced the same targets, worklist and notes. The private
archive contains the exact plans, control logs, trusted oracle material,
provenance and unsigned assessment template. The public receipt records
its file manifest and archive hash. Independent signatures remain pending.
[Handoff builder](build_protected_review_handoff.py) ·
[Handoff verification receipt](artifacts/protected-review-handoff-1328ce-2026-12-02.json)

From `engine/`, verify a copy of the extracted handoff using the pinned
cache and the exact engine recorded in the receipt.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_protected_review_handoff.py \
  CACHE inputs/normal-setup.json inputs/hard-setup.json inputs/worklist.json \
  inputs/lineage.json handoff/packet handoff \
  --requirements handoff/recipe-requirements.json --check
```

The separately sealed BB84 Hard addendum verifies 12 further controls
against the same frozen coverage. Its target binds six public requirements
and both documented findings for Hard Task 62.
[BB84 review addendum](protected-task62-bb84-value.md#current-hard-qualification)
### Complete targeted control handoff

The BB84 Normal and Hard addenda each verified a full 1,364-input
domain with eleven semantic controls and one malformed-output control.
Linux and Windows verified 30,010 isolated calls across both suites.
The final worklist covers all 286 offline cards. It attributes 212 to
current-source controls and 74 to retained controls with matching
execution inputs.

The private handoff preserves the base packet, both addenda, the final
worklist, and the original control logs. Its public receipt binds 63
files by digest. The recorded controls and unsigned notes are ready for
independent review. The publication gate remains closed.
[Normal and Hard BB84 qualification](protected-task62-bb84-value.md#current-normal-qualification) ·
[Complete targeted handoff receipt](artifacts/protected-complete-targeted-review-1328ce-2026-12-02.json)
On fresh extractions of the final archive, the installed Linux and Windows
copies reproduced the base review targets, both BB84 addenda and the
complete 286-card worklist. Verification used the archive, pinned dataset
cache and documented repository scripts.
[Fresh extraction receipt](artifacts/protected-handoff-replay-1328ce-2026-12-02.json)

### Task 128 review update

Linux and Windows reproduced the transition across all 286 offline task
configurations. For 260 recipe routes the frozen execution inputs matched.
For 24 structured-value routes the inputs matched and the formatted
contract module had the same Python syntax tree. The two Task 128 routes
changed only the exception policy in their trusted payloads. Both public
contracts retained their exact digests.

The updated private packet binds two passing and two failing authored
controls for Task 128 to the current judge. Linux executed all four.
Linux and Windows rebuilt the same 13 packet files and agreed on the
bundle verification report. The earlier receipts remain bound to their
recorded source and judge identities. Independent task assessment and
holdout qualification remain pending.
[Task 128 review transition receipt](artifacts/protected-task128-review-transition-2026-12-07.json)

### Complete repository regression before Task 131

Linux and Windows ran the complete test collection on Python 3.12.14 from
the same 1,787-file Git snapshot at `bd79f1a`. Five fixture checks passed
on each host before the full runs. Linux reported 4,475 passes, 19 skips,
and six expected failures with the pinned sandbox and parser images.
Windows reported 4,065 passes and 435 skips without Docker integration.
Both suites finished with zero unexpected failures or errors. The
verifier matched the sources, parsed the original JUnit files, and checked
the log hashes. [Cross-platform receipt](artifacts/task128-head-repository-regression-2026-12-07.json)

### Task 131 review update

The revised Protected plans retain all 286 public task contracts and
update the exception policy for Task 131 in both suites. Linux exercised
eight Task 131 controls. Four correct implementations passed, two
incorrect answers failed, and two unexpected exceptions received
candidate-error verdicts. The correct controls include a `ValueError`
subclass raised for an unknown backend.

Linux and Windows independently verified the same 13-file private
review packet. The packet binds the unchanged public task text, revised
judge, and new control log. It remains unsigned development evidence.
[Task 131 review receipt](artifacts/protected-task131-review-transition-2026-12-07.json)

The complete 4,502-case regression at `2536bbb` reported the same two
failures on Linux and Windows. Both route tests expected the older Task 131
recipe. Commit `2ead6da` updated the test fixture to the active recipe.
On the corrected `b9ade5e` snapshot, all 52 backend-profile tests
passed on each host. The full Windows run finished with **4,077 passes,
443 skips, and zero failures**. It passed both Normal and Hard route tests
that failed before the fixture update. A separate local OpenSSL rerun
passed both timestamp tests that had been skipped for a missing executable.
The original run counts and skips remain intact. The complete Linux
requalification is still pending. The later Task 62 budget change has
separate focused checks.
[Regression transition receipt](artifacts/task131-backend-profile-regression-transition-2026-12-07.json) ·
[Completed Windows baseline](artifacts/corrected-b9ade5e-windows-regression-2026-12-07.json)

### Required-return review update

The latest private review packet preserves all 286 public task contracts
and binds the revised conditions for Tasks 31, 47, and 63 in both suites.
It includes fresh controls for those six cards and both Task 131 cards.
Linux reproduced all 26 expected verdicts. Ten valid answers passed,
eight incorrect answers failed the checks, and eight unexpected exceptions
received candidate-error verdicts. Windows independently rebuilt and
verified the same 13 packet files.

The packet remains available for independent review. Its hash and the
targeted control summary are public.
Linux and Windows also rebuilt the same 24-card signed-review target
from the current bundle and private oracle roster. With zero supplied
signatures, the admission verifier rejected the assessment on both hosts.
The development packet remains available for independent review.
[Required-return review receipt](artifacts/protected-required-return-review-packet-2026-12-07.json)

### Prompt rendering on the required-return revision

On the engine in `b9ade5e`, Linux and Windows reproduced the same audit
of 1,812 locally prepared requests. Each of the six built-in adapters
preserved the pinned user prompt in its request body across all 151 Normal
and 151 Hard prompts. The audit used the full prompt collection, including
the 16 external-service prompts that remain outside offline scoring.
It made zero provider requests.

The admission inventory matches the tested engine source. It binds 286
Protected public contracts and judges, and contains zero signed reviews.
The publication gate remains closed.
[Current-source prompt and admission receipt](artifacts/current-original-prompt-release-audit-dfa041f-2026-12-07.json)

### Task 62 output limit review target

Linux and Windows rebuilt the same 12 files from fresh Python 3.12
installs of the Task 62 revision. The packet covers all 286 offline
task records and records the 16 external-service exclusions. It binds
262 recipe judges and 24 structured-value judges. Both Task 62 cards
bind the unchanged 1,364-case domain to the judge manifest with a
3 MiB output limit.

The private archive contains the packet, both frozen plans, and the
verification report. The public receipt records their digests.
This packet has zero independent approvals and zero new sandbox
controls. The archived controls and prior signed-review targets retain
their original source identities. Task 62's sandbox qualification
remains pending.
[Current unsigned review receipt](artifacts/task62-current-unsigned-review-packet-2026-12-07.json)

### Reference checks for the current judge

The current plans register 572 authored controls, with one expected
pass and one expected fail for every offline task in Normal and Hard.
Both reference ledgers start with zero model attempts. The reference
run started after Task 62 calibration passed under the exact current
judge identities.

The legacy Task 62 sandbox reproduced the output-cap failure with an
authored reference. It reached 1 MiB after 770 case receipts and returned
zero case verdicts. The same reference passed all 1,364 cases in each
suite under the 3 MiB budget. Linux captured 2,088,842 bytes per suite,
including 1,866,510 bytes of answer JSON. Windows checked every state
against independently computed amplitudes and verified both input domains,
the captured bytes, and their recorded digests.
[Independent Normal sandbox verification](artifacts/task62-normal-independent-sandbox-verification-2026-12-08.json) ·
[Independent Hard sandbox verification](artifacts/task62-hard-independent-sandbox-verification-2026-12-08.json)

The Qwen Normal replay matched the frozen Normal reference judge.
It preserved the previous replay plan's 143 request envelopes, matched
the path, body, and public headers of all 105 retained attempts, and
judged all 143 saved answers after the current Normal reference checks
passed. Five unsupported judgments keep the replay unscored.
[Replay registration](artifacts/fff1c33-protected-reference-and-qwen-replay-registration-2026-12-08.json) ·
[Verified replay](artifacts/qwen-protected-normal-complete-replay-fff1c33-2026-12-08.json)

Protected Normal completed all **286** opening reference controls on the
current `fff1c33` engine. The Linux sandbox accepted one correct control
and rejected one incorrect control for each of 143 tasks. Windows
independently rebuilt the judge map and control plan from the frozen
inputs, verified all 286 receipts against their cases, and recomputed the
phase report from the sealed ledger. The ledger contains zero provider
attempts and zero generations.
[Protected Normal reference receipt](artifacts/protected-normal-current-reference-qualification-fff1c33-2026-12-08.json)

### Protected Hard reference hold

Protected Hard matched **285/286** expected outcomes on the same engine.
Windows independently verified all receipts. The Task 62 positive control
returned successfully on the first 1,097 cases. For case 1,098, the host
recorded incomplete Docker capture before the worker reported readiness
or the host began sending its input. Cleanup was unverified. The capture
used 657,294 bytes against the 3 MiB limit. The runner left the opening
phase failed and the ledger contains zero model attempts.

A fresh ledger has the exact same setup, authored controls, and judge plan.
Its 286-control check is queued behind the active local sandbox jobs. The
previous ledger and phase report remain tied to the infrastructure failure.
[Hard reference hold and recovery plans](artifacts/protected-hard-reference-hold-and-recovery-fff1c33-2026-12-08.json)

The recovery also matched **285/286** controls. Windows verified
the new ledger and its frozen plan. Task 62 recorded its first 1,241
case receipts and stopped at case 1,242, compared with case 1,098 in the
original held run. Both failures occurred before readiness and before
the host started the input writer. The second run captured 755,024 bytes
against its 3 MiB limit.

For each affected container, the Docker daemon reported that removal
was already in progress when the host cancelled the explicit removal
request. The runner recorded cleanup as unverified, so its per-case
startup recheck stayed closed. Both ledgers preserve the infrastructure
outcomes and contain zero model attempts. The exact cause of startup
delay remains open.
[Repeated Task 62 hold](artifacts/protected-hard-repeated-task62-startup-hold-2026-12-08.json)

### Host-managed cleanup for fresh Protected workers

The Protected per-case recovery runner now uses explicit host removal
as the single cleanup path. It records the policy in its manifest and
requires verified teardown for a returned value, candidate error, or
candidate timeout. A startup recheck still requires verified teardown
and evidence that the host never started sending the payload.
Unverified cleanup holds the case as an infrastructure error.

On the pinned Docker image, three returning workers, one candidate
exception, and one candidate timeout all had verified removal. A
deliberately delayed test worker hit the startup deadline twice. Both
containers were removed and neither received the candidate payload.
The two original Hard reference ledgers still verify with their
recorded holds. The Windows regression recorded 47 passes and three
skips. Both suites have fresh 286-control plans and separate
ledgers. Qualification on the revised runner is pending.
[Cleanup and qualification receipt](artifacts/protected-host-managed-cleanup-2026-12-08.json)

### Portable Protected Normal review evidence

The private reviewer archive combines the current unsigned admission
packet with the sealed Protected Normal reference ledger, frozen setup,
authored controls, and recorded outcomes. The archive includes commands
for verifying the sealed ledger against its manifest and rebuilding the
286-case reference plan byte for byte.

Windows and Linux verified the same 11 file identities and ledger chain.
These checks executed zero candidate programs and made zero provider
requests. The archive is intended for controlled review because it
contains the reference controls and private judge material.
[Portable archive verification](artifacts/protected-normal-portable-review-fff1c33-2026-12-08.json)

### Cross-platform regression for the Protected review checkpoint

The exact `fff1c33` archive verified all 1,810 tracked repository files,
including 475 engine files, against Git. Both hosts ran Python 3.12.14,
passed seven fixture checks each, and collected 4,522 regression cases
each. Linux used the pinned evaluator and parser images. Windows ran
without Docker integration.

| Host | Passed | Skipped | Expected failures | Unexpected failures or errors |
| --- | ---: | ---: | ---: | ---: |
| Linux | 4,497 | 19 | 6 | 0 |
| Windows | 4,081 | 441 | 0 | 0 |

A second check matched the log and JUnit digests and paired 4,520 cases by
exact JUnit identity. Linux passed 418 cases Windows skipped. Windows
passed two extended-length path checks specific to Windows. Both hosts
passed two additional NumPy cases whose parameter IDs differ by platform.
The six expected Linux failures cover unresolved candidate-output
integrity checks. This regression records the tested coverage at
`fff1c33`. No model provider requests were made.
[Cross-platform receipt](artifacts/fff1c33-exact-cross-platform-regression-2026-12-08.json) ·
[Windows skip reasons](artifacts/windows-exact-source-regression-fff1c33-2026-12-08.json)

Windows also finished the full suite at the newer Native namespace
checkpoint `934c9aa` on Python 3.12.14. It recorded 4,088 passes, 441
skips, and zero failures or errors across 4,529 cases, plus seven separate
fixture checks. Verification matched the exact source archive and independently
recounted the JUnit results. This run did not exercise Docker integration.
[Windows `934c9aa` source and regression receipt](artifacts/windows-exact-source-regression-934c9aa-2026-12-08.json)

The Windows run at `bc1122b` used Python 3.12.14 and the complete
1,848-file Git archive. It recorded **4,109 passes, 451 skips, and zero
failures or errors** across 4,560 cases, plus 22 passing fixture checks.
A separate verification matched each archive file to its Git blob and
recounted both JUnit files after checking the log and JUnit hashes. Docker
integration was outside this run. The run made zero model requests.
[Windows `bc1122b` source and regression receipt](artifacts/windows-exact-source-regression-bc1122b-2026-12-08.json)

### Protected packet for the five required-return updates

The complete saved-answer replay on the revised Protected Normal judge
matched all 286 opening controls and judged 143 archived Qwen answers.
It resolved the five previously unsupported exception judgments as candidate
errors and left the other 138 verdicts unchanged. Linux executed the replay
and Windows checked the sealed source bindings and verdicts.
[Full Qwen Normal replay receipt](artifacts/qwen-protected-normal-full-replay-2274dff-2026-12-08.json)

The private packet at 2274dff binds all 286 offline Normal and Hard
task contracts and retains the 16 external-service exclusions. It
records the updated candidate exception policy for Tasks 9, 33, 48,
77, and 81 in both suites. Linux and Windows independently built and
verified 12 identical files, including the private calls and judge
manifests for those ten conditions.

The archive contains both frozen plans, the packet, and verification
instructions. It has zero signed approvals. The packet retains
historical controls with their original provenance, and the current
reference run is registered separately. The packet build made zero
provider requests and executed zero candidates.
[Packet and archive verification](artifacts/protected-review-packet-2274dff-2026-12-08.json)

### Protected packet for the host-managed cleanup checkpoint

The private packet at `2496e16` binds the exact Normal and Hard setups and
sentinel plans for the registered reference qualification. It preserves all
286 public task contracts, task conditions, and 16 external-service exclusions
from the `2274dff` packet. The judge identity changed for all 286 offline
tasks, so the new packet carries its own review target.

Linux and Windows rebuilt all 12 packet files byte for byte and verified
the same registered setup and sentinel digests. The packet retains historical
control evidence. The current-run control results are recorded separately, and
the packet has zero signed approvals. Building and checking it made zero model
requests and executed zero candidates.
[Packet verification and registered run bindings](artifacts/protected-review-packet-2496e16-2026-12-08.json)

### Completed Protected Hard controls at the cleanup checkpoint

Linux matched **286/286** expected outcomes at `2496e16`. All 143
canonical controls passed and all 143 incorrect controls failed.
Windows rebuilt the frozen Hard plan and independently verified the
sealed ledger and all checkpointed receipts. The Task 62 positive
control included **1,364 returned cases**. The recorded cleanup for
each confirmed removal or absence of its worker container.

The Hard receipt matches the setup and sentinel plan bound to the
current review packet. The earlier held Hard runs remain historical
evidence. This run made zero model requests and supplies control
qualification for Hard at this checkpoint.
[Verified Protected Hard controls](artifacts/protected-hard-host-managed-reference-verified-2026-12-08.json)

### Completed Protected Normal and Hard controls

Linux matched all **572/572** expected outcomes at `2496e16`. Each offline
suite had 143 canonical answers pass and 143 incorrect answers fail.
Windows independently verified both sealed ledgers. Each Task 62 positive
control recorded 1,364 returned cases with worker cleanup confirmed.
The Hard total includes the same run as the earlier standalone Hard receipt.
The reference runs made zero model requests.

The [reference verifier](verify_protected_reference_packet.py) rechecked
all 12 files in the existing unsigned packet and linked one positive and
one negative checkpoint to each of its 286 offline cards. Each link binds
the source task, exposed prompt, declared contract, and exact judge.
Linux and Windows produced identical task matrices and summaries.
The verifier rejected a Normal/Hard directory swap before writing evidence.
[Both-suite control receipt](artifacts/protected-normal-hard-host-managed-reference-verified-2026-12-08.json)

Reviewers can use the frozen engine at `2496e16`, the pinned Qiskit
HumanEval cache, the existing private packet, and the accompanying sealed
reference evidence:

```text
python -BP verify_protected_reference_packet.py \
  protected-review-packet-2496e16-2026-12-08.json packet \
  reference-registered.json reference-terminal.json \
  reference-independently-verified.json DATASET_CACHE \
  normal hard task-matrix.json summary.json
```

The reference checks show that the frozen judge distinguishes the two
registered controls for each task. The admission gates still require
independent review of the private cases and the allowed result channels,
signed approvals, and a fresh holdout. The earlier packet and its review
target are preserved byte for byte.

### Start an independent review

The private portable package combines the exact `2496e16` engine and
dependency lock, unsigned review packet, both sealed reference runs,
verification script, and two focused signing targets. After a fresh
extraction, Linux and Windows reproduced the same 572 control results,
task matrix, summary, and signing targets without calling a model or
executing a candidate. The public receipt identifies the archive and
all task and reference evidence by hash.
[Portable archive verification](artifacts/portable-protected-review-2496e16-2026-12-08.json)

The included `START-HERE.md` lays out four initial cards. Task 2 covers
the explicit Bell-state value contract in both suites. Task 82 covers
the QPY file contract in both suites. Reviewers can inspect the relevant
private calls and control receipts, record the scope and gaps they
found, then sign an assessment using their own key.
[Signature and trust policy](signed-admission-reviews.md#prepare-and-verify-an-assessment)

These four cards offer a focused starting assignment. The package
also carries evidence for the other 282 offline cards. Its verification
confirms the handoff and the exact evidence. Admission still requires
independent judgments and the complete set of signatures.

### Review packet for the current engine source

The packet at `1d73640` binds 143 Normal and 143 Hard offline tasks to
the current engine source. Linux and Windows independently rebuilt the
same setups and per-task bindings. The public tasks, task conditions,
runtime images, and prepared request fields match the earlier packet.
The request hashes include the bound adapter code digest, which changes
with the engine source.

All 262 recipe judge identities changed. The 24 value judge identities
matched their earlier bindings. The previous 572 reference outcomes
remain attached to their original checkout. The same 286 authored
controls per suite are queued against the current setups after the
exact Linux regression. They use no model requests.

Windows verified the bundle and rebuilt all 12 packet files byte for byte.
The current packet has zero signed independent assessments. Keep its
private calls and oracle payloads in the private review handoff.
[Packet verification and control registration](artifacts/protected-review-packet-1d73640-2026-12-08.json)

The current private review archive packages the frozen engine, setups,
and all 286 offline review cards. It includes focused Normal and Hard
targets for the Bell-state value contract (Task 2) and the QPY artifact
contract (Task 82), plus separate full targets for the 24 value cards
and 262 recipe cards. Linux and Windows independently unpacked and
verified all 502 files and rebuilt the four targets byte for byte.
The archive is unsigned. The reference supplement binds both sealed
control runs to the same packet. At `1d73640`, Linux matched all 286 Normal
controls and all 286 Hard controls, with one expected pass and one expected
failure per task. Windows rebuilt the 286-card result matrix from the
sealed ledgers. Each Task 62 positive control returned all 1,364 cases.
The runs used V6 extraction and the V2 QPY rule.
[Both-suite reference supplement](artifacts/protected-reference-normal-hard-1d73640-2026-12-08.json)
[Portable current-engine handoff verification](artifacts/portable-protected-review-1d73640-2026-12-08.json)

### V3 QPY review handoff

The packet for `05ebc74` covers all 286 offline task cards and records 16
service exclusions. It includes separate review targets for the 262 recipe
cards and 24 structured-value cards, plus smaller Task 2 and Task 82 targets.
Both Task 82 cards use the V3 QPY file rule. Fourteen fresh controls bind to
those cards and supply evidence for six public requirements. Linux verified
the packet, and Windows rebuilt all 13 packet files byte for byte.

We also compared V6 and V7 extraction on the 572 planned reference inputs
from `1d73640`. The extracted code, public prefix and error were identical
for every input. The receipt records the exact control rosters. Full-suite
execution results remain tied to their own frozen checkpoints. The handoff
is unsigned and records zero independent approvals and zero provider
requests. [V3 handoff and extraction verification receipt](artifacts/protected-qpy-v3-review-handoff-2026-12-08.json)

The full V3 reference run matched all 286 controls in each suite. Linux
executed one passing and one failing control per offline task. The verified
matrix links each outcome to its task card, public contract, and judge digest.
The run uses V7 extraction and the V3 QPY rule, with zero provider requests.
The private supplement contains the sealed ledgers, control rosters, and
verifier. Fresh extractions on Windows and Linux reproduced the full matrix
and summary from the saved evidence. [V3 full reference receipt](artifacts/protected-v3-full-reference-packet-2026-12-08.json)

### Full regression at the V3 engine checkpoint

Both hosts tested the same complete `a1aa2f3` checkout with Python 3.12.14.

| Host | Passed | Skipped | Expected failures | Unexpected failures or errors |
| --- | ---: | ---: | ---: | ---: |
| Windows | 4,165 | 464 | 0 | 0 |
| Linux | 4,604 | 19 | 6 | 0 |

Linux used the pinned evaluator and parser. It passed the raw Ollama completion
loopback test and the V2 and V3 QPY controls in both suites. The six expected
failures belong to the historical Task 2 object recipe. Retained test IDs
reproduced their prior outcomes on each platform. The paired verifier checked
the source archive, JUnit reports, and log digests.
[Cross-platform regression receipt](artifacts/cross-platform-exact-regression-a1aa2f3-2026-12-08.json) ·
[Windows skip reasons](artifacts/windows-exact-regression-a1aa2f3-2026-12-08.json)

The private regression archive contains both frozen source archives, source
receipts, test logs, JUnit reports, and the combined verifier. Fresh extractions
on Windows and Linux reproduced the exact cross-platform receipt by reading
the saved evidence. [Portable verification receipt](artifacts/portable-regression-proof-a1aa2f3-2026-12-08.json)

### What crosses the Protected judge boundary

Linux and Windows matched every scheduled task in the `2496e16` packet
to its exact judge manifest. Both suites have the same distribution.

| Result channel | Normal | Hard |
| --- | ---: | ---: |
| Candidate-side graph transport | 116 | 116 |
| Candidate-side proxy transport | 14 | 14 |
| Candidate-side value transport | 12 | 12 |
| Explicit QPY file artifact | 1 | 1 |

Thirteen graph tasks per suite declare a trusted observation policy.
Those observations still consume circuit data returned through the graph
transport. Each of the 12 value tasks per suite uses a fresh container per
case. Its worker still serializes the candidate's returned value inside
that container. The three candidate-side routes cover 142 tasks per suite.
The external oracle can evaluate the received data. Claims about the
original Python object or how it was produced require separate evidence.

Task 82 in each suite grades the submitted QPY file. A separate pinned
parser interprets that file for the trusted judge. This provides a
concrete reference for artifact-based contracts where the submitted
artifact is itself the answer. All 286 task cards remain pending
independent review.
[Result-channel verification](artifacts/protected-result-boundary-inventory-2026-12-08.json)

### Current Task 2 value controls

The full Protected roster selects the Bell-amplitude value contract for
Task 2 in both suites. It asks for four finite real/imaginary pairs for
Phi+ and permits global phase. The frozen evaluator checks the submitted
data using a host-side norm and amplitude calculation. Its evidence
records the answer as a submitted value.

Linux ran five authored answers per suite through the exact registered
judge and pinned image. Both global-phase variants passed. The relative
phase change and unnormalized state failed. The three-pair answer received
a candidate error for its shape. Windows independently calculated the
expected outcomes and verified all ten execution receipts and judge
bindings. This focused control run made zero provider requests.

The six expected integrity failures in the earlier Linux regression
belong to the separately named `qhe2-bell-statevector-v1` object recipe.
Its test records retain those failures. The current value controls
establish observed answer correctness for this explicit Task 2 contract.
They leave independent review and the remaining result-channel work open.
[Current Task 2 qualification](artifacts/protected-task2-value-boundary-2026-12-08.json) ·
[Earlier object recipe](task2-statevector-revision.md)

### Current Task 63 BB84 review evidence

The Protected Task 63 supplement uses the supplied receiver bases and the
current Normal and Hard judges. The replay matched all 16 expected
outcomes, including rejection of the archived constant answer in both
suites. The target and unsigned notes bind six public requirement links
and the relevant finding in each suite. Linux and Windows reproduced the
same notes. Independent assessments are still pending.
[Task 63 controls and review scope](task63-explicit-bases-revision.md#current-protected-review-supplement) ·
[Supplement receipt](artifacts/protected-task63-current-review-2026-12-08.json)

### Current recipe review expansion

The December 8 replay reserved 130 authored controls for Tasks 9, 23, 24,
36, 65, 78, 108 and 112 in both suites. Before execution, GrayBench checked
the historical case hashes and extracted code against the current 16 public
contracts. It bound the replay to the exact current judges and review cards.

Linux matched every expected verdict. All 38 correct controls passed and
all 92 wrong answers failed. Windows independently verified the saved
verdicts and rebuilt the 82 unsigned requirement links byte for byte. The
private supplement contains the archived inputs, current logs, review target
and replay commands. Task 9's known finding still requires an explicit
reviewer disposition. The other requirement links also remain unsigned.
[Current recipe review supplement receipt](artifacts/protected-current-recipe-review-expansion-2026-12-08.json)

### Task 9 cross-track false-pass controls

The December 8 check froze five authored programs on the same Qiskit 2.4.2
image for Native with shared globals, Native with separate globals, and
Proctored. All three conditions accepted the Qiskit constructor and a
hand-built equivalent in both suites. Both Native conditions also
accepted three incorrect circuits per suite. The Proctored judge rejected
all three.

The incorrect circuits included a reconstruction of the RX-only finding,
an RX-only variant with two full-width barriers, and the otherwise valid
construction with the entangling layer removed. Each program's bytes
matched across all six judgments. The first variant reproduces the
reported circuit structure. The other two test the rotation and
entangling-layer requirements with the barrier shape held fixed.

Linux executed the 30 cross-track controls and six additional Proctored
review controls. Windows verified the frozen evidence and rebuilt
identical unsigned notes linking two requirements to the known finding
in each suite. The historical Native test continues to measure acceptance
by the pinned upstream checker. Independent assessment remains pending.
[Cross-track replay and review packet receipt](artifacts/task9-native-protected-known-finding-2026-12-08.json)

### Consolidated private reviewer handoff

The December 8 handoff combines the current review archive, full reference
supplement, and the Task 63, Task 9 and eight-family recipe supplements.
The worklist links all 286 offline cards to 572 verified reference
checkpoints. Twenty cards have unsigned draft notes covering 96 distinct
task requirements. Six of the 106 cards with known findings have explicit
draft links to controls for those findings. Independent assessments remain
open for all 286 cards.

Linux and Windows verified the component manifests and independently
reconstructed the same worklist from the sealed evidence. The verifier
rejected a worklist with an invented assessment even after its manifest
hash had been recomputed. It verifies the saved evidence locally and
makes zero model requests.
[Consolidated handoff receipt](artifacts/consolidated-protected-review-handoff-2026-12-08.json) ·
[Portable verifier](verify_consolidated_protected_review.py)

### Current Task 2 value review supplement

All 18 Bell-amplitude controls matched their declared outcomes under the
exact current Normal and Hard judges. The controls exercise correct
states, global phase, relative phase, normalization, value shape, and
sampled differences on either side of the published amplitude
tolerance. Linux executed the controls. Windows verified every result and
reconstructed the ten unsigned requirement links. The focused packet binds
both known-finding links to the current private value case and keeps the
base inventory and coverage hashes fixed.
[Task 2 coverage and outcome details](protected-task2-value-development.md#review-controls-on-the-current-protected-judge) ·
[Supplement receipt](artifacts/protected-task2-current-value-review-2026-12-08.json)

### Current structured-value replay

The frozen replay covers 234 authored controls across 20 offline value
cards. Windows independently rebuilt the complete Linux plan with the
same bytes. The plan binds the earlier and current public records,
private case rosters, extracted programs, and exact current judge
identities. All retained results are judged again on the current source.

The first three groups matched all 152 expected outcomes across 14 cards.
They cover Tasks 136, 137, 138, 140, 142, 143 and 144 in both suites. The
review supplement also incorporates the 18 independently verified Bell
controls, for 170 controls and 68 unsigned requirement links on 16 cards.
Windows reproduced the three sealed group receipts and every note byte.
The replay and verification used zero model requests.

The execution sealed five groups with 218 expected outcomes on 18 cards,
adding both suites of Tasks 116 and 139. Windows verified all five logs.
The updated handoff combines those groups with the 18 Bell controls and
contains 92 unsigned requirement links for 20 cards. Both platforms
reconstructed the same notes. Independent assessments remain open.
[Expanded value handoff receipt](artifacts/current-value-review-20-cards-2026-12-08.json)

### Task 20 startup recovery

Fourteen of the 16 Task 20 controls matched in the original retained
replay. Two positive controls stopped before the sandbox signaled
readiness for the affected call. The host recorded incomplete captures
and unverified cleanup. Both interruptions remain in the original log.

Linux replayed the same two programs with their original judge identities.
Each passed all 210 layouts. Windows independently rebuilt the result
from the sealed logs and verified the recovery archive from a fresh
extraction. Together the five sealed groups and Task 20 recovery verify
all 234 preregistered retained controls. The handoff includes the earlier
18 Bell controls, unsigned notes for 20 cards, and the two Task 20
evidence records. Independent assessment remains open.
[Task 20 recovery receipt](artifacts/task20-protected-control-recovery-2026-12-08.json)


### Consolidated handoff with structured-value notes

The expanded handoff adds 170 verified structured-value controls and
their unsigned notes to the original recipe and QPY evidence. One
worklist now covers all 286 offline cards, with drafts for 36 cards
and 164 distinct requirements. Each draft binds to the frozen contract,
judge, and applicable control evidence. Independent reviews remain
open for the entire roster.

Linux and Windows verified the expanded handoff. The updated verifier
also reproduced the earlier archive's worklist. It rejected a value
note whose linked private case was changed even after the affected
manifests and note hashes were recomputed.
[Expanded archive receipt](artifacts/consolidated-protected-review-handoff-v2-2026-12-08.json) ·
[Portable verifier](verify_consolidated_protected_review.py)
