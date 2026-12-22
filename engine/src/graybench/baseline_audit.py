"""Audit published conditions and public datasets against a frozen campaign plan."""

import hashlib
import json
from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, ConfigDict, Field, model_validator

from graybench.contracts import Contract, ExtractionPolicy, Protocol, PublicTask
from graybench.datasets import JudgeTask
from graybench.identity import identity
from graybench.qhe_population import QheSuite

NonBlank = Annotated[str, Field(pattern=r"\S")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Suite = QheSuite
TaskKey = Annotated[str, Field(pattern=r"^(normal|hard)/qiskitHumanEval/(0|[1-9][0-9]*)$")]


def _public_source(value: str) -> str:
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("Use a public HTTPS source URL without credentials")
    return value


SourceURL = Annotated[str, AfterValidator(_public_source)]


class PublishedConditions(Contract):
    """Conditions evidenced for the displayed score, with null for undisclosed values."""

    suite: Suite | None = None
    task_count: int | None = Field(default=None, ge=1)
    task_keys: tuple[TaskKey, ...] | None = Field(default=None, min_length=1)
    dataset_revision: NonBlank | None = None
    model_checkpoint: NonBlank | None = None
    client_system_prompt_present: bool | None = None
    prompt_template: NonBlank | None = None
    repeats_per_task: int | None = Field(default=None, ge=1)
    effective_decoding: NonBlank | None = None
    effective_reasoning: NonBlank | None = None
    effective_output_token_limit: int | None = Field(default=None, ge=1)
    runtime: NonBlank | None = None
    runtime_image_sha256: Digest | None = None
    extraction: NonBlank | None = None
    graybench_extraction_id: ExtractionPolicy | None = None
    tests: NonBlank | None = None
    graybench_judge_digest: Digest | None = None
    max_dispatches_per_sample: int | None = Field(default=None, ge=1)
    retry_policy: NonBlank | None = None
    tools: NonBlank | None = None
    evaluation_date: date | None = None

    @model_validator(mode="after")
    def consistent_roster(self):
        if self.task_keys is not None:
            if len(self.task_keys) != len(set(self.task_keys)):
                raise ValueError("Published task keys must be unique")
            if self.task_count is not None and len(self.task_keys) != self.task_count:
                raise ValueError("Published task count disagrees with the task keys")
            if self.suite is not None and any(
                not key.startswith(f"{self.suite}/") for key in self.task_keys
            ):
                raise ValueError("Published suite disagrees with the task keys")
        return self


class SourceNote(Contract):
    url: SourceURL
    observation: NonBlank


class ReferenceCorpus(Contract):
    url: SourceURL
    sha256: Digest


class ReferenceTask(Contract):
    # Ignore ancillary fields such as difficulty and reference solutions.
    model_config = ConfigDict(extra="ignore")

    task_id: str = Field(pattern=r"^qiskitHumanEval/(0|[1-9][0-9]*)$")
    prompt: NonBlank
    entry_point: NonBlank
    test: NonBlank


class PublishedBaseline(Contract):
    schema_version: Literal["1"]
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    source_url: SourceURL
    source_location: NonBlank
    source_accessed: date
    model_label: NonBlank
    score_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    metric_label: NonBlank
    conditions: PublishedConditions
    source_notes: tuple[SourceNote, ...] = ()
    reference_corpus: ReferenceCorpus | None = None


def _unique_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON members in baseline evidence")
        result[key] = value
    return result


def load_baseline(payload: bytes) -> PublishedBaseline:
    # Validate the JSON form so calendar dates and frozen tuples use their JSON representations.
    json.loads(payload, object_pairs_hook=_unique_members)
    return PublishedBaseline.model_validate_json(payload)


def _condition_check(published, planned):
    if published is None or planned is None:
        status = "unknown"
    else:
        status = "matches" if published == planned else "differs"
    return {"published": published, "planned": planned, "status": status}


def _require_roster(tasks, task_keys, label):
    if len(tasks) != len(task_keys) or set(tasks) != set(task_keys):
        raise ValueError(f"{label} must cover the frozen task roster exactly")


def _reference_tasks(data):
    reference = {}
    for line in data.splitlines():
        row = ReferenceTask.model_validate(json.loads(line, object_pairs_hook=_unique_members))
        if row.task_id in reference:
            raise ValueError("Duplicate reference task ID")
        reference[row.task_id] = row
    if not reference:
        raise ValueError("Reference corpus must contain at least one task")
    return reference


def _audit_reference(corpus, data, public_tasks, pinned_tasks, task_keys):
    if hashlib.sha256(data).hexdigest() != corpus.sha256:
        raise ValueError("Reference corpus SHA-256 mismatch")
    reference = _reference_tasks(data)
    pinned = {f"{task.public.suite}/{task.public.task_id}": task for task in pinned_tasks}
    _require_roster(pinned, task_keys, "Pinned upstream records")
    if len(pinned_tasks) != len(pinned):
        raise ValueError("Pinned upstream records contain duplicate task keys")
    by_suite = {}
    for suite in sorted({task.suite for task in public_tasks}):
        planned = {task.task_id: task for task in public_tasks if task.suite == suite}
        shared = sorted(planned.keys() & reference.keys())
        by_suite[suite] = {
            "overlap_count": len(shared),
            "reference_only_count": len(reference.keys() - planned.keys()),
            "planned_only_task_ids": sorted(planned.keys() - reference.keys()),
            "different_field_task_ids": {
                "planned_public_prompt": [
                    key for key in shared if planned[key].prompt != reference[key].prompt
                ],
                "planned_entry_point": [
                    key for key in shared if planned[key].entry_point != reference[key].entry_point
                ],
                "pinned_upstream_test": [
                    key
                    for key in shared
                    if pinned[f"{suite}/{key}"].upstream_test != reference[key].test
                ],
            },
        }
    return {
        "comparison_status": "compared",
        "comparison_method": "exact_string_equality_by_task_id",
        "reference_task_count": len(reference),
        "by_suite": by_suite,
    }


def audit_baseline(
    baseline: PublishedBaseline,
    protocol: Protocol,
    public_tasks: tuple[PublicTask, ...],
    pinned_tasks: tuple[JudgeTask, ...] = (),
    corpus_bytes: bytes | None = None,
):
    """Compare plan fields and reference bytes. No score or match claim is made for the plan."""
    task_keys = protocol.task_keys
    _require_roster(
        tuple(f"{task.suite}/{task.task_id}" for task in public_tasks),
        task_keys,
        "Public tasks",
    )
    suites = sorted({task.suite for task in public_tasks})
    published = baseline.conditions.model_dump(mode="json")
    published["model_label"] = baseline.model_label
    if published["task_keys"] is not None:
        published["task_keys"] = sorted(published["task_keys"])
    if published["suite"] is not None:
        published["suite"] = [published["suite"]]
    planned = {
        "suite": suites,
        "model_label": protocol.model.model,
        "task_keys": sorted(task_keys),
        "task_count": len(task_keys),
        "client_system_prompt_present": protocol.system_prompt is not None,
        "repeats_per_task": protocol.repeats,
        "runtime_image_sha256": protocol.runtime_digest,
        "graybench_extraction_id": protocol.extraction,
        "graybench_judge_digest": protocol.judge_digest,
        "max_dispatches_per_sample": protocol.retry.max_attempts,
    }
    corpus = None
    if baseline.reference_corpus is not None:
        corpus = {
            **baseline.reference_corpus.model_dump(mode="json"),
            "relationship_to_published_score": "unverified",
            "comparison_status": "not_supplied",
        }
        if corpus_bytes is not None:
            corpus.update(
                _audit_reference(
                    baseline.reference_corpus, corpus_bytes, public_tasks, pinned_tasks, task_keys
                )
            )
    elif corpus_bytes is not None:
        raise ValueError("An unexpected reference JSONL file was supplied to this baseline")
    return {
        "schema_version": "published-baseline-audit-v1",
        "classification": "contextual_reference",
        "score_comparison_status": "no_observed_run",
        "publication_eligible": False,
        "published_baseline": baseline.model_dump(mode="json"),
        "published_baseline_digest": baseline.digest,
        "graybench_plan": {
            "protocol_digest": protocol.digest,
            "track": protocol.track,
            "dataset_digest": protocol.dataset_digest,
            "request_roster_digest": identity(protocol.request_digests),
            "client_system_prompt_digest": (
                identity(protocol.system_prompt) if protocol.system_prompt is not None else None
            ),
            "requested_settings": [
                setting.model_dump(mode="json") for setting in protocol.model.settings
            ],
            "retry_policy": protocol.retry.model_dump(mode="json"),
        },
        "condition_checks": {
            name: _condition_check(value, planned.get(name)) for name, value in published.items()
        },
        "reference_corpus": corpus,
    }
