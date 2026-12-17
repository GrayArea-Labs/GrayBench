"""Exercise the V2 evidence boundary with an authored empty answer."""

import json
import os
import runpy
from pathlib import Path

import pytest

from graybench.datasets import PINS, load_suite
from graybench.identity import canonical, identity

IMAGE = "sha256:" + "1" * 64
SCRIPT = Path(__file__).parents[2] / "docs/reliability-evidence/rejudge_v2_pilot.py"


@pytest.fixture
def archive(tmp_path):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Needs the pinned QHE parquet cache")
    cache = Path(cache)
    module = runpy.run_path(str(SCRIPT))
    tasks = load_suite("hard", cache)
    schedule = [task.public.task_id for task in tasks[:3]]
    manifest = {"task_ids": schedule, "protocol": "graybench-v2", "track": "single_generation"}
    metadata = {
        "run_id": "fixture",
        "suite": "hard",
        "provider": "openai",
        "model": "fixture",
        "status": "invalid",
        "n_samples": 1,
        "dataset_version": PINS["hard"]["revision"],
        "dataset_hash": module["legacy_dataset_hash"](tasks),
        "environment_info": json.dumps({"manifest": manifest}),
    }
    rows = []
    for index, outcome in enumerate(("empty_completion", "api_error")):
        task = tasks[index]
        prompt = task.public.prompt
        request = {"model": "fixture", "messages": [{"role": "user", "content": prompt}]}
        rows.append(
            {
                "run_id": "fixture",
                "task_id": task.public.task_id,
                "sample_id": 0,
                "outcome": outcome,
                "prompt": prompt,
                "completion": "",
                "raw_response": json.dumps({"graybench_request": request, "choices": []}),
            }
        )
    run_path = tmp_path / "run.jsonl"
    run_path.write_bytes(canonical(metadata) + b"\n")
    attempt_path = tmp_path / "attempts.jsonl"
    attempt_path.write_bytes(b"\n".join(canonical(row) for row in rows) + b"\n")
    return module, (cache, run_path, attempt_path, IMAGE), rows


def test_empty_answer_and_api_error_never_share_an_outcome(archive, tmp_path, monkeypatch):
    module, inputs, _ = archive
    plan, cohort, tasks, answers = module["archive_snapshot"](*inputs)
    assert plan["dataset_matches_pin"]
    assert plan["declared_sample_count"] == 3
    assert [plan["slots"][key]["status"] for key in plan["sample_order"]] == [
        "rejudge_ready",
        "api_error",
        "no_returned_answer",
    ]
    (sample,) = answers
    assert answers[sample] == ""
    run = module["run_plan"]
    monkeypatch.setitem(run.__globals__, "bind_campaign_runtime", lambda *_: "fixture")
    monkeypatch.setitem(run.__globals__, "unavailable_runtime", lambda *_: None)

    def unexpected(*_):
        pytest.fail("An empty fixture answer started candidate execution")

    monkeypatch.setattr(module["NativeJudge"], "_execute", unexpected)
    evidence = tmp_path / "verdicts.jsonl"
    report = run(plan, cohort, tasks, answers, inputs[0], evidence, "unused")
    assert report == module["evidence_report"](plan, answers, evidence)
    assert report["per_sample_verdict_transitions"] == {
        sample: {"v2_outcome": "empty_completion", "native_outcome": "candidate_error"}
    }
    assert not report["publication_eligible"]

    events = [json.loads(line) for line in evidence.read_bytes().splitlines()]
    previous = "0" * 64
    for event in events:
        event["previous"] = previous
        if event["event"]["kind"] == "result":
            event["event"]["evidence"]["judgment"]["extraction_method"] = "changed"
        event["digest"] = identity({key: val for key, val in event.items() if key != "digest"})
        previous = event["digest"]
    altered = tmp_path / "changed.jsonl"
    altered.write_bytes(b"\n".join(canonical(event) for event in events) + b"\n")
    with pytest.raises(ValueError, match="frozen task judge, answer, or extraction"):
        module["evidence_report"](plan, answers, altered)


def test_archive_preserves_empty_schedule_and_rejects_duplicate_or_changed_prompt(
    archive, tmp_path
):
    module, inputs, rows = archive
    attempt_path = inputs[2]
    attempt_path.write_bytes((canonical(rows[0]) + b"\n") * 2)
    with pytest.raises(ValueError, match="duplicate sample"):
        module["archive_snapshot"](*inputs)
    request = {
        "model": "fixture",
        "messages": [{"role": "user", "content": "different public task"}],
    }
    rows[0]["raw_response"] = json.dumps({"graybench_request": request, "choices": []})
    attempt_path.write_bytes(canonical(rows[0]) + b"\n")
    plan, _, _, answers = module["archive_snapshot"](*inputs)
    assert not answers
    assert plan["slots"][plan["sample_order"][0]]["status"] == "prompt_mismatch"
    attempt_path.write_bytes(b"")
    plan, _, _, answers = module["archive_snapshot"](*inputs)
    assert not answers
    assert [row["status"] for row in plan["slots"].values()] == ["no_returned_answer"] * 3
    with pytest.raises(ValueError, match="no eligible answers"):
        module["evidence_report"](plan, answers, tmp_path / "verdicts.jsonl")


@pytest.mark.parametrize(
    ("field", "status"),
    [
        ("model", "request_metadata_mismatch"),
        ("system", "request_metadata_mismatch"),
        ("answer", "completion_mismatch"),
    ],
)
def test_archive_requires_model_system_and_response_lineage(archive, field, status):
    module, inputs, rows = archive
    row = rows[0]
    captured = json.loads(row["raw_response"])
    if field == "model":
        captured["graybench_request"]["model"] = "other model"
    elif field == "system":
        captured["graybench_request"]["messages"].insert(0, {"role": "system", "content": "help"})
    else:
        captured["choices"] = [{"message": {"content": "new output"}}]
    row["raw_response"] = json.dumps(captured)
    inputs[2].write_bytes(canonical(row) + b"\n")
    plan, _, _, answers = module["archive_snapshot"](*inputs)
    assert not answers
    assert plan["slots"][plan["sample_order"][0]]["status"] == status
