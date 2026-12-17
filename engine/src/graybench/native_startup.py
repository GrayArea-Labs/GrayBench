"""Evidence required to repeat a Native startup before releasing a candidate."""

import re

NATIVE_STARTUP_RECHECK_POLICY = "recheck_one_unreleased_native_startup_v1"
_CONTAINER = re.compile(r"graybench-native-[0-9a-f]{32}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def native_container_name(value):
    return type(value) is str and _CONTAINER.fullmatch(value) is not None


def retryable_native_startup(evidence):
    return (
        evidence.get("reason") in {"native_startup_timeout", "native_start_not_observed"}
        and evidence.get("native_payload_released") is False
        and evidence.get("native_execution_started") is False
        and type(evidence.get("native_worker_ready")) is bool
        and evidence.get("native_cleanup_verified") is True
        and type(evidence.get("exit_code")) is int
        and native_container_name(evidence.get("native_container"))
        and "worker_result" not in evidence
        and "native_startup_recheck" not in evidence
    )


def verify_native_startup(evidence, ran_worker):
    manifest = evidence["manifest"]
    if manifest.get("startup_recheck_policy") != NATIVE_STARTUP_RECHECK_POLICY:
        if "native_startup_recheck" in evidence:
            raise ValueError("Native startup recheck is not authorized by the frozen judge")
        return
    payload = evidence.get("native_payload_sha256")
    container = evidence.get("native_container")
    bound_attempt = (
        type(payload) is str
        and _DIGEST.fullmatch(payload) is not None
        and native_container_name(container)
    )
    if ran_worker and (
        not bound_attempt
        or any(
            evidence.get(field) is not True
            for field in (
                "native_worker_ready",
                "native_payload_released",
                "native_cleanup_verified",
            )
        )
    ):
        raise ValueError("Scored Native worker lacks the required startup and cleanup evidence")
    if "native_startup_recheck" not in evidence:
        return
    first = evidence["native_startup_recheck"]
    if (
        not bound_attempt
        or type(first) is not dict
        or not retryable_native_startup(first)
        or first["native_container"] == container
        or first.get("native_payload_sha256") != payload
        or first.get("completion_sha256") != evidence.get("completion_sha256")
        or first.get("code_sha256") != evidence.get("code_sha256")
    ):
        raise ValueError("Native startup recheck must bind one unreleased attempt and its removal")
