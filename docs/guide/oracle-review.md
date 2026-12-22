# Oracle review and task admission

`oracle-review-inspect REVIEW.jsonl CACHE` checks a completed local authored
control run against the pinned task bytes. It verifies the event chain, case
identities, recorded expectations, source-manifest digest, and consistency of
the recorded judgments. Unexpected outcomes are listed rather than discarded.
Its `locally_verified` field means only internal consistency with pinned task
ancestry. A holder can rewrite an unsigned chain; the command cannot establish
semantic adequacy, reviewer identity, independence, or publication eligibility.
For the revised task-2 and task-20 value contracts, run the predeclared local
controls against an immutable Docker image:

```sh
uv run graybench protected-oracle-review CACHE REVIEW.jsonl --suite both --image sha256:IMAGE_DIGEST
uv run graybench oracle-review-inspect REVIEW.jsonl CACHE
```

The header freezes each source-bound protected judge manifest before any
candidate control executes. Inspection verifies every observed judgment against
that declaration. A failed or changed judge leaves an incomplete log. These
controls exercise numeric value semantics only, never native-object behavior.
The separate [task-62 BB84 value revision](../reliability-evidence/protected-task62-bb84-value.md)
uses explicit selection and its own source-bound [control bundle](../reliability-evidence/artifacts/task62-protected-value-2026-09-28/README.md):

```sh
uv run --locked graybench protected-oracle-review CACHE TASK62.jsonl --suite both --task 62 --image sha256:IMAGE_DIGEST
uv run --locked graybench oracle-review-inspect TASK62.jsonl CACHE
```

The task-62 result is a protected amplitude-value condition, not a native
`QuantumCircuit` score. It remains development-only and publication-ineligible.

The separate [task-116 evolution matrix-value condition](../reliability-evidence/protected-task116-evolution-value.md)
supports explicit `--task 116` control selection in both suites and task-116
selection in protected plans. It checks complex matrix values while permitting
equivalent algorithms; it changes the original circuit-return contract and
does not attest native objects or synthesis routines. Its authored local
controls and mathematical calibration are development evidence. Isolated
qualification and independent admission remain pending.

The [Task 140 probability-value condition](../reliability-evidence/protected-task140-probability-values.md)
validates probability mass and strictly greater Shannon entropy in bits.
Select Task 140 in a protected plan or use `protected-oracle-review --task 140`
to run its predeclared controls. The original normal and hard tests are
available through native reproduction.

The [one-qubit state dataset conditions](../reliability-evidence/protected-one-qubit-value-datasets.md)
cover Tasks 136, 142 and 143 in both suites. They validate dimensions and
state normalization before checking entropy, purity or fidelity. Select
these tasks in protected plans or pass their IDs to
`protected-oracle-review`.

The [two-qubit density dataset conditions](../reliability-evidence/protected-two-qubit-density-datasets.md)
cover Tasks 137, 138 and 144. Install the locked `qiskit` extra on the host
for their pinned NumPy metrics. Their public contracts declare output
length, state validity checks, threshold semantics and numerical resolution.

For protected value campaigns, use
`--case-execution fresh_container_per_case_v1` when freezing a separate
plan or running controls. It sends one call to each fresh worker and
retains verified case receipts. The aggregate timeout is configurable
when planning. See the [fresh case condition](../reliability-evidence/fresh-protected-cases.md)
for resource settings, receipt replay and qualification status.

Inventories written now use schema 3: they freeze the known-finding registry
and its digest alongside the historical creator-source digest. Validation
re-reads exact pinned task bytes and checks every card against that frozen
registry. Historical schema-2 inventories remain readable against their
original findings, while schema 1 retains its original current-source check.
To carry review work forward after a new finding, use
`admission-refresh-findings OLD_INVENTORY CACHE NEW_INVENTORY`; it refuses to
erase a historical finding. A legacy JSON inventory that omits
`schema_version` remains schema 1. To inspect local authored controls against
the entire inventory, run:

```sh
uv run graybench admission-control-audit INVENTORY.json CACHE AUDIT.json REVIEW1.jsonl REVIEW2.jsonl
```

The exclusive, content-addressed audit lists all 302 task cards, including
those with no controls, and names each control's artifact, case, task, expected
and actual outcome, and judge digest. It does not fill requirement evidence or
review attestations, infer semantic adequacy, or admit tasks. The saved control
logs must be available separately to reverify the audit.
The [committed local evidence bundle](../reliability-evidence/artifacts/admission-2026-09-28/README.md)
includes its inventory, three control logs, and exact schema-5 audit. With a
pinned dataset cache, `admission-bundle-verify BUNDLE CACHE` checks file hashes,
re-inspects every log, and recomputes the saved audit byte for byte. A matching
bundle is reproducible local evidence, not independent attestation.
The verifier reports separately how many declared-judge controls match the
inventory's engine source and how many come from a different engine source.
It also says whether the inventory source matches the engine running the
verification command. A bound historical control is preserved as evidence;
it is not a current-source control just because its judge digest matches.
The summary separates authored wrong controls that passed, authored correct
controls that failed, and other mismatches such as timeouts.

[Signed task reviews](../reliability-evidence/signed-admission-reviews.md)
bind a reviewer's decision and notes to selected task cards, the saved
admission audit and any verified private-call roster. Verification checks
the provided OpenSSH policy and preserves the publication gate.
The [current offline review packet](../reliability-evidence/current-admission-review-packet.md)
uses the two full Protected plans to bind their public tasks and prepare an
unsigned private-call review target for the structured value conditions.
Report schema 5 verifies any recorded judge manifest against its digest and
requires a judge manifest predeclared in the log header, plus an exact
card-bound protected judge digest, before a control can support a requirement.
The judge identity includes the oracle and private cases, so an earlier oracle
cannot qualify only because it shares a public contract. A matching
declaration is local, unsigned evidence, not independent attestation.
The [task-62 admission successor](../reliability-evidence/artifacts/admission-task62-protected-2026-09-28/README.md)
adds two protected value cards and a fourth source-bound control log. It
retains unresolved native findings and independent-review blockers; its
58 controls on ten cards are still development evidence, not a ranking.
The later [one-source protected-control successor](../reliability-evidence/artifacts/admission-current-controls-2026-09-28/README.md)
replays tasks 2, 20 and 62 under one engine source. Its verifier separates
42 inventory-source bound controls from the historical upstream observations;
it still admits no task and publishes no score.

## Remaining admission work

- Complete SDK/interface fidelity and uniform resource calibration, including long
  repeated-call workloads. No object-history dropping to manufacture a pass.
- Qualify every public requirement with valid alternatives and meaningful mutants.
  Use the [known upstream oracle findings](../ORACLE_REVIEW_FINDINGS.md)
  to guide review of the declared offline conditions.
- Validate live provider capabilities, effective settings and model provenance;
  freeze assistance, budgets, sampling and recovery before a campaign.
- Complete fresh holdout design, independent reproduction, external release
  signing and requirement-by-requirement review. Preserve all earlier evidence.

The [private holdout intake](../reliability-evidence/holdout-intake.md)
screens proposed tasks and preserves a replayable record for reviewers.

Green tests and passing canonical solutions do not make a benchmark fair or its
oracles adequate. Publication eligibility remains false until those gates pass.
