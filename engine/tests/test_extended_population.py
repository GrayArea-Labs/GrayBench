import json
import os
import sys
from pathlib import Path

import pytest

from graybench.batch_evidence import BatchRegistration
from graybench.batch_plan import build_batch_roster
from graybench.campaign_sentinel import (
    SENTINEL_CLAIMED,
    SentinelControl,
    make_sentinel_plan,
    prepare_sentinel,
)
from graybench.campaign_setup import CampaignSetup, execution_context
from graybench.cli import main
from graybench.contracts import BatchGenerationCondition, BatchProtocol
from graybench.datasets import load_suite
from graybench.extended_qhe import revised_extended_task
from graybench.ibm_snapshot import IbmSnapshot
from graybench.identity import identity
from graybench.ledger import Ledger, StateError
from graybench.native_campaign import NativeCampaignSetup
from graybench.providers import adapter
from graybench.qhe_population import EXTERNAL_IDS, offline_task_keys
from graybench.upstream import UpstreamJudge

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def cache():
    directory = os.environ.get("GRAYBENCH_TEST_CACHE")
    if directory is None:
        pytest.skip("Requires both pinned Qiskit HumanEval suites")
    return Path(directory)


@pytest.fixture
def snapshot_file(tmp_path):
    backends = [
        {
            "name": name,
            "num_qubits": 3,
            "operational": True,
            "pending_jobs": pending,
            "coupling_map": coupling_map,
            "readout_errors": [0.01, 0.04, 0.02],
            "rz_errors": [0.0, 0.03, None],
            "operations": ["cx", "id", "measure", "rz", "sx", "x"],
        }
        for name, pending, coupling_map in (
            ("ibm_alpha", 3, [[0, 1], [1, 2]]),
            ("ibm_beta", 4, [[0, 2], [2, 1]]),
        )
    ]
    path = tmp_path / "snapshot.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "captured_at": "2026-12-11T00:00:00Z",
                "backends": backends,
            }
        ),
        encoding="utf-8",
    )
    return path


def plan(monkeypatch, command, tmp_path, cache, *arguments, model_path=None):
    output = tmp_path / (command + ".json")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "graybench",
            command,
            str(model_path or EXAMPLES / "ollama-qwen3-8b.json"),
            str(cache),
            str(output),
            "--name",
            "snapshot qualification",
            "--image",
            IMAGE,
            *map(str, arguments),
        ],
    )
    main()
    return output.read_bytes()


def test_native_extended_plan_freezes_all_151_tasks(monkeypatch, tmp_path, cache, snapshot_file):
    data = plan(
        monkeypatch,
        "native-plan",
        tmp_path,
        cache,
        "--suite",
        "normal",
        "--label",
        "snapshot qualification",
        "--population",
        "extended_151",
        "--ibm-snapshot",
        snapshot_file,
    )
    setup = NativeCampaignSetup.model_validate_json(data)
    tasks = setup.tasks(cache)
    assert len(tasks) == len(setup.protocol.request_digests) == 151
    assert setup.cohort.excluded == {}
    assert setup.protocol.ibm_snapshot_digest == setup.cohort.ibm_snapshot.digest
    original = {task.public.task_id: task for task in load_suite("normal", cache)}
    changed = {
        int(task.public.task_id.rsplit("/", 1)[1])
        for task in tasks
        if task.digest != original[task.public.task_id].digest
    }
    assert changed == EXTERNAL_IDS
    ledger = Ledger(tmp_path / "native.sqlite")
    try:
        with pytest.raises(StateError, match="IBM snapshot differs"):
            ledger.create_run(setup.protocol)
        run_id = ledger.create_run(setup.protocol, {"setup": setup.model_dump(mode="json")})
        report = ledger.summary(run_id)
    finally:
        ledger.close()
    assert report["ibm_snapshot_digest"] == setup.cohort.ibm_snapshot.digest
    assert report["extended_qhe"] == {
        "suite": "normal",
        "offline_143": {"tasks": 143, "planned_samples": 143, "passes": None, "pass_at_1": None},
        "revised_8": {"tasks": 8, "planned_samples": 8, "passes": None, "pass_at_1": None},
    }


def test_protected_extended_plan_preserves_offline_conditions(
    monkeypatch, tmp_path, cache, snapshot_file, fixture_docker_endpoint
):
    conditions = EXAMPLES / "qhe-protected-development-conditions.json"
    data = plan(
        monkeypatch,
        "campaign-plan",
        tmp_path,
        cache,
        "--extended-suite",
        "hard",
        "--task-conditions",
        conditions,
        "--ibm-snapshot",
        snapshot_file,
    )
    setup = CampaignSetup.model_validate_json(data)
    assert setup.protocol.mixed_extended_suite == "hard"
    assert setup.protocol.ibm_snapshot_digest == setup.ibm_snapshot.digest
    assert len(setup.tasks(cache)) == 151
    original = json.loads(conditions.read_bytes())
    for key in offline_task_keys("hard"):
        assert setup.task_conditions[key].model_dump(mode="json") == original[key]
    tampered = json.loads(data)
    tampered["ibm_snapshot"]["backends"][0]["pending_jobs"] += 1
    with pytest.raises(ValueError, match="snapshot differs"):
        CampaignSetup.model_validate_json(json.dumps(tampered))
    legacy_time = json.loads(data)
    legacy_time["ibm_snapshot"]["captured_at"] = "2026-12-10T17:00:00-07:00"
    raw_digest_protocol = setup.protocol.model_copy(
        update={"ibm_snapshot_digest": identity(legacy_time["ibm_snapshot"])}
    )
    with pytest.raises(ValueError, match="normalized record"):
        raw_digest_protocol.verified_task_conditions(legacy_time)


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_protected_snapshot_coupling_runs_in_isolation(suite, cache, snapshot_file):
    image = os.environ.get("GRAYBENCH_TEST_AI_IMAGE")
    if not image:
        pytest.skip("Requires the immutable extended evaluator image")
    snapshot = IbmSnapshot.model_validate_json(snapshot_file.read_bytes())
    task_id = "qiskitHumanEval/97"
    source = next(task for task in load_suite(suite, cache) if task.public.task_id == task_id)
    task = revised_extended_task(source, snapshot, protected=True)
    judge = UpstreamJudge(
        image=image,
        protocol=4,
        graph_transport="delta-v1",
        graph_call_exception_policy="return-required-v1",
        extraction="unique_entrypoint_fence_v7",
    )
    result = judge.evaluate(task, task.canonical_solution)
    assert result.outcome == "pass", result.evidence.get("detail")


def test_extended_batch_registration_rechecks_snapshot(
    monkeypatch, tmp_path, cache, snapshot_file, fixture_docker_endpoint
):
    spec = tmp_path / "model.json"
    spec.write_text(
        json.dumps(
            {
                "adapter": "openai-chat",
                "model": "gpt-4o-mini-2024-07-18",
                "base_url": "https://api.openai.com/v1",
            }
        ),
        encoding="utf-8",
    )
    conditions = tmp_path / "conditions.json"
    key = "hard/qiskitHumanEval/97"
    conditions.write_text(json.dumps({key: {"recipe": "ibm-snapshot-graph-v1"}}), encoding="utf-8")
    data = plan(
        monkeypatch,
        "campaign-plan",
        tmp_path,
        cache,
        "--task-conditions",
        conditions,
        "--ibm-snapshot",
        snapshot_file,
        model_path=spec,
    )
    setup = CampaignSetup.model_validate_json(data)
    tasks = setup.tasks(cache)
    model = setup.protocol.model
    requests = {key: adapter(model.adapter).prepare(model, tasks[0].public, None)}
    batch = BatchProtocol(
        evaluation=setup.protocol,
        generation=BatchGenerationCondition(route="openai-chat-jsonl-v1"),
    )
    frozen, _ = prepare_sentinel(setup, tasks, cache)
    controls = tuple(
        SentinelControl(case_id=expected, task_key=key, expected=expected, completion=expected)
        for expected in ("pass", "fail")
    )
    sentinel = make_sentinel_plan(setup, frozen, controls, method=SENTINEL_CLAIMED)
    context = execution_context(setup)
    context["sentinel_plan"] = sentinel.model_dump(mode="json")
    registration = BatchRegistration(
        protocol=batch,
        roster=build_batch_roster(batch, requests, run_id="a" * 32),
        requests=requests,
        control_context=context,
    )
    registration.verify_roster()
    with pytest.raises(ValueError, match="frozen control context"):
        registration.model_copy(update={"control_context": None}).verify_roster()
    context["setup"].pop("ibm_snapshot")
    context["sentinel_plan"]["setup_digest"] = identity(context["setup"])
    bad = registration.model_copy(update={"control_context": context})
    with pytest.raises(ValueError, match="IBM snapshot differs"):
        bad.verify_roster()
