# Qiskit HumanEval

GrayBench evaluates the pinned Qiskit HumanEval (QHE) Normal and Hard suites.
Each suite has 151 tasks. `engine/src/graybench/suites.py` registers both
suites with their dataset pins, loaders, populations and supported tracks.

| Population | Tasks | Meaning |
| :--- | ---: | :--- |
| `offline_143` | 143 | The default. Excludes Tasks 43, 97, 98, 122, 129, 133, 134 and 146, which call IBM services. |
| `extended_151` | 151 | All tasks, including the eight service-dependent tasks. |
| `custom_development` | any | Explicit `--task` keys. Cannot be labeled a 143-task or 151-task score. |

Normal and Hard results are always reported separately.

- [Execution and task conditions](conditions.md) lists each judge selection
  and every revised task condition.
- [QHE 151 task notes](../../reliability-evidence/qhe-151.md) records
  per-task findings and the dependency pins.
- [Known upstream oracle findings](../../ORACLE_REVIEW_FINDINGS.md) lists
  defects in the original tests.

To add another benchmark, follow "Add a benchmark suite" in
[CONTRIBUTING](../../../CONTRIBUTING.md#add-a-benchmark-suite).
