# Task 62: separate protected BB84 value revision

The [pinned native task-62 probe](artifacts/task62-fixed-oracle-2026-09-28/README.md) demonstrates a concrete false pass: normal and hard tests accept a five-qubit circuit hard-coded for their seeded input even though it ignores both public arguments. The original task and that evidence remain intact. This revision asks for a JSON-compatible amplitude vector instead of a `QuantumCircuit`, under the explicit oracle name `task62-bb84-sender-amplitudes-v1`. It is a different benchmark condition and cannot be represented as a corrected native score.

The public function `bb84_sender_amplitudes(state, basis)` accepts equal-length binary lists of width 1 through 5. For qubit `i`, Z-basis bit 0 or 1 denotes `|0⟩` or `|1⟩`; X-basis bit 0 or 1 denotes `|+⟩` or `|−⟩`. It returns `2**width` `[real, imaginary]` pairs in Qiskit's little-endian amplitude order. The host computes the ideal tensor-product state without using the candidate's implementation. It requires finite components in `[-1,1]`, unit norm, and phase-aligned maximum amplitude error at most `1e-10` with zero relative tolerance. A common global phase is accepted. The normal suite uses a function-completion prefix; hard uses a standalone-function prompt. Qiskit use is allowed, but the protected judge attests only the value, never a circuit object, gate sequence or construction method.

The frozen 124-case set exhausts all 84 binary `state`/`basis` combinations at widths 1–3, includes 32 declared width-4 combinations and eight width-5 combinations. The validator requires the exact ordered case IDs and calls. The source task digest, revised public contract, private case digest, oracle source, runner and worker sources, resource limits, and immutable Python 3.12 runtime image enter the predeclared judge manifest. Candidate code runs in a separate isolated container; the expected values and judge code remain host-side.

A [case-coverage probe](task62-case-coverage-gap.md) now demonstrates an
input-specific wrong answer that passes all 124 frozen cases but fails on a
valid omitted width-4 input. The current condition remains development-only;
the probe does not alter its cases or any recorded verdict.

The separately named `task62-bb84-sender-amplitudes-all-inputs-v2` condition
keeps the exact public value contract and tests all 1,364 valid binary
state/basis inputs of widths 1 through 5, ordered by width, state, then basis.
It is now the default development revision; v1 remains explicitly selectable
for historical reconstruction. The [v2 control bundle](artifacts/task62-protected-exhaustive-2026-09-28/README.md)
records 18/18 expected outcomes under the pinned isolated runtime: three
correct styles pass and six wrong styles fail per suite. The mutant that
exposed the omitted v1 input fails in normal and hard v2. Complete coverage
of this finite value domain removes that case-set hole but does not establish
native-circuit semantics, adequate runtime limits for every correct program,
independent oracle review, or release eligibility.

The [preserved control bundle](artifacts/task62-protected-value-2026-09-28/README.md) records eight predeclared authored probes per suite under image `sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd`. An independent analytic tensor construction, a Qiskit circuit-derived `Statevector`, and a global-phase variant passed in both suites. Fixed-output, ignored-state, ignored-basis, reversed-wire-order and incorrect X-sign mutants failed in both suites. The source-bound log has SHA-256 `0e000f7129cc724acdbc08e50709b0a64807b1d36f3408e9d46b7c8f426c4d55` and reports 16/16 expected outcomes, six passes and ten failures. These are tests of this declared value contract, not a measured model success rate.

The revision is available for explicit development selection, with `release_eligible: false`. The task-62 admission finding remains unresolved for the pinned native task; this new condition also lacks independent fixture and oracle reviews, full-domain proof, and release authorization. Finite authored controls can find mistakes but cannot establish 100% semantic accuracy. The prior task-2/20 control logs bind their historical judge source, which differs from this source revision, and are not silently promoted to current task-62 evidence.

The state and basis convention follows [IBM Quantum's BB84 module](https://quantum.cloud.ibm.com/learning/en/modules/computer-science/quantum-key-distribution); amplitude index ordering follows [IBM's Qiskit bit-ordering guide](https://quantum.cloud.ibm.com/docs/en/guides/bit-ordering). These sources establish the stated conventions, not GrayBench's release readiness.

## Current sandbox qualification plan

The current Normal and Hard setups freeze a fresh candidate container per
case. The planner independently enumerates all 1,364 valid binary state and
basis inputs and checks that the frozen judge covers them exactly. It
records 12 controls per suite, with separate logs of four controls each.
Successful serialization reaches the semantic judge across the entire
domain. A malformed-output control can stop at its first candidate error.

The controls include an analytic construction, Qiskit's construction, an
equivalent global phase, wrong state and basis logic, reversed wire order,
and wrong length, norm and nonfinite components. A dedicated check requires
the input-specific mutant to fail at exactly the width-four input omitted
by v1. Both platforms reproduced the frozen plans and requirement maps.
The sandbox executions started with those exact plans.
[Planning receipt](artifacts/current-bb84-qualification-plan-2026-12-01.json)

Run from the engine directory. Prepare a fresh output directory for each
suite and pass its matching frozen Protected setup.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_bb84_value_tasks.py plan normal CACHE NORMAL_SETUP.json NORMAL_OUTPUT
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_bb84_value_tasks.py run normal CACHE NORMAL_SETUP.json NORMAL_OUTPUT
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_bb84_value_tasks.py verify normal CACHE NORMAL_SETUP.json NORMAL_OUTPUT
```

### Initial verdicts and infrastructure recovery

Linux and Windows verified all 12 Hard controls, including three correct
answers, eight semantic failures and one malformed-output rejection.
Eleven Normal controls matched expectations. In the Normal global-phase
control, the Docker client stopped before the worker started or received
the payload for the 715th call. Its receipt records
`worker_capture_incomplete` and classifies the attempt as infrastructure
failure. The original logs remain part of the evidence.
[Initial qualification receipt](artifacts/bb84-initial-qualification-2026-12-01.json)

Use the source, setup and original log directory in the frozen BB84 plan.
The recovery driver validates all original verdicts and reruns only
infrastructure-interrupted controls to a new log. A semantic discrepancy
requires review. The verifier checks the replacement log against the same
case and judge bindings and counts each reserved control once.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/recover_bb84_controls.py run normal CACHE NORMAL_SETUP.json NORMAL_OUTPUT RECOVERY.jsonl
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/recover_bb84_controls.py verify normal CACHE NORMAL_SETUP.json NORMAL_OUTPUT RECOVERY.jsonl
```

The Normal recovery ran one control against the original judge. The
global-phase answer passed all 1,364 calls. Linux and Windows reproduced
the recovery receipt, bringing both suites to 24 verified controls on
their frozen engine source. The original infrastructure interruption
still appears in the Normal evidence.
[Recovery verification](artifacts/bb84-recovered-qualification-2026-12-01.json)

### Frozen BB84 inputs on the Task 113 engine

Both current Task 62 judge manifests match the manifests declared in
the seven archived control logs, including the Normal recovery log.
Each suite retains all 1,364 private calls under the same judge digest.
Linux checked the saved log hashes. Linux and Windows reproduced the
judge alignment. The 24 executed controls keep their historical engine
identity.
[BB84 input alignment receipt](artifacts/bb84-frozen-input-alignment-2026-12-01.json)

### Current Hard qualification

The installed GrayBench wheel reproduced the current Hard and Normal plans
on Linux and Windows. Each plan binds 12 authored controls and the complete
1,364-input domain. The Hard run matched all 12 expected verdicts. Three
valid implementations passed, eight incorrect implementations failed and
the nonfinite output was rejected as a candidate error.

The eleven semantic controls recorded every input and the malformed
control recorded its first call. Linux and Windows verified all 15,005
isolated case receipts with zero startup rechecks. The case-specific mutant
failed on the width-four input omitted by the earlier 124-case condition.
Both platforms reproduced the unsigned addendum for six public requirements
and two documented findings. The Hard addendum left only
the Normal BB84 card pending targeted verification.
[Current Hard receipt](artifacts/bb84-hard-current-review-1328ce-2026-12-02.json)
### Current Normal qualification

Normal also matched all 12 expected outcomes. Three valid
implementations passed, eight deliberately wrong implementations failed,
and the nonfinite output produced a candidate error. Both installed
platforms verified the 15,005 isolated case receipts and reproduced
the unsigned requirement mapping. No startup rechecks or model
requests occurred.

Together, the Normal and Hard receipts cover 24 authored controls and
30,010 isolated calls. The review targets each bind six public
requirements and two documented findings. Targeted control coverage now
includes all 286 offline task cards, with independent review pending.
[Current Normal receipt](artifacts/bb84-normal-current-review-1328ce-2026-12-02.json)

### Numeric output budget

A saved Normal reference pass used 838,639 of 1,048,576 captured bytes under
the historical one-mebibyte condition. A separate analytic control rotated
the state by a global phase and retained tiny numerical residuals. It
satisfied all 1,364 declared checks. Its largest phase-aligned amplitude
error was below 2e-16, well within the 1e-10 tolerance. The ordinary worker
JSON framing would require 1,866,510 bytes for those answers alone.

There are 37,448 amplitude pairs across the full case set. A conservative
bound of 24 JSON bytes per Python binary64 component, plus the value lists,
response envelopes, and one ready line per case, gives 2,090,516 bytes
without extra candidate diagnostics. The new Normal and Hard development
plans set the Task 62 output limit to 3 MiB. Their model requests, numeric
contract, input cases, and timeouts are identical to the legacy plans.
The new runner limit changes the Task 62 judge digest in each suite.
Historical condition maps without the field still serialize with the
one-mebibyte default.

The phase-and-roundoff control is frozen for an isolated comparison of the
old Normal limit and both new limits. That sandbox qualification is pending.
The earlier measured reference uses the original limit and engine.
[Resource preflight receipt](artifacts/task62-output-limit-preflight-2026-12-07.json)

Linux and Windows each built and installed the Python 3.12 wheel from
the same committed source archive. All 209 package files had identical contents.
Both installs rebuilt the legacy and expanded plans and agreed on all
1,716 prepared request digests across the six built-in adapters. The
only judge manifest change in either roster was Task 62's output limit.
This check used local request preparation and made zero provider calls
or candidate executions.
[Installed package verification](artifacts/task62-installed-budget-verification-2026-12-07.json)
