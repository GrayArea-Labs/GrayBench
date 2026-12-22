# Task 117: transpiler layout condition

`qhe117-unitary-basis-graph-v1` and `-v2` score the raw wire order of the
returned circuit and ignore `circuit.layout`. The public contract does not
mention layout. At optimization level 2 or 3, `transpile` removes a SWAP
and records it in `final_layout`, so a correct answer returns a circuit
whose raw wires implement a different operator. `transpile` defaults to
level 2, so the most common correct answer failed (GitHub issue 42).

`qhe117-unitary-basis-graph-v3` fixes this. The trusted checker still
expands the returned circuit into numeric one-qubit gates and CX gates
under the v1 rules. If the circuit carries a layout, the checker places
that trusted matrix in a two-qubit circuit with the same layout and
applies `Operator.from_circuit`. Qiskit applies only the layout
permutation. It never synthesizes or reads the candidate's gates. The
public contract adds one sentence that states this rule, so v3 has its
own prompt, task digest, request digests and judge identity. V3 keeps the
v2 graph resources: depth 128 and a 16 MiB output budget.

V1 and v2 keep their prompts, checkers and verdicts. Old plans replay
unchanged. The checked-in Protected condition map selects v3 for new
plans.

## Controls

[`task117_protected_graph.py`](task117_protected_graph.py) keeps the v1
roster of 24 controls per suite and the v2 roster of 40. Selecting v3
appends three controls per suite, for 43:

| Control | v2 | v3 | What it checks |
| --- | --- | --- | --- |
| `transpile-default-level` | fail | pass | Default-level `transpile`, which moves the SWAP into `final_layout` |
| `transpile-level-3` | fail | pass | Level-3 `transpile` with the same layout behavior |
| `borrowed-final-layout` | pass | fail | A correct decomposition with a SWAP `final_layout` attached, which represents a different operator |

`engine/tests/test_task117_layout.py` runs the three layout controls under
v2 and v3 through the delta graph format in both suites. It also runs the
`direct` reference and the `wrong-wires` control under v3, and the layout
controls, `direct` and `constant-cx` in the pinned evaluator image. All
matched their declared outcomes.

```sh
cd engine
uv run python ../docs/reliability-evidence/task117_protected_graph.py --cache CACHE \
  --image sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd \
  --evaluation-recipe qhe117-unitary-basis-graph-v3 --output NEW_RESULTS.jsonl
```
