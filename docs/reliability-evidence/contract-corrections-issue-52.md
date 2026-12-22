# Contract corrections for issue 52

Issue 52 lists eight Protected conditions whose public contract and checker
disagree. Each fix below uses a new recipe identifier. The old identifiers keep
their exact prompt, checker and verdicts, so saved plans replay unchanged. The
[development condition map](../../engine/examples/qhe-protected-development-conditions.json)
selects the new identifiers for new plans.

| Task | Old identifier | New identifier | Kind of change |
| ---: | :--- | :--- | :--- |
| 12 | `qhe12-explicit-bell-operator-values-v1` | `qhe12-explicit-bell-operator-values-v2` | Contract wording |
| 26 | `qhe26-bell-wire-dag-graph-v1` | None | Control only |
| 65 | `qhe65-forward-qft-basis-graph-v1` | `qhe65-forward-qft-basis-graph-v2` | Contract wording |
| 68 | `qhe68-repeated-observation-probability-graph-v1` | `qhe68-repeated-observation-probability-graph-v2` | Contract wording |
| 110 | `qhe110-clifford-list-graph-v2` | `qhe110-clifford-list-graph-v3` | Checker and contract |
| 111 | `qhe111-bloch-sphere-coverage-values-v1` | `qhe111-bloch-sphere-coverage-values-v2` | Contract wording |
| 112 | `qhe112-ordered-pauli-evolution-graph-v1` | `qhe112-ordered-pauli-evolution-graph-v2` | Contract wording |
| 150 | `qhe150-conditional-loop-graph-v1` | `qhe150-conditional-loop-graph-v2` | Contract wording |

A wording change keeps the checker text byte for byte. Only the public prompt,
the task digest and the manifest's `public_contract` change.

## Task 12

The v1 contract allows integer, 16-bit and 32-bit array dtypes. None of them can
hold 1/sqrt(2) within the 1e-10 tolerance, so a correct operator in those dtypes
fails "Incorrect full operator". The v2 contract says so. It also says that a
complex64 array passes only when a global phase such as exp(i*pi/4) makes every
stored entry exact. The development controls in
[task12_controls.py](task12_controls.py) add `complex64-plain` and `float32-real`
as expected failures for v2.

## Task 26

The file checker passes resets into the prepared circuit, so
`h(0); cx(0, 1); reset(0); reset(1)` would pass a direct oracle call. The
Protected DAG projection has no reset codec. The answer stops at graph encoding
with "Unsupported operation in DAG projection" and scores `unsupported` in
Docker. It never reaches the checker, so no Protected verdict is wrong and no new
identifier is needed. `test_bell_dag_with_resets_cannot_reach_the_checker`
in `engine/tests/test_circuit_representation_revisions.py` keeps this control.

## Task 65

`qc.append(QFTGate(n), range(n))` has no graph codec. In Docker it scores
`unsupported` with "Retained Python operation requires another component codec".
It does not reach the arity rule in the checker. The v2 contract states that a
QFTGate scores `unsupported` and names `synth_qft_full(n)` or a decomposed
QFTGate as alternatives. A decomposed QFTGate passes under v1 and v2.

## Task 68

The v1 contract says "Use cycles+1 classical bits" immediately before the
`bomb_live=False` clause. The checker requires exactly one classical bit in that
case. The reference changed to use cycles+1 bits in the dud case fails with
"Incorrect cycle count or classical width" under v1 and v2. The v2 contract
states the one-bit rule for `bomb_live=False`.

## Task 110

`transpile` at the default level or level 3 moves the SWAP in the split case
into `final_layout`. The v2 checker ignores layouts, so that answer fails
"Incorrect Clifford action at 4/0". Level 1 keeps the SWAP as gates and passes.
The v3 checker computes each operator with `ignore_set_layout=False`, and the v3
contract states that rule. Transpiled answers at the default level, level 1 and
level 3 pass v3. An answer that attaches a layout it did not produce now fails,
while v2 ignores that layout and passes it.

## Task 111

`qc.h(0); qc.r(a, b, 0)` covers the whole Bloch sphere. The checker still fails
it with "Incorrect effective rotation sequence for coverage", because the
decomposition leaves three parameter-dependent rotations. The v1 contract states
the rule only abstractly. The v2 contract lists the decomposition of each gate,
the simplifications, the required two remaining rotations, and this example.
`qc.r(a, b, 0)` alone passes under v1 and v2.

## Task 112

Appending `PauliEvolutionGate` directly has no graph codec. In Docker it scores
`unsupported`, not `fail`. The v2 contract states this and names
`LieTrotter(reps=reps).synthesize(gate)` as the alternative.

## Task 150

The v1 text "apply CX from qubit 0 to qubit 1 with control on 1" can be read as
control qubit 1. The checker requires control qubit 0 with ctrl_state=1. The v2
contract states the control qubit, the target qubit and the control state.

## Verification

Run from `engine/` with the pinned dataset cache in `GRAYBENCH_TEST_CACHE`:

```bash
uv run --no-sync python -m pytest -q -p no:cacheprovider \
  tests/test_task12_revision.py tests/test_circuit_representation_revisions.py \
  tests/test_oracle_fourier_revisions.py tests/test_local_estimation_interference.py \
  tests/test_task110_campaign.py tests/test_bloch_coverage_values.py \
  tests/test_circuit_synthesis_revisions.py tests/test_task150_revision.py
```
