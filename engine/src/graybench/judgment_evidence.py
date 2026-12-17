"""Bind campaign verdicts to frozen tasks, judges and returned generation records.

These are local consistency checks. An unsigned ledger does not authenticate
its author, prove which code actually ran, or qualify an oracle for publication.
"""

import hashlib
import json
import re

from graybench.contracts import NATIVE_TIMING_POLICY, PRIVATE_HOLDOUT_TRACK
from graybench.identity import canonical, identity
from graybench.native_startup import verify_native_startup
from graybench.protected_value_contract import (
    FRESH_CANDIDATE_TIME_FLOOR_PER_CASE,
    FRESH_CASE_CONTAINERS_V3,
    FRESH_CASE_EXECUTIONS,
    HOST_MANAGED_REMOVAL,
    MAX_FRESH_TIMEOUT_SECONDS,
    SEPARATE_TIMING_CASE_EXECUTIONS,
    WORKER_NAME,
    ProtectedValueContract,
    ValueCall,
    decode_value_response,
    fresh_candidate_budgets_ns,
    retryable_startup_capture,
    validate_value,
    value_check_outcome,
    value_payload,
    verified_worker_cleanup,
)
from graybench.upstream_evidence import (
    OUTCOMES,
    count_holdout_returned_calls,
    verify_review_judgment,
)

POLICY = "cohort-bound-v1"
HEX = re.compile(r"[0-9a-f]{64}\Z")


def _digest(value):
    return type(value) is str and HEX.fullmatch(value) is not None


def completion_binding(completion):
    try:
        raw = completion.encode("utf-8")
        encoding = None
    except UnicodeEncodeError:
        raw = completion.encode("utf-8", "surrogatepass")
        encoding = "utf-8-surrogatepass"
    return {
        "completion_sha256": hashlib.sha256(raw).hexdigest(),
        **({"completion_digest_encoding": encoding} if encoding else {}),
    }


def _completion_matches(evidence, completion, *, depth=0):
    if depth > 16 or type(evidence) is not dict:
        raise ValueError("Invalid nested completion evidence")
    found = 0
    if "completion_sha256" in evidence:
        expected = completion_binding(completion)
        if any(
            evidence.get(field) != expected.get(field)
            for field in ("completion_sha256", "completion_digest_encoding")
        ):
            raise ValueError("Judged completion differs from returned generation text")
        found = 1
    for field in ("inner", "candidate_execution"):
        if field in evidence:
            found += _completion_matches(evidence[field], completion, depth=depth + 1)
    return found


def validate_fresh_case_receipts(outcome, evidence, *, completion=None):
    """Validate the actual attempted prefix and each successfully submitted value."""
    manifest = evidence.get("manifest")
    runner = manifest.get("runner") if type(manifest) is dict else None
    execution = evidence.get("candidate_execution")
    if type(runner) is not dict or runner.get("case_execution") not in FRESH_CASE_EXECUTIONS:
        if type(execution) is dict and "case_receipts" in execution:
            raise ValueError("Undeclared fresh-case receipts")
        return
    roster = manifest.get("case_call_digests")
    ids = manifest.get("case_ids")
    if (
        type(roster) is not list
        or not roster
        or any(not _digest(digest) for digest in roster)
        or len(set(roster)) != len(roster)
        or type(ids) is not list
        or len(ids) != len(roster)
    ):
        raise ValueError("Invalid fresh-case receipt roster")
    if (
        execution is None
        and outcome == "infrastructure_error"
        and evidence.get("reason") == "source_digest_mismatch"
    ):
        return
    if type(completion) is not str:
        raise ValueError("Fresh-case receipts require the frozen completion text")
    binding = completion_binding(completion)
    if (
        type(execution) is not dict
        or execution.get("manifest") != runner
        or execution.get("manifest_digest") != identity(runner)
        or any(
            bag.get(field) != binding.get(field)
            for bag in (execution, evidence)
            for field in ("completion_sha256", "completion_digest_encoding")
        )
    ):
        raise ValueError("Fresh-case receipts differ from the frozen runner or completion")
    receipts = execution.get("case_receipts")
    if type(receipts) is not list or len(receipts) > len(roster):
        raise ValueError("Invalid fresh-case receipt prefix")
    contract = ProtectedValueContract.model_validate_json(
        canonical(manifest.get("case_input_contract"))
    )
    if contract.digest != manifest.get("public_contract_digest") or contract.digest != runner.get(
        "contract_digest"
    ):
        raise ValueError("Fresh-case receipts differ from the frozen input contract")
    if any(
        type(receipt) is not dict or type(receipt.get("call")) is not dict for receipt in receipts
    ):
        raise ValueError("Fresh case receipt lacks its exact call")
    calls = tuple(ValueCall.model_validate_json(canonical(receipt["call"])) for receipt in receipts)
    prepared = value_payload(contract, completion, calls) if calls else None
    remaining_ns = None
    separate_timing = runner["case_execution"] in SEPARATE_TIMING_CASE_EXECUTIONS
    recover_startup = runner["case_execution"] == FRESH_CASE_CONTAINERS_V3
    if recover_startup and (
        type(runner.get("startup_recheck_limit")) is not int or runner["startup_recheck_limit"] != 1
    ):
        raise ValueError("Invalid fresh case startup recheck policy")
    require_worker_cleanup = "container_cleanup_policy" in runner
    if require_worker_cleanup and (
        not recover_startup or runner["container_cleanup_policy"] != HOST_MANAGED_REMOVAL
    ):
        raise ValueError("Invalid fresh case worker cleanup policy")
    if separate_timing:
        seconds = runner.get("timeout_seconds")
        if (
            type(seconds) not in {int, float}
            or not 0 < seconds <= MAX_FRESH_TIMEOUT_SECONDS
            or runner.get("candidate_time_floor_per_case_seconds")
            != FRESH_CANDIDATE_TIME_FLOOR_PER_CASE
        ):
            raise ValueError("Invalid fresh case timing budget")
        per_case_ns, remaining_ns = fresh_candidate_budgets_ns(seconds, len(roster))
    limit = runner.get("output_limit")
    if type(limit) is not int or limit <= 0:
        raise ValueError("Invalid fresh case output budget")
    total = 0
    returned_digests = []
    worker_names = set()
    stopped = None
    for expected, receipt in zip(roster, receipts, strict=False):
        if (
            stopped is not None
            or type(receipt) is not dict
            or receipt.get("call_digest") != expected
            or identity(receipt["call"]) != expected
            or type(receipt.get("capture")) is not dict
            or not _digest(receipt["capture"].get("payload_sha256"))
        ):
            raise ValueError("Fresh case receipt differs from the ordered call")
        capture = receipt["capture"]
        payload = canonical({**prepared, "calls": [receipt["call"]]})
        if hashlib.sha256(payload).hexdigest() != capture["payload_sha256"]:
            raise ValueError("Fresh case receipt differs from its prepared payload")
        if recover_startup:
            name = capture.get("worker_name")
            if type(name) is not str or WORKER_NAME.fullmatch(name) is None or name in worker_names:
                raise ValueError("Fresh case receipt lacks a distinct worker name")
            worker_names.add(name)
        if "startup_recheck" in capture:
            first = capture["startup_recheck"]
            if (
                not recover_startup
                or type(first) is not dict
                or "startup_recheck" in first
                or not retryable_startup_capture(first)
                or first.get("payload_sha256") != capture["payload_sha256"]
                or first["worker_name"] in worker_names
                or type(first.get("output_bytes")) is not int
                or not 0 <= first["output_bytes"] <= limit - total
            ):
                raise ValueError("Invalid unreleased worker startup capture")
            worker_names.add(first["worker_name"])
        count = capture.get("output_bytes", 0)
        if type(count) is not int or count < 0:
            raise ValueError("Invalid fresh case receipt output count")
        total += count
        status = receipt.get("outcome")
        if (
            require_worker_cleanup
            and status in ("returned", "candidate_error", "timeout")
            and not verified_worker_cleanup(capture)
        ):
            raise ValueError("Fresh case receipt lacks verified worker cleanup")
        if (
            recover_startup
            and (
                status in ("returned", "candidate_error", "timeout")
                or "candidate_elapsed_ns" in capture
            )
            and capture.get("payload_writer_started") is not True
        ):
            raise ValueError("Fresh worker receipt lacks its payload handoff")
        if remaining_ns is not None and (
            status != "infrastructure_error" or "candidate_elapsed_ns" in capture
        ):
            budget_ns = min(per_case_ns, remaining_ns)
            elapsed_ns = capture.get("candidate_elapsed_ns")
            if (
                type(elapsed_ns) is not int
                or not 0 <= elapsed_ns <= budget_ns
                or capture.get("worker_started") is not True
                or (status == "timeout" and elapsed_ns != budget_ns)
                or (status in ("returned", "candidate_error") and elapsed_ns >= budget_ns)
            ):
                raise ValueError("Fresh case receipt differs from the remaining candidate budget")
            remaining_ns -= elapsed_ns
        if status == "returned":
            returned_digests.append(_verify_fresh_return(receipt, count, contract.result))
        elif type(status) is str and status in {
            "candidate_error",
            "timeout",
            "infrastructure_error",
        }:
            if (
                set(receipt) != {"call", "call_digest", "outcome", "capture"}
                or type(capture.get("reason")) is not str
                or not capture["reason"]
            ):
                raise ValueError("Invalid unsuccessful fresh case receipt")
            stopped = status
        else:
            raise ValueError("Invalid fresh case receipt outcome")
    if total > limit:
        raise ValueError("Fresh case receipts exceed the frozen output budget")
    execution_outcome = execution.get("execution_outcome")
    if execution_outcome == "returned":
        cases = evidence.get("case_results")
        if (
            stopped is not None
            or len(returned_digests) != len(roster)
            or outcome not in {"pass", "fail", "infrastructure_error"}
            or type(cases) is not list
            or any(type(case) is not dict or type(case.get("passed")) is not bool for case in cases)
            or [case.get("case_id") for case in cases] != ids
            or [case.get("submitted_value_digest") for case in cases] != returned_digests
            or value_check_outcome(cases) != outcome
        ):
            raise ValueError("Fresh case receipt results differ from the declared judged roster")
    elif (
        type(execution_outcome) is not str
        or execution_outcome not in {"candidate_error", "timeout", "infrastructure_error"}
        or outcome != execution_outcome
        or (stopped is not None and stopped != execution_outcome)
        or (stopped is None and len(receipts) >= len(roster))
        or type(execution.get("reason")) is not str
    ):
        raise ValueError("Fresh case receipt prefix differs from its execution outcome")
    else:
        reason = execution["reason"]
        if stopped is not None:
            valid_stop = reason == "case_execution_stopped"
        elif reason == "aggregate_deadline_between_cases":
            valid_stop = not separate_timing and execution_outcome == "infrastructure_error"
        elif reason == "aggregate_output_limit":
            valid_stop = total == limit and execution_outcome == "candidate_error"
        elif reason in {
            "invalid_frozen_case",
            "docker_runtime_unavailable",
            "aggregate_deadline_before_runtime",
        }:
            valid_stop = not receipts and execution_outcome == "infrastructure_error"
        else:
            valid_stop = (
                not receipts
                and execution_outcome == "candidate_error"
                and reason
                in {
                    "payload_limit",
                    "TypeError",
                    "ValueError",
                    "UnicodeError",
                    "UnicodeEncodeError",
                    "UnicodeDecodeError",
                    "RecursionError",
                }
            )
        if not valid_stop:
            raise ValueError("Fresh case receipt stop reason differs from its execution prefix")


def _verify_fresh_return(receipt, count, shape):
    if set(receipt) != {"call", "call_digest", "outcome", "capture", "value", "value_digest"}:
        raise ValueError("Incomplete fresh case receipt")
    capture = receipt["capture"]
    text = capture.get("stdout_text")
    if type(text) is not str:
        raise ValueError("Fresh case receipt lacks its captured worker response")
    raw = text.encode("utf-8")
    if (
        capture.get("worker_started") is not True
        or capture.get("output_truncated") is not False
        or type(capture.get("exit_code")) is not int
        or capture["exit_code"] != 0
        or len(raw) > count
        or hashlib.sha256(raw).hexdigest() != capture.get("stdout_sha256")
        or not _digest(capture.get("stderr_sha256"))
        or identity(receipt["value"]) != receipt["value_digest"]
    ):
        raise ValueError("Invalid returned value in fresh case receipt")
    (submitted,) = decode_value_response(raw, expected_count=1)
    validate_value(submitted, shape)
    if identity(submitted) != receipt["value_digest"]:
        raise ValueError("Fresh case receipt differs from captured worker response")
    return receipt["value_digest"]


def validate_judgment_result(
    outcome, evidence, task_judge_digest, *, completion=None, require_completion=False
):
    if (
        type(outcome) is not str
        or outcome not in OUTCOMES
        or type(evidence) is not dict
        or type(evidence.get("manifest")) is not dict
        or identity(evidence["manifest"]) != task_judge_digest
    ):
        raise ValueError("Campaign judgment manifest differs from frozen task judge")
    verify_review_judgment(outcome, evidence)
    validate_fresh_case_receipts(outcome, evidence, completion=completion)
    if completion is not None:
        found = _completion_matches(evidence, completion)
        if (
            require_completion
            and outcome in {"pass", "fail", "candidate_error", "timeout"}
            and not found
        ):
            raise ValueError("Scored judgment lacks its judged completion binding")
    elif require_completion:
        raise ValueError("Missing returned completion text")
    # Native results are parsed observations, not trusted-process attestations.
    manifest = evidence["manifest"]
    if (
        manifest.get("track") == "qhe-pinned-native-v1"
        and manifest.get("timing_policy") == NATIVE_TIMING_POLICY
    ):
        ran_worker = outcome in {"pass", "fail", "timeout"} or (
            outcome == "candidate_error"
            and ("exit_code" in evidence or "worker_result" in evidence)
        )
        if ran_worker and evidence.get("native_execution_started") is not True:
            raise ValueError("Scored native verdict lacks observed native execution start")
        if outcome == "timeout" and evidence.get("reason") != "native_timeout":
            raise ValueError("Native timeout must bind the execution deadline")
        verify_native_startup(evidence, ran_worker)
    if (
        manifest.get("track") == "qhe-pinned-native-v1"
        and outcome in {"pass", "fail"}
        and "worker_result" not in evidence
    ):
        raise ValueError("Scored native verdict lacks its captured native worker result")
    if "worker_result" in evidence:
        result = evidence["worker_result"]
        if (
            type(result) is not dict
            or result.get("completed") is not True
            or result.get("status") != outcome
            or outcome not in {"pass", "fail", "candidate_error", "infrastructure_error"}
            or type(result.get("phase")) is not str
            or set(result) - {"completed", "status", "phase", "exception_type", "detail"}
        ):
            raise ValueError("Campaign outcome differs from captured native worker result")
        # The pinned worker writes this exact JSON encoding. This is consistency
        # with a parsed same-process result, not protection against its author.
        raw = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        artifact = evidence.get("result_artifact")
        expected = {
            "name": "result.json",
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "capture": "isolated-ephemeral-host-bind-v1",
        }
        if artifact != expected:
            raise ValueError("Captured native result artifact differs from worker result")
    if evidence["manifest"].get("track") == "graybench-protected-semantic-v1" and outcome in {
        "pass",
        "fail",
    }:
        cases = evidence.get("case_results")
        if (
            type(cases) is not list
            or not cases
            or any(
                type(case) is not dict
                or type(case.get("case_id")) is not str
                or not case["case_id"]
                or type(case.get("passed")) is not bool
                for case in cases
            )
        ):
            raise ValueError("Missing or invalid protected case results")
        ids = [case["case_id"] for case in cases]
        declared = evidence["manifest"].get("case_ids")
        if (
            len(set(ids)) != len(ids)
            or (declared is not None and ids != declared)
            or (require_completion and declared is None)
            or ((outcome == "pass") != all(case["passed"] for case in cases))
        ):
            raise ValueError("Protected outcome or case roster differs from declared case results")


def campaign_judgment_binding(
    protocol, task_key, generation_digest, outcome, evidence, *, completion=None
):
    """Validate a claimed binding; old undeclared bare evidence stays visibly unbound."""
    if type(evidence) is not dict or type(outcome) is not str or outcome not in OUTCOMES:
        raise ValueError("Invalid campaign judgment evidence or outcome")
    claimed = any(
        key in evidence for key in ("cohort", "generation_digest", "task_judge_digest", "judgment")
    )
    if not claimed and protocol.judgment_evidence_policy is None:
        verify_review_judgment(outcome, evidence)
        return "legacy_unbound"
    cohort = evidence.get("cohort")
    if (
        type(cohort) is not dict
        or set(cohort) != {"dataset_digest", "judge_digest", "runtime_digest", "tasks", "judges"}
        or evidence.get("generation_digest") != generation_digest
        or not _digest(generation_digest)
        or task_key not in protocol.task_keys
    ):
        raise ValueError("Campaign judgment lacks its exact generation/cohort binding")
    tasks, judges = cohort["tasks"], cohort["judges"]
    if (
        type(tasks) is not dict
        or type(judges) is not dict
        or set(tasks) != set(protocol.task_keys)
        or set(judges) != set(protocol.task_keys)
        or any(not _digest(value) for value in judges.values())
        or identity(tasks) != protocol.dataset_digest
        or identity(judges) != protocol.judge_digest
        or any(
            cohort[field] != getattr(protocol, field)
            for field in ("dataset_digest", "judge_digest", "runtime_digest")
        )
    ):
        raise ValueError("Campaign judgment cohort differs from frozen protocol")
    for record in tasks.values():
        valid = (
            type(record) is dict
            and set(record) == {"source", "revised_task"}
            and all(_digest(value) for value in record.values())
            if protocol.track == "graybench-protected-semantic-v1"
            else _digest(record)
        )
        if not valid:
            raise ValueError("Invalid campaign task identity")
    base = {"cohort", "generation_digest"}
    if set(evidence) in (base | {"error_type"}, base | {"error_type", "rejected_judgment"}):
        if (
            outcome != "infrastructure_error"
            or type(evidence["error_type"]) is not str
            or not evidence["error_type"].strip()
        ):
            raise ValueError("A host judgment exception cannot claim a candidate verdict")
        if "rejected_judgment" in evidence:
            rejected = evidence["rejected_judgment"]
            if type(rejected) is not dict or set(rejected) != {
                "outcome",
                "judge_digest",
                "evidence",
            }:
                raise ValueError("Invalid rejected-judgment diagnostic")
        return "bound"
    if (
        set(evidence) != base | {"task_judge_digest", "judgment"}
        or evidence["task_judge_digest"] != judges[task_key]
    ):
        raise ValueError("Campaign judgment differs from frozen task judge")
    validate_judgment_result(
        outcome,
        evidence["judgment"],
        judges[task_key],
        completion=completion,
        require_completion=protocol.judgment_evidence_policy is not None,
    )
    if (
        protocol.track == PRIVATE_HOLDOUT_TRACK
        and outcome in {"pass", "fail"}
        and not count_holdout_returned_calls(evidence["judgment"])
    ):
        raise ValueError("A holdout verdict requires a returned candidate call")
    return "bound"
