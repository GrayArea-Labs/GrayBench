import json
import shutil
import subprocess
from hashlib import sha256

import pytest
from test_holdout import screen as screen
from test_holdout_preflight import preflight as preflight

from graybench.cli import main
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.reference_scan import run_evidence_cases
from graybench.upstream_evidence import capture_judgment


@pytest.fixture
def qualified_controls(preflight, tmp_path, monkeypatch, capsys):
    freeze, rows, plan, split, controls = preflight
    freeze(rows)
    report = tmp_path / "private-report.json"
    target = tmp_path / "target.json"
    evidence = tmp_path / "evidence.jsonl"
    admission = tmp_path / "admission.json"

    def fixture_evaluate(judge, task, completion):
        from graybench.extraction import extract

        code = extract(completion, task.public, judge.extraction).code
        _, manifest = judge.configuration(task)
        outcome = "fail" if "return 1" in completion else "pass"
        call = {"kind": "call", "sequence": 1, "graph": {}}
        response = {
            "sequence": 1,
            "outcome": "returned",
            "response": {"protocol": 4, "sequence": 1, "graph": {}, "exception": None},
        }
        verdict, capture = capture_judgment(
            canonical({"kind": "judgment", "outcome": outcome, "evidence": {"calls": 1}}) + b"\n",
            limit=1024,
        )
        return Judgment(
            outcome,
            identity(manifest),
            {
                "manifest": manifest,
                "termination_source": "trusted_judgment",
                "trusted_judgment": verdict,
                "trusted_judgment_artifact": capture,
                "calls": 1,
                "transcript": [
                    {
                        "call": identity(call),
                        "response": identity(response),
                        "call_data": call,
                        "response_data": response,
                    }
                ],
                "completion_sha256": sha256(completion.encode()).hexdigest(),
                "extracted_code_sha256": sha256(code.encode()).hexdigest(),
                "public_task_digest": task.public.digest,
            },
        )

    def invoke(*args):
        capsys.readouterr()
        monkeypatch.setattr("sys.argv", ["graybench", *map(str, args)])
        main()
        return json.loads(capsys.readouterr().out)

    common = (split, tmp_path, report, target, controls, plan)
    with monkeypatch.context() as patch:
        patch.setattr("graybench.upstream.UpstreamJudge.evaluate", fixture_evaluate)
        patch.setattr(
            "graybench.cli.holdout.bind_campaign_runtime", lambda docker, resources: docker
        )
        assert invoke("holdout-preflight", *common, evidence)["state"] == "passed"
    return invoke, (*common, evidence, admission), evidence, admission


def test_admission_requires_complete_exact_qualification(qualified_controls, capsys):
    invoke, inputs, evidence, admission = qualified_controls
    full = evidence.read_bytes()
    evidence.write_bytes(b"".join(full.splitlines(keepends=True)[:3]))
    with pytest.raises(SystemExit):
        invoke("holdout-admission-target", *inputs)
    assert "passing holdout qualification" in capsys.readouterr().err
    assert not admission.exists()

    evidence.write_bytes(full)
    result = invoke("holdout-admission-target", *inputs)
    target = json.loads(admission.read_bytes())
    assert target["qualification_evidence_sha256"] == sha256(full).hexdigest()
    assert target["planned_controls"] == 6
    assert result["target_digest"] == identity(target)
    assert b"PRIVATE_TEST_MARKER" not in admission.read_bytes()
    assert b"return value" not in admission.read_bytes()


@pytest.fixture
def signed_controls(qualified_controls, tmp_path):
    invoke, inputs, evidence, admission = qualified_controls
    executable = shutil.which("ssh-keygen")
    if executable is None:
        pytest.skip("OpenSSH is required for real admission signatures")
    result = invoke("holdout-admission-target", *inputs)
    notes = tmp_path / "notes.json"
    notes.write_bytes(
        canonical(
            {
                "assessment": "Fixture authorship and provenance review.",
                "overlap_dispositions": [],
                "oracle_assessment": "Fixture assessment of the three controls per task.",
            }
        )
    )
    signers = tmp_path / "allowed-signers"
    reviews = []
    trust = []
    for principal in ("reviewer-one", "reviewer-two", "independent-author-example"):
        key = tmp_path / f"key-{principal}"
        subprocess.run(
            [executable, "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
            capture_output=True,
            check=True,
            timeout=15,
        )
        statement = tmp_path / f"statement-{principal}.json"
        signature = tmp_path / f"signature-{principal}"
        invoke("holdout-admission-statement", admission, principal, "approve", notes, statement)
        signature.write_bytes(
            subprocess.run(
                [
                    executable,
                    "-Y",
                    "sign",
                    "-f",
                    str(key),
                    "-n",
                    "graybench-holdout-admission-v1@github.com",
                ],
                input=statement.read_bytes(),
                capture_output=True,
                check=True,
                timeout=15,
            ).stdout
        )
        trust.append(
            principal.encode()
            + b" "
            + b" ".join(key.with_suffix(".pub").read_bytes().split()[:2])
            + b"\n"
        )
        reviews.append(("--review", statement, notes, signature))
    signers.write_bytes(b"".join(trust))

    return invoke, inputs, evidence, result["target_digest"], signers, reviews


def test_admission_replays_qualification_and_independent_signatures(signed_controls, capsys):
    invoke, inputs, evidence, target_digest, signers, reviews = signed_controls
    proof = invoke("holdout-admission-verify", *inputs, signers, *reviews[1], *reviews[0])
    assert proof["status"] == "admitted"
    assert proof["target_digest"] == target_digest
    assert proof["publication_eligible"] is False
    pending = invoke("holdout-admission-verify", *inputs, signers, *reviews[0])
    assert pending["status"] == "awaiting_approvals"

    with pytest.raises(SystemExit):
        invoke("holdout-admission-verify", *inputs, signers, *reviews[0], *reviews[2])
    assert "distinct from every declared author" in capsys.readouterr().err

    saved = evidence.read_bytes()
    evidence.unlink()
    # Use the same verified control outcomes in a differently timed, valid chain.
    rows = [json.loads(line) for line in saved.splitlines()]
    header = rows[0]["event"]
    by_key = {
        row["event"]["task_key"]: row["event"] for row in rows if row["event"]["kind"] == "result"
    }
    run_evidence_cases(
        [(key, header["tasks"][key], key) for key in by_key],
        lambda key: Judgment(
            by_key[key]["outcome"], by_key[key]["judge_digest"], by_key[key]["evidence"]
        ),
        evidence,
        purpose=header["purpose"],
        selection=header["selection"],
    )
    with pytest.raises(SystemExit):
        invoke("holdout-admission-verify", *inputs, signers, *reviews[0], *reviews[1])
    assert "differs from the replayed qualification" in capsys.readouterr().err
