"""Frozen single-suite cohorts for the development native QHE track."""

import re
from pathlib import Path
from typing import Literal, get_args

from pydantic import Field, model_validator

from graybench.contracts import (
    Contract,
    ExtractionPolicy,
    NativeExceptionPolicy,
    NativeNamespacePolicy,
    Protocol,
)
from graybench.datasets import JudgeTask, dataset_pin, load_suite
from graybench.extended_qhe import revised_extended_task
from graybench.extraction import EXTRACTION_POLICIES
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import canonical, identity
from graybench.provenance import source_manifest
from graybench.qhe_population import (
    external_task_keys,
    offline_exclusions,
    offline_task_keys,
)
from graybench.suites import PopulationName, SuiteName, get_suite, require_suite_population

Suite = SuiteName
Population = PopulationName
IMAGE_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
HEX_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
NATIVE_EXCEPTION_POLICIES = (
    "conservative_unattributed_v1",
    "test_exception_is_failure_v1",
)


def task_key(task: JudgeTask) -> str:
    return f"{task.public.suite}/{task.public.task_id}"


def suite_keys(suite: Suite) -> set[str]:
    return set(get_suite(suite).task_keys())


def population_source_digest(suite: Suite, population: str) -> str | None:
    return get_suite(suite).population(population).source_digest


def revise_native_tasks(
    tasks: tuple[JudgeTask, ...], snapshot: IbmSnapshot | None
) -> tuple[JudgeTask, ...]:
    if snapshot is None:
        return tasks
    return tuple(
        revised_extended_task(task, snapshot, protected=False)
        if task_key(task) in external_task_keys(task.public.suite)
        else task
        for task in tasks
    )


NATIVE_NAMESPACE_POLICIES = get_args(NativeNamespacePolicy)


class NativeCohort(Contract):
    """Content identity only; task admission and publication are separate gates."""

    track: Literal["qhe-pinned-native-v1"] = "qhe-pinned-native-v1"
    suite: Suite
    population: Population
    label: str = Field(min_length=1)
    task_keys: tuple[str, ...] = Field(min_length=1)
    task_digests: dict[str, str]
    excluded: dict[str, str]
    dataset_pin: dict[str, str]
    ibm_snapshot: IbmSnapshot | None = Field(default=None, exclude_if=lambda value: value is None)
    image: str
    extraction: ExtractionPolicy
    exception_policy: NativeExceptionPolicy = Field(
        default="conservative_unattributed_v1",
        exclude_if=lambda value: value == "conservative_unattributed_v1",
    )
    namespace_policy: NativeNamespacePolicy = Field(
        default="shared_globals_v1", exclude_if=lambda value: value == "shared_globals_v1"
    )
    source_digest: str
    certification: Literal["development_only"] = "development_only"

    @property
    def publication_eligible(self) -> bool:
        return False

    @model_validator(mode="after")
    def valid_frozen_scope(self) -> "NativeCohort":
        if not IMAGE_DIGEST.fullmatch(self.image):
            raise ValueError("Native image must be an immutable SHA-256 digest")
        if "native" not in get_suite(self.suite).tracks:
            raise ValueError(f"Suite {self.suite!r} does not support the native track")
        require_suite_population(self.suite, self.population)
        if self.extraction not in EXTRACTION_POLICIES:
            raise ValueError("Unknown extraction policy")
        if self.extraction == "exact_prompt_suffix_v1" and self.suite != "normal":
            raise ValueError("Exact prompt suffix is available only for the normal suite")
        if not HEX_DIGEST.fullmatch(self.source_digest):
            raise ValueError("Native source identity must be a SHA-256 digest")
        if not self.label.strip():
            raise ValueError("Native cohort label must be nonempty")
        if len(set(self.task_keys)) != len(self.task_keys):
            raise ValueError("Native task keys must be unique")
        if set(self.task_digests) != set(self.task_keys):
            raise ValueError("Native task digests must match scheduled keys")
        if any(not HEX_DIGEST.fullmatch(value) for value in self.task_digests.values()):
            raise ValueError("Invalid native task digest")
        expected = suite_keys(self.suite)
        scheduled = set(self.task_keys)
        if scheduled - expected or set(self.excluded) != expected - scheduled:
            raise ValueError("Native exclusions must cover every unscheduled pinned task")
        if any(not reason.strip() for reason in self.excluded.values()):
            raise ValueError("Native exclusions require explicit reasons")
        if self.population == "offline_143":
            if self.task_keys != offline_task_keys(
                self.suite
            ) or self.excluded != offline_exclusions(self.suite):
                raise ValueError("Offline cohort must be the exact 143-task pinned subset")
        if self.ibm_snapshot is not None and not scheduled.intersection(
            external_task_keys(self.suite)
        ):
            raise ValueError("Native IBM snapshot requires a scheduled service-dependent task")
        if self.population == "extended_151":
            if self.ibm_snapshot is None or self.task_keys != tuple(
                get_suite(self.suite).task_keys()
            ):
                raise ValueError("Extended Native cohort needs an IBM snapshot and all 151 tasks")
            retained = {key: self.task_digests[key] for key in offline_task_keys(self.suite)}
            if identity(retained) != population_source_digest(self.suite, "offline_143"):
                raise ValueError("Extended Native cohort changed the original offline tasks")
        if set(self.dataset_pin) != {"repo", "revision", "sha256"} or any(
            not value for value in self.dataset_pin.values()
        ):
            raise ValueError("Native dataset pin is incomplete")
        return self


def validate_native_binding(protocol: Protocol, cohort: NativeCohort) -> None:
    if (
        protocol.track != cohort.track
        or protocol.native_cohort_digest != cohort.digest
        or protocol.native_suite != cohort.suite
        or protocol.native_population != cohort.population
        or protocol.ibm_snapshot_digest
        != (cohort.ibm_snapshot.digest if cohort.ibm_snapshot is not None else None)
        or protocol.task_keys != cohort.task_keys
        or protocol.extraction != cohort.extraction
        or (protocol.native_exception_policy or "conservative_unattributed_v1")
        != cohort.exception_policy
        or (protocol.native_namespace_policy or "shared_globals_v1") != cohort.namespace_policy
        or protocol.dataset_digest != identity(cohort.task_digests)
        or protocol.runtime_digest != cohort.image.removeprefix("sha256:")
        or protocol.generation_code_digest != cohort.source_digest
    ):
        raise ValueError("Native protocol and cohort identities differ")


def native_offline_schedule_matches(protocol: Protocol) -> bool:
    return protocol.native_population != "offline_143" or protocol.task_keys == offline_task_keys(
        protocol.native_suite
    )


def validate_native_creation_pin(cohort: NativeCohort) -> None:
    if cohort.dataset_pin != dataset_pin(cohort.suite):
        raise ValueError("Native dataset pin differs from the active pinned release")
    if cohort.population == "offline_143" and (
        identity(cohort.task_digests) != population_source_digest(cohort.suite, "offline_143")
    ):
        raise ValueError("Native offline source tasks differ from the active pinned release")


def verified_native_cohort(
    protocol: Protocol, setup: dict | None, recorded_protocol_digest: str
) -> NativeCohort | None:
    """Validate a retained cohort without requiring the original cache or worker."""
    if protocol.track != "qhe-pinned-native-v1" or setup is None:
        return None
    if type(setup) is not dict or identity(setup.get("protocol")) != recorded_protocol_digest:
        raise ValueError("Native setup protocol differs from the stored run")
    cohort_record = setup.get("cohort")
    if identity(cohort_record) != protocol.native_cohort_digest:
        raise ValueError("Native protocol and cohort identities differ")
    cohort = NativeCohort.model_validate_json(canonical(cohort_record))
    validate_native_binding(protocol, cohort)
    return cohort


def validate_native_cohort(
    cohort: NativeCohort, tasks: tuple[JudgeTask, ...], *, cache: Path
) -> None:
    """Re-read pinned bytes so caller-supplied task objects cannot claim provenance."""
    # Pydantic's frozen models do not recursively freeze their dict fields.
    NativeCohort.model_validate_json(cohort.model_dump_json())
    if cohort.dataset_pin != dataset_pin(cohort.suite):
        raise ValueError("Pinned dataset revision changed")
    if cohort.source_digest != source_manifest()["digest"]:
        raise ValueError("Native engine source changed")
    pinned = revise_native_tasks(load_suite(cohort.suite, cache), cohort.ibm_snapshot)
    indexed = {task_key(task): task for task in pinned}
    keys = tuple(task_key(task) for task in tasks)
    if keys != cohort.task_keys:
        raise ValueError("Native scheduled task order or suite changed")
    if keys != tuple(key for key in indexed if key in cohort.task_digests):
        raise ValueError("Native task order differs from pinned dataset order")
    for key, task in zip(keys, tasks, strict=True):
        if task.digest != cohort.task_digests[key] or task.digest != indexed[key].digest:
            raise ValueError("Native task differs from the pinned dataset")


def freeze_native_cohort(
    tasks: tuple[JudgeTask, ...],
    *,
    cache: Path,
    suite: Suite,
    population: Population,
    image: str,
    extraction: ExtractionPolicy,
    exception_policy: NativeExceptionPolicy = "conservative_unattributed_v1",
    namespace_policy: NativeNamespacePolicy = "shared_globals_v1",
    label: str,
    excluded: dict[str, str],
    ibm_snapshot: IbmSnapshot | None = None,
) -> NativeCohort:
    """Freeze exact input and exclusions before any model generation."""
    cohort = NativeCohort(
        suite=suite,
        population=population,
        label=label,
        task_keys=tuple(task_key(task) for task in tasks),
        task_digests={task_key(task): task.digest for task in tasks},
        excluded=dict(excluded),
        dataset_pin=dataset_pin(suite),
        ibm_snapshot=ibm_snapshot,
        image=image,
        extraction=extraction,
        exception_policy=exception_policy,
        namespace_policy=namespace_policy,
        source_digest=source_manifest()["digest"],
    )
    validate_native_cohort(cohort, tasks, cache=cache)
    return cohort
