"""Every judge container pins swap to its memory limit and gives Rayon one thread."""

import os

import pytest

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.docker_runtime import THREAD_POLICY
from graybench.judge import ProtectedJudge
from graybench.native_judge import native_command
from graybench.protected_value_runner import value_command
from graybench.sandbox import Candidate
from graybench.upstream import UpstreamJudge

IMAGE = "sha256:" + "1" * 64


class Launched(Exception):
    def __init__(self, args):
        super().__init__("launch captured")
        self.args_list = list(args)


def capture(monkeypatch, module):
    launched = []

    def popen(args, **_kwargs):
        launched.append(list(args))
        raise Launched(args)

    monkeypatch.setattr(f"graybench.{module}.subprocess.Popen", popen)
    monkeypatch.setattr(f"graybench.{module}.subprocess.run", lambda *_a, **_k: None)
    return launched


def option(args, flag):
    return [args[i + 1] for i, value in enumerate(args) if value == flag]


def assert_bounded(args):
    assert option(args, "--memory-swap") == option(args, "--memory")
    assert len(option(args, "--memory")) == 1
    environment = option(args, "--env")
    assert "OMP_NUM_THREADS=1" in environment
    assert "RAYON_NUM_THREADS=1" in environment


def task():
    return JudgeTask(
        public=PublicTask(
            suite="hard",
            task_id="fixture",
            family_id="fixture",
            prompt="Implement answer(x).",
            entry_point="answer",
            prompt_format="standalone_function",
        ),
        canonical_solution="private",
        upstream_test="def check(candidate):\n    assert True",
        upstream_difficulty="fixture",
    )


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_protected_judge_container_has_no_extra_swap_and_one_rayon_thread(monkeypatch):
    launched = capture(monkeypatch, "judge")
    judge = ProtectedJudge(image=IMAGE)
    with pytest.raises(Launched):
        judge.evaluate({}, oracle="task20-ghz-state-v1")
    assert_bounded(launched[0])
    manifest = judge.manifest("task20-ghz-state-v1")
    assert manifest["memory_swap_bytes"] == manifest["memory_bytes"] == 4 * 1024**3
    assert manifest["thread_policy"] == THREAD_POLICY


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_upstream_judge_container_has_no_extra_swap_and_one_rayon_thread(monkeypatch):
    launched = capture(monkeypatch, "upstream")
    judge = UpstreamJudge(image=IMAGE)
    with pytest.raises(Launched):
        judge.evaluate(task(), "def answer(x): return x")
    assert_bounded(launched[0])
    _, manifest = judge.configuration(task())
    assert manifest["memory_swap_bytes"] == manifest["memory_bytes"] == 4 * 1024**3
    assert manifest["thread_policy"] == THREAD_POLICY


@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_candidate_container_has_no_extra_swap_and_one_rayon_thread(monkeypatch):
    class Control:
        def __init__(self, _runtime):
            pass

        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

    monkeypatch.setattr("graybench.sandbox.ContainerControl", Control)
    launched = capture(monkeypatch, "sandbox")
    with pytest.raises(Launched):
        Candidate("def answer(x):\n    return x", image=IMAGE)
    assert_bounded(launched[0])


def test_native_and_value_commands_give_rayon_one_thread(tmp_path):
    options = {
        "docker": "docker",
        "image": IMAGE,
        "name": "fixture",
        "memory_bytes": 2 * 1024**3,
        "cpus": 2,
        "pids_limit": 64,
        "tmpfs_bytes": 64 * 1024**2,
    }
    assert_bounded(native_command(mount_dir=tmp_path, result_dir=tmp_path, **options))
    assert_bounded(value_command(source_dir=tmp_path, **options))


@pytest.mark.skipif(
    not os.environ.get("GRAYBENCH_TEST_IMAGE"), reason="Pinned Docker image required"
)
def test_pinned_candidate_runtime_sees_one_rayon_thread_and_no_swap():
    code = """import os
def answer():
    swap = None
    if os.path.exists('/sys/fs/cgroup/memory.swap.max'):
        with open('/sys/fs/cgroup/memory.swap.max') as handle:
            swap = handle.read().strip()
    return [os.environ.get('RAYON_NUM_THREADS'), swap]
"""
    with Candidate(
        code,
        image=os.environ["GRAYBENCH_TEST_IMAGE"],
        docker=os.environ.get("GRAYBENCH_DOCKER", "docker"),
    ) as candidate:
        rayon, swap = candidate.call("answer")
    assert rayon == "1"
    # cgroup v2 reports the swap allowance beyond --memory; v1 hosts expose no such file.
    assert swap in (None, "0")
