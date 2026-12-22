"""Unexpected batch bridge failures stay unresolved even when the test catches them."""

import io
import json
import sys

import pytest

from graybench import upstream_graph_process
from graybench.graph_limits import GraphLimits, transport_record

CATCHING_CHECK = """def check(candidate):
    try:
        candidate.batch(((1,),))
    except Exception:
        pass
    assert True
"""


def run_trusted_process(tmp_path, monkeypatch, capsys, test, response):
    limits = GraphLimits()
    task = tmp_path / "task.json"
    task.write_text(
        json.dumps(
            {
                "graph_session": "batch-failure",
                "graph_limits": limits.record(),
                "graph_transport": transport_record("delta-v1", limits.message_bytes),
                "graph_batch": "positional-batch-v1",
                "test": test,
                "entry_point": "answer",
                "prefix": "",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(upstream_graph_process, "Path", lambda _: task)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(response), encoding="utf-8"))
    upstream_graph_process.main()
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


@pytest.mark.parametrize(
    "response",
    [b"not json\n", b'{"sequence": 1}\n'],
    ids=["undecodable", "missing-outcome"],
)
def test_unexpected_batch_failure_is_sticky_infrastructure_error(
    tmp_path, monkeypatch, capsys, response
):
    events = run_trusted_process(tmp_path, monkeypatch, capsys, CATCHING_CHECK, response)
    assert [event["kind"] for event in events] == ["call", "judgment"]
    assert events[0]["batch"] is True
    assert events[-1]["outcome"] == "infrastructure_error", events[-1]
    assert events[-1]["evidence"]["detail"].startswith("Unexpected trusted bridge failure")


def test_failed_batch_blocks_later_calls(tmp_path, monkeypatch, capsys):
    test = """def check(candidate):
    try:
        candidate.batch(((1,),))
    except Exception:
        pass
    assert candidate(1) == 1
"""
    events = run_trusted_process(tmp_path, monkeypatch, capsys, test, b"not json\n")
    # The second call never reaches the candidate after the first failure.
    assert [event["kind"] for event in events] == ["call", "judgment"]
    assert events[-1]["outcome"] == "infrastructure_error"
