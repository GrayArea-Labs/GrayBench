"""Versioned experiment contracts, independent of SDKs and private task oracles."""

import hashlib
import json
import os
import re
from datetime import date
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from graybench.adapter_provenance import validate_adapter_code_manifest
from graybench.identity import canonical, identity, reject_credential_value, reject_credentials
from graybench.qhe_population import QheSuite, full_task_keys, offline_task_keys
from graybench.request_headers import (
    freeze_credential_header_names,
    freeze_public_headers,
    validate_frozen_public_headers,
)
from graybench.suites import (
    PopulationName,
    SuiteName,
    get_suite,
    require_suite_population,
)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    @property
    def digest(self) -> str:
        # Equal to identity() for every value it accepts; also covers answer text
        # with lone surrogates. See lossless_canonical.
        return lossless_identity(self.model_dump(mode="json"))


class PublicTask(Contract):
    """The only task data a provider is allowed to receive."""

    suite: SuiteName
    task_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    entry_point: str = Field(pattern=r"^[A-Za-z_]\w*$")
    prompt_format: Literal["function_completion", "standalone_function"]


class Setting(Contract):
    name: str
    value: JsonValue
    support: Literal["documented", "verified", "unknown", "ignored", "unsupported"]
    evidence: str = Field(min_length=1)


class ControlSupport(Contract):
    """Evidence that a control can be requested, never that it took effect."""

    status: Literal["documented", "probe_accepted", "ignored", "unsupported", "unknown"]
    evidence_refs: tuple[str, ...] = ()


class CapabilityProfile(Contract):
    """Operator-frozen, exact-model endpoint evidence for request construction."""

    schema_version: Literal["1"] = "1"
    adapter: str = Field(min_length=1)
    model: str = Field(min_length=1)
    base_url: str = Field(min_length=1)
    generation_path: str = Field(pattern=r"^/[^?#]*$")
    checked_on: str
    documentation: tuple[str, ...] = ()
    probe_digests: tuple[str, ...] = ()
    controls: dict[str, ControlSupport] = Field(default_factory=dict)
    input_token_limit: int | None = Field(default=None, gt=0)
    output_token_limit: int | None = Field(default=None, gt=0)
    limit_evidence_refs: tuple[str, ...] = ()

    @field_validator("generation_path")
    @classmethod
    def relative_generation_path(cls, value: str) -> str:
        if value.startswith("//"):
            raise ValueError("Capability generation_path must be a relative API path")
        return value

    @model_validator(mode="after")
    def evidence_is_closed(self) -> "CapabilityProfile":
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.checked_on) is None:
            raise ValueError("Capability evidence checked_on must be YYYY-MM-DD")
        try:
            date.fromisoformat(self.checked_on)
        except ValueError as exc:
            raise ValueError("Capability evidence needs a valid checked_on date") from exc
        if len(set(self.documentation)) != len(self.documentation) or any(
            urlsplit(url).scheme != "https"
            or not urlsplit(url).hostname
            or urlsplit(url).username
            or urlsplit(url).password
            or urlsplit(url).query
            or urlsplit(url).fragment
            for url in self.documentation
        ):
            raise ValueError(
                "Capability documentation must be unique HTTPS URLs without credentials"
            )
        if len(set(self.probe_digests)) != len(self.probe_digests) or any(
            re.fullmatch(r"[0-9a-f]{64}", digest) is None for digest in self.probe_digests
        ):
            raise ValueError("Capability probe evidence must use unique SHA-256 digests")
        if not self.documentation and not self.probe_digests:
            raise ValueError("Capability profile needs at least one evidence source")
        documents, probes = set(self.documentation), set(self.probe_digests)
        for name, control in self.controls.items():
            refs = set(control.evidence_refs)
            if (
                not name.strip()
                or len(refs) != len(control.evidence_refs)
                or not refs <= documents | probes
                or (control.status == "documented" and not refs & documents)
                or (control.status == "probe_accepted" and not refs & probes)
                or (control.status in {"ignored", "unsupported"} and not refs)
                or (control.status == "unknown" and refs)
            ):
                raise ValueError(
                    "Capability control evidence is missing or mismatched, including probe evidence"
                )
        limit_refs = set(self.limit_evidence_refs)
        if (
            len(limit_refs) != len(self.limit_evidence_refs)
            or not limit_refs <= documents | probes
            or (self.input_token_limit is not None or self.output_token_limit is not None)
            and not limit_refs
            or (self.input_token_limit is None and self.output_token_limit is None)
            and limit_refs
        ):
            raise ValueError("Capability token limits need matching limit evidence")
        return self


_CREDENTIAL_SCOPE_PATTERN = r"^[A-Za-z][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:/-]*$"


MetadataPath = Annotated[tuple[Annotated[str, Field(min_length=1)], ...], Field(min_length=1)]


def valid_metadata_revision(value) -> bool:
    return bool(value.strip()) if type(value) is str else type(value) is int and value >= 0


class ModelMetadataIdentity(Contract):
    """One frozen per-model observation for an installed external provider."""

    schema_version: Literal["1"] = "1"
    method: Literal["GET", "POST"] = "GET"
    path: str
    body: dict[str, JsonValue] | None = None
    public_headers: dict[str, str] = Field(default_factory=dict)
    credential_header_names: tuple[str, ...] = ()
    model_path: MetadataPath
    revision_path: MetadataPath
    expected_revision: str | int | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    stable_paths: tuple[MetadataPath, ...] = ()

    @model_validator(mode="after")
    def validate_definition(self):
        if (
            not self.path.startswith("/")
            or self.path.startswith("//")
            or any(character in self.path for character in "?#\\")
            or any(character.isspace() for character in self.path)
        ):
            raise ValueError("Model metadata requires a query-free relative API path")
        if self.method == "GET" and self.body is not None:
            raise ValueError("GET model metadata cannot have a body")
        freeze_public_headers(self.public_headers)
        if freeze_credential_header_names(frozenset(self.credential_header_names)) != (
            self.credential_header_names
        ):
            raise ValueError("Model metadata credential header names must be canonical")
        if self.expected_revision is not None and not valid_metadata_revision(
            self.expected_revision
        ):
            raise ValueError(
                "Frozen metadata revision must be nonblank text or a nonnegative integer"
            )
        reject_credentials(self.body)
        fields = (self.model_path, self.revision_path, *self.stable_paths)
        if len(fields) != len(set(fields)):
            raise ValueError("Model metadata field paths must be distinct")
        return self

    def require_request(self, operations, public_headers, credential_names) -> None:
        if (
            identity(operations) != identity(((self.method, self.path, self.body),))
            or public_headers != freeze_public_headers(self.public_headers)
            or credential_names != self.credential_header_names
        ):
            raise ValueError("Plugin discovery differs from the frozen metadata request")


class ModelSpec(Contract):
    adapter: str = Field(min_length=1)
    model: str = Field(min_length=1)
    base_url: str
    credential_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*$")
    # Public operator-declared account/project scope; never put a credential here.
    credential_scope_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=_CREDENTIAL_SCOPE_PATTERN,
        exclude_if=lambda value: value is None,
    )
    settings: tuple[Setting, ...] = ()
    capability_profile: CapabilityProfile | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    accepted_returned_models: tuple[str, ...] = ()
    model_identity_evidence: str | None = None
    discovery_policy: Literal["required", "unverified_development"] = "required"
    discovery_exception_reason: str | None = Field(default=None, max_length=512)
    metadata_identity: ModelMetadataIdentity | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @field_validator("base_url")
    @classmethod
    def endpoint(cls, value: str) -> str:
        url = urlsplit(value)
        if (
            url.scheme not in {"https", "http"}
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Endpoint must be an HTTP(S) URL without credentials/query/fragment")
        if url.scheme == "http" and url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote endpoints require HTTPS; use a local tunnel for local HTTP")
        return value.rstrip("/")

    @model_validator(mode="after")
    def settings_unique(self) -> "ModelSpec":
        if len({s.name for s in self.settings}) != len(self.settings):
            raise ValueError("Duplicate model settings")
        reject_credentials({s.name: s.value for s in self.settings})
        profile = self.capability_profile
        if profile is not None:
            if (profile.adapter, profile.model, profile.base_url) != (
                self.adapter,
                self.model,
                self.base_url,
            ):
                raise ValueError("capability profile must match exact adapter, model, and base URL")
            for setting in self.settings:
                control = profile.controls.get(setting.name)
                if control is None or control.status not in {"documented", "probe_accepted"}:
                    raise ValueError("Requested setting lacks supported model capability")
                if setting.support == "verified" and control.status != "probe_accepted":
                    raise ValueError(
                        "Verified request support requires a probe_accepted capability"
                    )
        if len(set(self.accepted_returned_models)) != len(self.accepted_returned_models) or any(
            not name.strip() for name in self.accepted_returned_models
        ):
            raise ValueError("Returned model identities must be nonempty and unique")
        if self.accepted_returned_models and not (self.model_identity_evidence or "").strip():
            raise ValueError("Declared returned-model identities require supporting evidence")
        if self.discovery_policy == "unverified_development":
            if not (self.discovery_exception_reason or "").strip():
                raise ValueError(
                    "discovery_exception_reason is required for unverified development"
                )
        elif self.discovery_exception_reason is not None:
            raise ValueError("discovery_exception_reason requires unverified development policy")
        if self.metadata_identity is not None:
            from httpx import URL

            from graybench.providers import BUILTINS, OpenAICompatibleChat

            has_fixed_discovery = self.adapter in BUILTINS and self.adapter != (
                OpenAICompatibleChat.name
            )
            if has_fixed_discovery or self.discovery_policy != "required":
                raise ValueError(
                    "Declared model metadata cannot replace built-in or bypass discovery"
                )
            path = self.metadata_identity.path
            expected = urlsplit(self.base_url).path + path
            if not expected.isascii() or URL(self.base_url + path).raw_path != expected.encode():
                raise ValueError("Use a canonical metadata URL path without HTTP normalization")
            if bool(self.credential_env) != bool(self.metadata_identity.credential_header_names):
                raise ValueError("Metadata credential header presence differs from the model spec")
        if self.credential_scope_id and self.credential_env:
            credential = os.environ.get(self.credential_env, "")
            if credential and credential in self.credential_scope_id:
                raise ValueError("credential_scope_id must not contain the credential")
        credential = os.environ.get(self.credential_env, "") if self.credential_env else ""
        reject_credential_value(self.model_dump(mode="json"), credential, "model specification")
        return self


def require_credential_scope_for_new_run(
    model: ModelSpec, *, system_prompt: str | None = None
) -> None:
    """Keep old manifests readable while requiring a public scope for new API runs."""
    scope = model.credential_scope_id
    if model.credential_env and not scope:
        raise ValueError("credential_scope_id is required for a new credentialed campaign")
    # model_copy(update=...) bypasses Pydantic validation. Recheck at every
    # durable campaign boundary before a copied model can become an artifact.
    if scope is not None:
        if (
            not isinstance(scope, str)
            or len(scope) > 128
            or not re.fullmatch(_CREDENTIAL_SCOPE_PATTERN, scope)
        ):
            raise ValueError("credential_scope_id must be a public provider/label")
        credential = os.environ.get(model.credential_env, "") if model.credential_env else ""
        if credential and credential in scope:
            raise ValueError("credential_scope_id must not contain the credential")
    credential = os.environ.get(model.credential_env, "") if model.credential_env else ""
    reject_credential_value(model.model_dump(mode="json"), credential, "model specification")
    reject_credential_value(system_prompt, credential, "system prompt")


def reject_model_credential(model: ModelSpec, value: Any, context: str) -> None:
    """Keep the model's loaded credential out of one public artifact."""
    credential = os.environ.get(model.credential_env, "") if model.credential_env else ""
    reject_credential_value(value, credential, context)


class RetryPolicy(Contract):
    """Retry only an HTTP rejection whose status is listed.

    Transport records every 5xx response as ambiguous, because the server may already
    have generated an answer. An ambiguous delivery stops the run, so the 500 to 504
    entries in the default never cause a retry; only 429 can. The default stays as it
    is because frozen protocols and plans include it. New campaign builders freeze
    statuses=() and one attempt.
    """

    max_attempts: int = Field(default=3, ge=1, le=10)
    statuses: tuple[int, ...] = (429, 500, 502, 503, 504)
    delays_seconds: tuple[float, ...] = (2.0, 10.0)
    ambiguous_delivery: Literal["stop"] = "stop"

    @model_validator(mode="after")
    def valid_policy(self) -> "RetryPolicy":
        if len(self.delays_seconds) != self.max_attempts - 1:
            raise ValueError("Freeze one backoff delay per possible retry")
        if any(s not in {429, 500, 502, 503, 504} for s in self.statuses):
            raise ValueError("Only explicit transient HTTP failures may be retried")
        if any(not 0 <= d <= 3600 for d in self.delays_seconds):
            raise ValueError("Invalid backoff delay")
        return self


ExtractionPolicy = Literal[
    "raw_or_single_python_fence_v1",
    "unique_entrypoint_fence_v2",
    "unique_entrypoint_fence_v3",
    "unique_entrypoint_fence_v4",
    "unique_entrypoint_fence_v5",
    "unique_entrypoint_fence_v6",
    "unique_entrypoint_fence_v7",
    "unique_entrypoint_fence_v8",
    "unique_entrypoint_fence_v9",
    "exact_prompt_suffix_v1",
]

NativeExceptionPolicy = Literal[
    "conservative_unattributed_v1",
    "test_exception_is_failure_v1",
]


NativeNamespacePolicy = Literal["shared_globals_v1", "separate_globals_v1"]
NATIVE_TIMING_POLICY = "begin_at_native_worker_marker_v1"


class ModelObservationTiming(Contract):
    max_pre_age_seconds: float = Field(default=30.0, gt=0, le=3600, allow_inf_nan=False)
    max_post_delay_seconds: float = Field(default=120.0, gt=0, le=3600, allow_inf_nan=False)


PREDISPATCH_METADATA_POLICY = "read_only_gateway_recheck_v1"
POSTDISPATCH_METADATA_POLICY = "read_only_gateway_recheck_v1"
PRIVATE_HOLDOUT_TRACK = "graybench-private-holdout-v1"


class HoldoutAdmissionBinding(Contract):
    target_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    preflight_plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    qualification_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    allowed_signers_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    signed_reviews_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Protocol(Contract):
    schema_version: Literal["3.1", "3.2", "3.3"] = "3.1"
    name: str = Field(min_length=1)
    track: Literal[
        "upstream",
        "strengthened",
        "robustness",
        "qhe-pinned-native-v1",
        "graybench-protected-semantic-v1",
        "graybench-private-holdout-v1",
    ]
    # Absent fields are omitted to preserve historical protocol identities.
    native_cohort_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    native_suite: SuiteName | None = Field(default=None, exclude_if=lambda value: value is None)
    native_population: PopulationName | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    native_exception_policy: Literal["test_exception_is_failure_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    native_namespace_policy: Literal["separate_globals_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    protected_cohort_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    protected_suite: SuiteName | None = Field(default=None, exclude_if=lambda value: value is None)
    protected_population: Literal["custom_development"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    protected_excluded: dict[str, str] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    holdout_admission_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    dataset_digest: str = Field(pattern="^[0-9a-f]{64}$")
    task_conditions_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    mixed_offline_suite: QheSuite | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    mixed_extended_suite: QheSuite | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    ibm_snapshot_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    task_keys: tuple[str, ...]
    request_digests: dict[str, str]
    repeats: int = Field(default=1, ge=1, le=1000)
    system_prompt: str | None = None
    extraction: ExtractionPolicy = "raw_or_single_python_fence_v1"
    retry: RetryPolicy = RetryPolicy()
    # Omit the absent extension so historical 3.1/3.2 manifest digests stay stable.
    model_observation_timing: ModelObservationTiming | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    predispatch_metadata_policy: Literal["read_only_gateway_recheck_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    postdispatch_metadata_policy: Literal["read_only_gateway_recheck_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    model: ModelSpec
    generation_code_digest: str = Field(pattern="^[0-9a-f]{64}$")
    adapter_code_manifest: dict[str, JsonValue] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    runtime_digest: str = Field(pattern="^[0-9a-f]{64}$")
    judge_digest: str = Field(pattern="^[0-9a-f]{64}$")
    analysis_digest: str = Field(pattern="^[0-9a-f]{64}$")
    judgment_evidence_policy: Literal["cohort-bound-v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @field_validator("adapter_code_manifest")
    @classmethod
    def canonical_adapter_manifest(cls, value: dict | None) -> dict | None:
        return validate_adapter_code_manifest(value) if value is not None else None

    @model_validator(mode="after")
    def nonempty_unique_tasks(self) -> "Protocol":
        if self.schema_version == "3.3" and self.model_observation_timing is None:
            raise ValueError("Protocol 3.3 requires model_observation_timing")
        if self.schema_version != "3.3" and self.model_observation_timing is not None:
            raise ValueError("model_observation_timing requires protocol 3.3")
        if self.predispatch_metadata_policy is not None and self.schema_version != "3.3":
            raise ValueError("Predispatch metadata rechecks require protocol 3.3")
        if self.postdispatch_metadata_policy is not None and self.schema_version != "3.3":
            raise ValueError("Postdispatch metadata rechecks require protocol 3.3")
        if self.model.metadata_identity is not None:
            from graybench.providers import OpenAICompatibleChat

            if self.schema_version not in {"3.2", "3.3"}:
                raise ValueError("External metadata requires attempt-bound model observations")
            manifest = self.adapter_code_manifest or {}
            registered = {"registered_package_tree", "registered_module_file"}
            if self.model.adapter == OpenAICompatibleChat.name:
                if manifest != {
                    "schema": "adapter-code-v1",
                    "adapter": self.model.adapter,
                    "class": (
                        f"{OpenAICompatibleChat.__module__}.{OpenAICompatibleChat.__qualname__}"
                    ),
                    "coverage": "engine_source",
                    "engine_source_digest": self.generation_code_digest,
                }:
                    raise ValueError(
                        "Compatible endpoint metadata requires the frozen engine adapter"
                    )
            elif (
                manifest.get("coverage") not in registered
                or manifest.get("adapter") != self.model.adapter
                or manifest["entry_point"]["name"] != self.model.adapter
            ):
                raise ValueError("External metadata requires a frozen registered adapter manifest")
        if not self.task_keys or len(set(self.task_keys)) != len(self.task_keys):
            raise ValueError("Schedule must contain nonempty, unique task keys")
        if set(self.request_digests) != set(self.task_keys):
            raise ValueError("Freeze an exact public request digest for every task")
        if any(
            len(value) != 64 or any(c not in "0123456789abcdef" for c in value)
            for value in self.request_digests.values()
        ):
            raise ValueError("Invalid frozen request digest")
        if self.task_conditions_digest is not None and (
            self.schema_version != "3.3"
            or self.track != "strengthened"
            or self.judgment_evidence_policy is None
            or self.retry != RetryPolicy(max_attempts=1, statuses=(), delays_seconds=())
        ):
            raise ValueError(
                "Mixed conditions require protocol 3.3 with bound judgments and single dispatch"
            )
        if self.mixed_offline_suite is not None and (
            self.task_conditions_digest is None
            or self.task_keys != offline_task_keys(self.mixed_offline_suite)
            or self.ibm_snapshot_digest is not None
        ):
            raise ValueError("Mixed offline scope requires the exact 143 tasks in pinned order")
        if self.mixed_extended_suite is not None and (
            self.task_conditions_digest is None
            or self.ibm_snapshot_digest is None
            or self.task_keys != full_task_keys(self.mixed_extended_suite)
        ):
            raise ValueError("Mixed extended scope requires an IBM snapshot and all 151 tasks")
        if self.ibm_snapshot_digest is not None and not (
            self.native_population in {"extended_151", "custom_development"}
            or self.task_conditions_digest is not None
        ):
            raise ValueError("IBM snapshots require a snapshot-aware Native or mixed cohort")
        native_fields = (
            self.native_cohort_digest,
            self.native_suite,
            self.native_population,
        )
        protected_fields = (
            self.protected_cohort_digest,
            self.protected_suite,
            self.protected_population,
            self.protected_excluded,
        )
        if self.track == "qhe-pinned-native-v1":
            if self.schema_version != "3.3" or any(value is None for value in native_fields):
                raise ValueError("Native track requires protocol 3.3 and complete cohort identity")
            if "native" not in get_suite(self.native_suite).tracks:
                raise ValueError(f"Suite {self.native_suite!r} does not support the native track")
            require_suite_population(self.native_suite, self.native_population)
            if any(not key.startswith(f"{self.native_suite}/") for key in self.task_keys):
                raise ValueError("Native protocol cannot mix suites")
            if self.native_population == "extended_151" and (
                self.ibm_snapshot_digest is None
                or self.task_keys
                != get_suite(self.native_suite).population("extended_151").task_keys()
            ):
                raise ValueError("Native extended scope requires an IBM snapshot and all 151 tasks")
        elif any(value is not None for value in native_fields):
            raise ValueError("Native cohort fields require the native track")
        if self.track != "qhe-pinned-native-v1" and self.native_exception_policy is not None:
            raise ValueError("Native exception policy requires the native track")
        if self.track != "qhe-pinned-native-v1" and self.native_namespace_policy is not None:
            raise ValueError("Native namespace policy requires the native track")
        if self.track == "graybench-protected-semantic-v1":
            if self.schema_version != "3.3" or any(value is None for value in protected_fields):
                raise ValueError(
                    "Protected track requires protocol 3.3 and complete cohort identity"
                )
            suite = get_suite(self.protected_suite)
            if "protected" not in suite.tracks:
                raise ValueError(
                    f"Suite {self.protected_suite!r} does not support the protected track"
                )
            expected = suite.key_set()
            scheduled = set(self.task_keys)
            if (
                not scheduled <= expected
                or len(scheduled) != len(self.task_keys)
                or set(self.protected_excluded) != expected - scheduled
                or any(not reason.strip() for reason in self.protected_excluded.values())
            ):
                raise ValueError("Protected exclusions must cover all unscheduled suite tasks")
        elif any(value is not None for value in protected_fields):
            raise ValueError("Protected cohort fields require the protected track")
        if self.track == PRIVATE_HOLDOUT_TRACK:
            normal = {key[7:] for key in self.task_keys if key.startswith("normal/")}
            hard = {key[5:] for key in self.task_keys if key.startswith("hard/")}
            if not normal or normal != hard or len(self.task_keys) != 2 * len(normal):
                raise ValueError("Private holdout schedules require paired Normal and Hard tasks")
            if (
                self.schema_version != "3.3"
                or self.holdout_admission_digest is None
                or self.system_prompt is not None
                or self.judgment_evidence_policy is None
                or self.retry != RetryPolicy(max_attempts=1, statuses=(), delays_seconds=())
            ):
                raise ValueError(
                    "Private holdout requires bound admission and task-only single dispatch"
                )
        elif self.holdout_admission_digest is not None:
            raise ValueError("Holdout admission requires the private holdout track")
        return self

    def verified_holdout_admission(self, setup: dict | None) -> HoldoutAdmissionBinding | None:
        record = setup.get("holdout_admission") if type(setup) is dict else None
        if self.track != PRIVATE_HOLDOUT_TRACK and record is None:
            return None
        if not isinstance(record, dict) or setup.get("protocol") != self.model_dump(mode="json"):
            raise ValueError("Missing or invalid frozen holdout admission")
        binding = HoldoutAdmissionBinding.model_validate(record)
        if binding.digest != self.holdout_admission_digest:
            raise ValueError("Holdout admission differs from the frozen campaign")
        return binding

    @property
    def extended_suite(self) -> QheSuite | None:
        if self.native_population == "extended_151":
            return self.native_suite
        return self.mixed_extended_suite

    def verified_ibm_snapshot(self, setup: dict | None):
        owner = setup
        if self.track == "qhe-pinned-native-v1" and isinstance(owner, dict):
            owner = owner.get("cohort")
        snapshot = owner.get("ibm_snapshot") if isinstance(owner, dict) else None
        if snapshot is None and self.ibm_snapshot_digest is None:
            return
        if type(snapshot) is not dict or identity(snapshot) != self.ibm_snapshot_digest:
            raise ValueError("IBM snapshot differs from the frozen protocol")
        from graybench.ibm_snapshot import IbmSnapshot

        normalized = IbmSnapshot.model_validate_json(canonical(snapshot))
        if normalized.digest != self.ibm_snapshot_digest:
            raise ValueError("IBM snapshot differs from its normalized record")
        return normalized

    def verified_task_conditions(self, setup: dict | None) -> dict | None:
        snapshot = self.verified_ibm_snapshot(setup)
        conditions = setup.get("task_conditions") if type(setup) is dict else None
        if conditions is None and self.task_conditions_digest is None:
            return None
        if (
            type(conditions) is not dict
            or conditions.keys() != set(self.task_keys)
            or identity(conditions) != self.task_conditions_digest
        ):
            raise ValueError("Task condition map differs from the frozen protocol")
        if snapshot is not None:
            from graybench.mixed_task_conditions import (
                TASK_CONDITIONS,
                validate_ibm_task_conditions,
            )

            validate_ibm_task_conditions(TASK_CONDITIONS.validate_python(conditions), snapshot)
        return conditions


ANTHROPIC_BATCH_ROUTE = "anthropic-messages-v1"
OPENAI_RESPONSES_BATCH_ROUTE = "openai-responses-jsonl-v1"
BatchRoute = Literal[
    "openai-chat-jsonl-v1",
    "openai-responses-jsonl-v1",
    "gemini-inline-v1",
    "anthropic-messages-v1",
]
OPENAI_BATCH_PATHS = {
    "openai-chat-jsonl-v1": "/chat/completions",
    OPENAI_RESPONSES_BATCH_ROUTE: "/responses",
}
BATCH_ADAPTERS = {
    "openai-chat-jsonl-v1": ("openai-chat", "https://api.openai.com/v1"),
    OPENAI_RESPONSES_BATCH_ROUTE: ("openai-responses", "https://api.openai.com/v1"),
    "gemini-inline-v1": ("gemini", "https://generativelanguage.googleapis.com/v1beta"),
    ANTHROPIC_BATCH_ROUTE: ("anthropic-messages", "https://api.anthropic.com/v1"),
}
DEFAULT_BATCH_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_BATCH_RECEIPT_BYTES = 64 * 1024 * 1024
BATCH_MODEL_METADATA = "batch-model-metadata-v1"
GEMINI_BATCH_COUNTS = "gemini-batch-counts-v1"


class BatchGenerationCondition(Contract):
    """The provider route and limits used to construct exact batch inputs."""

    route: BatchRoute
    max_items_per_job: int = Field(default=250, ge=1, le=50_000)
    max_input_bytes: int = Field(default=5_000_000, ge=256, le=200_000_000)
    max_response_bytes: int = Field(
        default=DEFAULT_BATCH_RESPONSE_BYTES,
        ge=1024,
        le=MAX_BATCH_RECEIPT_BYTES,
        exclude_if=lambda value: value == DEFAULT_BATCH_RESPONSE_BYTES,
    )
    model_metadata_policy: Literal["batch-model-metadata-v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    gemini_terminal_count_policy: Literal["gemini-batch-counts-v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def provider_input_limit(self) -> "BatchGenerationCondition":
        if self.route == "gemini-inline-v1" and self.max_input_bytes >= 20_000_000:
            raise ValueError("Gemini inline input must be smaller than 20 MB")
        if self.gemini_terminal_count_policy is not None and self.route != "gemini-inline-v1":
            raise ValueError("Gemini batch counts require the Gemini inline route")
        return self


class BatchProtocol(Contract):
    """Batch generation wraps a frozen scoring setup with a distinct identity."""

    schema_version: Literal["graybench-batch-v1"] = "graybench-batch-v1"
    evaluation: Protocol
    generation: BatchGenerationCondition

    @model_validator(mode="after")
    def bind_provider(self) -> "BatchProtocol":
        if self.evaluation.track == PRIVATE_HOLDOUT_TRACK:
            raise ValueError("Private holdout requires the admission-checked synchronous runner")
        model = self.evaluation.model
        provider, endpoint = BATCH_ADAPTERS[self.generation.route]
        if model.adapter != provider:
            raise ValueError("Batch route differs from the frozen model adapter")
        if model.base_url != endpoint:
            raise ValueError("Batch route requires its documented provider endpoint")
        if self.evaluation.retry.max_attempts != 1:
            raise ValueError("Batch evaluation requires one generation per sample")
        if self.generation.route == ANTHROPIC_BATCH_ROUTE and not model.credential_env:
            raise ValueError("Anthropic Message Batches require a workspace credential")
        if self.generation.route == OPENAI_RESPONSES_BATCH_ROUTE and not model.credential_env:
            raise ValueError("OpenAI Responses Batch requires a project credential")
        if self.generation.model_metadata_policy and (
            not model.credential_env or model.discovery_policy != "required"
        ):
            raise ValueError("Batch model metadata requires authenticated provider discovery")
        require_credential_scope_for_new_run(model, system_prompt=self.evaluation.system_prompt)
        return self


class PreparedRequest(Contract):
    """Frozen public request body, headers, credential fields, and adapter code."""

    adapter: str
    model: str
    path: str
    body: dict[str, JsonValue]
    setting_evidence: tuple[Setting, ...]
    # Omitted on historical request artifacts to preserve their exact identity.
    public_headers: dict[str, str] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    credential_header_names: tuple[str, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    adapter_code_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    capability_profile_digest: str | None = Field(
        default=None, pattern="^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )

    @field_validator("public_headers")
    @classmethod
    def canonical_headers(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return validate_frozen_public_headers(value) if value is not None else None

    @field_validator("credential_header_names")
    @classmethod
    def canonical_credential_names(cls, value: tuple[str, ...] | None) -> tuple[str, ...] | None:
        if value is None:
            return None
        if freeze_credential_header_names(frozenset(value)) != value:
            raise ValueError("Credential header names are not canonical")
        return value


class Generation(Contract):
    """Empty or refused answers are still returned generations and cannot be replaced."""

    text: str
    returned_model: str | None
    response_id: str | None
    finish_reason: str | None
    usage: dict[str, JsonValue]
    effective_settings: dict[str, JsonValue] = Field(default_factory=dict)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


def lossless_canonical(value: Any) -> bytes:
    """Canonical bytes that keep lone surrogates; equal to canonical() wherever it succeeds.

    A model answer can hold a lone surrogate escape such as "\\ud800". Strict UTF-8 cannot
    encode it, so returned generations are stored as UTF-8 with the surrogatepass handler.
    This lives here, not in identity.py, because judge manifests hash identity.py.
    """
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8", "surrogatepass")


def lossless_identity(value: Any) -> str:
    """identity() over lossless_canonical bytes; equal to identity() wherever it succeeds."""
    return hashlib.sha256(lossless_canonical(value)).hexdigest()


def load_lossless(kind: type["Contract"], value: Any) -> Any:
    """Validate a stored contract whose answer text may hold lone surrogates.

    Pydantic's JSON parser rejects lone surrogates, so only such values skip the strict
    JSON path. They must then dump back to the exact stored bytes, so lax validation
    cannot coerce any field.
    """
    try:
        raw = canonical(value)
    except UnicodeEncodeError:
        result = kind.model_validate(value, strict=False)
        if lossless_canonical(result.model_dump(mode="json")) != lossless_canonical(value):
            raise ValueError(f"Stored {kind.__name__} does not round-trip") from None
        return result
    return kind.model_validate_json(raw)


def load_generation(value: Any) -> Generation:
    """Validate a stored generation, including text with lone surrogates."""
    return load_lossless(Generation, value)


class Observation(Contract):
    name: str
    status: Literal["observed", "unavailable", "error"]
    value: JsonValue = None
    detail: str | None = None
    evidence: dict[str, JsonValue] = Field(default_factory=dict)


def load_contract(kind: type[Contract], content: str) -> Any:
    # JSON arrays legitimately become tuple fields under strict JSON validation.
    return kind.model_validate_json(content)
