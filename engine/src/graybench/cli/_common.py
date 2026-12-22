"""Helpers shared by several command groups."""

from pathlib import Path

from graybench.binary_comparison import (
    load_binary_json,
)
from graybench.bundle_signature import read_regular_file
from graybench.campaign_sentinel import (
    SentinelControl,
    SentinelPlan,
    plan_from_context,
)
from graybench.campaign_setup import CampaignSetup, execution_context
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.native_campaign import NativeCampaignSetup
from graybench.protected_campaign import (
    ProtectedCampaignSetup,
)
from graybench.suites import suite_names

QHE_SUITES = suite_names(benchmark="qhe")


def _comparison_setup(payload: bytes):
    record = load_binary_json(payload)
    track = record.get("protocol", {}).get("track")
    setup_type = {
        "qhe-pinned-native-v1": NativeCampaignSetup,
        "graybench-protected-semantic-v1": ProtectedCampaignSetup,
    }.get(track, CampaignSetup)
    return setup_type.model_validate_json(canonical(record))


def _comparison_tasks(setup, cache: Path):
    if isinstance(setup, NativeCampaignSetup):
        tasks = setup.tasks(cache)
        setup.validate_for_run(cache, setup.protocol, tasks=tasks)
        return tasks
    if isinstance(setup, ProtectedCampaignSetup):
        setup.validate_for_run(cache, setup.protocol)
        return setup.tasks
    return setup.tasks(cache)


def _load_analysis_setup(payload: bytes, cache: Path):
    setup = _comparison_setup(payload)
    return setup, _comparison_tasks(setup, cache)


def _sentinel_controls(path):
    raw = load_binary_json(path.read_bytes())
    if type(raw) is not list:
        raise StateError("Sentinel controls must be an ordered JSON array")
    return tuple(SentinelControl.model_validate(value) for value in raw)


def _read_ibm_snapshot(path):
    if path is None:
        return None
    data = read_regular_file(path, limit=4 * 1024 * 1024, label="IBM snapshot")
    return IbmSnapshot.model_validate_json(canonical(load_binary_json(data)))


def _creation_context(setup, sentinel_path):
    context = execution_context(setup)
    if sentinel_path is not None:
        plan = SentinelPlan.model_validate_json(
            canonical(load_binary_json(sentinel_path.read_bytes()))
        )
        context["sentinel_plan"] = plan.model_dump(mode="json")
        plan_from_context(setup.protocol, context)
    return context
