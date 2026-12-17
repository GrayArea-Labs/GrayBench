# Task66: count-test variability and phase blindness

The pinned normal and hard tasks ask for a circuit preparing and measuring a W
state. Their exact source digests and test hashes are preserved in the
[predeclared plan](artifacts/task66-sampling-diagnostic-2026-10-07/plan.json).
Both private tests require three qubits, computational-basis counts with keys
`001`, `010`, `100`, each count between 300 and 400 inclusive, and total 1024.
The prompts do not state the width, shot total, count thresholds or classical
register name `meas`. The normal prefix supplies `QuantumCircuit`, `arccos` and
`sqrt`; hard intentionally omits these imports.

## Exact conditional false-rejection probability

For the symmetric three-qubit state

$$|W\rangle=(|001\rangle+|010\rangle+|100\rangle)/\sqrt{3},$$

ideal independent shots have three equally likely outcomes. The probability of
the private count test accepting is exactly

$$P_{\rm accept}=3^{-1024}\!
\sum_{\substack{a+b+c=1024\\300\leq a,b,c\leq400}}
\frac{1024!}{a!b!c!}.$$

Two integer-arithmetic derivations agree: a binomial coefficient sum over valid
pairs and a factorial multinomial sum over all bounded triples. Tests independently
enumerate every ordered three-label outcome sequence for shot counts zero through
seven over all inclusive bounds. The report saves reduced exact integer fractions.

The resulting ideal rejection probability is **0.007756595364539097**, approximately
**0.77566% per run**. This is conditional mathematical calibration, not an observed
Aer/Runtime sampler failure rate. It assumes independence and exactly one-third
probabilities and excludes imports, transpilation, runtime defaults and other
failure paths. Under the additional hypothetical independence of 20 replays,
the approximate chance of at least one rejection is 14.42155%; those replays were
not executed. A finite repeat screen does not eliminate this source of variability.

## What the counts cannot establish

Computational-basis probabilities depend on squared amplitude magnitudes, so
relative phase can change the state without changing these probabilities. The
pinned [Qiskit 2.4.2 Statevector source](https://raw.githubusercontent.com/Qiskit/qiskit/2.4.2/qiskit/quantum_info/states/statevector.py)
defines this probability calculation. The diagnostic checks nine trusted authored
circuits against independently specified probabilities and symmetric-W fidelities:

| Construction | Symmetric-W fidelity | Same ideal count law |
|---|---:|---|
| Canonical gate sequence | 1 | Yes |
| Independently prepared amplitudes | 1 | Yes |
| Permuted wires | 1 | Yes |
| Global phase | 1 | Yes |
| A minus sign on each of the three separate amplitudes, three fixtures | 1/9 | Yes |
| An `i` phase on one amplitude | 5/9 | Yes |
| Cube-root phases on two amplitudes | 0 | Yes |

The last state is orthogonal to the explicit symmetric W state. All nine states
have the same mathematical computational-basis probabilities. Numerical SDK
probability and fidelity errors remain below `1e-14` in the saved host evidence.
The original public wording does not define a phase convention; deciding whether
these alternatives meet that wording requires contract adjudication. This evidence
does establish that its count observable cannot enforce the explicit symmetric
state requirement.

For each circuit, six fixed count records are supplied to all seven exact top-level
assertion AST nodes from each pinned checker: **108 assertion trials**. Balanced
and inclusive-boundary records pass; lower-tail, upper-tail and incorrect-total
records fail. The first two failing tail records have nonzero probability under
ideal correct-state sampling. The outside-support record raises `AttributeError`
while constructing the original assertion's message (`result.keys()` on a circuit).
That is recorded as an error, not a successful oracle rejection.

These are assertion-slice observations. Candidate invocation, imports, sampler,
transpiler and job-result collection are excluded from those observations.

## Fresh-container Native replay on November 29, 2026

The sealed Native Normal comparison produced different outcomes for the same
positive reference under the same judge and runtime. The reference passed on
one side and failed the upstream count-range assertion on the other. The
preregistered comparison (plan SHA-256
`84d16f92362b8e7966570f06984f70b5477dbbe9918484c944d58aebcf3a7115`)
remains unscored.

A separate diagnostic fixed 300 trials per suite before running. It reused the
saved positive reference for each suite and alternated Normal and Hard in fresh
containers, with the exact upstream tests and their original sampler defaults.
It used evaluator image
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`
with Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0 and IBM Runtime 0.45.0. All
trials used saved reference code, with zero provider requests.

| Suite | Passed | Count-range assertion | Other outcomes |
|---|---:|---:|---:|
| Native Normal | 299 | 1 | 0 |
| Native Hard | 299 | 1 | 0 |

For each reference the observed rate was 0.33%, with a 95% Wilson interval
of 0.06% to 1.86% under the assumption of independent trials. That interval
covers the individual reference in this runtime. The remainder of each suite
was outside the diagnostic.

The retained `native-w-state-600-trials.tar.gz` archive contains the frozen
plan, all 600 trial receipts and the verifier. A fresh extraction reproduced
the verification output byte for byte. Its SHA-256 is
`c0fe472030d83aad194a94312e1da0eee9d43692d6d5d79fe93021f5df88a353`.
The diagnostic is separate from the comparison ledgers and leaves the original
failed control in place.

## Screening the full Native offline suites

A static screen searched the pinned test and canonical reference source
for explicit random APIs, sampling methods, sampler or simulator
constructors, and seed expressions. Windows and Linux reproduced the
same inventory. In each 143-task suite, the screen flagged **21 checkers**
and **36 references**, covering the same **51 task IDs** across Normal and
Hard. Of those 51, 15 showed indicators in the checker alone and 30 in the
reference alone. Scanning only the checker would miss those 30.

Task 66's checker constructs a sampler and reads counts. A seed expression
is a review indicator as well. For example, Task 63 seeds NumPy in the
checker, so that family needs a check of how the candidate and checker
share random state. The inventory records syntax. The fresh-container
repeats above measure actual verdict variability for Task 66.
[Offline inventory](artifacts/native-sampling-signal-inventory-2026-12-08.json) ·
[Task 63 evidence](task63-oracle-review.md)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_native_sampling_signals.py CACHE sampling-signals.json
```

The registered repeatability screen schedules 20 fresh-container executions
of every canonical answer in each offline suite. It covers all 286 task
variants and 5,720 planned judgments. It freezes the original checkers and
sampler defaults, the shared-globals Native condition, and the evaluator
image. Normal and Hard alternate first position across rounds.

Windows verified all 286 task, checker, and reference bindings before the
run. Linux will execute the registered plan after the full regression.
The completion verifier will check every round's evidence chain and report
per-task outcomes and any missing judgments. The screen makes zero model
requests and measures repeatability of canonical answers under the pinned
condition.
[Frozen repeatability registration](artifacts/native-full-repeatability-registration-2026-12-08.json)

## Consequence for the strengthened contract

Keep upstream replication unchanged, including these limits and its known
variability. A separately named strengthened condition must publicly declare
width, desired state/phase, admissible preparation and measurement behavior,
classical-bit mapping, tolerances and resource bounds before generation. State
preparation and measurement structure should be checked separately. A density
matrix or full-state requirement can distinguish coherence and relative phase;
sampling limits alone cannot do that, even with more shots or wider thresholds.

Do not demand a particular gate sequence or constructor merely because the
reference uses it. Correct global phases, different preparation methods and
register names/mappings permitted by the declared condition need controls. If
sampled output becomes a scored claim, preregister and calibrate its statistical
false-rejection rate and qualify the actual sampler/runtime. Host mathematics
cannot replace that qualification. Independent task admission is still required.

The [evidence bundle](artifacts/task66-sampling-diagnostic-2026-10-07/README.md)
contains exact-recreation data and tests. This is a diagnostic of one family's
requirements and observable, not a repaired scorer or completed benchmark audit.
