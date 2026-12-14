"""Export verified frontier scores, token usage, and standard API cost estimates."""

import argparse
import csv
import json
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path

from graybench.batch_journal import BatchJournal
from graybench.batch_results import completed_batch_import
from graybench.ledger import Ledger

VIEWS = ("native-normal", "native-hard", "protected-normal", "protected-hard")
PRICE_DATE = "2026-12-14"
ANTHROPIC_PRICES = "https://platform.claude.com/docs/en/about-claude/pricing"
QWEN = "graybench-qwen25-14b-qiskit-q4km-c301051"
MODELS = {
    "gpt-6.3-astra": (
        "GPT-6.3 Astra",
        "openai",
        "stream",
        "https://developers.openai.com/api/docs/models/gpt-6.3-astra",
        ("8", "0.40", "10", "20", "40"),
    ),
    "claude-opus-5-5": (
        "Claude Opus 5.5",
        "anthropic",
        "stream",
        ANTHROPIC_PRICES,
        ("4", "0.20", "5", "8", "20"),
    ),
    "gpt-6.2-astra": (
        "GPT-6.2 Astra",
        "openai",
        "batch",
        "https://developers.openai.com/api/docs/models/gpt-6.2-astra",
        ("4", "0.20", "5", "10", "20"),
    ),
    "claude-fable-5-2": (
        "Claude Fable 5.2",
        "anthropic",
        "batch",
        ANTHROPIC_PRICES,
        ("4", "0.10", "5", "8", "20"),
    ),
    QWEN: ("Qwen2.5-Coder-14B-Qiskit Q4_K_M", "local", "local", None, None),
}
MILLION = Decimal(1_000_000)
STANDARD_PRICE_MULTIPLIER = {"stream": 1, "batch": 2}
USAGE_COLUMNS = (
    "input_tokens",
    "uncached_input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "cache_write_short_tokens",
    "cache_write_long_tokens",
    "reasoning_tokens",
    "total_tokens",
)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def token_counts(model, usage):
    _, provider, mode, _, prices = MODELS[model]
    if provider == "openai":
        prompt = usage["input_tokens"]
        details = usage.get("input_tokens_details") or {}
        cache = details.get("cached_tokens", 0)
        write = details.get("cache_write_tokens", 0)
        writes = details.get("cache_write_tokens_details") or {}
        short = writes.get("ttl_30m_tokens", 0)
        long = writes.get("ttl_12h_tokens", 0)
        uncached = prompt - cache - write
        reasoning = (usage.get("output_tokens_details") or {}).get("reasoning_tokens")
        output = usage["output_tokens"]
        if prompt > 272_000:
            raise ValueError("The saved request requires long-context pricing")
    elif provider == "anthropic":
        cache = usage.get("cache_read_input_tokens", 0)
        write = usage.get("cache_creation_input_tokens", 0)
        writes = usage.get("cache_creation") or {}
        short = writes.get("ephemeral_5m_input_tokens", 0)
        long = writes.get("ephemeral_1h_input_tokens", 0)
        uncached = usage["input_tokens"]
        prompt = uncached + cache + write
        reasoning = (usage.get("output_tokens_details") or {}).get("thinking_tokens")
        output = usage["output_tokens"]
        if (
            usage.get("inference_geo", "global") != "global"
            or usage.get("speed", "standard") != "standard"
            or usage.get("service_tier", "batch" if mode == "batch" else "standard")
            != ("batch" if mode == "batch" else "standard")
        ):
            raise ValueError("The Anthropic response requires a different price tier")
    else:
        prompt = usage["prompt_tokens"]
        cache = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        uncached, write, short, long = prompt - cache, 0, 0, 0
        reasoning, output = None, usage["completion_tokens"]
    counts = (uncached, cache, short, long, output)
    if (
        any(type(value) is not int or value < 0 for value in counts)
        or short + long != write
        or usage.get("total_tokens", prompt + output) != prompt + output
        or (
            reasoning is not None
            and (type(reasoning) is not int or not 0 <= reasoning <= output)
        )
    ):
        raise ValueError("Token categories do not reproduce the provider totals")
    cost = (
        sum(
            Decimal(count) * Decimal(rate)
            for count, rate in zip(counts, prices, strict=True)
        )
        / MILLION
        * STANDARD_PRICE_MULTIPLIER[mode]
        if prices
        else None
    )
    return dict(
        zip(
            USAGE_COLUMNS,
            (
                prompt,
                uncached,
                output,
                cache,
                write,
                short,
                long,
                reasoning,
                prompt + output,
            ),
            strict=True,
        )
    ), cost


def task_row(
    model, view, key, outcome, usage, *, finish_reason, source_outcome=None, review=None
):
    tokens, cost = token_counts(model, usage)
    return {
        "model_id": model,
        "view": view,
        "task_key": key,
        "outcome": outcome,
        "original_outcome": source_outcome or outcome,
        "judgment_review": review,
        "finish_reason": finish_reason,
        **tokens,
        "standard_api_cost_usd": cost,
    }


def load_streamed(root):
    proof = read(root / "export-proof.json")
    card_path, tasks_path = (
        root / "streaming-scorecard.json",
        root / "task-telemetry.jsonl",
    )
    if (
        digest(card_path) != proof["scorecard_sha256"]
        or digest(tasks_path) != proof["jsonl_sha256"]
    ):
        raise ValueError("Streamed usage differs from the verified export")
    scorecard = read(card_path)
    source = {row["run_id"]: row for row in scorecard["runs"].values()}
    grouped = defaultdict(list)
    with tasks_path.open(encoding="utf-8") as file:
        for line in file:
            row = json.loads(line)
            run = source[row["run_id"]]
            if (
                row["outcome"] is None
                or row["tools_available"]
                or row["returned_model"] != run["model"]
            ):
                raise ValueError(
                    "Streamed response does not match the scored model and task"
                )
            grouped[row["run_id"]].append(
                task_row(
                    run["model"],
                    run["view"],
                    row["task_key"],
                    row["outcome"],
                    row["token_usage"],
                    finish_reason=row["finish_reason"],
                    source_outcome=row.get("source_outcome"),
                    review=row.get("outcome_resolution"),
                )
            )
    return [
        (
            record["model"],
            record["view"],
            record["cohorts"]["offline_143"]["passes"],
            record["cohorts"]["revised_8"]["passes"],
            record["passes"],
            record["score_status"],
            record["manifest_sha256"],
            {
                "run_id": run_id,
                "adapter": record["provider_route"],
                "settings": {
                    option["name"]: option["value"]
                    for option in record["model_settings"]
                },
                "source_commit": record["source_commit"],
                "protocol_digest": record["protocol_digest"],
                "dataset_digest": record["dataset_digest"],
                "judge_digest": record["judge_digest"],
                "runtime_digest": record["runtime_digest"],
                "extraction_policy": record["extraction_policy"],
                "controls": record["controls"],
            },
            grouped[run_id],
        )
        for run_id, record in source.items()
    ]


def archival_batch(root, view, model, expected):
    folder = (
        root
        if view.startswith("native-")
        else root.with_name("extended151-protected-recovery-20261212")
    )
    label = f"{model}-{view}"
    bundle = folder / f"{label}.sealed"
    report = read(folder / "live" / f"{label}.json")
    manifest_path = bundle / "manifest.json"
    manifest = read(manifest_path)
    if (
        report["stage"] != "sealed"
        or report["manifest_sha256"] != digest(manifest_path)
        or report["passed"] != expected["passed"]
        or report["score_status"] != "development_only"
        or expected["score_blockers"]
        or any(
            digest(bundle / file) != receipt["sha256"]
            for file, receipt in manifest["files"].items()
        )
    ):
        raise ValueError(f"{label} has incomplete or inconsistent sealed evidence")
    with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as ledger:
        if ledger.verify()["chain_head"] != manifest["ledger_integrity"]["chain_head"]:
            raise ValueError(f"{label} ledger does not match the sealed evidence")
        (run_id,) = ledger.db.execute(
            "SELECT run_id FROM batch_registrations"
        ).fetchone()
        journal = BatchJournal(ledger)
        registration = journal._registration(run_id)
        protocol = registration.protocol.evaluation
        model_id = protocol.model.model
        if MODELS[model_id][2] != "batch":
            raise ValueError("The model is outside the registered batch comparison")
        imported = completed_batch_import(
            registration,
            (
                journal.results(run_id, shard.index)
                for shard in registration.roster.shards
            ),
        )
        (imported_digest,) = ledger.db.execute(
            "SELECT content FROM batch_result_imports WHERE run_id=?",
            (run_id,),
        ).fetchone()
        if imported.digest != imported_digest:
            raise ValueError("Batch usage differs from the archived provider import")
        outcomes = dict(
            ledger.db.execute(
                "SELECT item_key,outcome FROM batch_judgment_steps WHERE run_id=? AND stage='recorded'",
                (run_id,),
            )
        )
        rows = [
            task_row(
                model_id,
                view,
                slot.item.task_key,
                outcomes[slot.item.key],
                slot.generation.usage,
                finish_reason=slot.generation.finish_reason,
            )
            for shard in imported.shards
            for slot in shard.items
        ]
    cohorts = report["extended_qhe"]
    batch_report = read(folder / "live" / f"{label}.report.json")
    if batch_report["controls"] != {"before": "passed", "after": "passed"}:
        raise ValueError(f"{label} lacks both passed reference control gates")
    return (
        model_id,
        view,
        cohorts["offline_143"]["passes"],
        cohorts["revised_8"]["passes"],
        report["passed"],
        report["score_status"],
        report["manifest_sha256"],
        {
            "run_id": run_id,
            "adapter": protocol.model.adapter,
            "settings": {
                option.name: option.value for option in protocol.model.settings
            },
            "source_commit": manifest["analysis_checkout"]["commit"],
            "protocol_digest": batch_report["protocol_digest"],
            "dataset_digest": protocol.dataset_digest,
            "judge_digest": protocol.judge_digest,
            "runtime_digest": protocol.runtime_digest,
            "extraction_policy": protocol.extraction,
            "controls": batch_report["controls"],
        },
        rows,
    )


def summarize(rows):
    passes = sum(row["outcome"] == "pass" for row in rows)
    combined = {key: sum(row[key] or 0 for row in rows) for key in USAGE_COLUMNS}
    if all(row["reasoning_tokens"] is None for row in rows):
        combined["reasoning_tokens"] = None
    prices = [
        row["standard_api_cost_usd"]
        for row in rows
        if row["standard_api_cost_usd"] is not None
    ]
    cost = sum(prices) if prices else None
    tasks = len(rows)
    return {
        "tasks": tasks,
        "passes": passes,
        "pass_at_1": passes / tasks,
        **combined,
        "reasoning_tokens_reported_tasks": sum(
            row["reasoning_tokens"] is not None for row in rows
        ),
        "tokens_per_problem": combined["total_tokens"] / tasks,
        "tokens_per_pass": combined["total_tokens"] / passes if passes else None,
        "standard_api_cost_usd": float(cost) if cost is not None else None,
        "standard_api_cost_per_problem_usd": float(cost / tasks)
        if cost is not None
        else None,
        "standard_api_cost_per_pass_usd": float(cost / passes)
        if cost is not None and passes
        else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("streamed", type=Path)
    parser.add_argument("batch", type=Path)
    parser.add_argument("ibm", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    streamed = load_streamed(args.streamed)
    original = read(args.batch / "scorecard.json")
    ibm = read(args.ibm)
    if (
        ibm["status"] != "verified_development"
        or ibm["saved_responses_replayed"] != 96
        or ibm["reference_verdicts"] != 128
        or ibm["changed_service_verdicts"] != 0
    ):
        raise ValueError("The IBM replay differs from the streamed score evidence")
    runs = streamed + [
        archival_batch(
            args.batch, view, model, original["views"][view]["models"][model]
        )
        for view in VIEWS
        for model in ("astra", "fable")
    ]
    view_rows = defaultdict(dict)
    tasks = defaultdict(list)
    for (
        model,
        view,
        offline,
        service,
        expected,
        status,
        manifest,
        configuration,
        rows,
    ) in runs:
        calculated = summarize(rows)
        if (
            len(rows) != 151
            or len({row["task_key"] for row in rows}) != 151
            or calculated["passes"] != expected
            or offline + service != expected
            or view in view_rows[model]
        ):
            raise ValueError(f"Task coverage does not reproduce {model} {view}")
        view_rows[model][view] = {
            **calculated,
            "offline_143_passes": offline,
            "service_8_passes": service,
            "verification_status": status,
            "source_manifest_sha256": manifest,
            "run_configuration": configuration,
        }
        tasks[model].extend(rows)

    models = []
    for model, (name, provider, mode, source, rates) in MODELS.items():
        if set(view_rows[model]) != set(VIEWS):
            raise ValueError(
                f"The scorecard lacks a complete four-view comparison for {name}"
            )
        totals = summarize(tasks[model])
        models.append(
            {
                "model_id": model,
                "name": name,
                "provider": provider,
                "mode": mode,
                "pricing_source": source,
                "standard_price_multiplier": STANDARD_PRICE_MULTIPLIER.get(mode),
                "standard_api_usd_per_million": (
                    dict(
                        zip(
                            (
                                "uncached_input",
                                "cache_read",
                                "short_cache_write",
                                "long_cache_write",
                                "output",
                            ),
                            (
                                float(rate) * STANDARD_PRICE_MULTIPLIER[mode]
                                for rate in rates
                            ),
                            strict=True,
                        )
                    )
                    if rates
                    else None
                ),
                "views": {view: view_rows[model][view] for view in VIEWS},
                "totals": totals,
            }
        )
    task_rows = [
        row
        for model in MODELS
        for row in sorted(
            tasks[model],
            key=lambda row: (
                VIEWS.index(row["view"]),
                int(row["task_key"].rsplit("/", 1)[1]),
            ),
        )
    ]
    prices = [
        row["standard_api_cost_usd"]
        for row in task_rows
        if row["standard_api_cost_usd"] is not None
    ]
    with (args.output / "benchmark-frontier-tasks.csv").open(
        "w", encoding="utf-8", newline=""
    ) as file:
        writer = csv.DictWriter(file, fieldnames=tuple(task_rows[0]))
        writer.writeheader()
        writer.writerows(task_rows)
    card = {
        "schema": "graybench-extended-frontier-v2",
        "as_of": PRICE_DATE,
        "status": "verified_development",
        "tasks_per_view": 151,
        "views": list(VIEWS),
        "model_responses": len(task_rows),
        "hosted_responses": len(prices),
        "cost_basis": "standard_api_list_rates",
        "standard_api_hosted_cost_usd": float(sum(prices)),
        "ibm_validation": {
            "saved_answers": ibm["saved_responses_replayed"],
            "reference_checks": ibm["reference_verdicts"],
            "changed_service_verdicts": ibm["changed_service_verdicts"],
            "qpu_seconds": ibm["hardware_qpu_seconds"],
            "qualified_backend": next(
                row["backend"]
                for row in ibm["hardware_controls"]
                if row["all_hardware_controls_passed"]
            ),
        },
        "models": models,
        "sources": {
            "streaming_scorecard_sha256": digest(
                args.streamed / "streaming-scorecard.json"
            ),
            "batch_scorecard_sha256": digest(args.batch / "scorecard.json"),
            "ibm_validation_sha256": digest(args.ibm),
            "task_csv_sha256": digest(args.output / "benchmark-frontier-tasks.csv"),
        },
    }
    (args.output / "benchmark-frontier.json").write_text(
        json.dumps(card, indent=2) + "\n"
    )
    print(
        f"Exported {len(task_rows):,} scored answers and ${sum(prices):.4f} at standard API list rates"
    )


if __name__ == "__main__":
    main()
