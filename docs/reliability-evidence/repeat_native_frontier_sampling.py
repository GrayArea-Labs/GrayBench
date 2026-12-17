"""Repeat frozen Native frontier answers on tasks flagged for checker sampling."""

import argparse
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory

from graybench.batch_journal import BatchJournal
from graybench.batch_results import completed_batch_import
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.ledger import Ledger
from graybench.native_assembly import native_payload
from graybench.native_campaign import NativeCampaignSetup
from graybench.native_cohort import freeze_native_cohort, task_key
from graybench.native_judge import NativeJudge
from graybench.provenance import source_manifest
from graybench.reference_scan import reference_evidence_lock
from graybench.saved_answer_judging import ExternalAnswerPlan

SOURCE = "2da1f6872988daf2560815361d5455cbd2f1b8a9da22278c00724190d9f60210"
IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
EXTRACTION = "unique_entrypoint_fence_v7"
EXCEPTION = "test_exception_is_failure_v1"
ROUNDS = 10
WORKERS = 4
RUNS = ("astra-normal", "fable-normal", "astra-hard", "fable-hard", "carbon-hard")
SCORABLE = {"pass", "fail", "candidate_error", "timeout"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write(path, record):
    with TemporaryDirectory(dir=path.parent, prefix=f".{path.stem}-") as temp:
        staged = Path(temp) / path.name
        with staged.open("xb") as stream:
            stream.write(canonical(record))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(staged, path)


def read_batch(root, name, pin, tasks):
    bundle = root / name
    manifest = bundle / "manifest.json"
    require(sha(manifest) == pin["manifest_sha256"], f"Changed archive manifest for {name}")
    archive = read(manifest)
    for file, record in archive["files"].items():
        require(file in {"ledger.sqlite", "judgments.jsonl", "summaries.jsonl"}, "Unexpected file")
        path = bundle / file
        require(
            path.stat().st_size == record["bytes"] and sha(path) == record["sha256"],
            "Changed archive member",
        )
    setup = NativeCampaignSetup.model_validate_json((bundle / "setup.json").read_bytes())
    for key, task in tasks.items():
        require(setup.cohort.task_digests[key] == task.digest, f"Archived task differs for {key}")
    for field, value in {
        "image": IMAGE,
        "extraction": EXTRACTION,
        "namespace_policy": "shared_globals_v1",
        "exception_policy": EXCEPTION,
    }.items():
        require(
            getattr(setup.cohort, field) == value, f"Archived condition differs for {name}: {field}"
        )
    run = pin["run_id"]
    cases = {}
    with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        verified = ledger.verify()
        require(
            verified["chain_head"]
            == pin["ledger_chain_head"]
            == archive["ledger_integrity"]["chain_head"],
            f"Changed ledger chain for {name}",
        )
        journal = BatchJournal(ledger)
        registration = journal._registration(run)
        require(
            registration.protocol.evaluation.digest == setup.protocol.digest,
            f"Changed batch setup for {name}",
        )
        imported = completed_batch_import(
            registration,
            (journal.results(run, shard.index) for shard in registration.roster.shards),
        )
        recorded = ledger.db.execute(
            "SELECT content FROM batch_result_imports WHERE run_id=?", (run,)
        ).fetchone()
        require(
            imported.digest == recorded["content"] == pin["import_digest"],
            f"Changed batch import for {name}",
        )
        results = {
            row["item_key"]: (row["outcome"], row["content"])
            for row in ledger.db.execute(
                "SELECT item_key,outcome,content FROM batch_judgment_steps "
                "WHERE run_id=? AND stage='recorded'",
                (run,),
            )
        }
        require(len(results) == 143, f"Incomplete archived judgments for {name}")
        for shard in imported.shards:
            for row in shard.items:
                item, generation = row.item, row.generation
                key = item.task_key
                if key not in tasks:
                    continue
                require(
                    key not in cases and item.replicate == 0 and generation is not None,
                    f"Invalid saved answer for {name}/{key}",
                )
                outcome, judgment = results[item.key]
                cases[key] = (
                    generation.text,
                    {
                        "archived_outcome": outcome,
                        "archived_judgment": judgment,
                        "generation_digest": generation.digest,
                        "request_digest": item.request_digest,
                    },
                )
    return cases, dict(Counter(outcome for outcome, _ in results.values()))


def read_carbon(root, pin, tasks):
    root = root / "carbon-hard"
    export, plan_file, verdicts = (
        root / name for name in ("export.json", "plan.json", "verdicts.jsonl")
    )
    require(sha(export) == pin["export_sha256"], "Changed Carbon export")
    require(sha(plan_file) == pin["plan_digest"], "Changed Carbon plan")
    require(sha(verdicts) == pin["evidence_sha256"], "Changed Carbon archived evidence")
    plan = ExternalAnswerPlan.model_validate_json(plan_file.read_bytes())
    require(
        plan.digest == pin["plan_digest"]
        and plan.export_sha256 == pin["export_sha256"]
        and len(plan.slots) == 143,
        "Carbon plan differs from its receipt",
    )
    inputs = {row["task_key"]: row for row in read(export)["tasks"]}
    results = {}
    for line in verdicts.read_bytes().splitlines():
        event = json.loads(line)["event"]
        if event["kind"] == "result":
            require(event["task_key"] not in results, "Duplicate Carbon outcome")
            results[event["task_key"]] = event
    require(len(inputs) == len(results) == 143, "Incomplete Carbon source")
    cases = {}
    for slot in plan.slots:
        key = slot.task_key
        if key not in tasks:
            continue
        (answer,) = inputs[key]["completions"]
        require(
            inputs[key]["task_prompt"] == tasks[key].public.prompt,
            f"Different Carbon prompt for {key}",
        )
        result = results[slot.sample_id]
        payload = native_payload(tasks[key], answer, EXTRACTION)
        require(
            payload["completion_sha256"]
            == slot.completion_sha256
            == result["evidence"]["completion_sha256"],
            f"Changed Carbon answer for {key}",
        )
        require(
            payload.get("code_sha256") == result["evidence"]["judgment"].get("code_sha256"),
            f"Changed Carbon program for {key}",
        )
        cases[key] = (
            answer,
            {
                "archived_outcome": result["outcome"],
                "archived_judgment": result["judge_digest"],
                "sample_id": slot.sample_id,
            },
        )
    return cases, dict(Counter(result["outcome"] for result in results.values()))


def prepare(root, cache):
    require(source_manifest()["digest"] == SOURCE, "Unexpected analysis engine")
    pins = read(root / "source-pins.json")
    sampling = root / "sampling-inventory.json"
    require(sha(sampling) == pins["sampling_inventory_sha256"], "Sampling inventory differs")
    inventory = read(sampling)
    cohorts = {}
    tasks = {}
    text = {}
    cases = {}
    counts = {}
    for suite in ("normal", "hard"):
        flagged = set(inventory["suites"][suite]["flagged_tasks"]["checker_indicators"])
        dataset = load_suite(suite, cache)
        selected = tuple(task for task in dataset if task.public.task_id in flagged)
        require(
            len(selected) == len(flagged) == 21, f"Unexpected checker screening roster for {suite}"
        )
        tasks[suite] = {task_key(task): task for task in selected}
        cohorts[suite] = freeze_native_cohort(
            selected,
            cache=cache,
            suite=suite,
            population="custom_development",
            image=IMAGE,
            extraction=EXTRACTION,
            exception_policy=EXCEPTION,
            label="Native saved frontier answer repeatability",
            excluded={
                task_key(task): "Outside static checker sampling screen"
                for task in dataset
                if task.public.task_id not in flagged
            },
        )
        for key, task in tasks[suite].items():
            case = f"reference/{key}"
            text[case] = task.canonical_solution
            cases[case] = {"suite": suite, "task_key": key, "archived_outcome": "pass"}
    for run in RUNS:
        suite = run.rsplit("-", 1)[1]
        loader = read_carbon if run == "carbon-hard" else read_batch
        if run == "carbon-hard":
            selected, counts[run] = loader(root, pins["runs"][run], tasks[suite])
        else:
            selected, counts[run] = loader(root, run, pins["runs"][run], tasks[suite])
        require(selected.keys() == tasks[suite].keys(), f"Incomplete saved-answer roster for {run}")
        require(counts[run] == pins["original_outcomes"][run], f"Archived counts differ for {run}")
        for key, (answer, binding) in selected.items():
            case = f"{run}/{key}"
            text[case] = answer
            cases[case] = {"suite": suite, "task_key": key, **binding}
    for case, row in cases.items():
        task = tasks[row["suite"]][row["task_key"]]
        payload = native_payload(task, text[case], EXTRACTION)
        for field in ("completion_sha256", "code_sha256", "extraction_method"):
            row[field] = payload.get(field)
    require(len(cases) == 147 and len(text) == 147, "Unexpected replay population")
    plan = {
        "schema": "graybench_native_frontier_checker_repeatability_v1",
        "engine_source_digest": SOURCE,
        "image": IMAGE,
        "source_pins_sha256": sha(root / "source-pins.json"),
        "sampling_inventory_sha256": sha(sampling),
        "cohorts": {suite: cohort.model_dump(mode="json") for suite, cohort in cohorts.items()},
        "rounds": ROUNDS,
        "workers": WORKERS,
        "archive_outcomes": counts,
        "cases": cases,
        "reference_judgments": 84,
        "saved_answer_judgments": 1050,
        "provider_requests": 0,
        "publication_eligible": False,
    }
    return plan, text, tasks, cohorts


def schedule(plan):
    references = sorted(key for key in plan["cases"] if key.startswith("reference/"))
    candidates = sorted(
        plan["cases"].keys() - set(references),
        key=lambda key: (plan["cases"][key]["task_key"], key),
    )
    yield "opening", references
    for round_number in range(1, ROUNDS + 1):
        offset = (round_number - 1) % len(candidates)
        yield f"round-{round_number:02d}", candidates[offset:] + candidates[:offset]
    yield "closing", list(reversed(references))


def verifier(plan, text, directory, plan_sha):
    manifest_pins = {}
    grouped = {case: Counter() for case in plan["cases"]}
    rounds = {}
    ref_nonpass = []
    files = {}
    for stage, expected in schedule(plan):
        path = directory / f"{stage}.json"
        record = read(path)
        require(
            record["plan_sha256"] == plan_sha and record["stage"] == stage,
            f"Wrong phase binding for {stage}",
        )
        require(
            [result["case"] for result in record["results"]] == expected,
            f"Wrong result roster for {stage}",
        )
        files[path.name] = sha(path)
        changes = Counter()
        for result in record["results"]:
            key = result["case"]
            case = plan["cases"][key]
            outcome = result["outcome"]
            evidence = result["evidence"]
            validate_judgment_result(
                outcome,
                evidence,
                result["judge_digest"],
                completion=text[key],
                require_completion=True,
            )
            manifest = evidence["manifest"]
            cohort = plan["cohorts"][case["suite"]]
            require(
                manifest["cohort_digest"] == identity(cohort)
                and manifest["task_key"] == case["task_key"]
                and manifest["task_digest"] == cohort["task_digests"][case["task_key"]],
                f"Different judging task for {key}",
            )
            require(
                manifest["image"] == IMAGE
                and manifest["extraction"] == EXTRACTION
                and manifest["exception_policy"] == EXCEPTION,
                f"Different judging conditions for {key}",
            )
            require(
                all(
                    evidence.get(field) == case[field]
                    for field in ("code_sha256", "completion_sha256", "extraction_method")
                ),
                f"Frozen answer extraction changed for {key}",
            )
            prior = manifest_pins.setdefault(case["task_key"], result["judge_digest"])
            require(prior == result["judge_digest"], f"Judge manifest changed for {key}")
            grouped[key][outcome] += 1
            if key.startswith("reference/"):
                if outcome != "pass":
                    ref_nonpass.append(
                        {"stage": stage, "task_key": case["task_key"], "outcome": outcome}
                    )
            else:
                run = key.split("/", 1)[0]
                changes[run] += int(outcome == "pass") - int(case["archived_outcome"] == "pass")
        if stage.startswith("round-"):
            rounds[stage] = dict(changes)
    variable = {
        key: dict(counts)
        for key, counts in grouped.items()
        if not key.startswith("reference/") and (len(counts) > 1 or set(counts) - SCORABLE)
    }
    pass_delta = {
        name: {
            "min": min(r[name] for r in rounds.values()),
            "max": max(r[name] for r in rounds.values()),
        }
        for name in RUNS
    }
    archived_disagreements = {
        key: {"archived": plan["cases"][key]["archived_outcome"], "observed": dict(counts)}
        for key, counts in grouped.items()
        if not key.startswith("reference/")
        and set(counts) != {plan["cases"][key]["archived_outcome"]}
    }
    return {
        "schema": "graybench_native_frontier_checker_repeatability_receipt_v1",
        "plan_sha256": plan_sha,
        "phase_sha256": files,
        "unique_saved_answers": 105,
        "saved_answer_judgments": 1050,
        "reference_judgments": 84,
        "reference_nonpasses": ref_nonpass,
        "variable_or_unscorable": variable,
        "archived_disagreements": archived_disagreements,
        "pass_count_delta_by_round": rounds,
        "pass_count_delta_range": pass_delta,
        "outcome_counts": {
            name: dict(
                sum(
                    (counts for key, counts in grouped.items() if key.startswith(f"{name}/")),
                    Counter(),
                )
            )
            for name in RUNS
        },
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "run", "verify"))
    parser.add_argument("inputs", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    plan, text, tasks, cohorts = prepare(args.inputs, args.cache)
    plan_path = args.output / "plan.json"
    if args.mode == "prepare":
        write(plan_path, plan)
        print(sha(plan_path))
        return
    require(
        sha(plan_path) == args.plan_sha256 and plan_path.read_bytes() == canonical(plan),
        "Frozen replay plan differs",
    )
    if args.mode == "run":
        judges = {
            suite: NativeJudge(cohort, tuple(tasks[suite].values()), cache=args.cache)
            for suite, cohort in cohorts.items()
        }

        def evaluate(case):
            row = plan["cases"][case]
            result = judges[row["suite"]].evaluate(tasks[row["suite"]][row["task_key"]], text[case])
            return {
                "case": case,
                "outcome": result.outcome,
                "judge_digest": result.judge_digest,
                "evidence": result.evidence,
            }

        with (
            reference_evidence_lock(
                plan_path, busy_message="A replay worker already holds this plan"
            ),
            ThreadPoolExecutor(max_workers=WORKERS) as pool,
        ):
            for stage, keys in schedule(plan):
                path = args.output / f"{stage}.json"
                if path.exists():
                    prior = read(path)
                    require(
                        prior["plan_sha256"] == args.plan_sha256
                        and [row["case"] for row in prior["results"]] == keys,
                        f"Existing stage differs from plan: {stage}",
                    )
                    continue
                record = {
                    "plan_sha256": args.plan_sha256,
                    "stage": stage,
                    "results": list(pool.map(evaluate, keys)),
                }
                write(path, record)
                print(f"{stage}: {len(keys)}", flush=True)
    print(canonical(verifier(plan, text, args.output, args.plan_sha256)).decode(), flush=True)


if __name__ == "__main__":
    main()
