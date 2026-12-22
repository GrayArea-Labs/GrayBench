"""Planning outputs use LF, external tasks need a snapshot, and parsed rows are hashed."""

import ast
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_native_cohort import IMAGE
from test_native_cohort import cache as _synthetic_cache

import graybench.cli
from graybench.cli import main
from graybench.contracts import ModelSpec
from graybench.datasets import PINS, load_suite
from graybench.native_campaign import NativeCampaignSetup

MODEL = ModelSpec(adapter="ollama", model="fixture", base_url="http://localhost:11434")


@pytest.fixture
def native_cache(tmp_path, monkeypatch):
    return _synthetic_cache.__wrapped__(tmp_path, monkeypatch)


def plan(native_cache, tmp_path, monkeypatch, *tasks):
    model_path = tmp_path / "model.json"
    model_path.write_text(MODEL.model_dump_json(), encoding="utf-8")
    setup_path = tmp_path / "setup.json"
    arguments = [value for task in tasks for value in ("--task", task)]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "graybench",
            "native-plan",
            str(model_path),
            str(native_cache),
            str(setup_path),
            "--name",
            "fixture",
            "--label",
            "custom",
            "--suite",
            "normal",
            "--population",
            "custom_development",
            *arguments,
            "--image",
            IMAGE,
        ],
    )
    main()
    return setup_path


def test_native_plan_writes_the_same_lf_bytes_on_every_os(
    native_cache, tmp_path, monkeypatch, capsys
):
    setup_path = plan(native_cache, tmp_path, monkeypatch, "normal/qiskitHumanEval/0")
    capsys.readouterr()
    raw = setup_path.read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"}\n")


def test_every_text_mode_cli_output_writes_lf():
    """capability-probe, campaign-plan, native-plan, protected-plan and admission outputs."""
    package = Path(graybench.cli.__file__).parent
    nodes = [
        node
        for module in sorted(package.glob("*.py"))
        for node in ast.walk(ast.parse(module.read_text(encoding="utf-8")))
    ]
    text_writes = []
    for node in nodes:
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "open"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and set(node.args[0].value) & {"x", "w", "a"}
            and "b" not in node.args[0].value
        ):
            newline = {k.arg: k.value for k in node.keywords}.get("newline")
            text_writes.append(
                (node.lineno, isinstance(newline, ast.Constant) and newline.value == "\n")
            )
    assert len(text_writes) >= 6
    assert [line for line, lf in text_writes if not lf] == []


def test_custom_native_plan_rejects_external_task_without_ibm_snapshot(
    native_cache, tmp_path, monkeypatch, capsys
):
    with pytest.raises(SystemExit) as stopped:
        plan(native_cache, tmp_path, monkeypatch, "normal/qiskitHumanEval/43")
    assert stopped.value.code == 2
    assert "--ibm-snapshot" in capsys.readouterr().err
    assert not (tmp_path / "setup.json").exists()


def test_custom_native_plan_labels_unscheduled_external_tasks(
    native_cache, tmp_path, monkeypatch, capsys
):
    setup_path = plan(native_cache, tmp_path, monkeypatch, "normal/qiskitHumanEval/0")
    assert json.loads(capsys.readouterr().out)["planned_samples"] == 1
    excluded = NativeCampaignSetup.model_validate_json(setup_path.read_bytes()).cohort.excluded
    assert excluded["normal/qiskitHumanEval/43"] == "external_service"
    assert excluded["normal/qiskitHumanEval/146"] == "external_service"
    assert excluded["normal/qiskitHumanEval/1"] == "out_of_scope_development"


def test_load_suite_parses_the_bytes_it_hashed(native_cache, monkeypatch):
    path = native_cache / "normal" / PINS["normal"]["revision"][:12]
    path = path / "data/test-00000-of-00001.parquet"
    rows = pq.read_table(path).to_pylist()
    rows[0]["prompt"] = "def answer():\n    '''Replaced after hashing.'''\n"
    replacement = native_cache / "replacement.parquet"
    pq.write_table(pa.Table.from_pylist(rows), replacement)
    original_read = Path.read_bytes

    def read_then_replace(self):
        data = original_read(self)
        if self == path:
            # A concurrent download replaces the file right after the digest read.
            replacement.replace(path)
        return data

    monkeypatch.setattr(Path, "read_bytes", read_then_replace)
    tasks = load_suite("normal", native_cache)
    assert "Replaced after hashing" not in tasks[0].public.prompt
    assert tasks[0].public.prompt == 'def answer():\n    """Return a number."""\n'
