# Native sampling stability audit

December 3, 2026. Linux and Windows independently reproduced a source census of all 302 pinned Qiskit HumanEval records. Among 286 offline records, 40 tests and 70 canonical answers contain named sampler or randomness calls. Those counts are source indicators. A named sampling call can be deterministic on its inputs, and a library or helper can use randomness without exposing a named call at the task source. The census retains the exact test and canonical-answer hashes for each record. [Source census](artifacts/native-sampling-audit-2026-12-03/sampling-census.json)

## Exact probabilities under ideal sampling

The calculations use the grader's finite-shot acceptance conditions and Python's rounding behavior. They condition on valid circuits, ideal state preparation, and independent fair shots. Task 28's two-series rate additionally assumes independent results across the two histograms.

| Task | Acceptance rule | Ideal chance of rejection |
| --- | --- | ---: |
| 1 | 401 through 599 zeros from 1,000 Bell shots | 0.0000000273% |
| 14 | Both Bell outcomes occur in 100 shots | 1.58 × 10⁻²⁸% |
| 28 | 451 through 549 zeros in each of two 1,000-shot Bell series | 0.345808% |
| 47 | 901 through 1,099 heads in 2,000 fair coin flips | 0.000846% |
| 51 | 461 through 563 receiver zeros in the 1,024-shot Hadamard case | 0.127650% |
| 66 | Each W-state outcome has 300 through 400 counts in 1,024 shots | 0.775660% |

Task 28's boundary controls used labelled, plotted counts. Its original Normal and Hard checks accepted the two balanced series and accepted a second series containing 451 and 549 shots. Both checks rejected the otherwise equivalent figure containing 450 and 550 shots in the second series. The latter pair is a possible outcome from correct independent fair samples. The frozen repeat schedule separately executes the exact stochastic canonical answer 300 times per suite.

## Task 28 fresh-container results

| Suite | Original canonical answer | Test assertion failures | Other failures |
| --- | ---: | ---: | ---: |
| Native Normal | 298/300 passed | 2 | 0 |
| Native Hard | 299/300 passed | 1 | 0 |

The campaign ran the original Native checks under Python 3.12.14 and Qiskit 2.4.2 using the pinned Docker image. It ran at most one trial per suite at a time and bound each receipt to the source record, exact answer, judge manifest and original grading code. Each observed canonical failure carried the generic Native assertion message. The physical witnesses below localize the cause for those controlled fixtures.

Four additional witnesses prepared the correct Bell circuits, obtained two real 1,000-shot simulator histograms from local Aer through Runtime Sampler, and returned the figure to the original grader. The seeds were selected to demonstrate the count boundary. Both graders accepted their inside-band samples and rejected the real second series with 550 occurrences of `00` and 450 occurrences of `11`. The first series stayed inside the band in both rejected controls. [Physical witness plan](artifacts/native-sampling-audit-2026-12-03/physical-seeded-plan.json)

Windows reproduced all 606 primary trial receipts and the Linux chain head. Both collection and verification used zero hosted model calls. The sealed receipt archive includes the original plan, all primary trial receipts and the separate physical witnesses. [Verified result](artifacts/native-sampling-audit-2026-12-03/verified.json)

| Evidence | SHA-256 |
| --- | --- |
| Repeat plan | `b1d5a366a4eee0565f6a449a5c0df9148226b6ecc07d2ca7842f793ec69e8cb4` |
| Final receipt in the repeat chain | `8a5450551cdbf59e3fbe923f28b4273629766b437b037beb7a4c63df23f7fb2f` |
| Primary trial log | `b828f3e9625ffe43962c74ac22e9e484f0663eb23189ee27785eaf00dd0089b3` |
| Receipt archive | `06c2e478b946aab77f8c8d123cce7fd5811c90049a4f9626987ff70a3e4db110` |

## Task 96 equality condition

Task 96's original check requires a similarity strictly below 1.0. The canonical answer returned the same seeded FakeKyoto histogram in both suite executions on the pinned evaluator. Its similarity with an identical histogram was exactly 1.0, which fails the original assertion. This shows the equality edge case with the real seeded reference histogram. The diagnostic did not estimate the chance that the grader's separate unseeded simulation returns that same histogram. [Task 96 equality witness](artifacts/native-sampling-audit-2026-12-03/task96-equality-witness.json)

The pinned Native grader retains its original sample checks for reproducibility. Protected conditions publish separate, versioned requirements. For example, the Protected Task 28 histogram checks ideal probabilities in X, Y, and Z, making the two Bell phases distinguishable. The protected noisy-count condition for Task 96 checks the preparation and verifies decoding of a trusted, seeded sample. [Protected Bell visualization](https://github.com/greene80501/GrayBench/blob/d61085711ec80ebca16347ea76728ce35a40fdbb/docs/reliability-evidence/bell-visualization-conditions.md) · [Protected seeded counts](https://github.com/greene80501/GrayBench/blob/d61085711ec80ebca16347ea76728ce35a40fdbb/docs/reliability-evidence/seeded-count-conditions.md)


## Reproduction

Install the engine from commit `e2c29ddbaf44390e5b234537627f2e35fcb5d250`
and use the pinned dataset cache. The benchmark source digest for this
study was `f79dbff25f433e00e88231bb66a5b100aa713fee63096030b9dfdd1009023cb7`.
The evaluator image was
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`.

The source census can be regenerated without Docker. With the private
receipt archive extracted to a new local directory, verify the saved
run and its original plan digest. For a new experiment, use a new
output directory and invoke the repeat collector's `freeze` and `run`
commands with the pinned dataset cache. A fresh experiment has a new
receipt chain and may observe different sampled counts.

```sh
python -IB audit_native_sampling_sources.py CACHE artifacts/native-sampling-audit-2026-12-03/sampling-census.json --check
python -IB repeat_native_bell_histogram.py verify RECEIPTS --plan-sha256 b1d5a366a4eee0565f6a449a5c0df9148226b6ecc07d2ca7842f793ec69e8cb4
```


## Admission and Protected verification

The current admission registry records Task 28's unseeded rounding and
phase-blindness findings, plus Task 96's fidelity equality finding,
on both Normal and Hard cards. The inventory migration changed only
those four cards. The earlier 302-card snapshot still verifies under
its frozen registry. The current audited snapshot requires explicit
resolution of the six new finding-to-card entries.
[Inventory migration](artifacts/native-sampling-audit-2026-12-03/admission-migration.json)

| Protected task | Accepted controls per suite | Rejected controls per suite |
| --- | --- | --- |
| 28 | Statevector probabilities and exact parity ratios with independently scaled series | Repeated Z histograms across all bases, biased histogram heights |
| 96 | Exact histogram decoding and a bitstring-based decoder with equivalent Bell preparation | Incorrect Bell phase, a one-count change in the noisy histogram |

For Task 96, both original-preparation controls returned the exact
histogram used in the Native equality witness. Protected accepted this
histogram by matching its trusted sample. The equivalent reversed-wire
preparation produced different counts after transpilation and also
passed when its decoder returned the actual observed histogram.
[Protected control receipt](artifacts/native-sampling-audit-2026-12-03/protected-review.json)

The unsigned review packet binds eight public clauses and six finding
links to the sixteen isolated controls. Windows reproduced the Linux
target notes from the private packet and rejected a missing finding
link. The source transition audit verified matching execution inputs
for all 262 Protected recipe judges and matching case rosters for
all 24 structured-value judges. This verification used zero hosted
model requests and zero real quantum jobs. Independent review remains
open.
[Requirement map](artifacts/native-sampling-audit-2026-12-03/finding-requirements.json) Â·
[Reproduction script](qualify_bell_sampling_findings.py)
