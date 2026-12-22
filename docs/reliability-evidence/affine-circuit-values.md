# Protected affine circuit value checks

For Task 111, `qhe111-bloch-sphere-coverage-values-v2` supersedes this condition for new plans. [Contract corrections for issue 52](contract-corrections-issue-52.md) explains the change. The older identifier stays selectable for replay.

Tasks 109 and 111 can use two explicit value conditions in the pinned normal
and hard suites.

| Condition | Coverage |
| --- | --- |
| `qhe109-equator-coverage-values-v1` | The entire one-qubit equator |
| `qhe111-bloch-sphere-coverage-values-v1` | The entire one-qubit sphere |

The [graph conditions](bloch-coverage-judges.md) require an exact replay of
the Qiskit symbolic representation. On Qiskit 2.4.2, `a / 2 + a / 3` has a
rational replay program, while building the recorded multiplication and
division produces a floating-point multiplier. A locally generated QPY
save and load produced the same representation change. The behavior was
tested on an authored one-qubit circuit. [Qiskit 2.4.2 expression
implementation](https://github.com/Qiskit/qiskit/blob/2.4.2/crates/circuit/src/parameter/parameter_expression.rs).

## Judgment contract

The candidate returns a Qiskit circuit. Protocol 3 encodes its logical
instructions, parameters and topology. After validating the circuit and
constructing its trusted Qiskit representation, the private judge receives
the original typed record as well. It derives the affine angle coefficients
from that record. Qiskit statevectors from independently chosen angle
bindings check the numerical rotation model within the documented tolerance.

The value conditions keep the one-qubit resource limits, continuous coverage
geometry, gate set, stable parameter binding requirements and numerical
tolerances of the graph coverage conditions. The public prompt uses the same
criteria for each provider. A finite numeric global phase is allowed.
Classical variables and stretches cannot be silently dropped by the circuit
value encoder. Task 111 specifies state reachability, with a sampling measure
outside the circuit contract.

The value conditions bind their exact source and revised task, private checker,
bridge result policy and engine implementation in the frozen campaign. Private
checkers and references stay out of provider requests. Both original upstream
tasks and the earlier graph condition task digests are retained for
reproduction under their recorded runtimes.

Both value conditions are for development. The pinned sandbox accepted
five Task 109 references and alternatives per suite, including the
mixed rational expression, and rejected all six incorrect circuits per
suite. Task 111 isolated execution and independent admission for both
conditions remain open.
[Current Task 109 controls](artifacts/protected-position-and-equator-controls-2026-12-02.json)

## Local verification

The staged production workers ran 20 authored controls on Windows with
Python 3.12.14 and Qiskit 2.4.2. All ten correct circuits passed. All ten
incorrect circuits failed for the expected reason. The cases covered mixed
rational gains, cancellation into a single parameter, correlated angles,
partial coverage and a symbolic global phase. The controls made zero model
requests. All four earlier normal and hard graph task revision digests
matched the saved evidence.

- Plan SHA-256 `cf8db9b2521bc809b43c4723661c53114d83964fab794a2416eb75fdc7a26919`
- Report SHA-256 `47ddbb3e36dd5a6ce139c85008f9808dd290a2d2ece95fa9224c1098470dc37d`
- Engine source `02e5512c04ff1abdc1df719dff5609a7b784d91d64fd8d48809bfef3eea7c406`

Selecting the value conditions for the two affected tasks produced a valid
condition for each in both full-suite roster audits. Each suite still has
38 configured, 105 pending and eight external tasks.
