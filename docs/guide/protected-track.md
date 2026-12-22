# Protected track

`protected-plan` supports separately versioned value contracts for task 2
(Bell amplitudes) and task 20 (GHZ amplitudes) as development examples. One or
both may be selected with repeated `--task` arguments in a single normal or
hard suite. It freezes the revised public contracts, private semantic cases, a
pinned image, exact provider requests, and an explicit exclusion for every
unscheduled task before generation. The candidate returns bounded numeric
values; the trusted host checks them without treating them as proof of native
Qiskit objects or construction steps. `protected-create` records the plan
without a model request, and `protected-step` performs at most one generation
or judgment. A generation step may be billable. For example:

```sh
uv run graybench protected-plan MODEL_SPEC.json CACHE SETUP.json --name trial --label 'two value tasks' --suite normal --task normal/qiskitHumanEval/2 --task normal/qiskitHumanEval/20 --image sha256:IMAGE_ID
uv run graybench protected-create SETUP.json CACHE LEDGER.sqlite
uv run graybench campaign-observe LEDGER.sqlite RUN_ID
uv run graybench protected-step LEDGER.sqlite RUN_ID CACHE
uv run graybench summary LEDGER.sqlite RUN_ID
```

New task-20 plans select the `task20-seven-qubit-ghz-amplitudes-all-layouts-v2`
oracle. It tests all 210 ordered layouts allowed by the public value contract.
The earlier three-layout v1 oracle remains separately identifiable for saved
development evidence; its score is not interchangeable with v2. See the
[versioned control replay](../reliability-evidence/task20-all-layouts.md).

This example has a two-task `custom_development` denominator, not an unchanged
QHE or 143/151-task score. Selecting only one task gives a one-task denominator.
All 302 pinned source cards remain pending independent admission review; see
the [task-2](../reliability-evidence/protected-task2-value-development.md)
and [task-20](../reliability-evidence/protected-task20-value-development.md)
development evidence.

`protected-plan` freezes one output limit for all cases of an answer. Without
`--output-limit` it uses the value the checked-in condition map gives the
selected oracles: 3 MiB (3,145,728 bytes) when Task 62 is selected and 1 MiB
otherwise. A correct Task 62 answer can return 1,062,189 bytes across its 1,364
cases. Plans made before this option recorded 1 MiB and replay with it. To
match the condition map for Task 62, also select fresh case containers:

```sh
uv run graybench protected-plan MODEL_SPEC.json CACHE SETUP.json --name task62 --label 'BB84 sender values' --suite normal --task normal/qiskitHumanEval/62 --image sha256:IMAGE_ID --case-execution fresh_container_per_case_v3
```

Use each command's `--help` for required arguments. See
[model discovery](../reliability-evidence/model-discovery.md) and
[evaluation recipes](../reliability-evidence/evaluation-recipes.md).
For task 82's explicit `task82-file-semantic-v1` or `task82-file-semantic-v2`
recipe, `campaign-plan --parser-image sha256:...`
freezes a separate patched QPY parser runtime while candidate and oracle use
`--image`. This remains a development-only recipe; see the
[task 82 evidence](../reliability-evidence/task82-semantic-track.md).

The other Protected value conditions, for Tasks 62, 116, 136 to 138, 140 and
142 to 144, are described in [Oracle review and task admission](oracle-review.md).
Graph conditions are listed in [QHE conditions](../benchmarks/qhe/conditions.md).
