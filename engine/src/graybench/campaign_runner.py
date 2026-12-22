"""Drive the frozen campaign's existing single-step engine from its ledger."""

import json
import subprocess
import tempfile
from collections.abc import Callable
from contextlib import ExitStack, closing
from pathlib import Path

from graybench.campaign_setup import CampaignSetup, validate_host
from graybench.contracts import PRIVATE_HOLDOUT_TRACK
from graybench.docker_runtime import DockerRuntime, bind_local_docker
from graybench.evaluation_campaign import UpstreamCampaign
from graybench.holdout_campaign import HoldoutCampaignSetup, VerifiedHoldout
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.native_campaign import NativeCampaign, NativeCampaignSetup
from graybench.protected_campaign import ProtectedCampaign, ProtectedCampaignSetup
from graybench.protected_value_runner import ValueRunner
from graybench.transport import Transport


def local_image_ready(docker, image: str) -> bool:
    return ValueRunner(docker=docker, image=image).local_image_ready()


def local_engine_available(runtime: DockerRuntime) -> bool:
    try:
        lookup = subprocess.run(
            [runtime.executable, "version", "--format", "{{json .Server.Version}}"],
            env=runtime.environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
        version = json.loads(lookup.stdout) if lookup.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    return isinstance(version, str) and bool(version.strip())


def bind_campaign_runtime(docker, resources: ExitStack) -> DockerRuntime:
    if isinstance(docker, DockerRuntime):
        return docker
    directory = resources.enter_context(
        tempfile.TemporaryDirectory(prefix="graybench-campaign-runtime-")
    )
    return bind_local_docker(docker, Path(directory))


def unavailable_runtime(setup, docker):
    if isinstance(setup, (CampaignSetup, HoldoutCampaignSetup)):
        images = [setup.image]
        if (
            isinstance(setup, CampaignSetup)
            and setup.parser_image is not None
            and setup.parser_image != setup.image
        ):
            images.append(setup.parser_image)
    else:
        images = [setup.cohort.image]
    try:
        with ExitStack() as resources:
            runtime = bind_campaign_runtime(docker, resources)
            missing = [image for image in images if not local_image_ready(runtime, image)]
            if missing and not local_engine_available(runtime):
                return {"state": "stopped", "reason": "docker_engine_unavailable"}
    except OSError:
        return {"state": "stopped", "reason": "local_docker_context_required"}
    if missing:
        return {
            "state": "stopped",
            "reason": "frozen_judge_image_unavailable",
            "missing_images": missing,
        }
    return None


def drive_steps(
    step: Callable[[], dict],
    max_steps: int,
    *,
    before_next: Callable[[], dict | None] | None = None,
) -> dict:
    result = {"steps_called": 0}
    for number in range(1, max_steps + 1):
        if number > 1 and before_next is not None:
            stop = before_next()
            if stop is not None:
                return {**result, **stop}
        last = step()
        state = last["state"]
        result = {"steps_called": number, "last_step": last}
        if state == "dispatched":
            if last["delivery"] == "returned":
                continue
            return {**result, "state": "stopped", "reason": last["delivery"]}
        if state == "judged":
            if last["outcome"] in {"pass", "fail", "candidate_error", "timeout"}:
                continue
            return {**result, "state": "stopped", "reason": last["outcome"]}
        if state == "stopped":
            return {**result, "state": "stopped", "reason": last["reason"]}
        if state == "deferred":
            return {**result, **last}
        if state == "judgments_complete":
            return {**result, "state": "finished"}
        return {**result, "state": "stopped", "reason": "unexpected_step_state"}
    return {**result, "state": "stopped", "reason": "step_limit"}


def run_campaign(
    ledger: Ledger,
    run_id: str,
    cache: Path,
    *,
    docker: str = "docker",
    max_steps: int | None = None,
    holdout: VerifiedHoldout | None = None,
    _step_only: bool = False,
) -> dict:
    if max_steps is not None and max_steps < 1:
        raise ValueError("--max-steps must be positive")
    summary = ledger.summary(run_id)
    protocol = ledger.protocol(run_id)
    context = ledger.context(run_id)
    setup_type = {
        "qhe-pinned-native-v1": NativeCampaignSetup,
        "graybench-protected-semantic-v1": ProtectedCampaignSetup,
        PRIVATE_HOLDOUT_TRACK: HoldoutCampaignSetup,
    }.get(protocol.track, CampaignSetup)
    setup = setup_type.model_validate_json(canonical(context["setup"]))
    if setup.protocol != protocol:
        raise StateError("Stored setup does not match the run protocol")

    initial = {
        "run_id": run_id,
        "track": protocol.track,
        "steps_called": 0,
        "summary": summary,
    }
    if isinstance(setup, HoldoutCampaignSetup):
        if not isinstance(holdout, VerifiedHoldout):
            return {**initial, "state": "stopped", "reason": "holdout_admission_required"}
        setup.validate_for_run(holdout)
    elif holdout is not None:
        raise StateError("Holdout admission cannot authorize another campaign track")
    if summary["complete"]:
        return {**initial, "state": "complete"}
    blockers = (
        "run_abandoned",
        "frozen_cohort_mismatch",
        "protocol_serialization_drift",
    )
    if not _step_only:
        blockers += ("infrastructure_error", "unsupported")
    for reason in blockers:
        if reason in summary["score_blockers"]:
            return {**initial, "state": "stopped", "reason": reason}
    if (blocker := ledger.sentinel_work_blocker(run_id)) is not None:
        return {**initial, "state": "stopped", "reason": blocker}
    if _needs_final_sentinel(summary):
        return {**initial, "state": "stopped", "reason": "sentinel_after_pending"}
    validate_host(context)
    if not _step_only:
        dispatch = [ledger.dispatch_state(sample["id"]) for sample in ledger.samples(run_id)]
        states = {state["state"] for state in dispatch}
        if "unresolved_delivery" in states:
            return {**initial, "state": "stopped", "reason": "unresolved_delivery"}
        if "exhausted" in states:
            return {**initial, "state": "stopped", "reason": "retry_exhausted"}
        if "deferred" in states:
            # This command bills no sample while any backoff is pending, so it can next
            # progress at the latest retry time. GenerationRunner.step dispatches other
            # ready samples first and reports the earliest retry time instead.
            not_before = max(
                state["not_before"] for state in dispatch if state["state"] == "deferred"
            )
            return {**initial, "state": "deferred", "not_before": not_before}

    with ExitStack() as resources:
        try:
            runtime = bind_campaign_runtime(docker, resources)
        except OSError:
            return {**initial, "state": "stopped", "reason": "local_docker_context_required"}

        def check_images():
            return unavailable_runtime(setup, runtime)

        if (stop := check_images()) is not None:
            return {**initial, **stop}
        if max_steps is None:
            max_steps = summary["planned_samples"] * (protocol.retry.max_attempts + 1) + 1
        transport = resources.enter_context(
            closing(
                Transport(
                    protocol.model,
                    timeout_seconds=setup.http_timeout,
                    max_response_bytes=setup.response_limit,
                )
            )
        )
        if isinstance(setup, NativeCampaignSetup):
            campaign = NativeCampaign(ledger, run_id, setup, cache, transport, docker=runtime)
        elif isinstance(setup, ProtectedCampaignSetup):
            campaign = ProtectedCampaign(ledger, run_id, setup, cache, transport, docker=runtime)
        elif isinstance(setup, HoldoutCampaignSetup):
            holdout.preflight.judge.docker = runtime
            campaign = UpstreamCampaign(
                ledger,
                run_id,
                holdout.tasks,
                holdout.preflight.judge,
                transport,
                holdout_admission=holdout.binding,
            )
        else:
            campaign = UpstreamCampaign(
                ledger, run_id, setup.tasks(cache), setup.judge(runtime), transport
            )
        result = drive_steps(campaign.step, max_steps, before_next=check_images)

    summary = ledger.summary(run_id)
    if summary["complete"]:
        result["state"] = "complete"
        result.pop("reason", None)
        result.pop("missing_images", None)
        result.pop("not_before", None)
    elif _needs_final_sentinel(summary) and (
        result["state"] == "finished" or result.get("reason") == "step_limit"
    ):
        result.update(state="stopped", reason="sentinel_after_pending")
    elif result["state"] == "finished":
        result.update(state="stopped", reason="summary_incomplete")
    return {**initial, **result, "summary": summary}


def step_campaign(ledger: Ledger, run_id: str, cache: Path, *, docker: str = "docker") -> dict:
    """Use a qualified runtime while allowing the single-step scheduler to advance."""
    report = run_campaign(ledger, run_id, cache, docker=docker, max_steps=1, _step_only=True)
    if "last_step" in report:
        step = report["last_step"]
    elif report["state"] == "complete":
        step = {"state": "judgments_complete"}
    else:
        step = {
            field: report[field]
            for field in ("state", "reason", "missing_images", "not_before")
            if field in report
        }
    return {**step, "summary": report["summary"]}


def _needs_final_sentinel(summary):
    return (
        "sentinel_after_pending" in summary["score_blockers"]
        and summary["judged_samples"] == summary["planned_samples"]
    )
