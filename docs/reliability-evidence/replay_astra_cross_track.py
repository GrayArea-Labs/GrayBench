"""Replay verified Astra Normal answers on the other frozen development judge."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import file_digest
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.identity import canonical, identity
from graybench.judgment_evidence import completion_binding, validate_judgment_result
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases
from graybench.saved_answer_judging import (
    MAX_EVENT_BYTES,
    SCORABLE,
    SavedAnswerPlan,
    _bind_replay_judge,
    saved_answer_snapshot,
    verify_saved_answers,
)

from graybench.cli import _load_analysis_setup

PURPOSE = "Astra Normal cross-track answer compatibility diagnostic"
TRACKS = ("native", "protected")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    encoded = canonical(value) + b"\n"
    with path.open("xb") as stream:
        stream.write(encoded)


def judgment_summary(outcome, evidence):
    inner = evidence.get("inner", evidence)
    worker = inner.get("worker_result") or {}
    return {
        "outcome": outcome,
        "code_sha256": inner.get("code_sha256", inner.get("extracted_code_sha256")),
        "extraction_method": inner.get("extraction_method"),
        "worker_phase": worker.get("phase"),
        "termination_source": inner.get("termination_source"),
    }


def export(args):
    anchor = read(args.audit)
    expected = anchor[args.track]
    require(sha256(args.archive) == expected["archive_sha256"], "Archive changed")
    require(
        sha256(args.archive.with_name("manifest.json")) == expected["bundle_manifest_sha256"],
        "Bundle manifest changed",
    )
    setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
    plan = SavedAnswerPlan.model_validate_json(args.plan.read_bytes())
    require(
        plan.digest == expected["plan_digest"] and plan.source_run_id == expected["run_id"],
        "Original replay does not match the audit",
    )
    proof = verify_saved_answers(plan, args.archive, setup, tasks, args.cache, args.evidence)
    require(
        proof["evidence_complete"]
        and proof["evidence_sha256"] == expected["evidence_sha256"]
        and proof["judged_samples"] == proof["returned_samples"] == proof["planned_samples"] == 143,
        "Original replay is incomplete or its evidence changed",
    )
    original = {}

    def collect(event):
        if event["kind"] == "result":
            sample = event["task_key"]
            evidence = event["evidence"]["judgment"]
            original[sample] = judgment_summary(event["outcome"], evidence)

    tape = inspect_reference_scan(
        args.evidence, check_event=collect, max_event_bytes=MAX_EVENT_BYTES, allow_resume=True
    )
    require(tape["file_sha256"] == proof["evidence_sha256"], "Original verdict tape changed")
    records = {}
    with saved_answer_snapshot(args.archive, plan.source_run_id, setup, tasks) as (
        snapshot,
        answer,
    ):
        require(snapshot == plan, "Archive snapshot changed")
        for slot in plan.slots:
            key = slot.task_key
            verdict = original[slot.sample_id]
            require(
                key not in records
                and slot.replicate == 0
                and verdict["outcome"] == anchor["tasks"][key][args.track],
                "Original task or verdict does not match the audit",
            )
            text = answer(slot)
            records[key] = {
                "request_digest": slot.request_digest,
                "generation_digest": slot.generation_digest,
                **completion_binding(text),
                "text": text,
                "verdict": verdict,
            }
    require(set(records) == set(anchor["tasks"]), "Export does not cover the audited tasks")
    require(sha256(args.archive) == expected["archive_sha256"], "Archive changed during export")
    write(
        args.output,
        {
            "track": args.track,
            "audit_sha256": sha256(args.audit),
            "archive_sha256": expected["archive_sha256"],
            "original_evidence_sha256": expected["evidence_sha256"],
            "original_plan_digest": plan.digest,
            "judge_setup_digest": setup.digest,
            "engine_source_digest": plan.engine_source_digest,
            "task_records": records,
        },
    )


def arm(args):
    native, protected = map(read, (args.native, args.protected))
    require(
        (native["track"], protected["track"]) == TRACKS
        and native["audit_sha256"] == protected["audit_sha256"],
        "Both original tracks must come from the same audit",
    )
    receiver, sender = (native, protected) if args.track == "native" else (protected, native)
    records = sender["task_records"]
    keys = tuple(sorted(records))
    setup, tasks = _load_analysis_setup(args.setup.read_bytes(), args.cache)
    source = source_manifest()
    require(
        setup.digest == receiver["judge_setup_digest"]
        and source["digest"] == receiver["engine_source_digest"],
        "Receiving judge differs from the archived judge",
    )
    require(
        len(keys) == 143
        and set(keys) == set(receiver["task_records"]) == set(setup.protocol.task_keys),
        "Task keys differ across tracks",
    )
    selection = {
        "answer_track": sender["track"],
        "judge_track": receiver["track"],
        "native_export_sha256": sha256(args.native),
        "protected_export_sha256": sha256(args.protected),
        "judge_setup_digest": setup.digest,
        "judge_digest": setup.protocol.judge_digest,
        "runtime_digest": setup.protocol.runtime_digest,
        "extraction": setup.protocol.extraction,
        "worker_script_sha256": sha256(Path(__file__)),
    }
    bindings = {
        key: identity({field: value for field, value in records[key].items() if field != "text"})
        for key in keys
    }
    for key in keys:
        record = records[key]
        require(
            all(
                record[field] == value
                for field, value in completion_binding(record["text"]).items()
            ),
            f"Completion hash changed for {key}",
        )
    observed = {}
    with ExitStack() as resources:
        docker = bind_campaign_runtime("docker", resources) if args.action == "run" else "docker"
        judges, evaluate = _bind_replay_judge(setup, tasks, args.cache, docker)

        def check(key, outcome, digest, evidence):
            require(digest == judges[key], f"Wrong judge for {key}")
            validate_judgment_result(
                outcome, evidence, digest, completion=records[key]["text"], require_completion=True
            )

        def assess(key):
            result = evaluate(key, records[key]["text"])
            check(key, result.outcome, result.judge_digest, result.evidence)
            return result

        def inspect(event):
            if event["kind"] == "header":
                require(
                    event["purpose"] == PURPOSE
                    and event["selection"] == selection
                    and event["tasks"] == bindings
                    and event["source"] == source,
                    "Evidence header differs from the frozen inputs",
                )
            elif event["kind"] == "result":
                key = event["task_key"]
                check(key, event["outcome"], event["judge_digest"], event["evidence"])
                observed[key] = judgment_summary(event["outcome"], event["evidence"])

        if args.action == "run":
            require(not unavailable_runtime(setup, docker), "Pinned Docker runtime unavailable")
            write(args.output.with_name(args.output.name + ".opening.json"), selection)
            run_evidence_cases(
                [(key, bindings[key], key) for key in keys],
                assess,
                args.output,
                purpose=PURPOSE,
                selection=selection,
                expected_source_digest=source["digest"],
                max_event_bytes=MAX_EVENT_BYTES,
            )
            return
        tape = inspect_reference_scan(
            args.output, check_event=inspect, max_event_bytes=MAX_EVENT_BYTES
        )
    require(
        tape["complete"] and tuple(observed) == keys, "Evidence does not cover the frozen roster"
    )
    outcomes = Counter(row["outcome"] for row in observed.values())
    report = {
        **selection,
        "state": "verified" if outcomes.keys() <= SCORABLE else "held_unscored",
        "purpose": PURPOSE,
        "publication_eligible": False,
        "provider_requests": 0,
        "task_count": len(keys),
        "outcome_counts": dict(outcomes),
        "chain_head": tape["chain_head"],
        "evidence_sha256": tape["file_sha256"],
        "tasks": {
            key: {
                "completion_sha256": records[key]["completion_sha256"],
                "original_verdict": records[key]["verdict"],
                "cross_track_verdict": observed[key],
            }
            for key in keys
        },
    }
    write(args.receipt, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="action", required=True)
    for action, files in (
        ("export", ("audit", "archive", "plan", "evidence")),
        ("run", ("native", "protected")),
        ("verify", ("native", "protected", "receipt")),
    ):
        command = subcommands.add_parser(action)
        command.add_argument("track", choices=TRACKS)
        for field in ("setup", "cache", "output", *files):
            command.add_argument(field, type=Path)
    args = parser.parse_args()
    (export if args.action == "export" else arm)(args)


if __name__ == "__main__":
    main()
