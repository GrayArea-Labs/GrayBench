# Native track

`native-plan` freezes one pinned normal or hard suite, an immutable image,
exclusions, extraction policy, requests and judge limits. Its default
`offline_143` population excludes the eight known external-service tasks;
`custom_development` requires explicit `--task` keys and cannot be labeled a
143-task score. `native-create` saves the run without generation, and
`native-step` performs at most one generation or native judgment. A step may
make a billable model request. Run `campaign-observe` with the native ledger to
record provider metadata. For example:

```sh
uv run graybench native-plan MODEL_SPEC.json CACHE SETUP.json --name trial --label 'pinned normal offline' --suite normal --image sha256:IMAGE_ID
uv run graybench native-create SETUP.json CACHE LEDGER.sqlite
uv run graybench campaign-observe LEDGER.sqlite RUN_ID
uv run graybench native-step LEDGER.sqlite RUN_ID CACHE
uv run graybench summary LEDGER.sqlite RUN_ID
```

New Native CLI plans default to `unique_entrypoint_fence_v7` for both suites.
It accepts Python source, a Normal function-body suffix, or a fenced answer
with an unambiguous entry point. To reproduce the earlier CLI default, pass
`--extraction raw_or_single_python_fence_v1` explicitly. For a **normal-suite
exact prompt suffix** condition, add
`--extraction exact_prompt_suffix_v1` to `native-plan`. That condition
concatenates the public prompt and raw response without choosing a code block
or replacing the prefix. Valid top-level helpers and replacement definitions
remain possible when they form valid Python, as with ordinary code completion.
It is unavailable for hard tasks, whose
public contract requests a standalone function. Plans and reports expose the
policy, and comparisons reject different policies; see the
[answer-format evidence](../reliability-evidence/native-answer-format-conditions.md).

Native plans also freeze an exception policy. The default
`conservative_unattributed_v1` preserves historical behavior: when a pinned
test raises a non-assertion exception after the candidate returns, the outcome
is `infrastructure_error` and the run remains unscored. Add
`--exception-policy test_exception_is_failure_v1` to count a completed
test-phase exception as a failed candidate answer. Candidate-code exceptions
remain `candidate_error`; Docker, timeout, missing-result and result-integrity
failures retain their separate outcomes. The selected policy is bound in the
cohort, protocol and judge manifest, shown in summaries, and cannot be mixed
in paired comparisons. Both conditions remain development-only. The
[286-case diagnostic](../reliability-evidence/native-null-return-screen.md)
shows why the distinction matters; task admission must still establish oracle
adequacy and stability before either condition can support publication. The
[policy record](../reliability-evidence/native-exception-policy.md)
defines both outcomes and their limits.

A candidate that exhausts the memory limit (2 GiB by default) or crashes the interpreter
scores `candidate_error` when Docker confirms the exit. Before it removes the
container, the judge reads the exit state with `docker inspect`. The reason is
`native_memory_kill` for an out-of-memory kill and `native_candidate_exit` for
a crash signal or an exit code from candidate code. Docker failures, the
worker's own exit code 2 and any state Docker cannot confirm stay
`infrastructure_error`. The judge manifest records
`exit_policy: docker-confirmed-candidate-exit-v1`; see
[candidate process exits](../reliability-evidence/native-exception-policy.md#candidate-process-exits).

The Native judge allows 15 seconds for Docker to start the worker and
deliver the payload. It releases the answer after the worker reports
readiness. The grading deadline starts when the host observes the
execution marker, which the worker emits after decoding the payload
and before running candidate code or the checker.

The judge can recheck startup once if no answer bytes were released
and Docker confirms removal of the first container. The judgment
records both attempts against the same saved answer and test payload.
A startup failure after the release still holds the score. A deadline
exceeded after the execution marker counts as a candidate timeout.
The judge manifest records the two time limits and the recheck rule.

Native evaluation also freezes how the candidate and checker names are bound.
The default `shared_globals_v1` executes both pieces of code in the same
namespace. Add `--namespace-policy separate_globals_v1` to `native-plan` or
`native-reference-scan` to give the checker its own globals. Both pieces run
in one Python process and exchange the actual candidate function and Qiskit
objects. The checker receives the public Normal preamble and the pinned
test bytes. Separate globals prevent ordinary checker imports from replacing
candidate imports. The Protected track provides process-level isolation.
The namespace policy is part of the cohort, protocol, and judge identity.
Use one namespace policy per comparison.
[Namespace comparison evidence](../reliability-evidence/v2-pilot-rejudging.md#completed-hard-replay-and-a-sampler-name-collision)

`native-reference-scan` runs pinned canonical answers through the same native
judge without making model requests or scores. It writes a new append-only,
source-bound evidence file; an existing path is never overwritten. By default
it scans the 143 offline tasks in one suite. Use repeated `--task` keys for a
declared subset, or `--include-external` to deliberately include the eight
service-dependent tasks. The extraction policy must be supplied explicitly.
Use `--exception-policy` to calibrate the same exception condition as a native
plan; omission selects the historical conservative condition.
Normal exact-suffix and hard standalone conditions
remain separate:

```sh
uv run graybench native-reference-scan CACHE NORMAL.jsonl --suite normal --image sha256:IMAGE_ID --extraction exact_prompt_suffix_v1
uv run graybench native-reference-scan CACHE HARD.jsonl --suite hard --image sha256:IMAGE_ID --extraction raw_or_single_python_fence_v1
uv run graybench reference-inspect NORMAL.jsonl
```

After an interruption, use `--resume-from` with the same source, suite,
task selection, evaluator image, and policies. Choose a new output file.
GrayBench verifies the original log and copies its evidence into the
continuation, then starts at the first unfinished task.

```sh
uv run graybench native-reference-scan CACHE CONTINUED.jsonl --suite normal --image sha256:IMAGE_ID --extraction exact_prompt_suffix_v1 --resume-from NORMAL.jsonl
uv run graybench reference-inspect CONTINUED.jsonl
```

One canonical pass establishes only that the pinned test can execute that
reference once in the specified image. It does not establish test stability,
oracle adequacy, or publication eligibility. See the
[native calibration evidence](../reliability-evidence/native-reference-calibration.md).

The native report names exactly one suite, population and denominator. It never
combines normal and hard, and `publication_eligible` remains false until task
admission and independent reproduction are complete.
