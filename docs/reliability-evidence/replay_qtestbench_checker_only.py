"""Check whether archived QTestBench modules need the Normal preamble in their globals."""

import ast
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path

from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases

PURPOSE = "QTestBench Normal checker-only public preamble diagnostic"
MAX_EVENT_BYTES = 4 * 1024 * 1024


def imported_statements(source):
    return {
        ast.dump(item)
        for item in ast.parse(source).body
        if isinstance(item, (ast.Import, ast.ImportFrom))
    }


def write(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value))


def setup(folder, cache):
    recovered, prior_plan, judge = run_path(str(folder / "replay-qtestbench.py"))["inputs"](
        folder, cache
    )
    source_plan = (folder / "plan.json").read_bytes()
    assert source_plan == canonical(prior_plan)
    audit_path = folder / "assembly-preamble-audit.json"
    audit = json.loads(audit_path.read_bytes())
    assert audit["plan_sha256"] == sha256(source_plan).hexdigest()
    rows = {}
    for key, (binding, _, answer, payload, manifest) in recovered.items():
        if (
            binding["arm"] != "graybench_native"
            or payload.get("extraction_error")
            or payload["extraction_method"] != "raw"
        ):
            continue
        prefix = payload["public_prefix"]
        reference = binding["answer_id"] == "reference"
        if not reference and not imported_statements(prefix) - imported_statements(answer):
            continue
        checker_payload = {
            **payload,
            "public_prefix": "",
            "test_prefix": prefix,
            "namespace_policy": "separate_globals_v1",
        }
        checker_manifest = {
            **manifest,
            "namespace_policy": "separate_globals_v1",
            "diagnostic": "public_preamble_only_in_checker_globals",
        }
        planned = {
            "reference": reference,
            "task_key": binding["task_key"],
            "answer_id": binding["answer_id"],
            "archived_oracle_label": binding["oracle_label"],
            "completion_sha256": binding["completion_sha256"],
            "native_arm_payload_sha256": binding["payload_sha256"],
            "checker_only_payload_sha256": identity(checker_payload),
            "checker_only_judge_digest": identity(checker_manifest),
        }
        rows[key] = (planned, answer, checker_payload, checker_manifest)
    records = {key: info[0] for key, info in rows.items()}
    expected_answers = audit["counts"]["archived_answers"][
        "preamble_import_statement_absent_at_source_top_level"
    ]
    assert sum(not row["reference"] for row in records.values()) == expected_answers == 18
    assert sum(row["reference"] for row in records.values()) == 10
    registration = {
        "purpose": PURPOSE,
        "input_plan_sha256": sha256(source_plan).hexdigest(),
        "assembly_evidence_sha256": sha256(audit_path.read_bytes()).hexdigest(),
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "engine_source": source_manifest()["digest"],
        "evaluator_image": prior_plan["sandbox_image"],
        "record_count": 28,
        "provider_requests": 0,
        "publication_eligible": False,
        "records": records,
    }
    return rows, registration, judge


def evaluate(judge, row):
    frozen, _, payload, manifest = row
    return judge._execute(
        canonical(payload),
        frozen["checker_only_judge_digest"],
        {
            "manifest": manifest,
            "completion_sha256": frozen["completion_sha256"],
            "code_sha256": payload["code_sha256"],
            "extraction_method": payload["extraction_method"],
        },
    )


def verify(rows, registration, tape):
    selection = {"plan_digest": identity(registration)}
    schedule = {key: identity(row[0]) for key, row in rows.items()}
    outcomes = {}

    def observe(event):
        if event["kind"] == "header":
            assert event["purpose"] == PURPOSE and event["selection"] == selection
            assert event["tasks"] == schedule and event["source"] == source_manifest()
        elif event["kind"] == "result":
            key = event["task_key"]
            declared, answer, _, manifest = rows[key]
            evidence = event["evidence"]
            assert event["judge_digest"] == declared["checker_only_judge_digest"]
            assert evidence["manifest"] == manifest
            assert evidence["native_payload_sha256"] == declared["checker_only_payload_sha256"]
            validate_judgment_result(
                event["outcome"],
                evidence,
                event["judge_digest"],
                completion=answer,
                require_completion=True,
            )
            status = evidence.get("worker_result", {})
            outcomes[key] = {
                "outcome": event["outcome"],
                "phase": status.get("phase"),
                "exception_type": status.get("exception_type"),
            }

    scan = inspect_reference_scan(tape, check_event=observe, max_event_bytes=MAX_EVENT_BYTES)
    assert scan["complete"] and tuple(outcomes) == tuple(rows)
    references = Counter(
        row["outcome"] for key, row in outcomes.items() if rows[key][0]["reference"]
    )
    answers = Counter(
        row["outcome"] for key, row in outcomes.items() if not rows[key][0]["reference"]
    )
    state = (
        "verified"
        if references == {"pass": 10}
        and (set(answers) <= {"pass", "fail", "candidate_error", "timeout"})
        else "held"
    )
    return {
        "state": state,
        "publication_eligible": False,
        "provider_requests": 0,
        "plan_digest": identity(registration),
        "evidence_sha256": scan["file_sha256"],
        "reference_outcomes": references,
        "answer_outcomes": answers,
        "per_case": outcomes,
    }


def main():
    mode, folder, cache = sys.argv[1:]
    folder, cache = Path(folder), Path(cache)
    rows, registration, judge = setup(folder, cache)
    output = folder / "checker-only-plan.json"
    tape = folder / "checker-only-evidence.jsonl"
    if mode == "plan":
        write(output, registration)
        return
    assert output.read_bytes() == canonical(registration)
    if mode == "run":
        run_evidence_cases(
            [(key, identity(row[0]), row) for key, row in rows.items()],
            lambda row: evaluate(judge, row),
            tape,
            purpose=PURPOSE,
            selection={"plan_digest": identity(registration)},
            expected_source_digest=registration["engine_source"],
            max_event_bytes=MAX_EVENT_BYTES,
        )
        return
    assert mode == "verify"
    write(folder / "checker-only-receipt.json", verify(rows, registration, tape))


if __name__ == "__main__":
    main()
