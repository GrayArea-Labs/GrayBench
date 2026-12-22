# Bell visualization and device conditions

Tasks 28, 29, 30, 32 and 123 bind exact Normal and Hard source records
to protected development contracts on Python 3.12, Qiskit 2.4.2,
IBM Runtime 0.45.0 and Matplotlib 3.10.1.

| Task | Protected verification | Output accepted by the original grader |
| --- | --- | --- |
| 28 | Two labelled, nonoverlapping histogram series with ideal probabilities in X, Y and Z | Two copies of the same Z-basis histogram |
| 29 | The full Bell circuit action on the five physical wires, supported native gate operands, initial and final layouts, and every plotted Athens coupling | A blank Figure |
| 30 | Actual signed real and imaginary density-matrix bars for several Bell phases | A blank two-axis Figure |
| 32 | Separate II, XX, YY and ZZ expectation values on six unitary preparations | The constant 4.0 |
| 123 | Belem and Manila topology and their single-qubit, directed two-qubit and readout calibration values | A named Figure with five empty axes |

The histogram check associates categories with the bars' data coordinates,
inspects visible legend handles, and matches the swatches to the series.
The 3D density check reads the cuboid geometry and both sets of basis
labels. Equivalent bar placements, styling, legend locations, and
nonzero-height outlines are accepted within the public plotting profile.
[Qiskit density city API](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.visualization.plot_state_city)

The Athens condition returns both the compiled circuit and its figure.
It exercises all eight directed neighboring placements. Device edges
must connect the labelled physical nodes in the figure. The calibration
condition shows the device diagram and plots the exact percentages in
separate panels, including directed two-qubit categories. These figures
use standard native Matplotlib artists in a bounded output profile.
[Qiskit circuit layout API](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.visualization.plot_circuit_layout)

On this Windows verification host, the checksum-verified Graphviz
executable was rejected at launch with status 0xC0E90002. The protected
device conditions use the installed Qiskit targets and Matplotlib
directly. The original Graphviz-backed reference drawings still require
separate container verification. [Graphviz downloads](https://graphviz.org/download/)

The figure and backend output codecs share immutable data snapshots.
A returned tuple, list, dictionary or supported Qiskit container can
hold projected artifacts, including repeated references or cycles.
The snapshot preserves aliases within the returned value. Subsequent
returns can reuse a native Figure or noise model and still record its
current data. Ordinary live argument graph containers retain their
existing identity and transport rules.

The estimator condition accepts an exact local statevector estimator
or mathematical expectation calculation. Its six supplied or default
unitary preparations cover multiple Bell phases, unequal state weights,
changed parity and a product state.
[StatevectorEstimator API](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.primitives.StatevectorEstimator)

## Task 29 layout guard

`qhe29-athens-layout-figure-graph-v1` and `-v2` call `initial_index_layout()`
and `final_index_layout()` on the returned `TranspileLayout` without a guard.
A wrong answer whose layout lacks the input qubit count or final layout
raised `TypeError` in the trusted checker. The graph judge scored that as
`infrastructure_error`, which blocks the run. `qhe29-athens-layout-figure-graph-v3`
keeps the v2 prompt and return policy and turns any error from those two calls
into the assertion "Invalid returned transpile layout". The default Protected
plans select v3. v1 and v2 keep their checkers for replay.

## Verification

The focused regression passed 187 tests. Separate staged host
workers accepted 22 correct answers and rejected 38 incorrect answers
over 162 graph exchanges. The five weak-check controls passed their
pinned native graders in each suite. I inspected four rendered examples
and reproduced the same PNG bytes after the final visibility changes.

The development map configures 129 of 143 offline tasks per suite.
The verified 258-slot ledger preserves all 248 earlier provider request
paths and bodies and records zero generation attempts.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `81ccae9a03d67386355d84ed1011a53e66ea1d79dcf2fc81b30186c4c74c1232` |
| Host plan | `a715fca70db0ae0c0faff990218e8be28325e6eb1a0c39d92e1eb52ba1623e86` |
| Host report | `2b9b49136f1cbb6d464051f8670d57ad7ed6eb08eb6ab3ea3a327958808f08ea` |
| Pinned original outcomes | `01a6cdef26c80c98303882cdf80c0d65652a701f2a7674838b3bcc4515bb1721` |
| Render manifest | `73f6b062ba66246d25f1a58cf35a8ee8542ed70636a2fbaa25f1c1845586b716` |
| Campaign setup identity | `f7b9b9ebc3f91558284b6ac18806cd1e353522fd6025bc36e0428ea5a456972c` |
