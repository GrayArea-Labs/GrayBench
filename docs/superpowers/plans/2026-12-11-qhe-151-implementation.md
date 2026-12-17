# Qiskit HumanEval 151-task implementation plan

**Goal.** Grade all 151 task families in Native and Protected Normal and Hard, with a reproducible IBM-data condition for the formerly excluded families.

**Design.** Keep the 143-task protocols available with unchanged input and output identities. Add an explicit 151-task population. Load the exact original dataset, then derive only the eight external-service tasks from a versioned IBM metadata snapshot or a documented local equivalent. Use the existing Native and Protected workers and their ledger, batch and review paths. Release requires the review and holdout gates in the [reliability plan](../../RELIABILITY_PLAN.md#18-definition-of-a-release-ready-for-serious-comparison).

## Snapshot and task contracts

- [x] Add the typed, immutable IBM snapshot and read-only capture in `engine/src/graybench/ibm_snapshot.py`. Test matching one Open Plan instance and fetching the complete fleet, missing calibration values, malformed responses and safe errors in `engine/tests/test_ibm_snapshot.py`.
- [x] Derive the seven service tasks in `extended_service_tasks.py` and the revised AI transpilation task in `extended_ai_transpilation.py`. Cover queue selection, directed coupling, missing and zero errors, job date windows and layout semantics.
- [x] Make the IBM snapshot available through `ibm-snapshot-capture`. Record only normalized backend data and capture time. Take Task 133 cases from a fixed, authored benchmark job history. Verify network and secret isolation during execution.

## Native and Protected planning

- [x] `native-plan --population extended_151 --ibm-snapshot FILE` reconstructs exactly 151 pinned IDs with 143 original Native tasks and binds the snapshot to the frozen cohort and protocol. Historical manifests omit the new fields.
- [x] `campaign-plan --extended-suite normal|hard --ibm-snapshot FILE --task-conditions EXISTING.json` reuses the 143 existing Protected conditions and binds eight explicit snapshot conditions. The existing Protected graph worker uses value representations for the cross-process boundary. An explicitly selected subset supports a pilot.
- [x] Bind snapshot, task order, model requests and judge identity in the create, grade, replay and report paths. Validate missing or modified snapshot evidence at registration and replay.

## Qualification and release

- [x] Build the pinned evaluation runtime and qualify the IBM local AI dependency. The [Extended 151 runbook](../../reliability-evidence/qhe-151.md) documents the evaluator and parser builds.
- [x] Run all 32 added task entries through the isolated judges with paired expected-pass and expected-fail controls. Verify 302 controls in each full view and retain the 143-task and eight-task subtotals in reports.
- [x] Finish the full engine regression. It recorded 4,299 passes, 467 skips, and zero failures.
- [x] Run a small local model pilot and prepare four paired Astra and Fable comparisons.
- [ ] Record independent acceptance of the finalized checkers and freeze the private holdout. Run the preregistered full model cohorts. Reconcile all results and reference checks before admitting scores.
- [ ] Publish signed release evidence through the reviewed website export. Preserve the development and historical records, and require page totals and downloads to agree with the release receipts.
