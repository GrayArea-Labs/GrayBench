import json
from hashlib import sha256

import pytest

from graybench.cli import main
from graybench.identity import canonical


def task(suite, name, family, prose, body):
    header = f"def {name}(value):\n"
    return {
        "public": {
            "suite": suite,
            "task_id": f"test/{name}",
            "family_id": family,
            "prompt": header + f'    """{prose}"""\n' if suite == "normal" else prose,
            "entry_point": name,
            "prompt_format": "function_completion" if suite == "normal" else "standalone_function",
        },
        "canonical_solution": body if suite == "normal" else header + body,
        "upstream_test": "def check(candidate):\n    raise Exception('PRIVATE_TEST_MARKER')\n",
        "upstream_difficulty": "authored",
    }


def family(name, prose, body):
    return {
        "author": "independent-author-example",
        "authored_on": "2026-11-22",
        "license": "Apache-2.0",
        "authorship_evidence_sha256": "a" * 64,
        "tasks": [task(suite, name, f"held/{name}", prose, body) for suite in ("normal", "hard")],
    }


@pytest.fixture
def screen(tmp_path, monkeypatch):
    from graybench.datasets import JudgeTask

    pinned = {
        suite: tuple(
            JudgeTask.model_validate(item)
            for item in family(
                "development",
                "Sort the given state entries and count the surviving nonzero entries.",
                "    ordered = sorted(value)\n    return sum(node != 0 for node in ordered)\n",
            )["tasks"]
            if item["public"]["suite"] == suite
        )
        for suite in ("normal", "hard")
    }
    monkeypatch.setattr("graybench.holdout.load_suite", lambda suite, cache: pinned[suite])
    split, report = (tmp_path / name for name in ("private-split.json", "private-report.json"))

    def invoke(*options):
        monkeypatch.setattr(
            "sys.argv",
            [
                "graybench",
                "holdout-screen",
                str(split),
                str(tmp_path),
                str(report),
                *map(str, options),
            ],
        )
        main()

    return split, report, invoke


def populate(path, *families):
    path.write_bytes(
        canonical({"schema_version": "1", "version": "private-demo-v1", "families": families})
    )


def test_replays_private_screen_and_binds_private_test_bytes(screen, capsys):
    split, report, invoke = screen
    first = family("distinct", "Return four phase labels.", '    return ["j", "-j"] * 2\n')
    populate(split, first)
    invoke()
    raw = report.read_bytes()
    result = json.loads(raw)
    assert result["holdout_sha256"] == sha256(split.read_bytes()).hexdigest()
    assert result["flagged_pairs"] == []
    assert not result["publication_eligible"]
    assert "PRIVATE_TEST_MARKER" not in raw.decode()
    capsys.readouterr()
    invoke("--check")
    assert report.read_bytes() == raw
    assert json.loads(capsys.readouterr().out)["verified"]

    first["tasks"][0]["upstream_test"] += "# audited revision\n"
    populate(split, first)
    with pytest.raises(SystemExit):
        invoke("--check")
    assert report.read_bytes() == raw


def test_flags_renamed_python_and_private_development_overlap(screen, tmp_path):
    split, report, invoke = screen
    renamed = family(
        "renamed",
        "Count active signals after ordering them.",
        "    prepared = sorted(value)\n    return sum(signal != 1 for signal in prepared)\n",
    )
    other = family("other", "Return the sum of a tuple of labels.", "    return tuple(value)\n")
    development = tmp_path / "development.json"
    variant = task(
        "hard",
        "used_before",
        "seen",
        other["tasks"][1]["public"]["prompt"],
        "    return list(value)\n",
    )
    development.write_bytes(canonical([variant["public"]]))
    populate(split, renamed, other)
    invoke("--development", development)
    result = json.loads(report.read_bytes())
    rows = result["flagged_pairs"]
    assert result["development_corpora"]["development/1"]["python_reference_records"] == 0
    assert any("same_python_structure" in row["reasons"] for row in rows)
    assert any(
        "same_prompt" in row["reasons"] and row["comparison_corpus"] == "development/1"
        for row in rows
    )
    assert all(row["holdout_task"] != row["comparison_task"] for row in rows)
    assert all(
        not any("python" in reason for reason in row["reasons"])
        for row in rows
        if row["comparison_corpus"] == "development/1"
    )


def test_flags_similar_prompts_across_distinct_holdout_families(screen):
    split, report, invoke = screen
    prose = (
        "Prepare a block diagonal array of phases in the original order and return the selected "
        "labels while retaining their numeric signs for every supplied row in the array."
    )
    first = family("first", prose, "    return complex(value)\n")
    second = family("second", prose.replace("selected", "requested"), "    return int(value) + 1\n")
    populate(split, first, second)
    invoke()
    pairs = json.loads(report.read_bytes())["flagged_pairs"]
    assert pairs
    assert all(row["comparison_corpus"] == "holdout" for row in pairs)
    assert any("similar_prompt" in row["reasons"] for row in pairs)


def test_rejects_mismatched_pairs_and_redacts_private_input(screen, capsys):
    split, report, invoke = screen
    proposed = family("incomplete", "Return a circuit.", "    return None\n")
    proposed["tasks"][1]["public"]["family_id"] = "PRIVATE_MISMATCH_MARKER"
    populate(split, proposed)
    with pytest.raises(SystemExit):
        invoke()
    assert not report.exists()
    assert "PRIVATE_MISMATCH_MARKER" not in capsys.readouterr().err


@pytest.fixture
def holdout_review(screen, tmp_path, monkeypatch, capsys):
    import shutil
    import subprocess

    executable = shutil.which("ssh-keygen")
    if not executable:
        pytest.skip("OpenSSH is required for real holdout signatures")
    split, report, screen_call = screen
    target = tmp_path / "target.json"
    allowed = tmp_path / "allowed-signers"

    def run(*args):
        capsys.readouterr()
        monkeypatch.setattr("sys.argv", ["graybench", *map(str, args)])
        main()
        return json.loads(capsys.readouterr().out)

    def prepare(proposed):
        populate(split, proposed)
        screen_call()
        return run("holdout-review-target", split, tmp_path, report, target)

    def make_key(name):
        path = tmp_path / f"key-{name}"
        subprocess.run(
            [executable, "-q", "-t", "ed25519", "-N", "", "-f", str(path)],
            capture_output=True,
            check=True,
            timeout=15,
        )
        return path

    def trust(*rows):
        allowed.write_bytes(
            b"".join(
                principal.encode()
                + b" "
                + b" ".join(key.with_suffix(".pub").read_bytes().split()[:2])
                + b"\n"
                for principal, key in rows
            )
        )

    def sign(principal, key, dispositions=(), *, decision="approve"):
        statement, notes_path, signature = (
            tmp_path / f"{principal}-{decision}.{ext}" for ext in ("json", "notes.json", "sig")
        )
        notes_path.write_bytes(
            canonical(
                {
                    "assessment": "Fixture reviewed the authorship declarations and provenance.",
                    "overlap_dispositions": list(dispositions),
                }
            )
        )
        run("holdout-review-statement", target, principal, decision, notes_path, statement)
        signature.write_bytes(
            subprocess.run(
                [
                    executable,
                    "-Y",
                    "sign",
                    "-f",
                    str(key),
                    "-n",
                    "graybench-holdout-review-v1@github.com",
                ],
                input=statement.read_bytes(),
                capture_output=True,
                check=True,
                timeout=15,
            ).stdout
        )
        return statement, notes_path, signature

    def verify(*signatures):
        arguments = [arg for triple in signatures for arg in ("--review", *triple)]
        return run(
            "holdout-review-verify",
            split,
            tmp_path,
            report,
            target,
            allowed,
            *arguments,
            "--verify-at",
            "20261201000000Z",
        )

    return prepare, make_key, trust, sign, verify, split, report


def test_holdout_approvals_bind_exact_split_and_replayed_report(holdout_review, capsys):
    prepare, key, trust, sign, verify, split, report = holdout_review
    proposed = family("distinct", "Return four phase labels.", '    return ["j", "-j"] * 2\n')
    result = prepare(proposed)
    assert result["flagged_pairs"] == 0
    assert result["holdout_sha256"] == sha256(split.read_bytes()).hexdigest()
    first, second = key("ada"), key("sam")
    trust(("ada", first), ("sam", second))
    left, right = sign("ada", first), sign("sam", second)
    assert verify(left)["review_status"] == "awaiting_approvals"
    completed = verify(right, left)
    assert completed["review_status"] == "two_approval_signatures_verified"
    assert completed["report_sha256"] == sha256(report.read_bytes()).hexdigest()
    assert completed["publication_eligible"] is False
    assert len({entry["signing_key_fingerprint"] for entry in completed["reviews"]}) == 2

    raw_notes = left[1].read_bytes()
    left[1].write_bytes(raw_notes + b"\n")
    with pytest.raises(SystemExit):
        verify(left, right)
    assert "review notes" in capsys.readouterr().err
    left[1].write_bytes(raw_notes)

    contents = json.loads(report.read_bytes())
    report.write_bytes(canonical({**contents, "flagged_pairs": [{"edited": True}]}))
    with pytest.raises(SystemExit):
        verify(left, right)
    assert "report" in capsys.readouterr().err


def test_holdout_reviews_need_distinct_keys_and_cannot_be_self_reviewed(holdout_review, capsys):
    prepare, key, trust, sign, verify, _, _ = holdout_review
    proposed = family("distinct", "Return four phase labels.", '    return ["j", "-j"] * 2\n')
    proposed["author"] = "Ada"
    prepare(proposed)
    first, second = key("ada"), key("sam")
    trust(("ada", first), ("sam", second), ("alias", second))
    with pytest.raises(SystemExit):
        verify(sign("ada", first))
    assert "author" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        verify(sign("sam", second), sign("alias", second))
    assert "distinct signing keys" in capsys.readouterr().err


def test_holdout_approval_has_to_address_each_flag(holdout_review, capsys):
    prepare, key, trust, sign, verify, _, report = holdout_review
    proposed = family(
        "renamed",
        "Count active signals after ordering them.",
        "    prepared = sorted(value)\n    return sum(signal != 1 for signal in prepared)\n",
    )
    result = prepare(proposed)
    assert result["flagged_pairs"] > 0
    first = key("ada")
    trust(
        ("ada", first),
    )
    with pytest.raises(SystemExit):
        sign("ada", first)
    assert "all flagged overlaps" in capsys.readouterr().err
    pair = {
        field: json.loads(report.read_bytes())["flagged_pairs"][0][field]
        for field in ("holdout_task", "comparison_corpus", "comparison_task")
    }
    red = ({**pair, "decision": "overlap", "rationale": "The reference reuses a structure."},)
    assert (
        verify(sign("ada", first, red, decision="reject"))["review_status"] == "rejection_recorded"
    )


def _named(report, *, order=None):
    pairs = json.loads(report.read_bytes())["flagged_pairs"]
    return [
        {
            "holdout_task": pair["holdout_task"],
            "comparison_corpus": pair["comparison_corpus"],
            "comparison_task": pair["comparison_task"],
            "decision": "distinct",
            "rationale": "Reviewed the flagged prompts and references; they differ in substance.",
        }
        for pair in (pairs if order is None else [pairs[i] for i in order])
    ]


def test_holdout_approval_names_each_flagged_pair_in_screen_order(holdout_review, capsys):
    prepare, key, trust, sign, verify, _, report = holdout_review
    proposed = family(
        "renamed",
        "Count active signals after ordering them.",
        "    prepared = sorted(value)\n    return sum(signal != 1 for signal in prepared)\n",
    )
    result = prepare(proposed)
    assert result["flagged_pairs"] >= 2 and result["identity_overlaps"] == 0
    first, second = key("ada"), key("sam")
    trust(("ada", first), ("sam", second))
    generic = [
        {"decision": "distinct", "rationale": "Reviewed and judged distinct for this cohort."}
    ] * result["flagged_pairs"]
    with pytest.raises(SystemExit):
        sign("ada", first, generic)
    assert "JSON schema" in capsys.readouterr().err
    named = _named(report)
    repeated = [named[0]] * len(named)
    with pytest.raises(SystemExit):
        sign("ada", first, repeated)
    assert "one flagged pair twice" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        sign("ada", first, _named(report, order=range(len(named) - 1, -1, -1)))
    assert "screen order" in capsys.readouterr().err
    completed = verify(sign("ada", first, named), sign("sam", second, named))
    assert completed["review_status"] == "two_approval_signatures_verified"


def test_historical_v1_target_keeps_count_only_notes(holdout_review, tmp_path):
    prepare, key, trust, sign, verify, _, _ = holdout_review
    proposed = family(
        "renamed",
        "Count active signals after ordering them.",
        "    prepared = sorted(value)\n    return sum(signal != 1 for signal in prepared)\n",
    )
    result = prepare(proposed)
    target = tmp_path / "target.json"
    legacy = json.loads(target.read_bytes())
    assert legacy.pop("method") == "holdout-review-target-v2"
    legacy.pop("flagged_pairs_sha256")
    target.write_bytes(canonical({**legacy, "method": "holdout-review-target-v1"}))
    generic = [
        {"decision": "distinct", "rationale": "Reviewed and judged distinct for this cohort."}
    ] * result["flagged_pairs"]
    first, second = key("ada"), key("sam")
    trust(("ada", first), ("sam", second))
    completed = verify(sign("ada", first, generic), sign("sam", second, generic))
    assert completed["review_status"] == "two_approval_signatures_verified"
    assert completed["method"] == "holdout-review-target-v1"
