"""The optional Protected recipe review packet binds the actual judge configuration."""

import importlib.util
import json
import os
import shutil
import stat
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from graybench.campaign_setup import build_setup
from graybench.datasets import load_suite
from graybench.fs_paths import readable_path
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.mixed_task_conditions import TASK_CONDITIONS, task_key
from graybench.qhe_population import select_offline_conditions


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_CACHE"), reason="Pinned cache required")
@pytest.mark.parametrize("use_frozen_map", [False, True], ids=["example", "frozen-map"])
def test_recipe_packet_binds_the_frozen_private_input(
    tmp_path, model, monkeypatch, capsys, use_frozen_map
):
    # The nested review filenames must cross MAX_PATH even with a short pytest base directory.
    if os.name == "nt" and len(str(tmp_path)) < 190:
        tmp_path /= "p" * (190 - len(str(tmp_path)))
        tmp_path.mkdir()
    script = (
        Path(__file__).resolve().parents[2]
        / "docs/reliability-evidence/build_current_admission_review.py"
    )
    spec = importlib.util.spec_from_file_location("current_admission_review", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    conditions = TASK_CONDITIONS.validate_json(module.CONDITIONS.read_bytes())
    map_options = {}
    map_args = []
    if use_frozen_map:
        frozen = {key: condition.model_dump(mode="json") for key, condition in conditions.items()}
        for suite in ("normal", "hard"):
            frozen[f"{suite}/qiskitHumanEval/11"]["recipe"] = "qhe11-statevector-action-graph-v1"
            frozen[f"{suite}/qiskitHumanEval/103"]["recipe"] = (
                "qhe103-fake-operation-catalog-graph-v1"
            )
        map_path = tmp_path / ("frozen-" + "conditions" * 10) / "conditions.json"
        readable_map = readable_path(map_path)
        readable_map.parent.mkdir()
        readable_map.write_bytes(canonical(frozen))
        conditions = TASK_CONDITIONS.validate_json(readable_map.read_bytes())
        map_options = {"condition_map": map_path}
        map_args = ["--condition-map", str(map_path)]
    paths = []
    for suite in ("normal", "hard"):
        selection = select_offline_conditions(conditions, suite)
        tasks = tuple(task for task in load_suite(suite, cache) if task_key(task) in selection)
        setup = build_setup(
            suite,
            model,
            tasks,
            "sha256:" + "1" * 64,
            task_conditions=selection,
            offline_suite=suite,
            parser_image="sha256:" + "2" * 64,
            extraction="unique_entrypoint_fence_v4",
        )
        path = tmp_path / f"{suite}.json"
        path.write_text(setup.model_dump_json(), encoding="utf-8")
        paths.append(path)

    destination = tmp_path / "review"
    archive_options = {}
    if os.name == "nt" and not use_frozen_map:
        archive = tmp_path / ("historical-" + "a" * 90)
        shutil.copytree(readable_path(module.ARCHIVE), readable_path(archive))
        manifest = json.loads((readable_path(archive) / "manifest.json").read_bytes())
        assert all(len(str(archive / review["file"])) > 260 for review in manifest["reviews"])
        archive_options = {"archive": archive}
    if use_frozen_map:
        with pytest.raises(ValueError, match="current full Protected offline plan"):
            module.build(cache, *paths, destination, include_recipe_oracles=True)
    report = module.build(
        cache, *paths, destination, include_recipe_oracles=True, **archive_options, **map_options
    )
    if os.name == "posix":
        assert stat.S_IMODE(destination.stat().st_mode) == 0o700
    recipe_path = destination / "private-recipe-oracles.json"
    raw = recipe_path.read_bytes()
    record = json.loads(raw)
    coverage_bytes = (destination / "coverage.json").read_bytes()
    coverage_record = json.loads(coverage_bytes)
    coverage = coverage_record["tasks"]
    if use_frozen_map:
        assert (
            coverage_record["condition_map_sha256"] == sha256(readable_map.read_bytes()).hexdigest()
        )
        assert coverage["hard/qiskitHumanEval/11"]["condition"] == {
            "recipe": "qhe11-statevector-action-graph-v1"
        }
    else:
        assert (
            coverage_record["checked_in_condition_map_sha256"]
            == sha256(module.CONDITIONS.read_bytes()).hexdigest()
        )
        for suite in ("normal", "hard"):
            assert coverage[f"{suite}/qiskitHumanEval/11"]["condition"] == {
                "recipe": "qhe11-statevector-action-graph-v2"
            }
            assert coverage[f"{suite}/qiskitHumanEval/103"]["condition"] == {
                "recipe": "qhe103-fake-operation-catalog-graph-v2"
            }
    assert record["source_digest"] == coverage_record["engine_source_digest"]
    assert record["coverage_sha256"] == sha256(coverage_bytes).hexdigest()
    assert report["recipe_oracles_sha256"] == sha256(raw).hexdigest()
    assert record["publication_eligible"] is False
    assert report["recipe_cards"] == len(record["tasks"]) == 262
    assert record["schema_version"] == report["recipe_oracles_schema_version"] == "3"
    inventory = json.loads((destination / "inventory.json").read_bytes())
    cards = {card["source_key"]: card for card in inventory["cards"]}
    for key, recipe in record["tasks"].items():
        assert cards[key]["public_contract_digest"] == coverage[key]["protected_public_digest"], key
        assert cards[key]["protected_judge_digest"] == recipe["judge_digest"], key
        assert cards[key]["protected_recipe"] == coverage[key]["condition"]["recipe"], key
        assert cards[key]["protected_recipe"] == recipe["judge_manifest"]["track"], key
        assert cards[key]["requirements"] == [] and cards[key]["reviews"] == [], key
        assert "requirements_missing" in coverage[key]["structural_admission_blockers"], key
    for key, row in coverage.items():
        if row["disposition"] == "excluded_external_service":
            assert cards[key]["public_contract_digest"] is None, key
            assert "protected_judge_digest" not in cards[key], key
    assert set(record["tasks"]) == {
        key
        for key, row in coverage.items()
        if row["disposition"] == "pending_independent_review"
        and row["condition"]["recipe"] != "protected-value-v1"
    }
    hard = {task_key(task): task for task in setup.tasks(cache)}
    for key in ("hard/qiskitHumanEval/3", "hard/qiskitHumanEval/82"):
        payload, manifest = setup.judge().configuration(hard[key])
        actual = record["tasks"][key]
        assert identity(actual["trusted_payload"]) == identity(payload), key
        assert identity(actual["judge_manifest"]) == identity(manifest), key
        assert actual["judge_digest"] == identity(manifest) == coverage[key]["judge_digest"]

    legacy = tmp_path / "legacy"
    legacy_report = module.build(cache, *paths, legacy, **map_options)
    legacy_recipe = tmp_path / "legacy-recipe"
    v1_report = module.build(
        cache,
        *paths,
        legacy_recipe,
        include_recipe_oracles=True,
        recipe_schema_version="1",
        **map_options,
    )
    shared_names = {file.name for file in legacy.iterdir()}
    assert {file.name for file in destination.iterdir()} == shared_names | {recipe_path.name}
    assert legacy_report == {
        key: value
        for key, value in v1_report.items()
        if key not in {"recipe_cards", "recipe_oracles_sha256"}
    }
    for name in shared_names - {"report.json"}:
        assert (
            sha256(readable_path(legacy_recipe / name).read_bytes()).hexdigest()
            == sha256(readable_path(legacy / name).read_bytes()).hexdigest()
        ), name
    assert (
        module.replay_packet(
            cache, *paths, legacy_recipe, include_recipe_oracles=True, **map_options
        )["recipe_oracles_sha256"]
        == v1_report["recipe_oracles_sha256"]
    )

    if not use_frozen_map:
        v2 = tmp_path / "version-two"
        v2_report = module.build(
            cache, *paths, v2, include_recipe_oracles=True, recipe_schema_version="2"
        )
        v2_inventory = json.loads((v2 / "inventory.json").read_bytes())
        assert all("protected_recipe" not in card for card in v2_inventory["cards"])
        assert v2_report["recipe_oracles_schema_version"] == "2"
        assert (
            module.replay_packet(cache, *paths, v2, include_recipe_oracles=True)[
                "recipe_oracles_sha256"
            ]
            == v2_report["recipe_oracles_sha256"]
        )

    monkeypatch.setattr(
        sys,
        "argv",
        [str(path) for path in (script, cache, *paths, destination)]
        + ["--include-recipe-oracles", "--check"]
        + map_args,
    )
    module.main()
    replay = json.loads(capsys.readouterr().out)
    assert replay["files_verified"] == len(shared_names) + 1
    assert replay["recipe_oracles_sha256"] == report["recipe_oracles_sha256"]

    report_file = destination / "report.json"
    saved_report = report_file.read_bytes()
    downgraded = json.loads(saved_report)
    downgraded.pop("recipe_oracles_schema_version")
    report_file.write_bytes(canonical(downgraded))
    with pytest.raises(ValueError, match="differs from the rebuilt"):
        module.main()
    report_file.write_bytes(saved_report)

    if use_frozen_map:
        original = readable_map.read_bytes()
        readable_map.write_bytes(original + b" ")
        with pytest.raises(ValueError, match="differs from the rebuilt coverage.json"):
            module.main()
        repeated = b'{"normal/qiskitHumanEval/11":{"recipe":"qhe11-statevector-action-graph-v1"},'
        readable_map.write_bytes(repeated + original[1:])
        with pytest.raises(StateError, match="Duplicate JSON keys"):
            module.main()
        readable_map.write_bytes(original)

    record["tasks"]["hard/qiskitHumanEval/3"]["trusted_payload"]["test"] += "\n"
    recipe_path.write_bytes(canonical(record))
    with pytest.raises(ValueError, match="differs from the rebuilt private-recipe-oracles.json"):
        module.main()
