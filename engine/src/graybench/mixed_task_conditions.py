"""Dispatch each frozen QHE task through its explicit development condition."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from graybench.contracts import Contract, ExtractionPolicy
from graybench.datasets import JudgeTask
from graybench.evaluation_recipes import (
    GRAPH_RETURN_POLICIES,
    EvaluationRecipe,
    recipe_judge,
    recipe_output_limit,
)
from graybench.evaluation_recipes import revised_tasks as revise_recipe_tasks
from graybench.extended_qhe import revised_extended_task
from graybench.file_evidence import FILE_RECIPES
from graybench.graph_rpc import GraphCallReturnPolicy
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.ledger import StateError
from graybench.protected_semantic_judge import ProtectedSemanticJudge, ProtectedSemanticTask
from graybench.protected_task_registry import revised_value_task
from graybench.protected_value_contract import SHARED_CASE_WORKER, CaseExecution
from graybench.protected_value_runner import ValueRunner
from graybench.qhe_population import QheSuite, external_task_keys
from graybench.upstream import UpstreamJudge

MIXED_RECIPE = "mixed-explicit-v1"
# The trusted checks in these recipes require a returned value from every candidate call.
EXPLICIT_RETURN_RECIPES = frozenset(
    {
        "qhe1-trusted-bell-counts-graph-v1",
        "qhe9-efficient-su2-layers-graph-v1",
        "qhe16-cairo-physical-compilation-graph-v1",
        "qhe26-bell-wire-dag-graph-v1",
        "qhe27-hadamard-append-dag-graph-v1",
        "qhe31-trusted-seeded-bell-counts-graph-v1",
        "qhe33-trusted-seeded-circuit-batch-graph-v1",
        "qhe40-trusted-vector-counts-graph-v1",
        "qhe45-seeded-clifford-tableau-graph-v1",
        "qhe47-trusted-coin-flips-graph-v1",
        "qhe48-trusted-random-bytes-graph-v1",
        "qhe50-remove-position-graph-v1",
        "qhe51-teleportation-channel-graph-v1",
        "qhe55-reversible-or-graph-v1",
        "qhe63-explicit-bases-v2",
        "qhe74-split-barriers-graph-v1",
        "qhe75-trusted-shot-bools-graph-v1",
        "qhe76-hxh-wire-rewrite-graph-v1",
        "qhe77-distribution-state-graph-v1",
        "qhe79-count-instructions-graph-v1",
        "qhe81-qasm2-bell-conversion-graph-v1",
        "qhe85-qasm2-export-graph-v1",
        "qhe88-conditional-measurement-graph-v1",
        "qhe88-conditional-measurement-graph-v2",
        "qhe94-qasm3-export-graph-v1",
        "qhe95-remove-barriers-graph-v1",
        "qhe99-remove-unbound-gates-graph-v1",
        "qhe100-clifford-t-approximation-graph-v1",
        *GRAPH_RETURN_POLICIES,
        "qhe110-clifford-list-graph-v2",
        "qhe110-clifford-list-graph-v3",
        "qhe112-ordered-pauli-evolution-graph-v1",
        "qhe112-ordered-pauli-evolution-graph-v2",
        "qhe117-unitary-basis-graph-v2",
        "qhe117-unitary-basis-graph-v3",
        "qhe120-diagonal-graph-v2",
        "qhe121-conditional-correction-graph-v1",
        "qhe125-gate-action-graph-v1",
        "qhe128-parity-preparation-graph-v1",
        "qhe135-readout-probabilities-graph-v1",
        "qhe147-controlled-y-graph-v1",
    }
)


class RecipeCondition(Contract):
    recipe: EvaluationRecipe
    graph_call_exception_policy: Literal["return-required-v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    graph_call_return_policy: GraphCallReturnPolicy | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def validate_graph_policies(self) -> RecipeCondition:
        if (
            self.graph_call_exception_policy is not None
            and self.recipe not in EXPLICIT_RETURN_RECIPES
        ):
            raise ValueError("Recipe does not support an explicit return requirement")
        if (
            self.graph_call_return_policy is not None
            and GRAPH_RETURN_POLICIES.get(self.recipe) != self.graph_call_return_policy
        ):
            raise ValueError("Recipe does not support the graph return contract")
        return self


class ValueCondition(Contract):
    recipe: Literal["protected-value-v1"]
    oracle: str = Field(min_length=1)
    case_execution: CaseExecution = SHARED_CASE_WORKER
    output_limit: int = Field(
        default=1024**2, ge=1024, le=16 * 1024**2, exclude_if=lambda value: value == 1024**2
    )


class IbmSnapshotCondition(Contract):
    recipe: Literal["ibm-snapshot-graph-v1"] = "ibm-snapshot-graph-v1"


TaskCondition = Annotated[
    RecipeCondition | ValueCondition | IbmSnapshotCondition, Field(discriminator="recipe")
]
TASK_CONDITIONS = TypeAdapter(dict[str, TaskCondition])


def condition_record(conditions: dict[str, TaskCondition]) -> dict:
    return {key: condition.model_dump(mode="json") for key, condition in conditions.items()}


def condition_output_limit(condition: TaskCondition) -> int:
    if isinstance(condition, ValueCondition):
        return condition.output_limit
    if isinstance(condition, IbmSnapshotCondition):
        return 4 * 1024**2
    return recipe_output_limit(condition.recipe)


def validate_ibm_task_conditions(
    conditions: dict[str, TaskCondition], snapshot: IbmSnapshot | None
) -> None:
    selected = {key for key, value in conditions.items() if isinstance(value, IbmSnapshotCondition)}
    external = external_task_keys("normal") | external_task_keys("hard")
    if selected and snapshot is None:
        raise ValueError("IBM snapshot conditions require a frozen snapshot")
    if snapshot is not None and (not selected or selected != external.intersection(conditions)):
        raise ValueError("IBM snapshot conditions must cover exactly the scheduled external tasks")


def extend_offline_conditions(
    conditions: dict[str, TaskCondition], suite: QheSuite
) -> dict[str, TaskCondition]:
    from graybench.qhe_population import offline_task_keys, select_offline_conditions

    scoped = select_offline_conditions(conditions, suite)
    if scoped.keys() != set(offline_task_keys(suite)):
        raise ValueError("Extended scope requires all 143 offline conditions for the suite")
    return {**scoped, **{key: IbmSnapshotCondition() for key in sorted(external_task_keys(suite))}}


def task_key(task: JudgeTask | RoutedTask) -> str:
    return f"{task.public.suite}/{task.public.task_id}"


@dataclass(frozen=True)
class RoutedTask:
    source: JudgeTask
    revised: JudgeTask | ProtectedSemanticTask
    condition: TaskCondition
    ibm_snapshot_digest: str | None = None

    @property
    def public(self):
        if isinstance(self.revised, ProtectedSemanticTask):
            return self.revised.contract.public
        return self.revised.public

    @property
    def digest(self):
        return identity(
            {
                "source": self.source.digest,
                "revised": self.revised.digest,
                "condition": self.condition.digest,
                **(
                    {"ibm_snapshot_digest": self.ibm_snapshot_digest}
                    if self.ibm_snapshot_digest is not None
                    else {}
                ),
            }
        )


def _bind_recipe_manifest(task: RoutedTask, manifest: dict) -> dict:
    binding = {
        "source_task_digest": task.source.digest,
        "public_contract_digest": task.public.digest,
        **(
            {"ibm_snapshot_digest": task.ibm_snapshot_digest}
            if task.ibm_snapshot_digest is not None
            else {}
        ),
    }
    if any(manifest.get(key, digest) != digest for key, digest in binding.items()):
        raise StateError("Task and public prompt differ from the recipe manifest")
    return {**manifest, **binding}


class MixedTaskJudge:
    track = "strengthened"

    def __init__(
        self,
        conditions: dict[str, TaskCondition],
        *,
        image,
        extraction: ExtractionPolicy,
        docker="docker",
        timeout=120.0,
        candidate_timeout=120.0,
        parser_timeout=30.0,
        parser_image=None,
        ibm_snapshot: IbmSnapshot | None = None,
    ):
        validate_ibm_task_conditions(conditions, ibm_snapshot)
        self.image, self.extraction = image, extraction
        self._conditions = dict(conditions)
        self._ibm_snapshot = ibm_snapshot
        self._judges = {}
        for condition in self._conditions.values():
            if condition.digest in self._judges:
                continue
            if isinstance(condition, ValueCondition):
                judge = ProtectedSemanticJudge(
                    ValueRunner(
                        image=image,
                        docker=docker,
                        timeout=candidate_timeout,
                        output_limit=condition_output_limit(condition),
                        case_execution=condition.case_execution,
                    )
                )
            elif isinstance(condition, IbmSnapshotCondition):
                judge = UpstreamJudge(
                    image=image,
                    docker=docker,
                    timeout=timeout,
                    candidate_timeout=candidate_timeout,
                    output_limit=condition_output_limit(condition),
                    protocol=4,
                    graph_transport="delta-v1",
                    graph_call_exception_policy="return-required-v1",
                    extraction=extraction,
                )
            else:
                judge_options = {}
                if condition.graph_call_exception_policy is not None:
                    judge_options["graph_call_exception_policy"] = (
                        condition.graph_call_exception_policy
                    )
                if condition.graph_call_return_policy is not None:
                    judge_options["graph_call_return_policy"] = condition.graph_call_return_policy
                judge = recipe_judge(
                    condition.recipe,
                    image=image,
                    docker=docker,
                    timeout=timeout,
                    candidate_timeout=candidate_timeout,
                    parser_timeout=parser_timeout,
                    parser_image=parser_image if condition.recipe in FILE_RECIPES else None,
                    output_limit=condition_output_limit(condition),
                    extraction=extraction,
                    **judge_options,
                )
            self._judges[condition.digest] = judge

    def revise(self, source: JudgeTask) -> RoutedTask:
        condition = self._conditions.get(task_key(source))
        if condition is None:
            raise StateError("No explicit condition for the selected task")
        if isinstance(condition, ValueCondition):
            revised = revised_value_task(
                source, oracle=condition.oracle, extraction=self.extraction
            )
        elif isinstance(condition, IbmSnapshotCondition):
            revised = revised_extended_task(source, self._ibm_snapshot, protected=True)
            return RoutedTask(source, revised, condition, self._ibm_snapshot.digest)
        else:
            (revised,) = revise_recipe_tasks((source,), self._judges[condition.digest])
        return RoutedTask(source, revised, condition)

    def _judge_for(self, task):
        if (
            not isinstance(task, RoutedTask)
            or self._conditions.get(task_key(task)) != task.condition
        ):
            raise StateError("Task differs from its frozen condition")
        if isinstance(task.condition, ValueCondition) and (
            not isinstance(task.revised, ProtectedSemanticTask)
            or task.revised.contract.extraction != self.extraction
        ):
            raise StateError("Protected value extraction differs from the frozen campaign")
        if (
            isinstance(task.condition, IbmSnapshotCondition)
            and task.ibm_snapshot_digest != self._ibm_snapshot.digest
        ):
            raise StateError("Protected task differs from its frozen IBM snapshot")
        return self._judges[task.condition.digest]

    def configuration(self, task):
        judge = self._judge_for(task)
        if isinstance(task.condition, ValueCondition):
            return None, judge.manifest(task.revised)
        payload, manifest = judge.configuration(task.revised)
        return payload, _bind_recipe_manifest(task, manifest)

    def evaluate(self, task, completion):
        judge = self._judge_for(task)
        if isinstance(task.condition, ValueCondition):
            return judge.evaluate(task.revised, task.source, completion)
        result = judge.evaluate(task.revised, completion)
        manifest = result.evidence.get("manifest")
        if not isinstance(manifest, dict) or result.judge_digest != identity(manifest):
            raise StateError("Recorded verdict differs from the recipe manifest")
        bound = _bind_recipe_manifest(task, manifest)
        if bound == manifest:
            return result
        return Judgment(result.outcome, identity(bound), {**result.evidence, "manifest": bound})
