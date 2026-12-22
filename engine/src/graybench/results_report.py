"""Export one retained run as rows in the published GrayBench results format.

The rows use the columns of results.csv in the GrayArea-Labs/GrayBench-results
dataset. Each row is one frozen sample slot from the response audit, so a run
that is not finished still reports its unreturned and unjudged slots.
"""

import csv
import io
from collections import Counter
from pathlib import Path

from graybench.response_audit import report_responses
from graybench.suites import get_suite

COLUMNS = (
    "track",
    "difficulty",
    "task_id",
    "function",
    "cohort",
    "model",
    "model_id",
    "outcome",
    "original",
    "stage",
    "finish",
    "final",
    "tokens",
    "cost_usd",
)
TRACK_NAMES = {
    "qhe-pinned-native-v1": "native",
    "graybench-protected-semantic-v1": "protected",
    "graybench-private-holdout-v1": "holdout",
}
OUTCOMES = ("pass", "fail", "candidate_error", "timeout")
# Stage names for scored outcomes follow the published dataset.
SCORED_STAGES = {"pass": "test", "fail": "correctness_check", "timeout": "execution_timeout"}


def _task_fields(task_key: str, functions: dict[str, str]) -> dict:
    suite_name, rest = task_key.split("/", 1)
    task_id = rest.removeprefix("qiskitHumanEval/")
    cohort = ""
    try:
        suite = get_suite(suite_name)
    except ValueError:
        suite = None
    if suite is not None and "offline_143" in suite.populations:
        offline = suite.population("offline_143").task_keys()
        cohort = "offline" if task_key in offline else "revised"
    return {
        "difficulty": suite_name,
        "task_id": task_id,
        "function": functions.get(task_key, ""),
        "cohort": cohort,
    }


def _functions(task_keys, cache: Path | None) -> dict[str, str]:
    if cache is None:
        return {}
    from graybench.datasets import load_suite

    functions = {}
    for suite in sorted({key.split("/", 1)[0] for key in task_keys}):
        for task in load_suite(suite, cache):
            functions[f"{task.public.suite}/{task.public.task_id}"] = task.public.entry_point
    return functions


def result_rows(audit: dict, *, model_name: str | None = None, functions=None) -> list[dict]:
    functions = functions or {}
    track = TRACK_NAMES.get(audit["track"], audit["track"])
    rows = []
    for slot in audit["slots"]:
        outcome = slot["outcome"] or ""
        stage = SCORED_STAGES.get(outcome) or slot["judgment_stage"]
        tokens = slot.get("reported_total_tokens")
        rows.append(
            {
                "track": track,
                **_task_fields(slot["task_key"], functions),
                "model": model_name or audit["model"],
                "model_id": audit["model"],
                "outcome": outcome,
                "original": outcome,
                "stage": stage,
                "finish": slot["finish_reason"] or "",
                "final": slot["answer_channel"] or "",
                "tokens": "" if tokens is None else tokens,
                "cost_usd": "",
            }
        )
    return rows


def rows_csv(rows: list[dict]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def score_table(rows: list[dict], repeats: int) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        groups.setdefault((row["track"], row["difficulty"], row["cohort"]), []).append(row)
    table = []
    for (track, difficulty, cohort), members in sorted(groups.items()):
        counts = Counter(row["outcome"] or "unjudged" for row in members)
        table.append(
            {
                "track": track,
                "difficulty": difficulty,
                "cohort": cohort,
                "samples": len(members),
                "tasks": len(members) // repeats if repeats else len(members),
                **{outcome: counts.get(outcome, 0) for outcome in (*OUTCOMES, "unjudged")},
                "pass_at_1": counts.get("pass", 0) / len(members),
            }
        )
    return table


def rows_markdown(audit: dict, rows: list[dict], table: list[dict]) -> str:
    lines = [
        f"# {rows[0]['model'] if rows else audit['model']} on GrayBench",
        "",
        f"Run `{audit['run_id']}`, track `{audit['track']}`, adapter `{audit['adapter']}`, "
        f"model `{audit['model']}`, extraction `{audit['extraction_policy']}`.",
        f"Ledger chain head `{audit['ledger_chain_head']}`.",
        "",
        "| Track | Difficulty | Cohort | Samples | Pass | Fail | Candidate error | Timeout "
        "| Unjudged | Pass@1 |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in table:
        lines.append(
            f"| {item['track']} | {item['difficulty']} | {item['cohort'] or '-'} "
            f"| {item['samples']} | {item['pass']} | {item['fail']} "
            f"| {item['candidate_error']} | {item['timeout']} | {item['unjudged']} "
            f"| {item['pass_at_1']:.1%} |"
        )
    lines += [
        "",
        "Pass@1 counts unjudged slots as not passed. Use `graybench summary` for score "
        "eligibility; this table is not a published score.",
        "",
    ]
    return "\n".join(lines)


def export_report(
    ledger,
    run_id: str,
    output: Path,
    *,
    fmt: str = "csv",
    model_name: str | None = None,
    cache: Path | None = None,
) -> dict:
    audit = report_responses(ledger, run_id, include_usage=True)
    task_keys = [slot["task_key"] for slot in audit["slots"]]
    rows = result_rows(audit, model_name=model_name, functions=_functions(task_keys, cache))
    repeats = len(audit["slots"]) // len(set(task_keys)) if task_keys else 1
    table = score_table(rows, repeats)
    if fmt == "csv":
        text = rows_csv(rows)
    elif fmt == "markdown":
        text = rows_markdown(audit, rows, table)
    else:
        raise ValueError(f"Unknown report format {fmt!r}")
    output.write_text(text, encoding="utf-8", newline="")
    return {
        "run_id": run_id,
        "format": fmt,
        "output": str(output),
        "rows": len(rows),
        "ledger_chain_head": audit["ledger_chain_head"],
        "scores": table,
    }
