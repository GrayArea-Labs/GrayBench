"""Frozen development campaign setup and host provenance; no implicit task certification."""

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from graybench.adapter_provenance import adapter_code_manifest
from graybench.capability_probe import CapabilityProbe, verify_probe_bundle
from graybench.contracts import (
    POSTDISPATCH_METADATA_POLICY,
    PREDISPATCH_METADATA_POLICY,
    Contract,
    ExtractionPolicy,
    ModelObservationTiming,
    ModelSpec,
    Protocol,
    RetryPolicy,
    reject_model_credential,
    require_credential_scope_for_new_run,
)
from graybench.datasets import JudgeTask, load_suite
from graybench.evaluation_campaign import cohort_identities, validate_cohort
from graybench.evaluation_recipes import (
    EvaluationRecipe,
    recipe_judge,
    recipe_output_limit,
    revised_tasks,
)
from graybench.graph_limits import DENSE_GRAPH_OUTPUT_BYTES
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import identity
from graybench.judgment_evidence import POLICY
from graybench.ledger import StateError
from graybench.matrix_semantics import DENSE_GRAPH_RECIPES
from graybench.mixed_task_conditions import (
    FILE_RECIPES,
    MIXED_RECIPE,
    MixedTaskJudge,
    TaskCondition,
    condition_output_limit,
    condition_record,
    task_key,
    validate_ibm_task_conditions,
)
from graybench.provenance import environment, source_manifest
from graybench.providers import adapter, prepared_discovery
from graybench.qhe_population import (
    FULL_SOURCE_DIGESTS,
    OFFLINE_SOURCE_DIGESTS,
    QHE_SUITES,
    QheSuite,
    full_task_keys,
    offline_task_keys,
)


class CampaignSetup(Contract):
    protocol: Protocol
    capability_probes: tuple[CapabilityProbe, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    purpose: Literal["development"] = "development"
    evaluation_recipe: EvaluationRecipe | Literal["mixed-explicit-v1"] = "upstream"
    task_conditions: dict[str, TaskCondition] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    ibm_snapshot: IbmSnapshot | None = Field(default=None, exclude_if=lambda value: value is None)
    image: str = Field(pattern="^sha256:[0-9a-f]{64}$")
    parser_image: str | None = Field(default=None, pattern="^sha256:[0-9a-f]{64}$")
    judge_timeout: float = Field(default=120.0, gt=0, le=3600, allow_inf_nan=False)
    candidate_timeout: float = Field(default=120.0, gt=0, le=3600, allow_inf_nan=False)
    parser_timeout: float = Field(default=30.0, gt=0, le=3600, allow_inf_nan=False)
    output_limit: int = Field(default=1048576, ge=1024, le=DENSE_GRAPH_OUTPUT_BYTES)
    http_timeout: float = Field(default=600.0, gt=0, le=3600, allow_inf_nan=False)
    response_limit: int = Field(default=16777216, ge=1024, le=67108864)

    @model_validator(mode="after")
    def valid_task_conditions(self):
        if (self.evaluation_recipe == MIXED_RECIPE) != (self.task_conditions is not None):
            raise ValueError("Mixed recipe requires explicit task conditions")
        if self.task_conditions is None:
            if self.ibm_snapshot is not None:
                raise ValueError("IBM snapshots require explicit mixed task conditions")
            self.protocol.verified_task_conditions(None)
            return self
        if not self.task_conditions or self.task_conditions.keys() != set(self.protocol.task_keys):
            raise ValueError("Task conditions must cover exactly the selected tasks")
        validate_ibm_task_conditions(self.task_conditions, self.ibm_snapshot)
        frozen = {"task_conditions": condition_record(self.task_conditions)}
        if self.ibm_snapshot is not None:
            frozen["ibm_snapshot"] = self.ibm_snapshot.model_dump(mode="json")
        self.protocol.verified_task_conditions(frozen)
        if self.output_limit != max(map(condition_output_limit, self.task_conditions.values())):
            raise ValueError("Mixed output limit must match the largest selected condition")
        return self

    @model_validator(mode="after")
    def parser_image_requires_file_recipe(self):
        recipes = (
            {condition.recipe for condition in self.task_conditions.values()}
            if self.task_conditions is not None
            else {self.evaluation_recipe}
        )
        if self.parser_image is not None and not recipes & FILE_RECIPES:
            raise ValueError("parser_image is only valid for task 82 file recipes")
        return self

    @model_validator(mode="after")
    def output_budget_matches_recipe(self):
        if self.evaluation_recipe in DENSE_GRAPH_RECIPES:
            if self.output_limit != DENSE_GRAPH_OUTPUT_BYTES:
                raise ValueError("Dense graph recipe requires its frozen output budget")
        elif self.task_conditions is None and self.output_limit > 16 * 1024 * 1024:
            raise ValueError(
                "Output over 16 MiB requires the dense QFT recipe or the dense Clifford recipe"
            )
        return self

    def judge(self, docker="docker"):
        options = dict(
            image=self.image,
            docker=docker,
            timeout=self.judge_timeout,
            candidate_timeout=self.candidate_timeout,
            parser_timeout=self.parser_timeout,
            parser_image=self.parser_image,
            extraction=self.protocol.extraction,
        )
        if self.task_conditions is not None:
            return MixedTaskJudge(self.task_conditions, ibm_snapshot=self.ibm_snapshot, **options)
        return recipe_judge(self.evaluation_recipe, output_limit=self.output_limit, **options)

    def tasks(self, cache: Path):
        verify_probe_bundle(
            self.protocol.model,
            self.capability_probes,
            adapter(self.protocol.model.adapter),
        )
        if (
            self.protocol.adapter_code_manifest is not None
            and adapter_code_manifest(adapter(self.protocol.model.adapter))
            != self.protocol.adapter_code_manifest
        ):
            raise StateError("Campaign adapter code differs from frozen plan")
        suite_scope = self.protocol.mixed_offline_suite or self.protocol.mixed_extended_suite
        suites = (suite_scope,) if suite_scope is not None else QHE_SUITES
        tasks = tuple(
            task
            for suite in suites
            for task in load_suite(suite, cache)
            if f"{suite}/{task.public.task_id}" in self.protocol.task_keys
        )
        judge = self.judge()
        tasks = revised_tasks(tasks, judge)
        validate_cohort(self.protocol, tasks, judge)
        return tasks


def host_contract(observation):
    # Volatile timestamps/GPU utilization are observations, not resume identities.
    return {
        key: observation[key]
        for key in ("python", "os", "packages", "executable_architecture_bits", "source")
    }


def execution_context(setup: CampaignSetup):
    require_credential_scope_for_new_run(
        setup.protocol.model, system_prompt=setup.protocol.system_prompt
    )
    reject_model_credential(setup.protocol.model, setup.model_dump(mode="json"), "campaign setup")
    verify_probe_bundle(
        setup.protocol.model,
        setup.capability_probes,
        adapter(setup.protocol.model.adapter),
    )
    observation = environment()
    if observation["source"]["digest"] != setup.protocol.generation_code_digest:
        raise StateError("Setup source does not match this engine")
    if (
        setup.protocol.adapter_code_manifest is not None
        and adapter_code_manifest(adapter(setup.protocol.model.adapter))
        != setup.protocol.adapter_code_manifest
    ):
        raise StateError("Setup adapter code differs from frozen campaign")
    return {
        "setup": setup.model_dump(mode="json"),
        "environment": observation,
        "host_contract": host_contract(observation),
        "certification": "not_certified",
    }


def validate_host(context):
    if host_contract(environment()) != context["host_contract"]:
        raise StateError("Host runtime or source changed since campaign creation")


def freeze_campaign_protocol(
    name,
    model,
    tasks,
    judge,
    *,
    repeats,
    system_prompt,
    extraction,
    protocol_version,
    model_observation_timing=None,
    capability_probes=(),
    task_conditions_digest=None,
    offline_suite=None,
    extended_suite=None,
    ibm_snapshot_digest=None,
    holdout_admission_digest=None,
):
    require_credential_scope_for_new_run(model, system_prompt=system_prompt)
    binding = cohort_identities(tasks, judge)
    source = source_manifest()["digest"]
    provider = adapter(model.adapter)
    if model.metadata_identity is not None:
        prepared_discovery(model, provider)
    verify_probe_bundle(model, capability_probes, provider)
    adapter_manifest = adapter_code_manifest(provider)
    adapter_digest = identity(adapter_manifest)
    requests = {}
    for task in tasks:
        request = provider.prepare(model, task.public, system_prompt)
        if request.adapter_code_digest != adapter_digest:
            raise StateError("Adapter code changed during campaign planning")
        requests[f"{task.public.suite}/{task.public.task_id}"] = request.digest
    return Protocol(
        schema_version=protocol_version,
        predispatch_metadata_policy=(
            PREDISPATCH_METADATA_POLICY if protocol_version == "3.3" else None
        ),
        postdispatch_metadata_policy=(
            POSTDISPATCH_METADATA_POLICY if protocol_version == "3.3" else None
        ),
        model_observation_timing=(
            model_observation_timing or ModelObservationTiming()
            if protocol_version == "3.3"
            else model_observation_timing
        ),
        name=name,
        track=getattr(judge, "track", "upstream"),
        model=model,
        repeats=repeats,
        system_prompt=system_prompt,
        extraction=extraction,
        retry=RetryPolicy(max_attempts=1, statuses=(), delays_seconds=()),
        task_keys=tuple(requests),
        request_digests=requests,
        dataset_digest=binding["dataset_digest"],
        task_conditions_digest=task_conditions_digest,
        mixed_offline_suite=offline_suite,
        mixed_extended_suite=extended_suite,
        ibm_snapshot_digest=ibm_snapshot_digest,
        holdout_admission_digest=holdout_admission_digest,
        judge_digest=binding["judge_digest"],
        runtime_digest=binding["runtime_digest"],
        generation_code_digest=source,
        adapter_code_manifest=adapter_manifest,
        # Conservatively bind all engine sources, including summary/metric implementation.
        analysis_digest=source,
        judgment_evidence_policy=POLICY,
    )


def build_setup(
    name: str,
    model: ModelSpec,
    tasks: tuple[JudgeTask, ...],
    image: str,
    *,
    repeats: int = 1,
    system_prompt: str | None = None,
    evaluation_recipe: EvaluationRecipe | None = None,
    task_conditions: dict[str, TaskCondition] | None = None,
    offline_suite: QheSuite | None = None,
    extended_suite: QheSuite | None = None,
    ibm_snapshot: IbmSnapshot | None = None,
    parser_image: str | None = None,
    extraction: ExtractionPolicy = "raw_or_single_python_fence_v1",
    protocol_version: Literal["3.1", "3.2", "3.3"] | None = None,
    model_observation_timing: ModelObservationTiming | None = None,
    capability_probes: tuple[CapabilityProbe, ...] = (),
) -> CampaignSetup:
    """Freeze exactly the supplied tasks and public requests without provider access."""
    require_credential_scope_for_new_run(model, system_prompt=system_prompt)
    if offline_suite is not None:
        if task_conditions is None:
            raise StateError("Mixed offline scope requires explicit task conditions")
        expected = offline_task_keys(offline_suite)
        if tuple(map(task_key, tasks)) != expected or set(task_conditions) != set(expected):
            raise StateError("Mixed offline scope requires the exact 143 tasks in pinned order")
        if identity({task_key(task): task.digest for task in tasks}) != OFFLINE_SOURCE_DIGESTS.get(
            offline_suite
        ):
            raise StateError("Mixed offline sources differ from the pinned suite")
    if extended_suite is not None:
        if task_conditions is None or ibm_snapshot is None:
            raise StateError("Mixed extended scope needs explicit conditions and an IBM snapshot")
        expected = full_task_keys(extended_suite)
        if tuple(map(task_key, tasks)) != expected or set(task_conditions) != set(expected):
            raise StateError("Mixed extended scope requires the exact 151 tasks in pinned order")
        if (
            identity({task_key(task): task.digest for task in tasks})
            != FULL_SOURCE_DIGESTS[extended_suite]
        ):
            raise StateError("Mixed extended sources differ from the pinned suite")
    options = dict(image=image, parser_image=parser_image, extraction=extraction)
    if task_conditions is None:
        protocol_version = "3.1" if protocol_version is None else protocol_version
        recipe = "upstream" if evaluation_recipe is None else evaluation_recipe
        output_limit = recipe_output_limit(recipe)
        judge = recipe_judge(recipe, output_limit=output_limit, **options)
    else:
        if evaluation_recipe is not None:
            raise StateError("Select a global recipe or explicit task conditions")
        if protocol_version not in (None, "3.3"):
            raise StateError("Mixed task conditions require protocol 3.3")
        if not task_conditions or task_conditions.keys() != {task_key(task) for task in tasks}:
            raise StateError("Task conditions must cover exactly the selected tasks")
        protocol_version = "3.3"
        recipe = MIXED_RECIPE
        output_limit = max(map(condition_output_limit, task_conditions.values()))
        judge = MixedTaskJudge(task_conditions, ibm_snapshot=ibm_snapshot, **options)
    tasks = revised_tasks(tasks, judge)
    protocol = freeze_campaign_protocol(
        name,
        model,
        tasks,
        judge,
        repeats=repeats,
        system_prompt=system_prompt,
        extraction=extraction,
        protocol_version=protocol_version,
        model_observation_timing=model_observation_timing,
        capability_probes=capability_probes,
        task_conditions_digest=(
            identity(condition_record(task_conditions)) if task_conditions is not None else None
        ),
        offline_suite=offline_suite,
        extended_suite=extended_suite,
        ibm_snapshot_digest=ibm_snapshot.digest if ibm_snapshot is not None else None,
    )
    setup = CampaignSetup(
        protocol=protocol,
        capability_probes=capability_probes,
        image=image,
        parser_image=parser_image,
        evaluation_recipe=recipe,
        task_conditions=task_conditions,
        ibm_snapshot=ibm_snapshot,
        output_limit=output_limit,
    )
    reject_model_credential(model, setup.model_dump(mode="json"), "campaign setup")
    validate_cohort(protocol, tasks, setup.judge())
    return setup
