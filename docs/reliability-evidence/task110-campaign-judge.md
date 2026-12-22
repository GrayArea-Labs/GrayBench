# Task 110 Clifford-list campaign judge

`qhe110-clifford-list-graph-v3` supersedes this condition for new plans. [Contract corrections for issue 52](contract-corrections-issue-52.md) explains the change. The older identifier stays selectable for replay.

The pinned normal and hard tests check each item they receive and accept
an empty result at count 10. Their tolerance also accepted 98 of 100
incorrect Clifford operators in a fixed-seed diagnostic.
[Task 110 diagnostic](task110-protected-graph-design.md)

The separately versioned `qhe110-clifford-list-graph-v2` condition
registers the deterministic Clifford-list adaptation for campaign use.
Both public prompts specify the same 1–5 qubit and 0–10 count domain.
They allow repeated equivalent outputs and different gate constructions.
The condition measures list size and circuit action. Randomness and
diversity fall outside this development contract.

The trusted checker derives the input operator from a Clifford tableau
and records its width before calling the candidate. It checks the list
length, the circuit dimensions, and every returned circuit. It builds
each output's operator in circuit wire order and ignores layout metadata.
It aligns the phase of the matrix inner product and compares entries
with absolute tolerance `1e-10` and zero relative tolerance. This
accepts equivalent operators built from canceling non-Clifford gates or a supported unitary
instruction. [Qiskit operator construction](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Operator#from_circuit)

```sh
graybench campaign-plan MODEL.json CACHE SETUP.json --image sha256:IMAGE_ID \
  --name qhe110-clifford-normal --protocol-version 3.3 \
  --evaluation-recipe qhe110-clifford-list-graph-v2 \
  --task normal/qiskitHumanEval/110
```

Use `--task hard/qiskitHumanEval/110` in a separate hard setup.

The recipe also works as a per-task condition in mixed plans. It
uses the existing matrix judge, pinned source records, delta graph
transport and separate trusted checker process. The dense graph
profile allows 64 MiB for graph messages, expanded state and cumulative
process output. The array and matrix limits are 48 MiB. The graph
domain uses register-backed qubits and the supported numeric gates.
[Explicit task conditions](mixed-task-conditions.md)

## Verification

Eight correct controls per suite passed all 13 calls. They included
copies, repeated references, phase changes, canceling gates in copies
and in the input, layout metadata, a direct unitary gate and a larger
list of unitary circuits. The larger valid control exceeded the
standard graph's array budget and crossed the dense profile successfully.
Ten wrong controls per suite failed. They covered missing circuits,
wrong return types, changed input width or action, nonunitary answers
and a wrong result at the end of a list.

The production candidate and trusted graph workers ran as separate
local Windows processes under Python 3.12.14 and Qiskit 2.4.2. The 36 runs
recorded 248 calls and zero model API requests. The verified local plan
SHA-256 is `fc25daeb3be325458460754a264d9af91b9ede3f6e1235295e466902a2f26fae`.
The report SHA-256 is
`8f9d43d4411b12717497738f98e1e88ac1e4bd9b7a020dfa163db426166fe7a4`.

Separate normal and hard CLI plans produced verified development
ledgers with their first samples still scheduled. The updated offline
roster audit shows 34 configured conditions and 109 pending tasks in
each suite. The adjacent regression passed 222 tests with 12 skips.

The earlier 18-trial standalone result is archived under its recorded
source and runtime. Docker qualification for the campaign version and
independent task admission remain pending.
[Archived Task 110 evidence](artifacts/task110-protected-controls-2026-10-06/README.md)
