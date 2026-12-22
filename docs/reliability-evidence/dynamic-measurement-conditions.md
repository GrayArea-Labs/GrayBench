# Dynamic circuits and measurements

These protected development conditions bind the exact normal and hard
records. The native track runs the original Qiskit HumanEval checks.
[Qiskit HumanEval dataset](https://github.com/qiskit-community/qiskit-human-eval)

| Task | Trusted comparison |
| --- | --- |
| 51 | Verify the supplied preparation on the sender before coupling, then evaluate the complete two-by-two transfer matrix for each of four measurement branches across six input programs. Check the required wire interactions and terminal measurement. |
| 61 | Check the single qubit and classical bit, their registers, and the only measurement's operands. |
| 72 | Preserve the existing circuit prefix and phase. Compare the full conditional unitary for all 86 classical assignments across seven cases with one- through four-qubit gates, including an empty control list. |
| 73 | Preserve the existing circuit prefix. Verify the X-basis measurement projectors and exact qubit-to-classical-bit mapping across six operand cases. |
| 88 | Verify the unitary Hadamard preparation, both measurements and the complete X and Z branch operators. |

The teleportation check projects the trusted prefix operator onto each
sender and ancilla outcome, then composes the corresponding receiver
correction. Each resulting transfer matrix must equal half the supplied
preparation operator up to a branch-wide global phase. This checks the
entire linear action and its one-quarter branch probability. A later
receiver gate cannot replace the required sender preparation.

The condition checker supports both tuple predicates and Qiskit classical
expressions. Predicates read classical operands from the containing scope.
Each block's operation operands are mapped independently through the
IfElseOp's ordered wire attachments. The checker accepts nested conditions,
different register names where the contract permits, equivalent gate
decompositions and reversed truth-value polarity with correspondingly
reversed branches.
[Qiskit IfElseOp](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.IfElseOp) ·
[Classical expressions](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_classical)

The X-basis check compares the projectors of both outcomes on the
selected wire. This catches accumulated numerical error above the
tolerance in either outcome. Equivalent rotations with different row
phases give the same projectors. Task 88's
Z branch is evaluated as an operator because the preceding measurement
collapses the state and the second measurement alone cannot observe
that phase change.

## Task 88 measurement guard

`qhe88-conditional-measurement-graph-v1` compares the last three decoded
items with `Measurement(0, 0)` before it checks their types. When the
returned circuit ends with two one-qubit gates on the same wire, the
comparison reaches two NumPy matrices and raises `ValueError`. The graph
judge scored that as `infrastructure_error`, which blocks the run.
`qhe88-conditional-measurement-graph-v2` keeps the v1 prompt and asserts that
both items are measurements first. The default Protected plans select v2
with the same `return-required-v1` call policy. v1 keeps its checker for
replay.

## Verification

Both production graph workers ran in separate local processes using
only their staged runtime modules and the appropriate task payload.
The runs used Python 3.12.14, Qiskit 2.4.2 and NumPy 2.2.4. The workers
accepted 20 authored references or equivalent implementations and
rejected 28 incorrect ones. All 116 graph exchanges matched their
recorded transcripts. The largest transcript was 137,208 bytes. The
runs made zero model requests.
The focused regression passed 202 tests and skipped seven that require
pinned Docker images.

In the recorded local native comparison, the original checks accepted
their ten original references and ten limited controls. Those controls
omitted the teleportation Z correction, omitted the registers, used OR
in place of the all-bits predicate, fixed the destination to classical
bit 0, or omitted Z in Task 88. The native teleportation check contains
unseeded sampling, so its outcome was observed for these runs.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `648120094ee3d254d04583251a226bb839daf3164111df2a18c3b73dc02944d3` |
| Protected verdicts | `6f6a6c6ce256f10ea7cb63add73aef0c4d8f20e7c009504993bdd38d23d61d18` |
| Original verdicts | `b84697a66858914d31fb3a07da12a8871fdf5ce5c9146fc0324f8c84a1e302be` |

The frozen roster covers 108 of 143 offline tasks in each suite. The
216-slot campaign ledger passed integrity and row verification with
zero generation attempts. All 206 prior provider request paths and
bodies matched their previous bytes. Docker isolation and release
admission remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

## Fresh-container Task 51 calibration

On December 3, 2026, a frozen 740-trial schedule reused the authored Qwen
baseline references. The wrong control changed only the conditional receiver
Z correction to identity. All trials ran in fresh local Docker sandboxes
with zero model requests.

| Judge | Suite | Correct reference accepted | Incorrect control accepted |
| --- | --- | ---: | ---: |
| Pinned Native | Normal | 300/300 | 30/30 |
| Pinned Native | Hard | 299/300 | 30/30 |
| Protected channel check | Normal | 20/20 | 0/20 |
| Protected channel check | Hard | 20/20 | 0/20 |

Native checks output counts in the computational basis, where the missing
Z correction changes phase without changing the measured probabilities.
The protected channel check rejected all 40 incorrect controls on the
channel criterion. Native Hard recorded one generic upstream assertion
failure on the correct reference. The separate initial Native Normal Qwen
gate also recorded a reference failure. Under independent fair shots, the
unseeded 1,024-shot Hadamard count check has about a 0.128% probability
of falling outside its acceptance range. The generic failure messages
do not locate the exact assertions that fired.

The calibration used evaluator image
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`
with Python 3.12.14 and Qiskit 2.4.2. A separate verifier validated the
same 740 receipts on Linux and Windows. The executions used one local
Docker host. The collector's embedded verifier stopped on the Protected
receipt layout after writing all scheduled trials.

| Private evidence | SHA-256 |
| --- | --- |
| Frozen trial plan | `84a5f39dcf902a2272433097b505d816781a792b5352908a11077622ad9a4a0c` |
| Final receipt in the chain | `9875923aaa9a5eb23c33285c097beabaed4d890c5f50d9596873db9c95c5ec05` |
| Receipt archive | `bfe30b106b4582af5b1f7ef0ae3510719c839c6c6f37dd765b8cb834960aefe1` |

The current admission registry records both findings on the Normal and
Hard task cards. Refresh earlier inventories with
`graybench admission-refresh-findings OLD_INVENTORY CACHE NEW_INVENTORY`
for current review. The new findings require explicit resolution before
admission. Historical score and control records bind their own versions.
Fresh Protected controls on the registration change reproduced all four
expected outcomes. Only the source provenance fields changed in the judge
manifests.
[Finding registry and migration](admission-control-audit.md#frozen-findings-and-task-62) · [Verified migration of the 302-card inventory](artifacts/task51-admission-2026-12-03.json)


## Task 51 review packet

The Task 51 target now binds eleven public clauses in each suite. The
Protected judge accepted two authored alternatives per suite and rejected
eleven incorrect variants per suite, each for its intended oracle condition.
The alternatives vary Bell preparation, measurement order, and the
representation of conditional corrections. The negative controls cover
quantum and classical width, the sender's input preparation, wire ordering,
measurement operands, dynamic receiver-only corrections, the transfer
operator, and branch probability.

The requirement map links the missing-Z finding to the exact transfer
check and the unseeded-sampling finding to the exact transfer and branch
probability checks. The trusted check projects the circuit operator into
the four measurement branches, then compares each unnormalized transfer
matrix. The biased-resource control changes the channel and branch
probabilities together. The retained public clauses and controls are
available for reviewers to assess alongside the oracle.
[Task 51 requirement map](task51-recipe-requirements.json)

Windows replayed all 26 Docker receipts and regenerated the Linux review
notes byte for byte from a fresh archive extraction. Removing one finding
link caused verification to reject the notes. These are unsigned targets
for independent review. The card findings remain open and the packet is
ineligible for publication.
[Verification receipt](artifacts/task51-recipe-review-2026-12-03.json)

With the pinned engine installed, verify the isolated controls from the
private archive with the qualification script. Its inputs are the pinned
dataset cache, the two saved setup files, the initial coverage file and
the control directory. Then use the existing recipe notes command with
the final review packet, the Task 51 target, the requirement map and the
control log to reproduce the unsigned notes.
[Qualification script](qualify_task51_recipe_controls.py) ·
[Recipe review procedure](signed-admission-reviews.md#link-known-findings-to-the-verified-controls)


## Effect on the full Protected roster

The Task 51 registry change gives the recipe judges new source hashes.
The roster audit checked both private archive digests, compared the
engine file inventories and verified that the only module change adds
the two findings to the current registry. A negative check rejected an
unrelated function edit.

All 262 recipe judges retained identical execution inputs and trusted
payloads after removing the source stamp for comparison. All 24
structured-value judges and case rosters matched exactly. The transition
worklist records fresh controls for both Task 51 cards and retained
controls with matching execution inputs for the other 284 offline cards.
The earlier evidence retains its original source and verdicts. The
worklist describes targeted evidence for review. Scoring admission still
requires independent reviews and resolution of the relevant findings.

Run the transition verifier with the previous complete review ZIP, the
Task 51 review archive, the exact `datasets.py` bytes from commits
`d610857` and `e2c29dd`, and an empty output directory. Using
`--check` reproduced the same receipt and worklist on Linux and Windows.
[Transition receipt](artifacts/task51-protected-roster-transition-2026-12-03.json)
· [Transition verifier](reconcile_task51_protected_transition.py)
