"""Verify sealed streamed campaigns and export response telemetry for the leaderboard."""

import argparse
import csv
import json
import statistics
import tarfile
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import file_digest
from hashlib import sha256 as hash_bytes
from pathlib import Path

from graybench.circuit_artifact_revisions import CONTRACTS, GRAPH_CONTRACT
from graybench.condition_evidence import replay_returned_answer
from graybench.identity import identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.ledger import Ledger
from graybench.ledger_bundle import verify_ledger_bundle
from graybench.matrix_semantics import GATE_CHECK, GATE_CONTRACT
from graybench.providers import adapter
from graybench.qhe_population import extended_score
from graybench.trusted_sampling_revisions import CONTRACTS as SAMPLING_CONTRACTS
from graybench.trusted_sampling_revisions import (
    GRAPH_CONTRACT as SAMPLING_GRAPH_CONTRACT,
)

ATTEMPTS_SQL = """
SELECT s.run_id,s.task_key,s.replicate,a.ordinal,a.started_at,d.finished_at,d.kind,d.http_status,
       a.request,d.evidence,g.content AS generation,j.outcome,j.evidence AS judgment
FROM attempts a JOIN samples s ON s.id=a.sample_id
LEFT JOIN deliveries d ON d.attempt_id=a.id
LEFT JOIN generations g ON g.attempt_id=a.id
LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? AND g.content IS NOT NULL
WHERE s.run_id=? ORDER BY s.task_key,s.replicate,a.ordinal
"""
TIMINGS = (
    "headers_ms",
    "first_body_chunk_ms",
    "first_text_ms",
    "last_text_ms",
    "visible_text_span_ms",
    "terminal_ms",
    "total_ms",
)
RATES = (
    "output_tokens_per_second_end_to_end",
    "ollama_decode_tokens_per_second",
    "llama_cpp_decode_tokens_per_second",
)
TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "reported_cache_read_input_tokens",
    "reported_cache_creation_input_tokens",
    "reported_reasoning_tokens",
    "reported_total_tokens",
)
PRE_DISPATCH = "initial_control_infrastructure_error_before_dispatch"
REFERENCE_RUNTIME = (
    "initial_reference_timeout_or_infrastructure_failure_before_dispatch"
)
LOCAL_RUNTIME = "unfinished_local_llm_or_judge_runtime_failure"
RASTER_FAILURE = "WireError: Unsupported graph object: memoryview"
EXCEPTION_FAILURE = (
    "WireError: Exception metadata or class requires a further graph capability"
)
GATE_CODEC_FAILURE = (
    "WireError: Extra or missing instruction fields require another codec"
)
GATE_REVIEW_FILE = "gate-action-saved-answer-review.json"


def sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def save_json(path, data):
    path.with_suffix(path.suffix + ".tmp").write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    path.with_suffix(path.suffix + ".tmp").replace(path)


def milliseconds(value):
    return value / 1_000_000 if type(value) is int else None


def rate(count, duration_ns):
    return (
        count * 1_000_000_000 / duration_ns
        if (type(count) is int and type(duration_ns) is int and duration_ns > 0)
        else None
    )


def timing_statistics(rows):
    result = {}
    for field in (*TIMINGS, *RATES):
        values = [row[field] for row in rows if row.get(field) is not None]
        result[field] = {
            "available": len(values),
            "median": statistics.median(values) if values else None,
            "p95": statistics.quantiles(values, n=20, method="inclusive")[18]
            if len(values) > 1
            else None,
        }
    return result


def export_attempt(ledger, protocol, provider, row, model, view, pause_windows):
    evidence = ledger.blob(row["evidence"]) if row["evidence"] else {}
    capture = evidence.get("stream_capture") or {}
    chunks = capture.get("chunks") or []
    request = ledger.blob(row["request"])
    body = request.get("body", {})
    if body.get("stream") is not True or body.get("tools"):
        raise ValueError(
            "A benchmark request differed from the frozen tool-free streaming route"
        )
    export = {
        "model": model,
        "provider_route": provider.name,
        "view": view,
        "run_id": row["run_id"],
        "task_key": row["task_key"],
        "replicate": row["replicate"],
        "attempt": row["ordinal"],
        "attempt_started_at_utc": row["started_at"],
        "attempt_finished_at_utc": row["finished_at"],
        "http_status": row["http_status"],
        "delivery": row["kind"] or "unresolved",
        "outcome": row["outcome"],
        "request_digest": row["request"],
        "response_evidence_digest": row["evidence"],
        "generation_digest": row["generation"],
        "judgment_digest": row["judgment"],
        "tools_available": False,
        "wire_bytes": evidence.get("wire_bytes"),
        "decoded_bytes": evidence.get("response_bytes"),
        "request_dispatched_at_utc": capture.get("started_at_utc"),
        "first_body_chunk_ms": milliseconds(chunks[0][1]) if chunks else None,
        "timing_eligible": False,
    }
    if row["generation"] is None:
        export["error_type"] = evidence.get("error_type")
        return export
    generation, raw = replay_returned_answer(ledger, row, protocol, provider)
    if raw is None:
        raise ValueError("The returned generation lacks verifiable HTTP evidence")
    telemetry = generation.metadata["stream"]
    usage = generation.usage
    local = provider.name == "ollama"
    compatible = provider.name == "openai-compatible-chat"
    if local:
        input_tokens, output_tokens = (
            usage.get("prompt_eval_count"),
            usage.get("eval_count"),
        )
    elif compatible:
        input_tokens, output_tokens = (
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
    else:
        input_tokens, output_tokens = (
            usage.get("input_tokens"),
            usage.get("output_tokens"),
        )
    output_detail = (
        usage.get(
            "completion_tokens_details" if compatible else "output_tokens_details"
        )
        or {}
    )
    reasoning = output_detail.get(
        "reasoning_tokens", output_detail.get("thinking_tokens")
    )
    input_detail = (
        usage.get("prompt_tokens_details" if compatible else "input_tokens_details")
        or {}
    )
    cache_read = (
        usage.get("prompt_eval_cached_count")
        if local
        else input_detail.get("cached_tokens", usage.get("cache_read_input_tokens"))
    )
    cache_creation = input_detail.get(
        "cache_write_tokens", usage.get("cache_creation_input_tokens")
    )
    total_tokens = usage.get("total_tokens")
    first_text = telemetry["first_text_ns"]
    last_text = telemetry["last_text_ns"]
    if (first_text is None) != (last_text is None):
        raise ValueError("The replay did not bind both visible text timestamps")
    dispatched = datetime.fromisoformat(telemetry["started_at_utc"])
    ended = dispatched + timedelta(microseconds=telemetry["total_ns"] / 1000)
    overlap = any(
        dispatched < resumed and paused < ended for paused, resumed in pause_windows
    )
    export.update(
        returned_model=generation.returned_model,
        finish_reason=generation.finish_reason,
        visible_answer_chars=len(generation.text),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reported_cache_read_input_tokens=cache_read,
        reported_cache_creation_input_tokens=cache_creation,
        reported_reasoning_tokens=reasoning,
        reported_total_tokens=total_tokens,
        token_usage=usage,
        request_dispatched_at_utc=telemetry["started_at_utc"],
        headers_ms=milliseconds(telemetry["headers_ns"]),
        first_text_ms=milliseconds(first_text),
        last_text_ms=milliseconds(last_text),
        visible_text_span_ms=milliseconds(last_text - first_text)
        if first_text is not None
        else None,
        terminal_ms=milliseconds(telemetry["terminal_ns"]),
        total_ms=milliseconds(telemetry["total_ns"]),
        stream_chunks=telemetry["chunks"],
        timing_eligible=not overlap,
        timing_interruption="operator_pause" if overlap else None,
        provider_event_counts=telemetry["event_counts"],
        output_tokens_per_second_end_to_end=rate(
            output_tokens, telemetry["terminal_ns"]
        ),
        ollama_decode_tokens_per_second=rate(
            output_tokens, generation.metadata.get("eval_duration")
        )
        if local
        else None,
    )
    if local:
        export["server_timings_ns"] = {
            k: generation.metadata.get(k)
            for k in (
                "load_duration",
                "prompt_eval_duration",
                "eval_duration",
                "total_duration",
            )
        }
    if compatible and generation.metadata.get("server_timings"):
        timings = generation.metadata["server_timings"]
        export["server_timings"] = timings
        decode = timings.get("predicted_ms")
        tokens = timings.get("predicted_n")
        if type(decode) in (int, float) and decode > 0 and type(tokens) is int:
            export["llama_cpp_decode_tokens_per_second"] = tokens * 1000 / decode
    return export


def raster_review(calls):
    if len(calls) != 3:
        raise ValueError("The raster failure requires the three frozen calls")
    returned = calls[-1]["response_data"]
    graph = calls[-1]["call_data"]["graph"]
    kwargs_id = graph["roots"]["kwargs"]["ref"]
    if (
        any(event["response_data"]["outcome"] != "returned" for event in calls[:-1])
        or returned
        != {"detail": RASTER_FAILURE, "outcome": "unsupported", "sequence": 3}
        or not any(
            node["id"] == kwargs_id
            and node["kind"] == "dict"
            and node["state"] == [["drawing", True]]
            for node in graph["nodes"]
        )
    ):
        raise ValueError("The recorded failure is outside the drawing return call")
    return {
        "rule": "qhe3_published_raster_return_type",
        "observed_type": "memoryview",
        "required_type": "numpy.ndarray",
    }


def sampling_review(calls):
    if len(calls) != 1:
        raise ValueError("The BV failure requires the frozen independent sample call")
    graph = calls[0]["call_data"]["graph"]
    nodes = {node["id"]: node for node in graph["nodes"]}
    args = nodes[graph["roots"]["args"]["ref"]]
    kwargs = nodes[graph["roots"]["kwargs"]["ref"]]
    values = args["state"]
    if (
        args["kind"] != "tuple"
        or kwargs["kind"] != "dict"
        or kwargs["state"] != []
        or len(values) != 2
        or values[0] is not None
        or type(values[1]) is not dict
        or nodes[values[1]["ref"]]["kind"] != "primitive_result"
        or calls[0]["response_data"]
        != {"detail": EXCEPTION_FAILURE, "outcome": "unsupported", "sequence": 1}
    ):
        raise ValueError("The recorded exception is outside the valid BV sample call")
    return {
        "rule": "qhe37_published_sample_return_requirement",
        "observed_behavior": "candidate_raised_during_required_return",
        "required_type": "list",
    }


def gate_replay_review(ledger, attempt, directory, manifest, inner):
    if [call["response_data"] for call in inner["transcript"]] != [
        {"detail": GATE_CODEC_FAILURE, "outcome": "unsupported", "sequence": 1}
    ]:
        raise ValueError("The archived gate report does not identify a codec rejection")

    archived = (directory / GATE_REVIEW_FILE).read_bytes()
    proof = json.loads(archived)
    runtime = manifest["inner"]
    bindings = {
        "schema": "qhe125_saved_return_gate_action_v1",
        "run_id": attempt["run_id"],
        "task_key": attempt["task_key"],
        "original_generation_digest": attempt["generation_digest"],
        "original_judgment_digest": attempt["judgment_digest"],
        "task_digest": manifest["task_digest"],
        "public_contract_digest": manifest["public_contract_digest"],
        "judge_check_sha256": hash_bytes(GATE_CHECK.encode("utf-8")).hexdigest(),
        "original_extracted_code_sha256": inner["extracted_code_sha256"],
        "replay_protocol": 3,
        "image": runtime["image"],
    }
    if any(proof.get(key) != value for key, value in bindings.items()):
        raise ValueError("The gate replay is detached from the original judgment")

    references = {
        case["case_id"]: case
        for case in read_json(directory / "sentinel.json")["cases"]
        if case["task_key"] == attempt["task_key"]
    }
    results = proof["results"]
    if (
        len(references) != 2
        or {case["expected"] for case in references.values()} != {"pass", "fail"}
        or set(results) != {*references, "saved_response"}
    ):
        raise ValueError("The gate replay must include both frozen reference cases")

    task_payload = identity(
        {"test": GATE_CHECK, "prefix": "", "entry_point": "circ_to_gate"}
    )
    for case_id, result in results.items():
        judgment = result["judgment"]
        replay = judgment["manifest"]
        completion = result["completion"]
        outcome = result["outcome"]
        validate_judgment_result(
            outcome,
            judgment,
            result["judge_digest"],
            completion=completion,
            require_completion=True,
        )
        if (
            replay["protocol"] != "upstream-proxy-v1"
            or replay["task_payload"] != task_payload
            or judgment["termination_source"] != "trusted_judgment"
            or judgment["public_task_digest"] != manifest["public_contract_digest"]
            or any(
                runtime.get(key) != value
                for key, value in replay.items()
                if key not in {"protocol", "files", "task_payload"}
            )
            or any(
                runtime["files"].get(key) != digest
                for key, digest in replay["files"].items()
            )
        ):
            raise ValueError("The replay used a different gate criterion or evaluator")

        completion_digest = hash_bytes(completion.encode("utf-8")).hexdigest()
        if result["completion_sha256"] != completion_digest:
            raise ValueError("The replay completion digest does not match its text")
        if outcome == "pass" and judgment["calls"] != 18:
            raise ValueError("A passing gate replay requires all 18 cases")
        if case_id in references:
            control = references[case_id]
            if (outcome, completion_digest) != (
                control["expected"],
                control["completion_sha256"],
            ):
                raise ValueError("The gate replay did not reproduce a frozen control")
        elif (
            completion != ledger.blob(attempt["generation_digest"])["text"]
            or judgment["extracted_code_sha256"] != inner["extracted_code_sha256"]
            or outcome not in {"pass", "fail"}
        ):
            raise ValueError(
                "The gate replay did not grade the original extracted code"
            )

    candidate = results["saved_response"]
    return {
        "rule": "qhe125_protected_gate_value_replay",
        "resolved_outcome": candidate["outcome"],
        "replay_protocol": "protected_value_v3",
        "replay_evidence_sha256": hash_bytes(archived).hexdigest(),
        "replay_calls": candidate["judgment"]["calls"],
    }


def resolve_public_contract_failure(ledger, attempt, directory):
    """Apply the frozen return requirement to an attested unsupported response."""
    task = attempt["task_key"]
    if task in {"normal/qiskitHumanEval/3", "hard/qiskitHumanEval/3"}:
        recipe = "qhe3-ghz-raster-graph-v1"
        contract = CONTRACTS[3] + GRAPH_CONTRACT
        failure, review = RASTER_FAILURE, raster_review
    elif task in {"normal/qiskitHumanEval/37", "hard/qiskitHumanEval/37"}:
        recipe = "qhe37-trusted-bv-sampling-graph-v1"
        contract = SAMPLING_CONTRACTS[37] + SAMPLING_GRAPH_CONTRACT
        failure, review = EXCEPTION_FAILURE, sampling_review
    elif task == "hard/qiskitHumanEval/125":
        recipe = "qhe125-gate-action-graph-v1"
        contract, failure = GATE_CONTRACT, GATE_CODEC_FAILURE
    else:
        raise ValueError(f"{task} requires separate judgment review")
    evidence = ledger.blob(attempt["judgment_digest"])
    judgment = evidence["judgment"]
    manifest = judgment["manifest"]
    if (
        evidence["generation_digest"] != attempt["generation_digest"]
        or manifest["track"] != recipe
        or manifest["public_contract"] != contract
    ):
        raise ValueError("Judgment differs from the frozen public return contract")
    inner = judgment["inner"]
    if (
        inner["termination_source"] != "trusted_judgment"
        or inner["trusted_judgment"]["outcome"] != "unsupported"
        or inner["trusted_judgment"]["evidence"]["detail"] != failure
    ):
        raise ValueError("The protected judgment lacks the verified return failure")
    if task == "hard/qiskitHumanEval/125":
        reviewed = gate_replay_review(ledger, attempt, directory, manifest, inner)
    else:
        reviewed = review(inner["transcript"])
    return {
        "task_key": task,
        "public_contract_digest": manifest["public_contract_digest"],
        "generation_digest": attempt["generation_digest"],
        "judgment_digest": attempt["judgment_digest"],
        "source_outcome": "unsupported",
        "resolved_outcome": "fail",
        **reviewed,
    }


def export_run(directory, registration, result, pause_windows=()):
    name = registration["name"]
    if result["run_id"] != registration["run_id"]:
        raise ValueError(f"{name} outcome differs from its frozen run ID")
    for filename, field in (
        ("setup.json", "setup_sha256"),
        ("sentinel.json", "sentinel_sha256"),
    ):
        if sha256(directory / filename) != registration[field]:
            raise ValueError(f"{name} {filename} differs from its frozen registration")
    manifest_sha = result["manifest_sha256"]
    bundle = directory / "sealed"
    verify_ledger_bundle(bundle, expected_manifest_digest=manifest_sha)
    audited_coverage = result.get("contract_review") is True
    resolutions = []
    with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as ledger:
        run_id = registration["run_id"]
        report = ledger.summary(run_id)
        if audited_coverage:
            if report["score_blockers"] != ["unsupported"]:
                raise ValueError(
                    f"{name} has unresolved requirements beyond type review"
                )
            controls = report["sentinels"]
            if (
                (controls["before"], controls["after"]) != ("passed", "passed")
                or controls["progress"] != {"before": 302, "after": 302}
                or report["returned_samples"] != registration["tasks"]
                or report["judged_samples"] != registration["tasks"]
                or report["planned_samples"] != registration["tasks"]
            ):
                raise ValueError(
                    f"{name} type review requires all responses and both closing gates"
                )
        elif report["score_status"] != "development_only" or report["score_blockers"]:
            raise ValueError(f"{name} lacks a complete verified development score")
        protocol = ledger.protocol(run_id)
        provider = adapter(protocol.model.adapter)
        attempts = [
            export_attempt(
                ledger,
                protocol,
                provider,
                row,
                registration["model"],
                registration["view"],
                pause_windows,
            )
            for row in ledger.db.execute(ATTEMPTS_SQL, (protocol.judge_digest, run_id))
        ]
        settings = [
            setting.model_dump(mode="json") for setting in protocol.model.settings
        ]
        if audited_coverage:
            for attempt in attempts:
                if attempt["outcome"] == "unsupported":
                    resolution = resolve_public_contract_failure(
                        ledger, attempt, directory
                    )
                    resolutions.append(resolution)
                    attempt["source_outcome"] = attempt["outcome"]
                    attempt["outcome"] = resolution["resolved_outcome"]
                    attempt["outcome_resolution"] = resolution["rule"]
    scored = [attempt for attempt in attempts if attempt["outcome"] is not None]
    assert len(scored) == len({r["task_key"] for r in scored}) == registration["tasks"]
    passed = sum(row["outcome"] == "pass" for row in scored)
    if audited_coverage:
        if not resolutions or any(
            row["outcome"] not in {"pass", "fail", "candidate_error", "timeout"}
            for row in scored
        ):
            raise ValueError(f"{name} has unresolved judgments")
        suite = registration["view"].rsplit("-", 1)[1]
        cohorts = extended_score(
            suite, 1, {r["task_key"]: int(r["outcome"] == "pass") for r in scored}
        )
    else:
        assert passed == result["passes"] == report["passes"]
        cohorts = report.get("extended_qhe")
    assert all(row["returned_model"] == protocol.model.model for row in scored)
    token_reports = {
        field: [r[field] for r in scored if type(r.get(field)) is int]
        for field in TOKEN_FIELDS
    }
    return attempts, {
        "model": registration["model"],
        "view": registration["view"],
        "run_id": run_id,
        "protocol_digest": protocol.digest,
        "judge_digest": protocol.judge_digest,
        "dataset_digest": protocol.dataset_digest,
        "runtime_digest": protocol.runtime_digest,
        "dataset_pin": report.get("dataset_pin"),
        "extraction_policy": report.get("extraction_policy"),
        "controls": report.get("sentinels"),
        "score_status": "development_only_contract_review"
        if audited_coverage
        else "development_only",
        "passes": passed,
        "tasks": registration["tasks"],
        "pass_at_1": passed / registration["tasks"],
        "cohorts": cohorts,
        "judgment_resolutions": resolutions,
        "manifest_sha256": manifest_sha,
        "operator_reporting_repair": result.get("operator_reporting_repair"),
        "provider_route": provider.name,
        "model_settings": settings,
        "concurrent_requests_per_model": 1,
        "attempts": len(attempts),
        "provider_counted_tokens": {
            field: sum(values) if values else None
            for field, values in token_reports.items()
        },
        "provider_token_reports": {
            field: len(values) for field, values in token_reports.items()
        },
        "timing_exclusions": {
            "operator_pause": sum(
                r["timing_interruption"] == "operator_pause" for r in scored
            )
        },
        "telemetry": timing_statistics([r for r in scored if r["timing_eligible"]]),
    }


def read_json(path):
    return json.loads(path.read_bytes())


def reconcile_protected_progress(directory, registration, result):
    coverage_path = directory / "coverage-completed.json"
    if result["stage"] == "held" and coverage_path.is_file():
        coverage = read_json(coverage_path)
        if (
            not registration["view"].startswith("protected-")
            or not result.get("reason", "").endswith("(unsupported)")
            or coverage["original_operator_status"] != result
            or coverage["run_id"] != result["run_id"]
            or coverage["run_id"] != registration["run_id"]
            or coverage["returned"] != registration["tasks"]
            or coverage["judged"] != registration["tasks"]
            or coverage["score_blockers"] != ["unsupported"]
            or coverage["manifest_sha256"]
            != read_json(directory / "verify.json")["manifest_sha256"]
        ):
            raise ValueError("The saved coverage does not match the held Protected run")
        return {
            **result,
            "stage": "sealed",
            "manifest_sha256": coverage["manifest_sha256"],
            "contract_review": True,
        }
    if result["stage"] != "held" or result.get("reason") != "'denominator'":
        return result
    if not registration["view"].startswith("protected-"):
        raise ValueError("Missing Protected progress field reported on another track")
    bundle = directory / "sealed"
    manifest_sha = read_json(directory / "verify.json")["manifest_sha256"]
    verify_ledger_bundle(bundle, expected_manifest_digest=manifest_sha)
    saved = [
        json.loads(line)
        for line in (bundle / "summaries.jsonl").read_bytes().splitlines()
    ]
    if len(saved) != 1 or saved[0] != read_json(directory / "summary.json"):
        raise ValueError("The original and sealed Protected summaries disagree")
    summary = saved[0]
    controls = summary["sentinels"]
    if (
        result["run_id"] != registration["run_id"]
        or summary["run_id"] != registration["run_id"]
        or summary["score_status"] != "development_only"
        or summary["score_blockers"]
        or summary["planned_samples"] != registration["tasks"]
        or summary["returned_samples"] != registration["tasks"]
        or summary["judged_samples"] != registration["tasks"]
        or (controls["before"], controls["after"]) != ("passed", "passed")
        or controls["progress"]
        != {
            "before": registration["controls_per_phase"],
            "after": registration["controls_per_phase"],
        }
    ):
        raise ValueError(
            "Protected progress cannot be reconciled to a complete verified run"
        )
    return {
        **result,
        "stage": "sealed",
        "passes": summary["passes"],
        "manifest_sha256": manifest_sha,
        "operator_reporting_repair": "used_verified_planned_samples_for_protected_progress",
    }


def verify_replacement(directory, former, replacement, reason):
    name = former["name"]
    reported_reason = replacement["replacement_reason"]
    allowed_reasons = (
        {reason, REFERENCE_RUNTIME} if reason == PRE_DISPATCH else {reason}
    )
    if (
        reported_reason not in allowed_reasons
        or replacement["replaces_run_id"] != former["run_id"]
        or any(replacement[key] != former[key] for key in former if key != "run_id")
    ):
        raise ValueError(f"{name} replacement differs from its frozen registration")
    with closing(Ledger(directory / "run.sqlite", readonly=True)) as ledger:
        ledger.verify()
        controls = ledger.sentinel_status(former["run_id"])
        attempts = ledger.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        if reason == PRE_DISPATCH:
            if controls["before"] != "failed" or attempts:
                raise ValueError(f"{name} is ineligible for pre-dispatch recovery")
            if reported_reason == REFERENCE_RUNTIME:
                frozen = read_json(directory / "sentinel.json")
                before = read_json(directory / "before.json")
                expected = {c["case_id"]: c["expected"] for c in frozen["cases"]}
                differences = {
                    case: outcome
                    for case, outcome in before["outcomes"].items()
                    if expected[case] != outcome
                }
                if (
                    not differences
                    or not set(differences.values())
                    <= {"timeout", "infrastructure_error"}
                    or replacement["opening_mismatches"] != differences
                    or before["report_digest"] != controls["reports"]["before"]
                ):
                    raise ValueError(
                        f"{name} recovery differs from its reference failure"
                    )
        else:
            protocol = ledger.protocol(former["run_id"])
            summary = ledger.summary(former["run_id"])
            ambiguous = ledger.db.execute(
                "SELECT COUNT(*) FROM deliveries WHERE kind='ambiguous'"
            ).fetchone()[0]
            infrastructure = ledger.db.execute(
                "SELECT COUNT(*) FROM judgments WHERE outcome='infrastructure_error'"
            ).fetchone()[0]
            if (
                protocol.model.adapter != "ollama"
                or controls["before"] != "passed"
                or not 0 < attempts <= former["tasks"]
                or summary["returned_samples"] >= former["tasks"]
                or not (ambiguous or infrastructure)
                or (
                    replacement["original_returned_samples"],
                    replacement["original_ambiguous_deliveries"],
                    replacement["original_infrastructure_judgments"],
                )
                != (summary["returned_samples"], ambiguous, infrastructure)
            ):
                raise ValueError(f"{name} is ineligible for local runtime recovery")
    if (
        replacement["original_dispatched_attempts"] != attempts
        or replacement["original_before_report_digest"] != controls["reports"]["before"]
    ):
        raise ValueError(f"{name} replacement metadata differs from its predecessor")


def choose_runs(root, registered, results, recoveries):
    recovered = {}
    for recovery, reason in recoveries:
        for name, result in read_json(recovery / "recovery-summary.json").items():
            if name in recovered:
                raise ValueError(f"{name} has multiple replacement results")
            recovered[name] = (recovery, reason, result)
    choices = []
    used_recovery = set()
    for former in registered:
        name = former["name"]
        directory = root / name
        result = reconcile_protected_progress(directory, former, results[name])
        if result["stage"] == "sealed":
            choices.append((directory, former, result))
            continue
        if result["stage"] != "held" or name not in recovered:
            raise ValueError(f"{name} is still held")
        recovery, reason, replacement_result = recovered[name]
        candidate = recovery / name
        new = read_json(candidate / "registration.json")
        verify_replacement(directory, former, new, reason)
        replacement_result = reconcile_protected_progress(
            candidate, new, replacement_result
        )
        if replacement_result["stage"] != "sealed":
            raise ValueError(f"{name} replacement is still held")
        choices.append((candidate, new, replacement_result))
        used_recovery.add(name)
    if used_recovery != set(recovered):
        raise ValueError(
            "Recovery contains results outside the set of selected replacements"
        )
    return choices


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("campaign_directory", type=Path)
    options.add_argument("--control-recovery", type=Path)
    options.add_argument("--runtime-recovery", type=Path)
    args = options.parse_args()
    root = args.campaign_directory
    registration = read_json(root / "campaign-registered.json")
    results = read_json(root / "campaign-summary-verified.json")
    registered = registration["registrations"]
    names = {run["name"] for run in registered}
    planned = sum(run["tasks"] for run in registered)
    if (
        not names
        or len(names) != len(registered)
        or set(results) != names
        or planned != registration["planned"]
    ):
        raise ValueError("Export requires every run from the frozen campaign roster")
    recoveries = [
        (path, reason)
        for path, reason in (
            (args.control_recovery, PRE_DISPATCH),
            (args.runtime_recovery, LOCAL_RUNTIME),
        )
        if path is not None
    ]
    choices = choose_runs(root, registered, results, recoveries)
    resume_path = root / "user-resume-state.json"
    pause_windows = ()
    if resume_path.is_file():
        resume = read_json(resume_path)
        paused = datetime.fromisoformat(resume["pause_started_at_utc"])
        resumed = datetime.fromisoformat(resume["resumed_at_utc"])
        if not paused < resumed:
            raise ValueError("The saved pause timestamps are out of order")
        pause_windows = ((paused, resumed),)
    rows, summaries = [], {}
    for directory, run, result in choices:
        name = run["name"]
        attempts, summary = export_run(directory, run, result, pause_windows)
        rows.extend(attempts)
        summaries[name] = summary
        print(f"Verified {name} ({summary['passes']}/{summary['tasks']})", flush=True)
    scorecard = {
        "schema": "graybench-streamed-extended-151-v1",
        "purpose": "development",
        "source_commit": registration["source_commit"],
        "task_responses": planned,
        "runs": summaries,
        "pre_dispatch_replacements": {
            run["name"]: {
                "original_run_id": run["replaces_run_id"],
                "verified_run_id": run["run_id"],
                "original_dispatched_attempts": run["original_dispatched_attempts"],
                "reason": run["replacement_reason"],
            }
            for _, run, _ in choices
            if run.get("replacement_reason") in {PRE_DISPATCH, REFERENCE_RUNTIME}
        },
        "local_runtime_replacements": {
            run["name"]: {
                "original_run_id": run["replaces_run_id"],
                "verified_run_id": run["run_id"],
                "original_dispatched_attempts": run["original_dispatched_attempts"],
                "original_returned_samples": run["original_returned_samples"],
                "reason": run["replacement_reason"],
            }
            for _, run, _ in choices
            if run.get("replacement_reason") == LOCAL_RUNTIME
        },
        "metric_definitions": {
            "headers_ms": "Client dispatch to HTTP response headers",
            "first_body_chunk_ms": "Client dispatch to first received HTTP body chunk",
            "first_text_ms": "Client dispatch to first visible text event, at HTTP chunk resolution",
            "last_text_ms": "Client dispatch to last visible text event, at HTTP chunk resolution",
            "visible_text_span_ms": "Interval from first to last visible text event",
            "terminal_ms": "Client dispatch to the event that finalized the response",
            "total_ms": "Client dispatch to the end of stream consumption",
            "output_tokens_per_second_end_to_end": "Provider output token count per second to terminal event",
            "ollama_decode_tokens_per_second": "Provider eval_count divided by server-side eval_duration",
            "llama_cpp_decode_tokens_per_second": "Server predicted_n divided by server-side predicted_ms in seconds",
            "token_usage": "Provider-native counters, including cache and reasoning counts when reported",
            "timing_eligible": "Returned stream timing without overlap with a recorded operator pause",
        },
    }
    for filename in ("local-runtime-observed.json", "ollama-runtime-observed.json"):
        runtime_path = root / filename
        if runtime_path.is_file():
            scorecard["local_runtime_observation"] = read_json(runtime_path)
            break
    evaluator_path = root / "evaluator-runtime-observed.json"
    if evaluator_path.is_file():
        scorecard["evaluator_runtime_observation"] = read_json(evaluator_path)
    save_json(root / "streaming-scorecard.json", scorecard)
    with (root / "task-telemetry.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    fields = (
        "model",
        "view",
        "provider_route",
        "run_id",
        "task_key",
        "replicate",
        "attempt",
        "attempt_started_at_utc",
        "request_dispatched_at_utc",
        "attempt_finished_at_utc",
        "delivery",
        "outcome",
        "source_outcome",
        "outcome_resolution",
        "http_status",
        "returned_model",
        "finish_reason",
        "visible_answer_chars",
        "tools_available",
        "wire_bytes",
        "decoded_bytes",
        "stream_chunks",
        "timing_eligible",
        "timing_interruption",
        *TOKEN_FIELDS,
        *TIMINGS,
        *RATES,
    )
    with (root / "task-telemetry.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    # The private archive retains complete provider bodies, prompts and judgments.
    archive = root / "streamed151-private-evidence.tar.gz"
    with tarfile.open(archive, "w:gz", compresslevel=4) as tar:
        for filename in (
            "campaign-registered.json",
            "campaign-summary-verified.json",
            "streaming-scorecard.json",
            "task-telemetry.jsonl",
            "task-telemetry.csv",
        ):
            tar.add(root / filename, arcname=filename, recursive=False)
        for optional in (
            "conformance-openai.json",
            "conformance-anthropic.json",
            "local-runtime-observed.json",
            "ollama-runtime-observed.json",
            "evaluator-runtime-observed.json",
            "campaign-summary.json",
            "user-pause-state.json",
            "user-resume-state.json",
            "operator-qualification.tar.gz",
        ):
            if (root / optional).is_file():
                tar.add(root / optional, arcname=optional, recursive=False)
        for recovery, _ in recoveries:
            tar.add(
                recovery / "recovery-summary.json",
                arcname=f"{recovery.name}/recovery-summary.json",
                recursive=False,
            )
        for directory, run, _ in choices:
            name = run["name"]
            original_status = root / name / "original-opening-status.json"
            if original_status.is_file():
                tar.add(
                    original_status,
                    arcname=f"{name}/original-opening-status.json",
                    recursive=False,
                )
            for filename in (
                "model.json",
                "setup.json",
                "sentinel.json",
                "registration.json",
                "sealed",
            ):
                tar.add(directory / filename, arcname=f"{name}/{filename}")
            for filename in ("coverage-completed.json", GATE_REVIEW_FILE):
                if (directory / filename).is_file():
                    tar.add(
                        directory / filename,
                        arcname=f"{name}/{filename}",
                        recursive=False,
                    )
            if "replaces_run_id" in run:
                for filename in ("registration.json", "before.json", "run.sqlite"):
                    tar.add(
                        root / name / filename,
                        arcname=f"{directory.parent.name}/predecessors/{name}/{filename}",
                        recursive=False,
                    )
        replay = root / "qwen-native-hard-first-replay"
        if (replay / "verified.json").is_file():
            for filename in ("plan.json", "replay.jsonl", "verified.json"):
                tar.add(
                    replay / filename,
                    arcname=f"{replay.name}/{filename}",
                    recursive=False,
                )
    save_json(
        root / "export-proof.json",
        {
            "scorecard_sha256": sha256(root / "streaming-scorecard.json"),
            "jsonl_sha256": sha256(root / "task-telemetry.jsonl"),
            "csv_sha256": sha256(root / "task-telemetry.csv"),
            "archive_sha256": sha256(archive),
            "graded_answers": planned,
            "attempt_rows": len(rows),
        },
    )


if __name__ == "__main__":
    main()
