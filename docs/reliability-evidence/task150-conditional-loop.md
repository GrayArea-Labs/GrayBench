# Task 150 conditional loop

`qhe150-conditional-loop-graph-v2` supersedes this condition for new plans. [Contract corrections for issue 52](contract-corrections-issue-52.md) explains the change. The older identifier stays selectable for replay.

The pinned normal and hard tests inspect the first loop at `n=2`.
They accepted a branch with no break, a break on bit value 0, and a loop
with a fixed count of two. [Pinned Task 150 evidence](task150-loop-oracle-review.md)

The separate `qhe150-conditional-loop-graph-v1` recipe checks the same
dynamic operation sequence in both suites. It checks every count from
1 through 8 and repeats a count later in the session. The input circuits
include flat and split registers, spectator wires, existing measurements
and a nonzero global phase. Both prompts describe the same input domain
and place the measurement on classical bit 0.

The checker freezes the input operation sequence and phase before the
candidate call. The result can be the original circuit with the loop
appended or a copy preserving that prefix. Nested operands are mapped by
bit position through the loop and conditional blocks. The judge checks
the exact ordered RY, H, closed-control CX and measurement operations.
It binds the RY parameter at every reachable index and compares the angle
at absolute tolerance `1e-10`. It checks the preserved circuit phase at
the same tolerance modulo one turn.

The checker evaluates the measured-bit predicate for both Boolean values.
The selected block for 1 must break across the entire loop scope. The
selected block for 0 must be empty. This accepts a direct test and the
equivalent inverted condition with the break in the else branch. It also
accepts single-bit register predicates, supported Boolean expressions and
explicit Qiskit block construction. [Qiskit 2.4 circuit API](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.QuantumCircuit)

```sh
graybench campaign-plan MODEL.json CACHE SETUP.json --image sha256:IMAGE_ID \
  --name qhe150-control-flow --protocol-version 3.3 \
  --evaluation-recipe qhe150-conditional-loop-graph-v1 \
  --task normal/qiskitHumanEval/150 --task hard/qiskitHumanEval/150
```

The same recipe can be named for Task 150 in an explicit mixed campaign.
The judge binds protocol 4 delta transport, a 16 MiB graph message and
state budget, a 16 MiB process output budget and a graph-depth bound of
128. [Explicit task conditions](mixed-task-conditions.md)

## Verification

Seven correct controls per suite passed all nine calls. They covered the
pinned reference, builder conditions on a bit or register, Boolean
expressions and casts, phase wraparound, and an explicit else branch
with reordered operands. Eight incorrect controls per suite failed,
including breaks on the wrong bit or value, insufficient break scope,
open-control CX, prefix changes, and the fixed count.

The production graph and judge workers ran in separate Windows
processes under Python 3.12.14 and Qiskit 2.4.2. The 30 control runs
recorded 158 calls and zero model API requests. The local proof plan
SHA-256 is `c83537a5e4de95de8d3fe83422e9fdcc41be5c70257cda923a8a50aeca1af88f`.
The local proof report SHA-256 is
`c616da49fac98cdda76ce5c2a0e0b18f104275d84375a8bc58696075982d1fb6`.
The focused regression passed 127 tests with 7 skips.

The verdict checks the circuit's declared operations and branch behavior
deterministically. It covers the stated case roster and uses the pinned
Qiskit 2.4.2 graph interface. Docker isolation, independent oracle
admission and model campaign results remain pending.
