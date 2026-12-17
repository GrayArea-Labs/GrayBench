"""Replay the Extended 151 service-dependent answers against fresh IBM observations."""

import argparse
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from hashlib import file_digest
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import build_setup
from graybench.cli import _comparison_setup, _comparison_tasks
from graybench.datasets import load_suite
from graybench.evaluation_campaign import prepare_judge
from graybench.ibm_snapshot import IbmSnapshot, ObservedRuntimeJob
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding, validate_judgment_result
from graybench.native_campaign import NativeCampaignSetup, build_native_setup
from graybench.native_cohort import freeze_native_cohort, revise_native_tasks
from graybench.provenance import source_manifest
from graybench.qhe_population import external_task_keys
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases
from graybench.saved_answer_judging import (
    MAX_EVENT_BYTES,
    SCORABLE,
    saved_answer_snapshot,
)

VIEWS = ("native-normal", "native-hard", "protected-normal", "protected-hard")
MODELS = ("astra", "opus", "qwen")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def freeze(path, record):
    data = canonical(record)
    if path.is_file():
        if path.read_bytes() != data:
            raise ValueError(f"{path} differs from the frozen replay")
    else:
        with path.open("xb") as file:
            file.write(data)


def bind_live_observations(fleet_path, hardware_dir):
    fleet = IbmSnapshot.model_validate_json(fleet_path.read_bytes())
    intent_path = hardware_dir / "intent.json"
    result_path = hardware_dir / "result.json"
    intent, result = read(intent_path), read(result_path)
    if (
        result["status"] != "DONE"
        or result["intent_sha256"] != digest(intent_path)
        or result["job_id"] != read(hardware_dir / "submission.json")["job_id"]
        or result["backend"] != intent["backend"]
        or result["backend"] not in {backend.name for backend in fleet.backends}
        or intent["snapshot_digest"] != fleet.digest
        or intent["circuits_sha256"] != digest(hardware_dir / "trusted-circuits.qpy")
        or intent["plan"] != "open"
        or not 0 < result["quantum_seconds"] <= intent["max_execution_seconds"]
    ):
        raise ValueError("The QPU receipt differs from the frozen live hardware plan")
    planned = intent["expected_bitstrings"]
    controls = result["controls"]
    if len(planned) != len(controls):
        raise ValueError("The QPU receipt does not cover the planned controls")
    for row, (name, expected) in zip(controls, planned, strict=True):
        shots = sum(row["counts"].values())
        fraction = row["counts"].get(expected, 0) / shots
        if (
            (row["case"], row["expected_bitstring"]) != (name, expected)
            or shots != intent["shots_per_circuit"]
            or fraction != row["expected_fraction"]
            or row["passed"] != (fraction >= intent["minimum_expected_fraction"])
        ):
            raise ValueError("A QPU control does not reproduce the shot-level result")
    if result["hardware_controls_passed"] != all(row["passed"] for row in controls):
        raise ValueError("The QPU quality verdict contradicts the archived controls")
    job = ObservedRuntimeJob.model_validate_json(
        canonical(
            {
                "created_at": result["creation_date"],
                "observed_at": result["verified_at_utc"],
            }
        )
    )
    return fleet.model_copy(update={"observed_job": job}), digest(result_path)


def new_setup(old, snapshot, suite, cache, label):
    protocol = old.protocol
    source_tasks = load_suite(suite, cache)
    settings = {
        "repeats": protocol.repeats,
        "system_prompt": protocol.system_prompt,
        "model_observation_timing": protocol.model_observation_timing,
        "capability_probes": old.capability_probes,
    }
    if isinstance(old, NativeCampaignSetup):
        tasks = revise_native_tasks(source_tasks, snapshot)
        cohort = old.cohort
        live_cohort = freeze_native_cohort(
            tasks,
            cache=cache,
            suite=suite,
            population=cohort.population,
            image=cohort.image,
            extraction=protocol.extraction,
            exception_policy=cohort.exception_policy,
            namespace_policy=cohort.namespace_policy,
            label=f"Extended 151 live IBM Native {suite}",
            excluded=cohort.excluded,
            ibm_snapshot=snapshot,
        )
        return build_native_setup(
            label,
            protocol.model,
            live_cohort,
            tasks,
            cache=cache,
            judge_timeout=old.judge_timeout,
            output_limit=old.output_limit,
            memory_bytes=old.memory_bytes,
            cpus=old.cpus,
            pids_limit=old.pids_limit,
            tmpfs_bytes=old.tmpfs_bytes,
            **settings,
        )
    live = build_setup(
        label,
        protocol.model,
        source_tasks,
        old.image,
        task_conditions=old.task_conditions,
        extended_suite=suite,
        ibm_snapshot=snapshot,
        parser_image=old.parser_image,
        extraction=protocol.extraction,
        **settings,
    )
    if any(
        getattr(live, key) != getattr(old, key)
        for key in (
            "candidate_timeout",
            "judge_timeout",
            "parser_timeout",
            "output_limit",
        )
    ):
        raise ValueError(
            "Live-data replay changed the original Protected resource limits"
        )
    return live


def archive_for(campaign, label, row):
    parent = (
        campaign
        if row["evidence_group"] == "hosted"
        else campaign / "llama-cpp-campaign"
    )
    matches = []
    for directory in (parent / label, parent / "control-recovery" / label):
        registration = directory / "registration.json"
        if registration.is_file() and read(registration)["run_id"] == row["run_id"]:
            matches.append(directory)
    if len(matches) != 1:
        raise ValueError(f"{label} has no unique archived run")
    directory = matches[0]
    if (
        digest(directory / "setup.json")
        != read(directory / "registration.json")["setup_sha256"]
    ):
        raise ValueError(f"{label} setup differs from its registration")
    frozen_source = (
        "source" if row["evidence_group"] == "hosted" else "llama-compatible-source"
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "graybench.cli",
            "ledger-bundle-verify",
            str(directory / "sealed"),
            "--expected-manifest-digest",
            row["manifest_sha256"],
        ],
        env={
            **os.environ,
            "PYTHONPATH": str(campaign / frozen_source / "engine" / "src"),
        },
        stdout=subprocess.DEVNULL,
        check=True,
    )
    return directory


def qualified_controls(path, suite, selected, registrations):
    source_sha = digest(path)
    if any(
        registration["controls_sha256"] != source_sha for registration in registrations
    ):
        raise ValueError("Control fixtures differ from the published scorecard runs")
    cases = [row for row in read(path) if row["task_key"] in selected]
    if len(cases) != 16 or {(c["task_key"], c["expected"]) for c in cases} != {
        (key, expected)
        for key in external_task_keys(suite)
        for expected in ("pass", "fail")
    }:
        raise ValueError("Each service task needs both original reference controls")
    return cases


def phase(path, cases, evaluate, judges, selection, verify_only):
    frozen = [
        (key, identity({**case, **completion_binding(case["completion"])}), case)
        for key, case in cases.items()
    ]

    def validate(case, outcome, judge_digest, evidence):
        completion = case["completion"]
        binding = completion_binding(completion)
        if (
            any(evidence[key] != value for key, value in binding.items())
            or judges[case["task_key"]] != judge_digest
        ):
            raise ValueError(
                "Replay verdict differs from the frozen judge or completion"
            )
        validate_judgment_result(
            outcome,
            evidence["judgment"],
            judge_digest,
            completion=completion,
            require_completion=True,
        )

    def assess(case):
        completion = case["completion"]
        judgment = evaluate(case["task_key"], completion)
        evidence = {**completion_binding(completion), "judgment": judgment.evidence}
        validate(case, judgment.outcome, judgment.judge_digest, evidence)
        return Judgment(judgment.outcome, judgment.judge_digest, evidence)

    purpose = "Extended 151 live IBM data replay; development evidence"
    frozen_roster = {key: case_hash for key, case_hash, _ in frozen}
    engine = source_manifest()

    def inspect_event(event):
        if event["kind"] == "header":
            if (
                event["purpose"] != purpose
                or event["selection"] != selection
                or event["tasks"] != frozen_roster
                or event["source"] != engine
            ):
                raise ValueError("The replay header does not match the frozen phase")
        elif event["kind"] == "result":
            key = event["task_key"]
            validate(
                cases[key], event["outcome"], event["judge_digest"], event["evidence"]
            )

    if not path.exists():
        if verify_only:
            raise FileNotFoundError(path)
        run_evidence_cases(
            frozen,
            assess,
            path,
            purpose=purpose,
            selection=selection,
            max_event_bytes=MAX_EVENT_BYTES,
        )
    report = inspect_reference_scan(
        path,
        check_event=inspect_event,
        max_event_bytes=MAX_EVENT_BYTES,
    )
    if not report["complete"] or set(report["results"]) != set(cases):
        raise ValueError("The replay chain does not match the frozen phase")
    receipt = {}
    for key, case in cases.items():
        outcome = report["results"][key]
        if outcome not in SCORABLE or (
            "expected" in case and outcome != case["expected"]
        ):
            raise ValueError(f"{key} produced {outcome} under the live-data condition")
        receipt[key] = outcome
    return receipt, report["file_sha256"]


def run_view(args, view, snapshot, hardware_digest, source):
    suite = view.rsplit("-", 1)[1]
    selected = external_task_keys(suite)
    out = args.output / view
    out.mkdir(exist_ok=True)
    archives, cases, judges, evaluator, registrations = {}, {}, None, None, []
    with ExitStack() as stack:
        docker = bind_campaign_runtime("docker", stack)
        for model in MODELS:
            label = f"{model}-{view}"
            row = source["runs"][label]
            directory = archive_for(args.campaign, label, row)
            registrations.append(read(directory / "registration.json"))
            old = _comparison_setup((directory / "setup.json").read_bytes())
            target = new_setup(
                old, snapshot, suite, args.cache, f"{label} live IBM replay"
            )
            tasks = _comparison_tasks(target, args.cache)
            binding, evaluate = prepare_judge(target, tasks, args.cache, docker=docker)
            if unavailable_runtime(target, docker):
                raise RuntimeError(f"Frozen evaluator unavailable for {label}")
            if judges is None:
                judges, evaluator = binding["judges"], evaluate
            elif judges != binding["judges"]:
                raise ValueError("Models in one view have different live judges")
            plan, read_completion = stack.enter_context(
                saved_answer_snapshot(
                    directory / "sealed" / "ledger.sqlite",
                    row["run_id"],
                    target,
                    tasks,
                )
            )
            freeze(out / f"{model}-setup.json", target.model_dump(mode="json"))
            archived_slots = [slot for slot in plan.slots if slot.task_key in selected]
            if (
                len(archived_slots) != 8
                or {slot.task_key for slot in archived_slots} != selected
            ):
                raise ValueError(
                    "The saved answer plan does not cover exactly eight service tasks"
                )
            archives[model] = {
                "run_id": row["run_id"],
                "sealed_manifest_sha256": row["manifest_sha256"],
                "replay_setup_digest": target.digest,
                "archive_plan_digest": plan.digest,
                "source_chain_head": plan.source_chain_head,
                "source_protocol_digest": plan.source_protocol_digest,
                "slots": [slot.model_dump(mode="json") for slot in archived_slots],
            }
            for slot in archived_slots:
                if slot.original_outcome not in SCORABLE or not slot.generation_digest:
                    raise ValueError("An original service task lacks a scored answer")
                cases[f"{model}/{slot.task_key}"] = {
                    "task_key": slot.task_key,
                    "completion": read_completion(slot),
                    "generation_digest": slot.generation_digest,
                    "original_judgment_digest": slot.original_judgment_digest,
                }

        controls = qualified_controls(
            args.controls / f"{view}.controls.json",
            suite,
            selected,
            registrations,
        )
        control_cases = {row["case_id"]: row for row in controls}
        plan = {
            "view": view,
            "snapshot_digest": snapshot.digest,
            "hardware_receipt_sha256": hardware_digest,
            "source_scorecard_sha256": digest(
                args.campaign / "verified-leaderboard" / "streaming-scorecard.json"
            ),
            "archives": archives,
            "judges": {key: judges[key] for key in sorted(selected)},
        }
        freeze(out / "plan.json", plan)
        phases = (
            ("opening", control_cases),
            ("saved-answers", cases),
            ("closing", control_cases),
        )
        verdicts, proofs = {}, {}
        for name, phase_cases in phases:
            print(f"{view} {name} {len(phase_cases)}", flush=True)
            verdicts[name], proofs[name] = phase(
                out / f"{name}.jsonl",
                phase_cases,
                evaluator,
                judges,
                {"plan_digest": identity(plan), "phase": name},
                args.verify_only,
            )

    rows = {}
    for model in MODELS:
        label = f"{model}-{view}"
        archive = source["runs"][label]
        offline = archive["cohorts"]["offline_143"]
        earlier = archive["cohorts"]["revised_8"]
        if offline["tasks"] != 143 or earlier["tasks"] != 8:
            raise ValueError("Archived view has the wrong cohort counts")
        original = {
            slot["task_key"]: slot["original_outcome"]
            for slot in archives[model]["slots"]
        }
        revised = {
            key: verdicts["saved-answers"][f"{model}/{key}"] for key in sorted(selected)
        }
        if sum(outcome == "pass" for outcome in original.values()) != earlier["passes"]:
            raise ValueError(
                "Original service verdicts disagree with the verified scorecard"
            )
        earned = sum(outcome == "pass" for outcome in revised.values())
        total = offline["passes"] + earned
        rows[label] = {
            "model": archive["model"],
            "view": view,
            "source_run_id": archive["run_id"],
            "source_151_passes": archive["passes"],
            "offline_143_passes": offline["passes"],
            "service_8_passes": earned,
            "tasks": 151,
            "passes": total,
            "pass_at_1": total / 151,
            "original_service_outcomes": original,
            "live_service_outcomes": revised,
            "archived_offline_score_status": archive["score_status"],
        }
        print(f"{label} {earned}/8 live service, {total}/151 overall", flush=True)
    freeze(
        out / "verified.json",
        {
            "view": view,
            "snapshot_digest": snapshot.digest,
            "rows": rows,
            "reference_checks": {"before": 16, "after": 16},
            "evidence_sha256": proofs,
        },
    )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("fleet", type=Path)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--view", choices=VIEWS, action="append")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    snapshot, hardware_digest = bind_live_observations(args.fleet, args.hardware)
    freeze(args.output / "live-inputs.json", snapshot.model_dump(mode="json"))
    source = read(args.campaign / "verified-leaderboard" / "streaming-scorecard.json")
    for view in args.view or VIEWS:
        run_view(args, view, snapshot, hardware_digest, source)


if __name__ == "__main__":
    main()
