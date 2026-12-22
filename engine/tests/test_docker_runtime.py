import json
import os
import stat
from types import SimpleNamespace

import pytest

from graybench.native_judge import native_command
from graybench.protected_value_runner import value_command


@pytest.mark.skipif(os.name != "posix", reason="POSIX bind mount permissions")
def test_readonly_bind_tree_is_accessible_beneath_a_private_host_parent(tmp_path):
    from graybench.docker_runtime import prepare_readonly_bind_tree

    private = tmp_path / "private"
    tree = private / "worker"
    package = tree / "package"
    package.mkdir(parents=True)
    for directory in (private, tree, package):
        directory.chmod(0o700)
    module = package / "worker.py"
    module.write_text("pass", encoding="utf-8")
    module.chmod(0o600)

    prepare_readonly_bind_tree(tree)

    assert stat.S_IMODE(private.stat().st_mode) == 0o700
    assert stat.S_IMODE(tree.stat().st_mode) == 0o755
    assert stat.S_IMODE(package.stat().st_mode) == 0o755
    assert stat.S_IMODE(module.stat().st_mode) == 0o644


def test_native_and_value_workers_never_pull_images(tmp_path):
    options = {
        "docker": "docker",
        "image": "sha256:" + "a" * 64,
        "name": "fixture",
        "memory_bytes": 2 * 1024**3,
        "cpus": 2,
        "pids_limit": 64,
        "tmpfs_bytes": 64 * 1024**2,
    }
    commands = (
        native_command(mount_dir=tmp_path, result_dir=tmp_path, **options),
        value_command(source_dir=tmp_path, **options),
    )
    for command in commands:
        assert command[:2] == ["docker", "run"]
        assert command.count("--pull=never") == 1
        assert command.index("--pull=never") < command.index(options["image"])


@pytest.mark.parametrize("host", ["unix:///run/graybench.sock", "npipe:////./pipe/graybench"])
def test_bound_endpoint_uses_a_clean_config_and_survives_context_drift(monkeypatch, tmp_path, host):
    from graybench.docker_runtime import bind_local_docker

    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("DOCKER_CONTEXT", "graybench-fixture")
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path / "user-config"))
    monkeypatch.setenv("DOCKER_CUSTOM_HEADERS", "irrelevant=fixture")
    monkeypatch.setenv("HTTPS_PROXY", "http://example.invalid:3128")
    user = tmp_path / "user-config"
    user.mkdir()
    original = b'{"proxies":{"default":{"httpsProxy":"http://example.invalid:3128"}}}'
    (user / "config.json").write_bytes(original)

    def inspect(command, **_):
        assert command[-2:] == ["--", "graybench-fixture"]
        return SimpleNamespace(stdout=json.dumps(host).encode())

    monkeypatch.setattr("graybench.docker_runtime.subprocess.run", inspect)
    monkeypatch.setattr("graybench.docker_runtime.resolve_docker_executable", lambda name: name)
    bound = bind_local_docker("docker", tmp_path)
    monkeypatch.setenv("DOCKER_CONTEXT", "another")
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid:2375")
    assert bind_local_docker(bound, tmp_path) is bound
    env = bound.environment()
    assert env["DOCKER_HOST"] == host and bound.endpoint == host
    assert "DOCKER_CONTEXT" not in env and "DOCKER_CUSTOM_HEADERS" not in env
    assert "HTTPS_PROXY" not in env
    assert env["DOCKER_CONFIG"] == str(bound.config)
    assert (bound.config / "config.json").read_bytes() == b"{}"
    assert (user / "config.json").read_bytes() == original


def test_worker_launchers_fail_closed_on_remote_endpoint(monkeypatch, task):
    from test_protected_value_runner import contract

    from graybench.datasets import JudgeTask
    from graybench.judge import ProtectedJudge
    from graybench.protected_value_contract import ValueCall
    from graybench.protected_value_runner import ValueRunner
    from graybench.sandbox import Candidate, SandboxInfrastructureError
    from graybench.upstream import UpstreamJudge

    def forbidden(*_args, **_kwargs):
        pytest.fail("An unsupported Docker endpoint must stop before launching a process")

    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid:2375")
    monkeypatch.setattr("subprocess.Popen", forbidden)
    monkeypatch.setattr("subprocess.run", forbidden)
    image = "sha256:" + "a" * 64
    code = "def answer(x):\n    return x + 1\n"
    pinned = JudgeTask(
        public=task,
        canonical_solution=code,
        upstream_test="def check(candidate): assert candidate(1) == 2",
        upstream_difficulty="fixture",
    )
    with pytest.raises(SandboxInfrastructureError) as stopped:
        Candidate(code, image=image)
    assert stopped.value.evidence["candidate_authorized"] is False
    assert UpstreamJudge(image=image).evaluate(pinned, code).outcome == "infrastructure_error"
    assert (
        ProtectedJudge(image=image).evaluate({}, oracle="task20-ghz-state-v1").outcome
        == "infrastructure_error"
    )
    values = ValueRunner(image=image).execute(contract(), code, (ValueCall(args=(1,)),))
    assert values.outcome == "infrastructure_error"


def fake_executable(folder, name="docker"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.exe" if os.name == "nt" else name)
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


def test_bare_docker_name_skips_working_directory_and_relative_path_entries(monkeypatch, tmp_path):
    from graybench.docker_runtime import resolve_docker_executable

    planted = fake_executable(tmp_path / "work")
    trusted = fake_executable(tmp_path / "bin")
    monkeypatch.chdir(planted.parent)
    monkeypatch.setenv("PATH", os.pathsep.join((".", "work", str(trusted.parent))))
    assert os.path.samefile(resolve_docker_executable("docker"), trusted)


def test_missing_docker_fails_closed_before_any_process(monkeypatch, tmp_path):
    from graybench.docker_runtime import DockerRuntimeError, bind_local_docker

    fake_executable(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", ".")
    monkeypatch.setattr(
        "graybench.docker_runtime.subprocess.run",
        lambda *_a, **_k: pytest.fail("A bare name must not reach CreateProcess"),
    )
    with pytest.raises(DockerRuntimeError, match="absolute PATH"):
        bind_local_docker("docker", tmp_path)


def test_bound_runtime_launches_the_resolved_absolute_executable(monkeypatch, tmp_path):
    from graybench.docker_runtime import bind_local_docker

    trusted = fake_executable(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(trusted.parent))
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    launched = []

    def inspect(command, **_):
        launched.append(command[0])
        return SimpleNamespace(stdout=json.dumps("unix:///run/graybench.sock").encode())

    monkeypatch.setattr("graybench.docker_runtime.subprocess.run", inspect)
    runtime = bind_local_docker("docker", tmp_path)
    assert os.path.isabs(runtime.executable)
    assert os.path.samefile(runtime.executable, trusted)
    assert launched == [runtime.executable]
    explicit = str(trusted)
    (tmp_path / "explicit").mkdir()
    assert bind_local_docker(explicit, tmp_path / "explicit").executable == explicit
