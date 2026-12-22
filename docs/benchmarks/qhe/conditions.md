# QHE execution and task conditions

See [Qiskit HumanEval](README.md) for the suites and populations.

| Selection | Behavior | Current limitation |
|---|---|---|
| `upstream` (default) | Historical protocol-3 value transport and exact pinned tests | Known object-identity verdict defects; retained for explicit historical conditions |
| `upstream-graph-v4` | Protected protocol-4 judge with complete graph snapshots | Incomplete SDK coverage and resource calibration; candidate snapshot substitution is not attested |
| `upstream-graph-delta-v1` | Same graph validation with changed-record transport | Reduces wire traffic; still cannot attest a candidate's native return object |
| Named semantic revision | Explicitly revised task contract/test, frozen before generation | Development-only; not an upstream score or complete task certification |
| `qhe-pinned-native-v1` | Candidate and original pinned test run in one isolated Python/Qiskit process | Preserves native semantics, but same-process candidate code can inspect or tamper with tests; development-only |

Each run uses its selected condition. See
[evaluation recipes](../../reliability-evidence/evaluation-recipes.md),
[gate revisions](../../reliability-evidence/gate-semantics-revisions.md), and
[the registry](../../../engine/src/graybench/evaluation_recipes.py) for exact names and family checks.

To freeze the checked-in development selection, supply a model specification,
the pinned dataset cache, and the two local judge image digests. This plans
all 143 offline tasks in one suite with zero model requests.
[Development condition map](../../../engine/examples/qhe-protected-development-conditions.json).
The [circuit synthesis conditions](../../reliability-evidence/circuit-synthesis-conditions.md)
explain the revised checks for preparation, ordered evolution, arithmetic and fidelity.
The [backend profile conditions](../../reliability-evidence/backend-profile-conditions.md)
explain the directed topology, target placement and Aer noise checks.
The [Bell and device figure conditions](../../reliability-evidence/bell-visualization-conditions.md)
explain the projected chart, Bell observable and calibration checks.

```sh
uv run --locked --extra dataset --extra qiskit graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name qhe-protected-development --image sha256:IMAGE_ID --parser-image sha256:PARSER_IMAGE_ID \
  --task-conditions examples/qhe-protected-development-conditions.json \
  --offline-suite normal --extraction unique_entrypoint_fence_v9
```

New Protected plans use `unique_entrypoint_fence_v9`. Published Protected
results record their own extractor. The December 17 Mistral Extended 151 runs
used `unique_entrypoint_fence_v7`. See the
[Protected extractor history](../../../README.md#protected-extractor-history).

The [task-50 circuit editing condition](../../reliability-evidence/task50-position-removal-development.md)
freezes the revised public requirement before generation, permits both copied
and modified input circuits, and tests every position across 25 authored inputs.
It uses graph protocol 4 and remains development-only pending isolated controls
and independent admission; it does not replace the pinned native test.

The [task-108 Choi condition](../../reliability-evidence/task108-protected-graph-design.md)
checks all three returned matrices across 19 input pairs, with independently
computed channel adjoints and compositions. Its public numerical rules and
resource bounds are frozen before requests. It retains full graph history,
uses delta transport, and remains development-only pending isolated controls
and independent admission. The condition map selects `qhe108-choi-values-graph-v4`,
which requires a return value, checks the subsystem dimensions of each map and
scores a wrong return type as a fail. Versions 1 to 3 stay selectable for replay; see
[wrong return types](../../reliability-evidence/task108-protected-graph-design.md#wrong-return-types).

The [task-117 unitary condition](../../reliability-evidence/task117-unitary-basis-development.md)
checks the supplied operator and expanded CX basis across 15 inputs, permits
global phase and equivalent decompositions, and does not require CX for identity.
Its 48 authored controls include an independent QR/Givens implementation. The
judge evaluates supplied definitions without synthesizing opaque two-qubit
matrix instructions. Select `qhe117-unitary-basis-graph-v1` explicitly; isolated
controls, resource calibration and independent admission remain pending.

The separate [task-117 v2 resource condition](../../reliability-evidence/task117-nesting-resource-condition.md)
keeps the same task and checker while freezing graph depth 128 to carry the
declared circuit nesting. V1 retains its historical depth ceiling of 32.
Select `qhe117-unitary-basis-graph-v2` explicitly; resource conditions have
different judge identities and cannot be combined in one score.

The [task-117 v3 layout condition](../../reliability-evidence/task117-layout-condition.md)
applies a returned transpiler layout as `Operator.from_circuit` does and
states that rule in the public contract. V1 and v2 score the raw wire order,
so default-level `transpile` answers fail there. The checked-in condition map
selects `qhe117-unitary-basis-graph-v3`.

The [source-bound matrix conditions](../../reliability-evidence/matrix-semantics-development.md)
cover Pauli evolution, diagonal action and circuit-to-Gate action under explicit
contracts. Select `qhe116-evolution-graph-v2`, `qhe120-diagonal-graph-v2` or
`qhe125-gate-action-graph-v1` separately. Canonical evolution's native matrix
storage still requires runtime qualification; these conditions remain development-only.

The graph bridge is implemented and opt-in. It uses separate persistent arenas in
candidate and trusted judge containers; the host relays bounded data without
constructing candidate-supplied Qiskit objects. Its retained references, cycles,
mutation and selected SDK cache/owner semantics repair the six preserved identity
fixtures from the value-only bridge. Candidate code still shares a process with
its graph snapshot encoder and can substitute the serialized value; the
[protected task-2 probe](../../reliability-evidence/protected-worker-encoder-integrity.md)
reproduces that false pass. Graph transport therefore does not establish arbitrary
Python or Qiskit equivalence or native-object integrity. See
[protected graph scope](../../reliability-evidence/protected-graph-development.md),
[delta transport](../../reliability-evidence/graph-delta-transport-development.md),
and [live capture validation](../../reliability-evidence/graph-live-capture-development.md).

Protected-track candidates have no private tests or reference answers mounted.
Native-track candidates share a process with the pinned test; this limitation is
recorded in each judgment. Neither track mounts credentials or the Docker socket.
Runtime images must use immutable local `sha256:...` IDs. Protected candidate
processes freeze between calls. Bootstrap and active-wall-time accounting are
explicit; resource ceilings remain subject to calibration. Candidate output has
no verdict authority. Unsupported interfaces and judge infrastructure failures
remain unscored blockers. Basic exception type/argument transport is bounded;
arbitrary exception metadata is not supported.
The [runtime reproduction recipe](../../../engine/runtime/README.md) freezes Debian packages
and checks a rebuilt image against the historical evaluator's installed-package
fingerprint. Matching that fingerprint does not certify benchmark scores.
The [campaign reference checks](../../reliability-evidence/campaign-sentinels.md)
can require authored controls before dispatch and after judging before a
development score is shown.

## Task conditions

A Python 3.12 implementation of the [reliability plan](../../RELIABILITY_PLAN.md).
This engine is under development and is **not certified for model ranking**.
The archived V2 package in `archive/v2/` and its pilot results remain historical evidence.
Engine version 3 and graph protocol 4 are different version identifiers.

The [Task 6 basis preparation condition](../../reliability-evidence/task6-basis-preparation.md)
is selected with `qhe6-basis-preparation-graph-v1`. It declares widths 1 to 6 and
checks circuit width and the full prepared state. The original one-width
check remains in pinned QHE.

The source-bound [Task 11 state-action condition](../../reliability-evidence/task11-statevector-action-development.md)
is selected explicitly with `qhe11-statevector-action-graph-v1`. It checks varied
unitary input circuits against independently derived states and permits equivalent
phase and input mutation. The original fixed-example false pass remains archived;
this development condition still needs isolated qualification and independent admission.

The separate [Task 12 complete-operator condition](../../reliability-evidence/task12-explicit-operator.md)
resolves an ambiguous Bell-preparation prompt with an explicit full-matrix contract.
It uses logical numeric values without hidden array-ownership requirements and
publicly specifies phase alignment. All 56 authored semantic controls matched
their expected verdicts in the pinned Linux evaluator. Further runtime
qualification and independent admission remain open.

The separate [Task 41 subsystem condition](../../reliability-evidence/task41-explicit-subsystems.md)
resolves conflicting Pauli labels and a previously undisclosed qubit placement.
It checks the complete operator and dimensions under a public value contract;
the pinned sandbox accepted both tensor and basis-action constructions and
rejected wrong placements, signs and dimensions. Independent admission
remains pending.
[Current control evidence](../../reliability-evidence/artifacts/protected-explicit-input-controls-2026-12-02.json)

The separate [Task 66 symmetric-state condition](../../reliability-evidence/task66-symmetric-w.md)
is selected with `qhe66-symmetric-w-measurement-graph-v1`. It checks the complete
W-state density and terminal measurement map under a public contract. Its authored
host controls now all transfer and agree with direct judgments, including both
correct initialization constructions. See the [initialization transport evidence](../../reliability-evidence/initialize-transport.md).
Isolated qualification and independent admission remain pending.

The [Bell-shot diagnostic](../../reliability-evidence/bell-shot-diagnostics.md)
quantifies shot-count sensitivity and missing obligations in Tasks 1, 14, 15 and
31. It runs source-bound checks on trusted data, preserves original tasks, and
does not attest sampler execution or seeded runtime behavior.
The [host reference experiment](../../reliability-evidence/artifacts/bell-native-reference-2026-11-28/README.md)
separately records original reference executions and returned samples on the
pinned Windows runtime.

The [Task 14 protected sampling request](../../reliability-evidence/artifacts/task14-protected-sampling-2026-11-28/README.md)
uses `qhe14-bell-sampling-request-graph-v1`. It checks the submitted Bell
preparation and has the judge perform the requested level-1 transpilation and
100-shot Aer run. The revised public interface and host controls are a separate
development condition. Isolated qualification and independent admission remain
pending.
Select `qhe14-bell-sampling-request-graph-v2` to require the ordered shots in
the saved trusted judgment. The [v2 replay evidence](../../reliability-evidence/artifacts/task14-ordered-shot-evidence-2026-11-28/README.md)
checks the saved sequence and graph call against the frozen campaign.

New campaign plans also freeze a [judgment evidence policy](../../reliability-evidence/campaign-judgment-binding.md).
The runner, ledger writer and report verifier bind each verdict to its stored
answer and frozen task/judge cohort, and check declared trusted terminal captures.
An inconsistent returned verdict remains an unscored infrastructure error with
its rejected evidence preserved. Historical bare judgments stay visibly unbound;
this consistency check does not certify an oracle or authenticate a ledger owner.

[Saved-answer judging](../../reliability-evidence/saved-answer-judging.md)
applies a frozen destination judge to an archived run without making model
requests. It preserves original verdicts and records separate evidence and
verdict transitions.

[External export replay](../../reliability-evidence/saved-answer-judging.md#replay-an-external-export)
scores saved text from another harness with a frozen task roster and
the same local judge, without provider calls.
