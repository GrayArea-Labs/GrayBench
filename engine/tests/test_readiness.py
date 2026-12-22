import json

import pytest

from graybench import cli
from graybench.readiness import (
    check_credentials,
    check_datasets,
    check_docker,
    check_images,
    readiness,
)

MISSING_DOCKER = "graybench-no-such-docker"


def model_spec(tmp_path, **fields):
    path = tmp_path / "model.json"
    spec = {
        "adapter": "openai-chat",
        "model": "test-model",
        "base_url": "https://api.openai.com/v1",
        **fields,
    }
    path.write_text(json.dumps(spec), encoding="utf-8")
    return path


def test_missing_docker_fails(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    result = check_docker(MISSING_DOCKER, timeout=5)
    assert result["status"] == "failed"


def test_datasets_report_missing_files_per_suite(tmp_path):
    assert check_datasets(None)[0]["status"] == "skipped"
    results = check_datasets(tmp_path)
    assert [item["name"] for item in results] == ["dataset:normal", "dataset:hard"]
    assert {item["status"] for item in results} == {"missing"}


def test_images_skip_without_a_lock_and_report_absent_images(tmp_path):
    assert check_images(tmp_path / "absent.json")[0]["status"] == "skipped"
    lock = tmp_path / "images.lock.json"
    lock.write_text(
        json.dumps(
            {
                "schema": "graybench-images-lock-v1",
                "images": {
                    "evaluator": {
                        "id": "sha256:" + "0" * 64,
                        "source": "pin",
                        "recorded_at": "2026-12-22T00:00:00+00:00",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (result,) = check_images(lock, MISSING_DOCKER)
    assert (result["name"], result["status"]) == ("image:evaluator", "missing")
    lock.write_text("{", encoding="utf-8")
    assert check_images(lock)[0]["status"] == "failed"


def test_credentials_report_presence_without_the_value(tmp_path, monkeypatch):
    assert check_credentials(None)[0]["status"] == "skipped"
    path = model_spec(tmp_path, credential_env="GRAYBENCH_TEST_READINESS_KEY")
    monkeypatch.delenv("GRAYBENCH_TEST_READINESS_KEY", raising=False)
    assert check_credentials(path)[0]["status"] == "missing"
    secret = "sk-test-readiness-value"
    monkeypatch.setenv("GRAYBENCH_TEST_READINESS_KEY", secret)
    (result,) = check_credentials(path)
    assert result["status"] == "ok"
    assert secret not in json.dumps(result)
    assert check_credentials(model_spec(tmp_path))[0]["status"] == "ok"
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    assert check_credentials(tmp_path / "bad.json")[0]["status"] == "failed"


def test_doctor_check_exits_nonzero_when_a_check_fails(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    assert readiness(docker=MISSING_DOCKER)["ready"] is False
    with pytest.raises(SystemExit) as stopped:
        cli.main(["doctor", "--check", "--docker", MISSING_DOCKER, "--cache", str(tmp_path)])
    assert stopped.value.code == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["readiness"]["ready"] is False
    assert "python" in printed


def test_doctor_without_check_keeps_its_output(capsys):
    cli.main(["doctor"])
    assert "readiness" not in json.loads(capsys.readouterr().out)
