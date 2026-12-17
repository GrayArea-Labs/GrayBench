"""Read-only Native correctness diagnostic for saved IBM Qwen Normal passes."""

import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
from pathlib import Path
from textwrap import indent

from graybench.identity import canonical, identity
from graybench.native_assembly import native_payload
from graybench.native_campaign import NativeCampaignSetup
from graybench.provenance import source_manifest

out, source, cache = map(Path, sys.argv[1:])
if any((out / name).exists() for name in ("calibration.json", "receipt.json")):
    raise FileExistsError("Use a new audit directory for each execution")
spec_path = out / "frozen-checks.json"
specs = json.loads(spec_path.read_bytes())
spec_digest = sha256(spec_path.read_bytes()).hexdigest()
if spec_digest not in {
    "14ad5e25960b10967890229419fc0af58fd7c539369b41aa346447edc91e6086",
    "0a9a13e467e4447efce0e76124c3f4b9e39f3efd9b6a6b11e3461bd8db51f0fd",
}:
    raise ValueError("Unrecognized frozen audit rules")
setup = NativeCampaignSetup.model_validate_json((source / "setup.json").read_bytes())
assert setup.cohort.suite == "normal"
assert (
    setup.cohort.image == "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
)
assert setup.cohort.extraction == "unique_entrypoint_fence_v7"
tasks = setup.tasks(cache)
original = setup.judge(cache, tasks)
by_number = {t.public.task_id.rsplit("/", 1)[-1]: t for t in tasks}
archive = source / "bundle/ledger.sqlite"
bundle_meta = json.loads((source / "bundle/manifest.json").read_bytes())
with archive.open("rb") as raw:
    archive_sha = file_digest(raw, "sha256").hexdigest()
assert bundle_meta["files"]["ledger.sqlite"]["sha256"] == archive_sha
query = """SELECT s.task_key, g.content, j.evidence, j.outcome, g_blob.content, j_blob.content
           FROM samples s JOIN generations g ON g.sample_id=s.id
           JOIN judgments j ON j.sample_id=s.id
           JOIN blobs g_blob ON g_blob.digest=g.content
           JOIN blobs j_blob ON j_blob.digest=j.evidence"""
with sqlite3.connect(archive.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
    saved = {row[0].rsplit("/", 1)[-1]: row[1:] for row in db.execute(query)}
assert len(saved) == 143 and sum(r[2] == "pass" for r in saved.values()) == 59
assert all(saved[n][2] == "pass" for n in specs)


def diagnostic_test(number):
    return (
        "def check(candidate):\n"
        "    def must(ok, requirement):\n"
        "        assert ok, 'documented contract: ' + requirement\n"
        + indent(specs[number]["check"], "    ")
        + "\n"
    )


def check(n, source_label, completion):
    t = by_number[n]
    payload = native_payload(t, completion, setup.protocol.extraction)
    if "code_sha256" not in payload:
        raise ValueError(f"Audit control did not extract: {n}/{source_label}")
    _, manifest = original.configuration(t)
    test = diagnostic_test(n)
    diagnostic_manifest = {
        "purpose": "saved-Qwen-original-contract-diagnostic-v1",
        "diagnostic_test_sha256": sha256(test.encode()).hexdigest(),
        "checks_sha256": spec_digest,
        "original_judge": manifest,
    }
    payload.update(test=test, exception_policy=setup.cohort.exception_policy)
    judged = original._execute(
        canonical(payload),
        identity(diagnostic_manifest),
        {
            "manifest": diagnostic_manifest,
            "code_sha256": payload["code_sha256"],
            "completion_sha256": payload["completion_sha256"],
        },
    )
    worker = judged.evidence.get("worker_result", {})
    return {
        "label": source_label,
        "outcome": judged.outcome,
        "verdict": judged.judge_digest,
        "loaded_code_sha256": judged.evidence["code_sha256"],
        "worker_result": worker,
        "diagnostic_test_sha256": diagnostic_manifest["diagnostic_test_sha256"],
        "contract_failure": judged.outcome == "fail"
        and worker.get("exception_type") == "AssertionError"
        and worker.get("detail", "").startswith("documented contract: "),
    }


def calibrate(number):
    t = by_number[number]
    yes = check(number, "canonical", t.canonical_solution)
    no = check(number, "negative", specs[number]["wrong"])
    return number, {
        "canonical": yes,
        "negative": no,
        "qualified": yes["outcome"] == "pass" and no["contract_failure"],
    }


numbers = tuple(sorted(specs, key=int))
with ThreadPoolExecutor(max_workers=3) as pool:
    calibrated = dict(pool.map(calibrate, numbers))
(out / "calibration.json").write_bytes(canonical(calibrated) + b"\n")
qualified = sum(row["qualified"] for row in calibrated.values())
print(f"Calibrated {qualified}/{len(numbers)} rule sets on authored controls.", flush=True)


def replay(number):
    t = by_number[number]
    if not calibrated[number]["qualified"]:
        return number, {"state": "uncalibrated"}
    generation, orig_verdict, orig_outcome, generation_raw, evidence_raw = saved[number]
    assert orig_outcome == "pass"
    assert sha256(generation_raw).hexdigest() == generation
    assert sha256(evidence_raw).hexdigest() == orig_verdict
    row, evidence = json.loads(generation_raw), json.loads(evidence_raw)
    assert evidence["generation_digest"] == generation
    assert row["returned_model"] == "graybench-qwen25-14b-qiskit:q4_k_m-6448d4f"
    completion = row["text"]
    payload = native_payload(t, completion, setup.protocol.extraction)
    assert evidence["judgment"]["code_sha256"] == payload["code_sha256"]
    assert evidence["judgment"]["manifest"]["task_digest"] == t.digest
    upstream = original.evaluate(t, completion)
    assert upstream.evidence["code_sha256"] == payload["code_sha256"]
    outcome = check(number, "saved-qwen", completion)
    again = check(number, "saved-qwen-repeat", completion) if outcome["contract_failure"] else None
    state = (
        "passes_checked_clause"
        if upstream.outcome == outcome["outcome"] == "pass"
        else "unresolved"
    )
    if upstream.outcome == "pass" and again and again["contract_failure"]:
        if again["worker_result"]["detail"] == outcome["worker_result"]["detail"]:
            state = "confirmed_prompt_violation"
    return number, {
        "state": state,
        "upstream_replay": upstream.outcome,
        "archived_verdict": orig_verdict,
        "generation_digest": generation,
        "task_digest": t.digest,
        "claim": specs[number]["claim"],
        "diagnostic": outcome,
        "repeat": again,
    }


with ThreadPoolExecutor(max_workers=3) as pool:
    findings = dict(pool.map(replay, numbers))
status = {
    "schema": "qwen_native_normal_contract_diagnostic_v1",
    "image": setup.cohort.image,
    "spec_sha256": spec_digest,
    "driver_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
    "engine_source_digest": source_manifest()["digest"],
    "ledger_sha256": archive_sha,
    "archived_native_passes": 59,
    "archived_roster": 143,
    "selected_task_ids": sorted(map(int, numbers)),
    "qualified_rules": qualified,
    "hosted_model_requests": 0,
    "confirmed_prompt_violations": [
        int(n) for n, row in findings.items() if row["state"] == "confirmed_prompt_violation"
    ],
    "scope": "Finite diagnostics in the Native same-process sandbox on saved passes",
    "calibration": calibrated,
    "findings": findings,
}
with (out / "receipt.json").open("xb") as handle:
    handle.write(canonical(status) + b"\n")
print({n: row["state"] for n, row in findings.items()}, flush=True)
