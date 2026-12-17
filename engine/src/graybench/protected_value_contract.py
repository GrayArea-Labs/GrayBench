"""Public, explicitly value-based call contracts for protected semantic tasks."""

from __future__ import annotations

import json
import math
import re
from typing import Literal

from pydantic import Field, JsonValue, model_validator

from graybench.contracts import Contract, ExtractionPolicy, PublicTask
from graybench.extraction import extract

HEX = re.compile(r"[0-9a-f]{64}\Z")
CaseExecution = Literal[
    "shared_worker_v1",
    "fresh_container_per_case_v1",
    "fresh_container_per_case_v2",
    "fresh_container_per_case_v3",
]
SHARED_CASE_WORKER = "shared_worker_v1"
FRESH_CASE_CONTAINERS = "fresh_container_per_case_v1"
FRESH_CASE_CONTAINERS_V2 = "fresh_container_per_case_v2"
FRESH_CASE_CONTAINERS_V3 = "fresh_container_per_case_v3"
HOST_MANAGED_REMOVAL = "host_managed_removal_v1"
SEPARATE_TIMING_CASE_EXECUTIONS = (FRESH_CASE_CONTAINERS_V2, FRESH_CASE_CONTAINERS_V3)
FRESH_CASE_EXECUTIONS = (FRESH_CASE_CONTAINERS, *SEPARATE_TIMING_CASE_EXECUTIONS)
WORKER_NAME = re.compile(r"graybench-protected-value-[0-9a-f]{32}\Z")
NS_PER_SECOND = 1_000_000_000
MAX_FRESH_TIMEOUT_SECONDS = 3600
FRESH_CANDIDATE_TIME_FLOOR_PER_CASE = 1.0


def fresh_candidate_budgets_ns(timeout: float, case_count: int) -> tuple[int, int]:
    """Return the per-case cap and total window for separately timed cases."""
    per_case = max(1, round(timeout * NS_PER_SECOND))
    floor = case_count * round(FRESH_CANDIDATE_TIME_FLOOR_PER_CASE * NS_PER_SECOND)
    return per_case, max(per_case, floor)


def verified_worker_cleanup(capture: dict) -> bool:
    """A completed client and confirmed removal or a verified absent worker."""
    return (
        capture.get("client_exited_before_cleanup") is True
        and type(capture.get("exit_code")) is int
        and type(capture.get("client_killed_by_host")) is bool
        and (
            capture.get("worker_cleanup") == "removed"
            or (
                capture.get("worker_cleanup") == "absent"
                and not capture["client_killed_by_host"]
                and capture["exit_code"] >= 0
            )
        )
    )


def retryable_startup_capture(capture: dict) -> bool:
    """A host startup failure with no candidate write and verified teardown."""
    return (
        capture.get("reason")
        in (
            "worker_capture_incomplete",
            "worker_startup_timeout",
            "worker_payload_not_delivered",
        )
        and capture.get("payload_writer_started") is False
        and verified_worker_cleanup(capture)
        and "candidate_elapsed_ns" not in capture
        and type(capture.get("worker_started")) is bool
        and type(capture.get("output_truncated")) is bool
        and type(capture.get("stderr_excerpt")) is str
        and len(capture["stderr_excerpt"]) <= 4096
        and all(
            type(capture.get(field)) is str and HEX.fullmatch(capture[field]) is not None
            for field in ("stdout_sha256", "stderr_sha256")
        )
        and type(capture.get("worker_name")) is str
        and WORKER_NAME.fullmatch(capture["worker_name"]) is not None
    )


class TrustedCaseError(ValueError):
    """The frozen judge supplied an invalid call; it is not a candidate mistake."""


class ValueShape(Contract):
    kind: Literal["null", "boolean", "integer", "number", "string", "array", "object"]
    minimum: float | None = Field(default=None, allow_inf_nan=False)
    maximum: float | None = Field(default=None, allow_inf_nan=False)
    max_length: int = Field(default=65536, ge=0, le=1048576)
    min_items: int = Field(default=0, ge=0, le=10000)
    max_items: int = Field(default=10000, ge=0, le=10000)
    item: ValueShape | None = None
    properties: dict[str, ValueShape] = Field(default_factory=dict)
    required: tuple[str, ...] = ()

    @model_validator(mode="after")
    def consistent_shape(self) -> ValueShape:
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Value range is reversed")
        if self.min_items > self.max_items:
            raise ValueError("Value item bounds are reversed")
        if self.kind == "array" and self.item is None:
            raise ValueError("Array values require an item shape")
        if self.kind != "array" and self.item is not None:
            raise ValueError("Item shape only applies to arrays")
        if self.kind != "object" and (self.properties or self.required):
            raise ValueError("Properties only apply to objects")
        if self.kind == "object" and (
            len(set(self.required)) != len(self.required)
            or set(self.required) - set(self.properties)
        ):
            raise ValueError("Object required keys must be unique declared properties")
        if self.kind not in {"integer", "number"} and (
            self.minimum is not None or self.maximum is not None
        ):
            raise ValueError("Numeric bounds only apply to numeric values")
        return self


class ValueCall(Contract):
    args: tuple[JsonValue, ...] = ()
    kwargs: dict[str, JsonValue] = Field(default_factory=dict)


class ProtectedValueContract(Contract):
    schema_version: Literal["1"] = "1"
    track: Literal["graybench-protected-semantic-v1"] = "graybench-protected-semantic-v1"
    source_task_digest: str
    public: PublicTask
    positional: tuple[ValueShape, ...]
    keywords: dict[str, ValueShape] = Field(default_factory=dict)
    result: ValueShape
    extraction: ExtractionPolicy = "raw_or_single_python_fence_v1"

    @model_validator(mode="after")
    def valid_contract(self) -> ProtectedValueContract:
        if not HEX.fullmatch(self.source_task_digest):
            raise ValueError("Protected value task requires pinned source identity")
        if set(self.keywords) & {"args", "kwargs"}:
            raise ValueError("Reserved call field name")
        return self


def validate_value(value: JsonValue, shape: ValueShape, *, depth: int = 0, budget=None) -> None:
    """Accept only finite JSON values of the exact declared recursive shape."""
    if budget is None:
        budget = [10000]
    budget[0] -= 1
    if depth > 16 or budget[0] < 0:
        raise ValueError("Value structural limit exceeded")
    kind = shape.kind
    if kind == "null":
        valid = value is None
    elif kind == "boolean":
        valid = type(value) is bool
    elif kind == "integer":
        valid = type(value) is int
    elif kind == "number":
        valid = type(value) is int or (type(value) is float and math.isfinite(value))
    elif kind == "string":
        valid = type(value) is str and len(value) <= shape.max_length
        if valid:
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError("Value contains invalid Unicode") from exc
    elif kind == "array":
        valid = type(value) is list and shape.min_items <= len(value) <= shape.max_items
        if valid:
            for item in value:
                validate_value(item, shape.item, depth=depth + 1, budget=budget)
    else:
        valid = (
            type(value) is dict
            and shape.min_items <= len(value) <= shape.max_items
            and set(shape.required) <= set(value)
            and set(value) <= set(shape.properties)
        )
        if valid:
            for key, item in value.items():
                if type(key) is not str:
                    raise ValueError("JSON object keys must be strings")
                try:
                    key.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise ValueError("JSON object key contains invalid Unicode") from exc
                validate_value(item, shape.properties[key], depth=depth + 1, budget=budget)
    if not valid:
        raise ValueError("Value does not match declared " + kind + " shape")
    if kind in {"integer", "number"} and (
        (shape.minimum is not None and value < shape.minimum)
        or (shape.maximum is not None and value > shape.maximum)
    ):
        raise ValueError("Value is outside declared numeric range")


def value_check_outcome(checks: list[dict]) -> Literal["pass", "fail", "infrastructure_error"]:
    """An unresolved check can only block a verdict left open by the other checks."""
    if any(not check["passed"] and not check.get("unresolved") for check in checks):
        return "fail"
    if any(check.get("unresolved") for check in checks):
        return "infrastructure_error"
    return "pass"


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Non-finite JSON constant: " + value)


def decode_value_response(wire: bytes, *, expected_count: int) -> tuple[JsonValue, ...]:
    """Use the same strict envelope for live responses and stored receipt replay."""
    if len(wire) > 8 * 1024 * 1024:
        raise ValueError("Candidate value response exceeds byte limit")
    response = json.loads(
        wire.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_pairs,
        parse_constant=_reject_constant,
    )
    if (
        type(response) is not dict
        or set(response) != {"protocol", "completed", "values"}
        or response["protocol"] != "protected-value-v1"
        or response["completed"] is not True
        or type(response["values"]) is not list
        or len(response["values"]) != expected_count
    ):
        raise ValueError("Candidate did not submit the declared number of values")
    return tuple(response["values"])


def value_payload(
    contract: ProtectedValueContract, completion: str, calls: tuple[ValueCall, ...]
) -> dict:
    """Prepare only candidate code and call inputs using the frozen contract."""
    try:
        if not calls:
            raise ValueError("Protected value evaluation requires at least one call")
        wire_calls = []
        for call in calls:
            if len(call.args) != len(contract.positional) or set(call.kwargs) != set(
                contract.keywords
            ):
                raise ValueError("Call does not match declared argument names and count")
            for value, shape in zip(call.args, contract.positional, strict=True):
                validate_value(value, shape)
            for name, value in call.kwargs.items():
                name.encode("utf-8")
                validate_value(value, contract.keywords[name])
            wire_calls.append(call.model_dump(mode="json"))
    except Exception as exc:
        raise TrustedCaseError("Invalid frozen protected call") from exc
    extracted = extract(completion, contract.public, contract.extraction)
    if extracted.error:
        raise ValueError("Candidate answer does not match frozen extraction policy")
    return {
        "protocol": "protected-value-v1",
        "entry_point": contract.public.entry_point,
        "code": extracted.public_prefix + extracted.code,
        "calls": wire_calls,
    }
