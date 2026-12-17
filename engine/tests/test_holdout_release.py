import runpy
from pathlib import Path

import pytest
from test_holdout import screen as screen
from test_holdout_admission import qualified_controls as qualified_controls
from test_holdout_admission import signed_controls as signed_controls
from test_holdout_comparison import pair as pair
from test_holdout_preflight import preflight as preflight

from graybench.ledger_bundle import export_ledger_bundle

SCRIPT = Path(__file__).resolve().parents[2] / "docs/reliability-evidence/build_holdout_release.py"


def test_release_requires_complete_scores_before_producing_manifest(pair, tmp_path, monkeypatch):
    invoke, proof, approved, (left, right), _ = pair
    plan, report = tmp_path / "pair-plan.json", tmp_path / "pair-report.json"
    invoke(
        "holdout-comparison-plan",
        *proof,
        *left,
        *right,
        plan,
        "--seed",
        "3",
        "--configuration-comparison",
        "Synthetic",
        *approved,
    )
    invoke("holdout-compare", *proof, *left, *right, plan, report, *approved)
    bundles = [tmp_path / f"bundle-{side}" for side in ("left", "right")]
    for (ledger, _), bundle in zip((left, right), bundles, strict=True):
        export_ledger_bundle(ledger, bundle)
    manifest = tmp_path / "release.json"
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    monkeypatch.setattr(
        "sys.argv",
        [
            str(SCRIPT),
            "freeze",
            *map(str, proof),
            str(plan),
            str(report),
            *map(str, bundles),
            str(tmp_path / "missing-commitment"),
            str(tmp_path / "missing-receipt"),
            str(tmp_path / "missing-tsa-policy"),
            str(manifest),
            "--query",
            str(tmp_path / "missing-query"),
            *map(str, approved),
        ],
    )
    with pytest.raises(ValueError, match="requires two complete scored runs"):
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert not manifest.exists()
