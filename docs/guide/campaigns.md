# Plan and run campaigns

`campaign-plan` freezes selected tasks, requests, an explicit evaluation recipe
and `--extraction`. The default `raw_or_single_python_fence_v1` is retained.
Use [`--task-conditions`](../reliability-evidence/mixed-task-conditions.md)
to freeze a judge and public revision for each task in a strengthened run.
The [complete offline development map](../../engine/examples/qhe-protected-development-conditions.json)
configures all 143 offline tasks in each suite. Use the same map to plan and
verify each suite separately before requesting any answers.

```sh
for suite in normal hard; do
  uv run --locked --extra dataset --extra qiskit graybench campaign-plan MODEL.json CACHE "$suite-setup.json" \
    --name "$suite-offline" --image sha256:IMAGE_ID --parser-image sha256:PARSER_IMAGE_ID \
    --task-conditions examples/qhe-protected-development-conditions.json \
    --offline-suite "$suite" --extraction unique_entrypoint_fence_v9
  uv run --locked --extra dataset --extra qiskit graybench campaign-create "$suite-setup.json" CACHE "$suite.sqlite"
  uv run --locked graybench verify-ledger "$suite.sqlite"
done
```

Each ledger starts with 143 slots and records that suite's exact requests and
judges. Plan and ledger creation make zero model calls. Report Normal and Hard
results separately.
Release admission and Docker qualification remain pending.
[Offline coverage evidence](../reliability-evidence/local-estimation-interference-conditions.md)

The separate `unique_entrypoint_fence_v2` development condition can select
the sole Python block defining the public entry point from a multi-block
answer; duplicate alternatives and malformed fences reject. The selected
method and exact judge policy are retained in judgment evidence and cohort
identity. This is a labeled formatting-sensitivity condition, not an
automatic retry or repair. See the [extraction policy evidence](../reliability-evidence/extraction-protocol-v2-development.md).
The separately versioned `unique_entrypoint_fence_v3` also recognizes
zero-to-three-space-indented backtick fences; its ambiguity controls and
[development evidence](../reliability-evidence/extraction-protocol-v3-development.md)
remain distinct from both earlier policies. A small
[hosted provider check](../reliability-evidence/hosted-generation-conformance-2026-09-27.md)
records real OpenAI and Google attempts without a certified score.
`unique_entrypoint_fence_v4` adds one auditable line separator when an
indented normal-suite chat answer needs it. Select it with `--extraction`
before generation. [Chat boundary evidence](../reliability-evidence/extraction-protocol-v4-development.md).
`unique_entrypoint_fence_v5` checks the assembled program for competing
bindings of the requested entry point. `unique_entrypoint_fence_v6` also
preserves triple backticks that are part of compilable raw Python or the
contents of a recognized Python fence. The policy is frozen with the plan.
A Normal body can still use the published function prefix.
`unique_entrypoint_fence_v7` also rejects competing bindings outside one
fence. `unique_entrypoint_fence_v8` accepts one empty trailing fence marker.
`unique_entrypoint_fence_v9` keeps the v8 rules and accepts a wildcard import
that comes before the last module-level definition of the entry point. See the
[entry-point policy evidence](../reliability-evidence/extraction-protocol-v5-development.md#wildcard-imports-before-the-definition).
New Protected plans use v9. Native plans keep their v7 default.
Mixed campaigns use the same selected policy for graph and value conditions.
Standalone `protected-plan` and `protected-oracle-review` also accept
`--extraction`. [Protected value extraction evidence](../reliability-evidence/protected-value-extraction.md).
The [Ollama provider check](../reliability-evidence/ollama-generation-conformance-2026-09-27.md)
records a separately frozen local run with the same task family and release
limitations.
The [output budget ladder](../reliability-evidence/output-budget-ladder.md)
freezes cap-only request changes and replays provider finish reasons across
development runs.
The [prompt factor study](../reliability-evidence/prompt-factor-study.md)
checks runtime-version disclosure and code-only instructions independently
against the same task, model and judge settings.
Published 101-task Qiskit HumanEval results and why they cannot yet be compared
to this 151-task condition are recorded in the
[external baseline review](../reliability-evidence/external-baseline-comparability.md).
`campaign-create` saves the validated setup without generating answers.
`campaign-step` performs at most one scheduled generation or protected judgment;
it may make a billable request. `campaign-observe` records provider metadata.

[`graybench run`](run-an-experiment.md) performs the plan, create, observe and
run commands below for one experiment file. They remain the low-level steps
for recovery.

`campaign-run` drives a run created by `campaign-create`, `native-create`, or
`protected-create`. It restores the frozen track and setup from the ledger.
Before each step, it checks that Docker targets a local socket or named pipe
and that the exact pinned image is available, including any separate parser
image. Generations can be billable.

Worker launches require the cached image and use a separate empty
Docker client configuration. Candidate control, launch and cleanup
share the validated local endpoint. [Local Docker runtime policy](../reliability-evidence/local-docker-runtime.md)

```sh
uv run --locked --extra dataset graybench campaign-run LEDGER.sqlite RUN_ID CACHE --max-steps 2
uv run --locked --extra dataset graybench campaign-run LEDGER.sqlite RUN_ID CACHE
```

Each step can dispatch one generation or record one judgment. Omit
`--max-steps` to allow the frozen maximum attempts and one judgment per
sample, plus a terminal check. The command returns JSON with its state,
the last step, and the verified ledger summary. A deferred step returns its
recorded retry time. A non-returned delivery, unresolved state, unsupported
or infrastructure verdict, or a step limit ends the invocation. Ordinary
wrong answers, candidate errors, and candidate timeouts count as scored
outcomes. Resume with the same ledger and run ID. A pending retry window
prevents further dispatch in this command until its recorded retry time.
Active campaigns require their original engine source and host contract.
An already complete campaign on the matching engine version returns its
verified summary without a provider or Docker connection. Use one active
runner per run ID. Ledger claims prevent duplicate sample attempts, while
concurrent step commands can advance other samples before an invocation
sees their stop condition.

Use one active evaluator job at a time for a timing-sensitive comparison,
including the before and after reference checks. Shared host load can change
wall-clock verdicts. Run Docker-heavy regressions separately and retain any
failed reference phase in its ledger.
[Timing and shared hosts](../reliability-evidence/local-docker-runtime.md#timing-and-shared-hosts)

`abandonment-plan` and `abandon-run` provide an explicit terminal path for
incomplete runs after workers have stopped. They preserve the frozen snapshot
and all original evidence, block subsequent execution and keep scores withheld.
See [run abandonment](../reliability-evidence/run-abandonment.md) for the
operator declaration, irreversible closure and historical verification limits.

The append-only ledger binds schedules, requests, returned answers, judgments,
artifacts and event history. Source, environment, image and configuration
identities are recorded. Ambiguous dispatch or interrupted judgment blocks
automatic replay. Provider name and discovery checks detect specified metadata
changes; they cannot verify proprietary model weights. Development discovery is
required before campaign dispatch for adapters with metadata endpoints. An
adapter without one may use a frozen, reasoned `unverified_development` exception;
those runs retain a publication blocker. Live capability calibration remains
required for release.

Model specs may include an exact-model `capability_profile` with dated
documentation, request-probe digests, declared control support and token
limits. Its digest travels with new prepared requests. Reports distinguish
this operator evidence from effective settings, which remain unattested by a
successful request alone. See the
[capability evidence contract](../reliability-evidence/provider-capability-evidence.md).
`capability-probe MODEL_SPEC OUTPUT` makes one non-benchmark provider request
and saves a non-secret record. Four plan commands accept repeated
`--capability-probe PATH` arguments: `campaign-plan`, `native-plan`,
`protected-plan` and `holdout-campaign-plan`. Each embeds every cited accepted probe in
its setup. A bare digest cannot qualify a new campaign. The local record
verifies request acceptance and consistency, not effective decoding or provider
weight identity.

If a protocol 3.3 attempt has a saved post-request model observation but its
timing check was interrupted, run
`graybench recover-post-check LEDGER.sqlite ATTEMPT_ID`. The command verifies
the ledger, appends one timing check using the current clock, and does not call
the model or repeat the answer. A late or
backward-clock check remains a timing violation and cannot yield a score.
Missing post observations and unresolved deliveries require separate
adjudication; this command cannot synthesize them.
