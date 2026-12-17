# Explicit development comparisons

`comparison-plan LEFT_SETUP RIGHT_SETUP CACHE PLAN --seed SEED --configuration-comparison TEXT`
freezes two protocols, task families, source, resample count (default 10,000),
confidence level (default 0.95) and a description of configuration differences.
It uses pinned task records and regenerates public requests for each model.
Create the plan before dispatch. Use the [timestamp verifier](comparison-preregistration.md)
to bind the exact plan and both run IDs to a signed time before recorded dispatch.

`compare PLAN LEFT_LEDGER LEFT_RUN RIGHT_LEDGER RIGHT_RUN CACHE OUTPUT` revalidates
task/family identity, protocols, analysis source and both complete ledger reports.
It creates an exclusive output file. Unsupported or incomplete cohorts stay unscored.
Different task sets, repeats, system prompts, extraction, retry policy, evaluation
track, judge, runtime or code identity are rejected. Effective equivalence of model
settings requires separate calibration and is explicitly not certified.

## Auditing the prepared requests

Both paired analysis formats freeze a `request_audit` before dispatch.
For the built-in adapters, the audit reconstructs the expected route,
public user message, declared system prompt, requested controls and
header fields independently of the preparation code. Every prepared
request must match the expected envelope and its frozen digest.
An added message, tool or header invalidates the comparison plan.

The plan records each side's adapter, paths for known envelopes,
requested values and raw output-token fields. On one adapter, it
identifies changed or omitted fields. Unset controls are left to the
provider defaults. Across adapters, the audit shows the original fields
and values for inspection. Token accounting and effective settings
require separate provider evidence.

Registered adapters can participate with their envelopes marked
`unmapped`. Their prepared request digests remain bound. The audit
records their declared settings and public header roster digest.
Both report commands reconstruct the frozen audit before evaluating
scores. Historical plans retain their serialized format.

## Judgment boundaries in the frozen Protected comparison

The current Protected Normal and Hard review packet binds all 286 judge
manifests to their task and condition identities. Each offline suite has the
same distribution of worker interfaces.

| Candidate output checked by the trusted judge | Tasks per suite |
| --- | ---: |
| Graph delta representation | 115 |
| Graph snapshot representation | 1 |
| Structured proxy result | 14 |
| Explicit value contract | 12 |
| File artifact checked through the isolated parser | 1 |

Graph and proxy scores describe correctness of the submitted representations
under their declared contracts. The host validates the data and owns the
verdict. The candidate process owns its encoding. A claim about the origin of
a native Qiskit object would require additional evidence. [Execution conditions](../../engine/README.md#execution-conditions)

Both frozen Task 2 conditions use a numeric amplitude contract. The six
expected failures in the Linux regression exercise older Task 2 encoder
configurations. They remain relevant to the limits of graph and proxy
transport. Independent admission of the frozen task conditions remains open.

The route audit rebuilt each judge manifest from its frozen plan and matched
it to both the coverage record and its private review card. The graph rows
use the manifest's transport mode. One task per suite uses graph snapshots,
which the previous inventory counted under structured proxy. The audit
records configuration on Linux and Windows. It runs zero model answers or
sandbox controls.
[Route audit receipt](artifacts/protected-judge-route-audit-2026-12-07.json) ·
[Reproduce the frozen review packet](current-admission-review-packet.md#task-62-output-limit-review-target)

## Pinned offline rehearsal

The audit replayed on all four 143-task Native and Protected plans.
The Native fixtures used OpenAI Chat and Gemini. Both requested 512
through their respective cap fields, and the audit retained both
field names. The Protected fixtures used two Ollama specifications
and flagged `num_predict` changing from 256 to 512.

The family and binary plans retained the same request audit in each
rehearsal. All eight ledgers verified with zero attempts. Comparison
replay returned `unscored` for each pair. The focused regression passed
138 tests. Two judged comparisons were skipped because they require
the pinned Docker environment.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `b624f586bec90c819463bd5640d12fccfb543f9fca33e3a78438789712f75703` |
| Native Normal and Hard rehearsal | `c639798cc5a3fb45905da3da4d8f98459883c391ced89670835c7a5932f81f2d` |
| Protected Normal and Hard rehearsal | `c25e5a597064cc1d387ae4b47785a62090d902612f1003c9c90c24b4fd427903` |
| Focused regression JUnit report | `ecf337cff476851a764801aebb6d438ea367f6afcd12082cd9c6cfd138048323` |

## Effect and uncertainty

The estimate is left minus right mean single-attempt success. Whole families are
sampled with replacement using the same indices for both models. Normal/hard
variants and observed repeats remain together. Summed pass differences are divided
by sampled slot totals, preserving task weighting for unequal family sizes.

The exploratory interval uses percentile endpoints with linear interpolation and
a frozen Python 3.12 Random/randrange seed. Python identity and the distribution
digest are recorded. With fewer than two families or no empirical between-family
variation, the report withholds the interval and gives a reason. It does not claim
certainty from a collapsed interval, a p-value, or a universal ranking.

This is **task-family resampling uncertainty conditional on observed generations**.
It assumes exchangeable families; the benchmark is not a probability sample of all
possible tasks. The bootstrap intervals do not account for new answer variability. Multiple comparisons,
coverage calibration and alternative interval methods remain required work. Small or unusual
samples can have poor percentile-bootstrap coverage. Reports remain development-only.

The paired-index construction and percentile procedure follow the
[SciPy bootstrap reference](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html),
which also describes other commonly used interval methods. Stochastic generation
uncertainty is a separate concern; see
[Towards Reproducible LLM Evaluation](https://arxiv.org/abs/2410.03492).

## Repeat-generation uncertainty on the fixed roster

For plans with more than one scheduled answer per task and model, the
plan freezes `fixed-task-independent-hoeffding-v1`. The
`fixed_task_generation` report targets the difference in mean first-answer
success on these exact tasks, over new generations from the same
conditions. Each task receives equal weight. The existing family
bootstrap keeps its conditional interpretation.

Let `N` be the number of scheduled answers per model and `c` the confidence
level. Each of the `2N` signed binary outcomes has range width `1/N`. The
two-sided Hoeffding bound gives a margin of
`sqrt(log(2 / (1 - c)) / N)` around the observed difference. Bounds are
clipped to the possible difference range from −1 to 1.
The guarantee requires mutually independent answer outcomes across
tasks, repeats, and models. It treats the success probability for each
model and task as fixed across repeated requests. [Hoeffding, Theorem 2 and corollary](https://www.cs.rpi.edu/academics/courses/spring06/random/hoefding.pdf)

The report counts pass versus scored non-pass outcomes among unordered pairs of
observed repeats within the same task. For a task with `k` passes from
`r` repeats, `k * (r - k)` of the `r * (r - 1) / 2` pairs disagree.
This is descriptive, including when every pair agrees. The interval
still has nonzero width in that case. Incomplete cohorts and comparisons
that reuse the same run withhold the fixed-roster interval.

At 95% confidence and 143 tasks, the untruncated margin is about 9.3
percentage points with three repeats per model and 5.1 with ten.
These are consequences of the bound. Evaluations that share changing
backend state or correlated randomness can violate its assumptions.
Each report retains development-only status.

An exact enumeration with independent Bernoulli outcomes reproduced the
implementation over every possible aggregate difference in two synthetic
cohorts. The 95% intervals covered the specified difference with probability
99.22% for the balanced cohort and 99.99% for the heterogeneous cohort.
These examples illustrate the conservatism of the bound at finite sample sizes.

### Verification

The CLI froze the same plans as the Python API on all four Native and
Protected Normal and Hard fixtures. Each model had 429 scheduled answers
across 143 pinned tasks. All eight ledgers replayed with zero attempts,
zero provider requests, and no interval. Completed synthetic ledgers
verified the margin, disagreement counts and withholding for a reused run.
The focused regression passed 70 tests with two Docker-dependent skips.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `03ae706f078f9c4c08e33d0f1f60f64caff2dc5d9c740e741a917617624d5297` |
| Native Normal and Hard rehearsal | `30ab59f859279a959003de9d8aac57724d1a15ce5ae8d8865f77764b03a01649` |
| Protected Normal and Hard rehearsal | `67165fa6a574a27b93cbf64e44d230613601b862c5eacdf54224be4083991924` |
| Exact coverage calculation | `b20ef71bcf742149e9e54ef1c892c8a594e85c6283a02c5afc05b9418fcb0979` |
| Focused regression JUnit | `5a74e15d531415e9ea234d1c164cab11c480a7d80f058a902a463c747d894a9d` |

Tests cover a two-family distribution with known support, unequal cluster sizes,
sign reversal, seed/order reproducibility, degenerate intervals, family identity,
incompatible protocols, unsupported cohorts and CLI creation without overwriting.
Synthetic fixture results are not model benchmark scores.

The separate [exact binary study](exact-binary-comparisons.md) supports planned
Holm correction only for single independent paired observations. It cannot be
applied to these clustered bootstrap intervals or repeated/related task records.

Historical validation of the original bootstrap addition:269 tests passed with
Docker enabled, zero failures/errors/skips; lint,
format and credential-value checks pass. An offline plan from the real pinned
datasets contains302 tasks in151 two-variant families. Its digest is
`8bfdde50f033ddf759eed4ce183e03df42d16b0918bfc7261e29f77147ac72c9`.
The plan uses explicitly unverified placeholder models; no API requests or model
results are implied.
