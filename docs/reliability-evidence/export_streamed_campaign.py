"""Verify sealed streamed campaigns and export response telemetry for the leaderboard."""

import argparse
import csv
import json
import statistics
import tarfile
from contextlib import closing
from hashlib import file_digest
from pathlib import Path

from graybench.condition_evidence import replay_returned_answer
from graybench.ledger import Ledger
from graybench.ledger_bundle import verify_ledger_bundle
from graybench.providers import adapter

ATTEMPTS_SQL = """
SELECT s.task_key,s.replicate,a.ordinal,a.started_at,d.finished_at,d.kind,d.http_status,
       a.request,d.evidence,g.content AS generation,j.outcome,j.evidence AS judgment
FROM attempts a JOIN samples s ON s.id=a.sample_id
LEFT JOIN deliveries d ON d.attempt_id=a.id
LEFT JOIN generations g ON g.attempt_id=a.id
LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? AND g.content IS NOT NULL
WHERE s.run_id=? ORDER BY s.task_key,s.replicate,a.ordinal
"""
TIMINGS = ("first_text_ms", "last_text_ms", "terminal_ms", "total_ms")
RATES = ("output_tokens_per_second_end_to_end", "ollama_decode_tokens_per_second")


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


def export_attempt(ledger, protocol, provider, row, model, view):
    evidence = ledger.blob(row["evidence"]) if row["evidence"] else {}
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
    input_tokens = usage.get("prompt_eval_count" if local else "input_tokens")
    output_tokens = usage.get("eval_count" if local else "output_tokens")
    output_detail = usage.get("output_tokens_details") or {}
    reasoning = output_detail.get(
        "reasoning_tokens", output_detail.get("thinking_tokens")
    )
    total_tokens = usage.get("total_tokens")
    export.update(
        returned_model=generation.returned_model,
        finish_reason=generation.finish_reason,
        visible_answer_chars=len(generation.text),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reported_reasoning_tokens=reasoning,
        reported_total_tokens=total_tokens,
        token_usage=usage,
        headers_ms=milliseconds(telemetry["headers_ns"]),
        first_text_ms=milliseconds(telemetry["first_text_ns"]),
        last_text_ms=milliseconds(telemetry["last_text_ns"]),
        terminal_ms=milliseconds(telemetry["terminal_ns"]),
        total_ms=milliseconds(telemetry["total_ns"]),
        stream_chunks=telemetry["chunks"],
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
    return export


def export_run(root, registration, result):
    name = registration["name"]
    directory = root / name
    manifest_sha = result["manifest_sha256"]
    bundle = directory / "sealed"
    verify_ledger_bundle(bundle, expected_manifest_digest=manifest_sha)
    with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as ledger:
        run_id = registration["run_id"]
        report = ledger.summary(run_id)
        if report["score_status"] != "development_only" or report["score_blockers"]:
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
            )
            for row in ledger.db.execute(ATTEMPTS_SQL, (protocol.judge_digest, run_id))
        ]
        settings = [
            setting.model_dump(mode="json") for setting in protocol.model.settings
        ]
    scored = [attempt for attempt in attempts if attempt["outcome"] is not None]
    assert len(scored) == len({r["task_key"] for r in scored}) == registration["tasks"]
    assert (
        sum(row["outcome"] == "pass" for row in scored)
        == result["passes"]
        == report["passes"]
    )
    assert all(row["returned_model"] == protocol.model.model for row in scored)
    return attempts, {
        "model": registration["model"],
        "view": registration["view"],
        "score_status": "development_only",
        "passes": report["passes"],
        "tasks": registration["tasks"],
        "pass_at_1": report["pass_at_1"],
        "cohorts": report.get("extended_qhe"),
        "manifest_sha256": manifest_sha,
        "provider_route": provider.name,
        "model_settings": settings,
        "concurrent_requests_per_model": 1,
        "attempts": len(attempts),
        "provider_counted_tokens": {
            field: sum(r[field] for r in scored if type(r.get(field)) is int)
            for field in ("input_tokens", "output_tokens", "reported_reasoning_tokens")
        },
        "telemetry": timing_statistics(scored),
    }


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("campaign_directory", type=Path)
    root = options.parse_args().campaign_directory
    registration = json.loads((root / "campaign-registered.json").read_bytes())
    results = json.loads((root / "campaign-summary-verified.json").read_bytes())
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
    rows, summaries = [], {}
    for run in registration["registrations"]:
        name = run["name"]
        if results[name]["stage"] != "sealed":
            raise ValueError(f"{name} is still held")
        attempts, summary = export_run(root, run, results[name])
        rows.extend(attempts)
        summaries[name] = summary
        print(f"Verified {name} ({summary['passes']}/{summary['tasks']})", flush=True)
    scorecard = {
        "schema": "graybench-streamed-extended-151-v1",
        "purpose": "development",
        "source_commit": registration["source_commit"],
        "task_responses": planned,
        "runs": summaries,
        "metric_definitions": {
            "first_text_ms": "Client dispatch to first visible text event, at HTTP chunk resolution",
            "last_text_ms": "Client dispatch to last visible text event, at HTTP chunk resolution",
            "terminal_ms": "Client dispatch to the event that finalized the response",
            "output_tokens_per_second_end_to_end": "Provider output token count per second to terminal event",
            "ollama_decode_tokens_per_second": "Provider eval_count divided by server-side eval_duration",
        },
    }
    runtime_path = root / "ollama-runtime-observed.json"
    if runtime_path.is_file():
        scorecard["local_runtime_observation"] = json.loads(runtime_path.read_bytes())
    save_json(root / "streaming-scorecard.json", scorecard)
    with (root / "task-telemetry.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    fields = (
        "model",
        "view",
        "task_key",
        "replicate",
        "attempt",
        "delivery",
        "outcome",
        "http_status",
        "returned_model",
        "finish_reason",
        "input_tokens",
        "output_tokens",
        "reported_reasoning_tokens",
        "reported_total_tokens",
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
            "conformance-openai.json",
            "conformance-anthropic.json",
        ):
            tar.add(root / filename, arcname=filename, recursive=False)
        for optional in ("ollama-runtime-observed.json", "campaign-summary.json"):
            if (root / optional).is_file():
                tar.add(root / optional, arcname=optional, recursive=False)
        for run in registration["registrations"]:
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
                tar.add(root / name / filename, arcname=f"{name}/{filename}")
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
