"""Versioned replacements for external-service Qiskit HumanEval tasks."""

from graybench.datasets import JudgeTask
from graybench.ibm_snapshot import IbmSnapshot
from graybench.qhe_population import EXTERNAL_IDS


def revised_extended_task(
    source: JudgeTask, snapshot: IbmSnapshot, *, protected: bool
) -> JudgeTask:
    number = int(source.public.task_id.rsplit("/", 1)[1])
    if number not in EXTERNAL_IDS:
        raise ValueError("IBM snapshot conditions apply only to the eight external-service tasks")
    if number == 122:
        from graybench.extended_ai_transpilation import revised_ai_task

        return revised_ai_task(source)
    from graybench.extended_service_tasks import revised_service_task

    return revised_service_task(source, snapshot, protected=protected)
