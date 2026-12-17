"""Audit the one published Hard task shared by the remaining Gemini disagreements."""

import argparse
import ast
import json
import re
from collections import Counter
from hashlib import sha1, sha256
from pathlib import Path

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.native_assembly import native_payload
from graybench.native_cohort import freeze_native_cohort
from graybench.native_judge import NativeJudge
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases

RELEASE = "1c4a349094524b15e99171fa57c10a05d09e3f71"
CONTENT_SHA = "29623997a1cee388c00242ff7f2123766ea9aa638880292e948d5a4e9639d8cd"
CONTENT_OBJECT = "14b7cc0de5cec36d56d47406709e8e0defadac40"
DATASET_SHA = "d6bacd0504e3bcc46384bcfa111dd72fb28e151ad0e22a56cb0f03285dc42bd5"
DATASET_OBJECT = "84f680849732f8e7f7792894cd0555be519e8db8"
IMAGE = "sha256:8e3bfa0b5439b4eb4169234b98991df6c1ffdc8a57738976a1b7bc85e000d339"
TASK = "qiskitHumanEval/125"
EXTRACTION = "unique_entrypoint_fence_v4"
EXCEPTIONS = "test_exception_is_failure_v1"
MISSING_NAME = re.compile(r"""name ['"]circ_to_gate['"] is not defined""")


def public_git_blob(path, expected, object_id):
    raw = path.read_bytes()
    prefix = f"blob {len(raw)}\0".encode()
    if sha256(raw).hexdigest() != expected or sha1(prefix + raw).hexdigest() != object_id:
        raise ValueError(f"Public release bytes differ: {path.name}")
    return json.loads(raw)


def defines_entry(code, entry):
    try:
        module = ast.parse(code)
    except SyntaxError:
        return False
    return any(isinstance(node, ast.FunctionDef) and node.name == entry for node in module.body)


def freeze(cache, content_path, dataset_path):
    content = public_git_blob(content_path, CONTENT_SHA, CONTENT_OBJECT)
    dataset = public_git_blob(dataset_path, DATASET_SHA, DATASET_OBJECT)
    item = next(row for row in dataset if row["task_id"] == TASK)
    exported = content["tasks"][TASK]
    if exported["prompt"] != item["prompt"]:
        raise ValueError("Published dataset and problem content prompts differ")
    entry = item["entry_point"]
    if entry != "circ_to_gate":
        raise ValueError("Released entry point differs")
    (pinned,) = (task for task in load_suite("hard", cache) if task.public.task_id == TASK)
    cohort = freeze_native_cohort(
        (pinned,),
        cache=cache,
        suite="hard",
        population="custom_development",
        image=IMAGE,
        extraction=EXTRACTION,
        exception_policy=EXCEPTIONS,
        label="Quantum Leap Hard Task 125 across published model answers",
        excluded={
            f"hard/qiskitHumanEval/{number}": "out_of_scope_development"
            for number in range(151)
            if number != 125
        },
    )
    public = pinned.public.model_copy(update={"prompt": item["prompt"], "entry_point": entry})
    exact = pinned.model_copy(update={"public": public, "upstream_test": item["test"]})
    records, payloads = {}, {}

    def add(key, answer, **record):
        wire = native_payload(exact, answer, EXTRACTION)
        wire["exception_policy"] = EXCEPTIONS
        encoded = canonical(wire)
        records[key] = {
            **record,
            "completion_sha256": wire["completion_sha256"],
            "extracted_code_sha256": wire.get("code_sha256"),
            "payload_sha256": sha256(encoded).hexdigest(),
            "published_code_has_top_level_entry": defines_entry(answer, entry),
            "extraction_rejected": "extraction_error" in wire,
        }
        payloads[key] = (encoded, records[key]["extraction_rejected"])

    add("opening/reference", exported["canonical_solution"], authored_expected="pass")
    add(
        "opening/invalid-value",
        "def circ_to_gate(circ):\n    return 17\n",
        authored_expected="fail",
    )
    for index, (name, rows) in enumerate(sorted(content["models"].items())):
        cases = rows[TASK]
        if len(cases) != 5 or len(rows) != 151:
            raise ValueError(f"Published roster or sample count differs for {name}")
        for sample, row in enumerate(cases):
            answer = row["code"]
            if not isinstance(answer, str) or type(row["passed"]) is not bool:
                raise ValueError("Published sample schema differs")
            add(
                f"published/{index:02d}/{sample}",
                answer,
                model=name,
                sample=sample,
                published_pass=row["passed"],
                published_missing_name=bool(MISSING_NAME.search(str(row["logs"]))),
            )
    plan = {
        "schema": "graybench_quantum_leap_hard_task125_audit_v1",
        "paper_release": RELEASE,
        "published_answer_archive_object": CONTENT_OBJECT,
        "published_dataset_object": DATASET_OBJECT,
        "published_test_sha256": sha256(item["test"].encode()).hexdigest(),
        "cohort_digest": cohort.digest,
        "engine_source_digest": source_manifest()["digest"],
        "image": IMAGE,
        "extraction": EXTRACTION,
        "exception_policy": EXCEPTIONS,
        "namespace_policy": "shared_globals_v1",
        "cases": records,
        "provider_requests": 0,
    }
    if len(records) != 77:
        raise ValueError("Expected two authored controls plus 75 published answers")
    return plan, cohort, pinned, payloads


def execute(plan, cohort, task, payloads, cache, output):
    judge = NativeJudge(cohort, (task,), cache=cache)
    items = [(key, identity(row), key) for key, row in plan["cases"].items()]
    verified_opening = True

    def evaluate(key):
        nonlocal verified_opening
        row = plan["cases"][key]
        if key.startswith("published/") and not verified_opening:
            raise ValueError("The authored reference or negative control failed")
        wire, rejected = payloads[key]
        registration = {"condition": key, "image": IMAGE, "payload_sha256": row["payload_sha256"]}
        arm = identity(registration)
        if rejected:
            from graybench.judge import Judgment

            return Judgment(
                "candidate_error",
                arm,
                {"replay": registration, "reason": "fixed_extraction_rejection"},
            )
        result = judge._execute(wire, arm, {"replay": registration})
        if "authored_expected" in row:
            verified_opening = verified_opening and result.outcome == row["authored_expected"]
        return result

    run_evidence_cases(
        items,
        evaluate,
        output,
        purpose="Released Hard Task 125 same-answer sandbox audit",
        expected_source_digest=plan["engine_source_digest"],
        selection={"plan_sha256": sha256(canonical(plan)).hexdigest()},
    )


def verify(plan, path):
    observed = {}

    def check(event):
        if event["kind"] == "header":
            assert event["source"]["digest"] == plan["engine_source_digest"]
            assert event["selection"] == {"plan_sha256": sha256(canonical(plan)).hexdigest()}
            assert event["tasks"] == {key: identity(row) for key, row in plan["cases"].items()}
        if event["kind"] != "result":
            return
        key = event["task_key"]
        row = plan["cases"][key]
        evidence = event["evidence"]
        expected = {"condition": key, "image": IMAGE, "payload_sha256": row["payload_sha256"]}
        assert evidence["replay"] == expected and event["judge_digest"] == identity(expected)
        outcome = event["outcome"]
        if row["extraction_rejected"]:
            assert (
                outcome == "candidate_error"
                and evidence.get("reason") == "fixed_extraction_rejection"
            )
        else:
            worker = evidence.get("worker_result")
            if worker:
                assert worker["status"] == outcome and worker["completed"] is True
            else:
                assert outcome in {"infrastructure_error", "timeout", "candidate_error"}
        observed[key] = outcome

    journal = inspect_reference_scan(path, check_event=check)
    assert journal["complete"] and observed.keys() == plan["cases"].keys()
    assert observed["opening/reference"] == "pass" and observed["opening/invalid-value"] == "fail"
    models = {}
    totals = Counter()
    for key, row in plan["cases"].items():
        if "model" not in row:
            continue
        counts = models.setdefault(row["model"], Counter())
        counts["answers"] += 1
        counts["published_passes"] += row["published_pass"]
        counts["published_missing_name"] += row["published_missing_name"]
        counts["missing_name_with_top_level_entry"] += (
            row["published_missing_name"] and row["published_code_has_top_level_entry"]
        )
        counts["replay_" + observed[key]] += 1
        counts["replay_pass_among_missing_names"] += (
            row["published_missing_name"] and observed[key] == "pass"
        )
    for group in models.values():
        totals.update(group)
    return {
        "schema": "graybench_quantum_leap_hard_task125_audit_receipt_v1",
        "paper_release": RELEASE,
        "source_digest": plan["engine_source_digest"],
        "image": IMAGE,
        "published_test_sha256": plan["published_test_sha256"],
        "answer_archive_git_object": CONTENT_OBJECT,
        "dataset_git_object": DATASET_OBJECT,
        "plan_sha256": sha256(canonical(plan)).hexdigest(),
        "evidence_sha256": journal["file_sha256"],
        "evidence_chain_head": journal["chain_head"],
        "opening_controls": {k: v for k, v in observed.items() if k.startswith("opening/")},
        "models": models,
        "totals": totals,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("freeze", "run", "verify"))
    for field in ("cache", "content", "dataset", "plan", "log", "report"):
        p.add_argument(field, type=Path)
    a = p.parse_args()
    plan, cohort, task, payloads = freeze(a.cache, a.content, a.dataset)
    raw = canonical(plan)
    if a.mode == "freeze":
        with a.plan.open("xb") as out:
            out.write(raw)
        print("Frozen 75 archived answers and two sentinels", sha256(raw).hexdigest())
        return
    if a.plan.read_bytes() != raw:
        raise ValueError("The scoped published replay plan changed")
    if a.mode == "run":
        execute(plan, cohort, task, payloads, a.cache, a.log)
    report = verify(plan, a.log)
    with a.report.open("xb") as out:
        out.write(canonical(report))
    print(json.dumps(report["totals"], sort_keys=True))


if __name__ == "__main__":
    main()
