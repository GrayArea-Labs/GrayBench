import csv
import io
import json

import httpx
import pytest

from graybench import cli
from graybench.providers import Ollama
from graybench.response_audit import report_responses, usage_tokens
from graybench.results_report import COLUMNS, export_report
from graybench.transport import Transport


def finished_run(ledger, protocol, task):
    """One returned and judged slot, one returned answer without text, one never sent."""
    protocol = protocol.model_copy(update={"repeats": 3})
    run = ledger.create_run(protocol)
    provider = Ollama()
    request = provider.prepare(protocol.model, task, None)
    first, second, _ = ledger.samples(run)
    for sample, reason, text, outcome, evidence in (
        (first, "stop", "def answer(x):\n    return x + 1\n", "pass", {"phase": "test"}),
        (second, "length", "", "candidate_error", {"phase": "extraction"}),
    ):
        response = {
            "model": protocol.model.model,
            "done": True,
            "done_reason": reason,
            "prompt_eval_count": 40,
            "eval_count": 60,
            "message": {"role": "assistant", "content": text},
        }
        transport = httpx.MockTransport(lambda _, body=response: httpx.Response(200, json=body))
        with httpx.Client(transport=transport) as client:
            delivery = Transport(protocol.model, client=client).generate(request, provider)
        attempt = ledger.begin_attempt(sample["id"], request)
        ledger.finish_attempt(attempt, delivery.kind, delivery.evidence, 200, delivery.generation)
        ledger.judge(sample["id"], protocol.judge_digest, outcome, evidence)
    return run


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        ({"total_tokens": 12, "prompt_tokens": 5}, 12),
        ({"prompt_tokens": 5, "completion_tokens": 7}, 12),
        ({"input_tokens": 3, "output_tokens": 4}, 7),
        ({"promptTokenCount": 1, "candidatesTokenCount": 2, "thoughtsTokenCount": 3}, 6),
        ({"totalTokenCount": 9, "promptTokenCount": 1}, 9),
        ({"prompt_eval_count": 40, "eval_count": 60}, 100),
        ({}, None),
        (None, None),
        ({"total_tokens": -1}, None),
    ],
)
def test_usage_tokens_reads_each_provider_shape(usage, expected):
    assert usage_tokens(usage) == expected


def test_response_audit_output_is_unchanged_without_usage(ledger, protocol, task):
    run = finished_run(ledger, protocol, task)
    plain = report_responses(ledger, run)
    assert all("reported_total_tokens" not in slot for slot in plain["slots"])
    detailed = report_responses(ledger, run, include_usage=True)
    assert [slot["reported_total_tokens"] for slot in detailed["slots"]] == [100, 100, None]


def test_csv_rows_use_the_published_columns(ledger, protocol, task, tmp_path):
    run = finished_run(ledger, protocol, task)
    before = ledger.verify()
    output = tmp_path / "results.csv"
    result = export_report(ledger, run, output, model_name="Test Model")
    rows = list(csv.DictReader(io.StringIO(output.read_text(encoding="utf-8"))))
    assert tuple(rows[0]) == COLUMNS
    assert output.read_text(encoding="utf-8").splitlines()[0] == ",".join(COLUMNS)
    passed, capped, unsent = rows
    assert passed == {
        "track": "strengthened",
        "difficulty": "hard",
        "task_id": "0",
        "function": "",
        "cohort": "offline",
        "model": "Test Model",
        "model_id": protocol.model.model,
        "outcome": "pass",
        "original": "pass",
        "stage": "test",
        "finish": "stop",
        "final": "nonempty_final_answer",
        "tokens": "100",
        "cost_usd": "",
    }
    assert (capped["outcome"], capped["stage"], capped["finish"], capped["final"]) == (
        "candidate_error",
        "extraction",
        "length",
        "empty_final_answer",
    )
    assert (unsent["outcome"], unsent["stage"], unsent["tokens"]) == ("", "unjudged", "")
    assert result["rows"] == 3
    (score,) = result["scores"]
    assert (score["samples"], score["tasks"], score["pass"], score["unjudged"]) == (3, 1, 1, 1)
    assert score["pass_at_1"] == pytest.approx(1 / 3)
    assert ledger.verify() == before


def test_markdown_report_and_command(ledger, protocol, task, tmp_path, capsys):
    run = finished_run(ledger, protocol, task)
    ledger.close()
    output = tmp_path / "report.md"
    cli.main(["report", str(tmp_path / "ledger.sqlite"), run, str(output), "--format", "markdown"])
    printed = json.loads(capsys.readouterr().out)
    assert printed["rows"] == 3 and printed["format"] == "markdown"
    text = output.read_text(encoding="utf-8")
    assert f"Run `{run}`" in text
    assert "| strengthened | hard | offline | 3 | 1 | 0 | 1 | 0 | 1 | 33.3% |" in text
    with pytest.raises(SystemExit):
        cli.main(["report", str(tmp_path / "missing.sqlite"), run, str(output)])
