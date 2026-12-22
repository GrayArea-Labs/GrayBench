# Protected oracle and Fourier-transform conditions

For Task 65, `qhe65-forward-qft-basis-graph-v2` supersedes this condition for new plans. [Contract corrections for issue 52](contract-corrections-issue-52.md) explains the change. The older identifier stays selectable for replay.

The recipes bind revised public contracts to the exact pinned normal and
hard source records. Normal prefixes retain their source imports. Native
reproduction keeps the original prompts and tests.

| Task | Recipe | Checked requirement |
| --- | --- | --- |
| 23 | `qhe23-constant-oracle-graph-v1` | Either constant XOR action, with both inputs preserved and both target states checked |
| 24 | `qhe24-oracle-classification-graph-v1` | Boolean classification of constant, balanced and unbalanced reversible oracles |
| 36 | `qhe36-bv-oracle-action-graph-v1` | Complete XOR action for secrets of one to six bits, including nonpalindromic secrets |
| 65 | `qhe65-forward-qft-basis-graph-v1` | Complete forward Fourier action and expanded primitive arity at widths zero through eight |
| 78 | `qhe78-swapless-inverse-qft-graph-v1` | Complete swapless inverse Fourier action, with no expanded SWAP primitives and an empty zero-width circuit |

For the circuit-returning tasks, a trusted checker composes the
graph-supported primitive operators in operand order and compares every
complex matrix entry, allowing one global phase. It derives the oracle
matrices from Boolean truth functions and the Fourier matrices directly
from basis indices. The swapless inverse reverses column bits in the
negative-exponent transform. It is the adjoint of the swapless forward
circuit. [Qiskit QFT conventions](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.QFT)

Task 24 includes both classifications at shared widths and a pair of
wrapped oracles with two CX gates each. The repeated control cancels
in the constant oracle, while distinct controls produce a balanced one.
Two unbalanced cases exercise the prompt's broader constant-versus-other
classification. The judge compares the submitted Boolean with the known
classification. The method used to obtain that Boolean would require
separate observation. [Deutsch–Jozsa algorithm](https://quantum.cloud.ibm.com/learning/en/courses/fundamentals-of-quantum-algorithms/quantum-query-algorithms/deutsch-jozsa-algorithm)

## Offline verification

Separate local production candidate and judge processes accepted 34
correct controls and rejected 14 wrong controls, including ten exact
pinned completions among the accepted cases. The pinned tests accepted
12 of the wrong controls and rejected six valid alternatives. The
focused Python 3.12.14 and Qiskit 2.4.2 regression passed 274 tests.
Recorded cumulative output, including worker startup and standard error,
used at most 182,675 bytes for the candidate and 107,154 for the judge
in one control. The declared limit is 1 MiB per process. These checks
made zero model calls. Docker isolation and independent admission
remain open.

Each offline v4 roster configured 75 of 143 tasks, with 68 pending and
zero invalid conditions. Each full suite also has eight external tasks.
The checked-in map covers 150 development slots. The frozen plan passed
ledger verification before generation, and all 140 shared provider paths
and request bodies matched the previous setup.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `d1e13a31aa562dfcd6119923098e24b90243db1b343fc249e29775be8cf23150`
- Worker control plan SHA-256 `dbcac90e7287fed593a033c70e5e595c3bf1bdcb2963786435ce88b98d998728`
- Worker control report SHA-256 `70dbdd1196fdc25af5f0aec70e8b33bb98df4d0d615a3559ef29756a1263d3de`
- Normal roster SHA-256 `6815aa6c0da0ccc3cfd0c315e89a60b217a3c3f9761570d13b0069db193a4c7c`
- Hard roster SHA-256 `18bc09fe03140329bd5fe64e647eee6b4d8ea8bfd5e364001b8ec7c7bb4dfb97`

## Requirement controls for the frozen Protected plans

The [control auditor](audit_oracle_fourier_controls.py) freezes 60
authored answers for Tasks 23, 24, 36, 65 and 78 in Normal and Hard.
Its requirement map quotes 40 selected clauses from the frozen public
prompts and pairs them with passing alternatives and incorrect controls.
The checks exercise input-wire preservation, balanced and unbalanced
classifications, bit order, Fourier sign, gate arity and the zero-width
condition. The alternatives include explicit Fourier circuits and
independent truth-table and phase-kickback classifiers.

Use the two frozen setups and the `coverage.json` from the corresponding
[review packet](current-admission-review-packet.md#protected-controls-and-review-targets-on-the-provider-limit-revision).
Set `AUDITOR` to the linked script and create an empty directory at `OUT`.
Run from the exact archived engine source. Windows can use an LF archive
to reproduce the hashes of the audit scripts.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDITOR" plan \
  CACHE NORMAL.json HARD.json COVERAGE.json "$OUT"
uv run --locked --extra dataset --extra qiskit python "$AUDITOR" run \
  CACHE NORMAL.json HARD.json COVERAGE.json "$OUT" --plan-sha256 PLAN_HASH
uv run --locked --extra dataset --extra qiskit python "$AUDITOR" verify \
  CACHE NORMAL.json HARD.json COVERAGE.json "$OUT" --plan-sha256 PLAN_HASH
```

The `run` command executes the authored answers in the frozen evaluator.
The `verify` command replays the receipt checks from the retained control
log. Use `requirements.json` and `controls.jsonl` to prepare unsigned
notes for the ten selected cards. Independent assessment and signatures
follow the [recipe review procedure](signed-admission-reviews.md#bind-isolated-verdicts-to-individual-requirements).

The host graph check accepted all 20 alternatives and rejected all 40
incorrect controls. Windows reproduced the Linux plan and requirements
byte for byte and rejected a changed plan hash. The host check and planning
made zero provider requests. The sandbox replay is queued separately.
[Frozen plan and host check receipt](artifacts/current-protected-review-2026-12-01/oracle-fourier-frozen-controls.json)
