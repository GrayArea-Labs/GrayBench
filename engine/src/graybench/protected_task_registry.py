"""Available development-only value revisions of pinned QHE tasks."""

from collections.abc import Callable

from graybench.contracts import ExtractionPolicy
from graybench.datasets import JudgeTask
from graybench.evolution_value import TASK116_ORACLE
from graybench.extraction import EXTRACTION_POLICIES
from graybench.one_qubit_values import QUBIT_TASK_KEYS
from graybench.probability_values import TASK140_ORACLE
from graybench.probability_values_v2 import TASK140_ORACLE_V2
from graybench.protected_qubit_datasets import qubit_dataset_task
from graybench.protected_semantic_judge import (
    TASK2_ORACLE,
    TASK20_ORACLE,
    TASK20_ORACLE_V2,
    TASK62_ORACLE,
    TASK62_ORACLE_V2,
    TASK139_ORACLE,
    TASK139_ORACLE_V2,
    ProtectedSemanticTask,
)
from graybench.protected_task2 import task2_value_task
from graybench.protected_task20 import task20_value_task, task20_value_task_v2
from graybench.protected_task62 import task62_value_task, task62_value_task_v2
from graybench.protected_task116 import task116_value_task
from graybench.protected_task139 import task139_value_task, task139_value_task_v2
from graybench.protected_task140 import task140_value_task, task140_value_task_v2
from graybench.protected_two_qubit_datasets import two_qubit_dataset_task
from graybench.two_qubit_values import TWO_QUBIT_TASK_KEYS

VALUE_TASKS: dict[str, Callable[[JudgeTask], ProtectedSemanticTask]] = {
    "qiskitHumanEval/2": task2_value_task,
    "qiskitHumanEval/20": task20_value_task_v2,
    "qiskitHumanEval/62": task62_value_task_v2,
    "qiskitHumanEval/139": task139_value_task_v2,
    "qiskitHumanEval/116": task116_value_task,
    "qiskitHumanEval/140": task140_value_task_v2,
    **dict.fromkeys(QUBIT_TASK_KEYS.values(), qubit_dataset_task),
    **dict.fromkeys(TWO_QUBIT_TASK_KEYS.values(), two_qubit_dataset_task),
}

# Output limits the checked-in condition map freezes for value oracles. A
# correct Task 62 answer can return more than 1 MiB across its 1,364 cases.
DEFAULT_VALUE_OUTPUT_LIMIT = 1024**2
VALUE_OUTPUT_LIMITS = {TASK62_ORACLE_V2: 3 * 1024**2}


def value_output_limit(tasks: tuple[ProtectedSemanticTask, ...]) -> int:
    """Return the largest mapped output limit among the selected value tasks."""
    return max(
        (VALUE_OUTPUT_LIMITS.get(task.oracle, DEFAULT_VALUE_OUTPUT_LIMIT) for task in tasks),
        default=DEFAULT_VALUE_OUTPUT_LIMIT,
    )


def revised_value_task(
    source: JudgeTask, *, oracle: str | None = None, extraction: ExtractionPolicy | None = None
) -> ProtectedSemanticTask:
    if oracle is None:
        try:
            constructor = VALUE_TASKS[source.public.task_id]
        except KeyError as error:
            raise ValueError("No reviewed protected value revision for this task") from error
    else:
        historical = {
            ("qiskitHumanEval/2", TASK2_ORACLE): task2_value_task,
            ("qiskitHumanEval/20", TASK20_ORACLE): task20_value_task,
            ("qiskitHumanEval/20", TASK20_ORACLE_V2): task20_value_task_v2,
            ("qiskitHumanEval/62", TASK62_ORACLE): task62_value_task,
            ("qiskitHumanEval/62", TASK62_ORACLE_V2): task62_value_task_v2,
            ("qiskitHumanEval/139", TASK139_ORACLE): task139_value_task,
            ("qiskitHumanEval/139", TASK139_ORACLE_V2): task139_value_task_v2,
            ("qiskitHumanEval/116", TASK116_ORACLE): task116_value_task,
            ("qiskitHumanEval/140", TASK140_ORACLE): task140_value_task,
            ("qiskitHumanEval/140", TASK140_ORACLE_V2): task140_value_task_v2,
            **{(task, key): qubit_dataset_task for key, task in QUBIT_TASK_KEYS.items()},
            **{(task, key): two_qubit_dataset_task for key, task in TWO_QUBIT_TASK_KEYS.items()},
        }
        try:
            constructor = historical[(source.public.task_id, oracle)]
        except KeyError as error:
            raise ValueError("No reviewed protected value revision for this oracle") from error
    task = constructor(source)
    if extraction is None:
        return task
    if extraction not in EXTRACTION_POLICIES:
        raise ValueError("Unknown extraction policy")
    if (
        extraction == "exact_prompt_suffix_v1"
        and task.contract.public.prompt_format != "function_completion"
    ):
        raise ValueError("Exact prompt suffix requires a function-completion task")
    if task.contract.extraction == extraction:
        return task
    return task.model_copy(
        update={"contract": task.contract.model_copy(update={"extraction": extraction})}
    )
