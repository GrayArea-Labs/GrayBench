"""Recover infrastructure errors recorded in a completed saved-answer replay."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import CampaignSetup
from graybench.fs_paths import readable_path
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases
from graybench.saved_answer_judging import (
    MAX_EVENT_BYTES,
    SavedAnswerPlan,
    _bind_saved_answers,
    _replay_worker_lock,
    _saved_answer_event_check,
    _validate_verdict,
)

PURPOSE = "infrastructure recovery of saved answers; development only"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    for path in ("archive", "plan", "setup", "cache", "parent", "retry"):
        parser.add_argument(path, type=Path)
    parser.add_argument("--docker", default="docker")
    args = parser.parse_args()

    plan = SavedAnswerPlan.model_validate_json(readable_path(args.plan).read_bytes())
    setup = CampaignSetup.model_validate_json(readable_path(args.setup).read_bytes())
    tasks = setup.tasks(args.cache)
    output = readable_path(args.retry.parent.resolve() / args.retry.name)
    source = source_manifest()

    with ExitStack() as resources:
        runtime = args.docker
        if args.mode == "run":
            runtime = bind_campaign_runtime(runtime, resources)
            if problem := unavailable_runtime(setup, runtime):
                raise ValueError(f"Frozen replay runtime unavailable: {problem}")
        roster, read, judges, evaluate = resources.enter_context(
            _bind_saved_answers(plan, args.archive, setup, tasks, args.cache, docker=runtime)
        )
        parent = inspect_reference_scan(
            args.parent,
            check_event=_saved_answer_event_check(plan, roster, read, judges),
            max_event_bytes=MAX_EVENT_BYTES,
            allow_resume=True,
        )
        if not parent["complete"]:
            raise ValueError("Complete the interrupted replay with saved-answer-run --resume-from")
        selected = {
            key: roster[key]
            for key, outcome in parent["results"].items()
            if outcome == "infrastructure_error"
        }
        if not selected:
            raise ValueError("The parent replay contains no recorded infrastructure errors")
        binding = {"parent_sha256": parent["file_sha256"], "plan_digest": plan.digest}
        case_digests = {key: slot.digest for key, slot in selected.items()}

        def assess(slot):
            answer = read(slot)
            result = evaluate(slot.task_key, answer)
            evidence = {**completion_binding(answer), "judgment": result.evidence}
            _validate_verdict(slot, answer, judges, result.outcome, result.judge_digest, evidence)
            return Judgment(result.outcome, result.judge_digest, evidence)

        if args.mode == "run":
            resources.enter_context(_replay_worker_lock(output))
            run_evidence_cases(
                [(key, slot.digest, slot) for key, slot in selected.items()],
                assess,
                output,
                purpose=PURPOSE,
                selection=binding,
                expected_source_digest=plan.engine_source_digest,
                max_event_bytes=MAX_EVENT_BYTES,
            )

        input_counts = {}

        def check_retry(event):
            if event["kind"] == "header":
                if (
                    event["purpose"] != PURPOSE
                    or event["selection"] != binding
                    or event["source"] != source
                    or event["tasks"] != case_digests
                ):
                    raise ValueError(
                        "Retry header differs from the verified parent or frozen cases"
                    )
            elif event["kind"] == "result":
                slot = selected[event["task_key"]]
                _validate_verdict(
                    slot,
                    read(slot),
                    judges,
                    event["outcome"],
                    event["judge_digest"],
                    event["evidence"],
                )
                capture = event["evidence"]["judgment"].get("candidate_execution", {})
                if "case_receipts" in capture:
                    input_counts[slot.task_key] = len(capture["case_receipts"])

        retry = inspect_reference_scan(
            output, check_event=check_retry, max_event_bytes=MAX_EVENT_BYTES
        )
        if not retry["complete"] or retry["results"].keys() != selected.keys():
            raise ValueError("Retry evidence does not cover all selected infrastructure errors")
        report = {
            **binding,
            "evidence_sha256": retry["file_sha256"],
            "chain_head": retry["chain_head"],
            "provider_requests": 0,
            "input_counts": input_counts,
            "tasks": {selected[key].task_key: value for key, value in retry["results"].items()},
        }
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
