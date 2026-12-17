"""Link sealed Protected reference outcomes to the unchanged review packet.

Run with the packet's frozen GrayBench engine and the pinned dataset cache.
Each suite directory contains setup.json, sentinels.json, controls.json, and
sealed-reference.sqlite. The task matrix contains identities and verdicts only.
"""

import argparse
from collections import Counter
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path

from graybench.campaign_sentinel import (
    SentinelPlan,
    checkpoint_report,
    make_sentinel_plan,
    phase_binding,
    prepare_sentinel,
    sentinel_host,
    verified_checkpoint_receipt,
)
from graybench.campaign_setup import CampaignSetup
from graybench.cli import _sentinel_controls
from graybench.identity import canonical, identity
from graybench.ledger import Ledger
from graybench.mixed_task_conditions import ValueCondition, task_key
from graybench.provenance import source_manifest
from graybench.qhe_population import offline_task_keys


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def verify_suite(suite, folder, cache, registered, terminal, coverage, cards):
    setup = CampaignSetup.model_validate_json((folder / "setup.json").read_bytes())
    assert setup.protocol.mixed_offline_suite == suite, f"Wrong setup suite for {suite}"
    plan = SentinelPlan.model_validate_json((folder / "sentinels.json").read_bytes())
    controls = folder / "controls.json"
    db = folder / "sealed-reference.sqlite"
    assert sha(controls) == registered["controls_sha256"], "Control bytes changed"
    assert sha(db) == terminal["sealed_ledger_sha256"], "Sealed ledger bytes changed"
    assert all(terminal[key] == value for key, value in registered.items())
    assert setup.digest == registered["setup_digest"]
    assert setup.protocol.judge_digest == registered["judge_digest"]
    assert plan.digest == registered["plan_digest"]

    tasks = setup.tasks(cache)
    binding, _ = prepare_sentinel(setup, tasks, cache)
    assert make_sentinel_plan(setup, binding, _sentinel_controls(controls), method=plan.method) == plan
    keys = offline_task_keys(suite)
    assert tuple(task_key(task) for task in tasks) == keys
    assert set(keys) == {
        key for key, row in coverage.items()
        if key.startswith(suite + "/") and row["disposition"] == "pending_independent_review"
    }
    matrix = {}
    for key, task in zip(keys, tasks, strict=True):
        row, card = coverage[key], cards[key]
        assert task.source.digest == row["source_task_digest"] == card["source_task_digest"], key
        assert task.public.digest == row["protected_public_digest"], key
        contract_digest = task.public.digest
        if isinstance(task.condition, ValueCondition):
            contract = task.revised.contract
            assert contract.model_dump(mode="json") == row["protected_value_contract"], key
            contract_digest = contract.digest
        assert contract_digest == card["public_contract_digest"], key
        assert task.digest == row["protected_task_digest"] == binding["tasks"][key], key
        assert task.condition.model_dump(mode="json") == row["condition"], key
        assert plan.judges[key] == row["judge_digest"] == card["protected_judge_digest"], key
        matrix[key] = {
            "source_task_digest": task.source.digest,
            "routed_task_digest": task.digest,
            "public_task_digest": task.public.digest,
            "public_contract_digest": contract_digest,
            "judge_digest": plan.judges[key],
            "controls": {},
        }

    run = registered["run_id"]
    with closing(Ledger(db, readonly=True)) as ledger:
        assert ledger.verify()["chain_head"] == terminal["closing_chain_head"]
        assert ledger.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
        context = ledger.context(run)
        assert setup.model_dump(mode="json") == context["setup"]
        assert plan.model_dump(mode="json") == context["sentinel_plan"]
        status = ledger.sentinel_status(run)
        assert status["before"] == terminal["state"] == "passed"
        phase = phase_binding(plan, run, "before", sentinel_host(setup.protocol, context))
        receipts = ledger.db.execute(
            "SELECT case_index,content FROM run_sentinel_receipts WHERE run_id=? "
            "AND phase='before' ORDER BY case_index", (run,),
        )
        report_rows = []
        for index, (row, case) in enumerate(zip(receipts, plan.cases, strict=True)):
            assert row["case_index"] == index
            step = verified_checkpoint_receipt(plan, phase, index, ledger.blob(row["content"]))
            outcome = step.receipt.outcome
            assert step.digest == row["content"] and outcome == case.expected, case.case_id
            checked = matrix[case.task_key]["controls"]
            assert outcome not in checked, case.case_id
            checked[outcome] = {"case_id": case.case_id, "checkpoint_digest": step.digest}
            report_rows.append((step.digest, outcome))
        assert all(set(task["controls"]) == {"pass", "fail"} for task in matrix.values())
        assert len(report_rows) == registered["planned"] == terminal["matched"] == 2 * len(keys)
        assert Counter(outcome for _, outcome in report_rows) == terminal["outcomes"]
        report = checkpoint_report(plan, phase, report_rows)
        assert report.digest == status["reports"]["before"] == terminal["report_digest"]
    return matrix


def main():
    if not __debug__:
        raise SystemExit("Run this verifier with Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("anchor", "packet", "registered", "terminal", "independent", "cache",
                 "normal", "hard", "matrix", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    anchor = read_json(args.anchor)
    registered = read_json(args.registered)
    terminal = read_json(args.terminal)
    independent = read_json(args.independent)
    assert sha(args.registered) == anchor["reference_registration_sha256"]
    assert sha(args.terminal) == independent["terminal_sha256"]
    assert registered["suites"] == anchor["registered_suites"]
    engine_digest = source_manifest()["digest"]
    for doc in (anchor, registered, terminal, independent):
        assert doc["engine_source_digest"] == engine_digest
        assert doc["publication_eligible"] is False and doc["provider_requests"] == 0
    assert independent["state"] == terminal["state"] == "reference_finished"
    assert independent["verification_candidate_executions"] == 0
    for doc in (registered, terminal, independent):
        assert set(doc["suites"]) == {"normal", "hard"}
    for name, digest in anchor["packet_file_digests"].items():
        assert sha(args.packet / name) == digest, f"Review packet bytes changed for {name}"
    coverage = read_json(args.packet / "coverage.json")["tasks"]
    inventory = read_json(args.packet / "inventory.json")["cards"]
    cards = {card["source_key"]: card for card in inventory}
    assert len(cards) == len(inventory) and cards.keys() == coverage.keys()

    matrix = {}
    summary = {}
    for suite, folder in (("normal", args.normal), ("hard", args.hard)):
        observed = terminal["suites"][suite]
        verified = independent["suites"][suite]
        assert all(verified[key] == value for key, value in observed.items())
        matrix[suite] = verify_suite(
            suite, folder, args.cache, registered["suites"][suite], observed, coverage, cards,
        )
        summary[suite] = {
            **verified,
            "paired_review_cards": len(matrix[suite]),
            "task_matrix_sha256": identity(matrix[suite]),
        }
    result = {
        **independent,
        "schema": "graybench_protected_reference_review_packet_v1",
        "review_packet_anchor_sha256": sha(args.anchor),
        "reference_registration_sha256": sha(args.registered),
        "independent_receipt_sha256": sha(args.independent),
        "review_packet_files_verified": len(anchor["packet_file_digests"]),
        "task_matrix_sha256": identity(matrix),
        "signed_approvals_at_packet_registration": anchor["signed_approvals"],
        "suites": summary,
    }
    with args.matrix.open("xb") as stream:
        stream.write(canonical(matrix))
    with args.output.open("xb") as stream:
        stream.write((json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
