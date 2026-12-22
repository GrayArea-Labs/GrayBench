# Historical agent design specs and implementation plans

This directory holds **historical design and planning artifacts**, not user-facing
documentation or current operating instructions. It is kept in the public
repository as provenance for the engineering and reliability-evidence reports that
link to specific documents here.

- **`specs/` (19 files):** design specifications written before implementing major
  V3 engine features, covering graph-based call/object transport, extraction
  protocols, native track isolation and storage, protected task value contracts,
  and runtime execution boundaries.
- **`plans/` (96 files):** task-by-task implementation plans paired with those
  specs (for example `2026-09-19-call-object-graph.md` and
  `2026-09-27-extraction-protocol.md`), authored between September 19 and
  December 11, 2026.

## How to read these documents

- Several `docs/reliability-evidence/` reports and `engine/native/README.md` link
  directly into `specs/` and `plans/` to cite the design intent behind an audited
  change; moving or deleting them would break those links.
- Many plans were formatted for agentic execution workflows (checkbox step lists,
  TDD micro-steps, references to `superpowers:*` skills, and historical branch or
  file paths). Checkboxes and referenced commits reflect their state when written
  and are not maintained as live status trackers.
- Treat these files as historical context. For how to run and configure GrayBench
  today, use the root [`README.md`](../../README.md) and
  [`engine/README.md`](../../engine/README.md). For verified measurements,
  review status, and release gates, use
  [`docs/RELIABILITY_PLAN.md`](../RELIABILITY_PLAN.md) and
  [`docs/reliability-evidence/`](../reliability-evidence/current-admission-review-packet.md).
