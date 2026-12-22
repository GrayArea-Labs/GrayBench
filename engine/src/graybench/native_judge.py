"""Host supervisor for native same-process pinned QHE reproduction.

Candidate and pinned test share an interpreter by design. This preserves Python/Qiskit
semantics but cannot certify resistance to deliberate same-process test tampering.
"""

import hashlib
import json
import math
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from graybench.contracts import NATIVE_TIMING_POLICY
from graybench.datasets import JudgeTask
from graybench.docker_runtime import (
    THREAD_POLICY,
    DockerRuntimeError,
    bind_local_docker,
    docker_runtime_manifest,
    prepare_readonly_bind_tree,
)
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.native_assembly import native_payload
from graybench.native_cohort import NativeCohort, task_key, validate_native_cohort
from graybench.native_startup import NATIVE_STARTUP_RECHECK_POLICY, retryable_native_startup
from graybench.native_worker import EXECUTION_START, WORKER_READY

WORKER = Path(__file__).with_name("native_worker.py")
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
MAX_RESULT_BYTES = 16 * 1024
NATIVE_EXIT_POLICY = "docker-confirmed-candidate-exit-v1"
# native_worker.py returns 2 for its own payload and result-file failures.
WORKER_FAILURE_EXIT = 2
# SIGILL, SIGABRT, SIGBUS, SIGFPE and SIGSEGV come from the process itself.
CRASH_SIGNALS = frozenset({4, 6, 7, 8, 11})


def container_state(executable: str, name: str, env: dict) -> dict | None:
    """Read the exit state Docker recorded for a stopped native container."""
    try:
        inspected = subprocess.run(
            [executable, "inspect", "--format", "{{json .State}}", name],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
            env=env,
        )
        if inspected.returncode != 0:
            return None
        state = json.loads(inspected.stdout)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return None
    if not isinstance(state, dict):
        return None
    return {
        **{key: state.get(key) for key in ("Status", "Running", "Paused", "ExitCode", "OOMKilled")},
        "reported_error": state.get("Error") != "",
    }


def candidate_exit_reason(code, state) -> str | None:
    """Name a Docker-confirmed exit caused by code in the container, else None."""
    if (
        state is None
        or type(code) is not int
        or code <= 0
        or state["Status"] != "exited"
        or state["Running"] is not False
        or state["Paused"] is not False
        or state["reported_error"]
        or type(state["ExitCode"]) is not int
        or state["ExitCode"] != code
        or type(state["OOMKilled"]) is not bool
    ):
        return None
    if state["OOMKilled"]:
        return "native_memory_kill"
    if (0 < code < 125 and code != WORKER_FAILURE_EXIT) or code - 128 in CRASH_SIGNALS:
        return "native_candidate_exit"
    return None


def native_command(
    *,
    docker: str,
    image: str,
    name: str,
    mount_dir: Path,
    result_dir: Path,
    memory_bytes: int,
    cpus: float,
    pids_limit: int,
    tmpfs_bytes: int,
    mark_execution: bool = False,
    handshake: bool = False,
) -> list[str]:
    """Construct one isolated Docker invocation without credential or user mounts."""
    return [
        docker,
        "run",
        "--pull=never",
        "-i",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        str(pids_limit),
        "--memory",
        str(memory_bytes),
        "--memory-swap",
        str(memory_bytes),
        "--cpus",
        str(cpus),
        "--user",
        "65534:65534",
        "--tmpfs",
        f"/tmp:rw,nosuid,nodev,mode=1777,size={tmpfs_bytes}",
        "--mount",
        f"type=bind,source={mount_dir.resolve()},target=/native,readonly",
        "--mount",
        f"type=bind,source={result_dir.resolve()},target=/result",
        "--workdir",
        "/tmp",
        "--env",
        "HOME=/tmp",
        "--env",
        "OMP_NUM_THREADS=1",
        "--env",
        "RAYON_NUM_THREADS=1",
        image,
        "python",
        "-u",
        "/native/native_worker.py",
        "/result/result.json",
        *(
            ["--host-handshake"]
            if handshake
            else ["--mark-execution-start"]
            if mark_execution
            else []
        ),
    ]


class NativeJudge:
    track = "qhe-pinned-native-v1"

    def __init__(
        self,
        cohort: NativeCohort,
        tasks: tuple[JudgeTask, ...],
        *,
        cache: Path,
        docker: str = "docker",
        timeout: float = 120,
        startup_timeout: float = 15,
        output_limit: int = 1024 * 1024,
        memory_bytes: int = 2 * 1024**3,
        cpus: float = 2,
        pids_limit: int = 64,
        tmpfs_bytes: int = 64 * 1024**2,
    ):
        if (
            not math.isfinite(timeout)
            or timeout <= 0
            or not math.isfinite(startup_timeout)
            or startup_timeout <= 0
            or not math.isfinite(cpus)
            or cpus <= 0
            or type(output_limit) is not int
            or not 1024 <= output_limit <= 16 * 1024**2
            or type(memory_bytes) is not int
            or memory_bytes < 128 * 1024**2
            or type(pids_limit) is not int
            or pids_limit < 2
            or type(tmpfs_bytes) is not int
            or tmpfs_bytes < 1024**2
        ):
            raise ValueError("Invalid native resource limit")
        self.cohort, self.tasks, self.cache = cohort, tasks, cache
        self.image, self.extraction = cohort.image, cohort.extraction
        self.docker, self.timeout, self.output_limit = docker, timeout, output_limit
        self.startup_timeout = startup_timeout
        self.memory_bytes, self.cpus = memory_bytes, cpus
        self.pids_limit, self.tmpfs_bytes = pids_limit, tmpfs_bytes

    def configuration(self, task: JudgeTask) -> tuple[dict, dict]:
        key = task_key(task)
        if self.cohort.task_digests.get(key) != task.digest:
            raise ValueError("Native task differs from frozen cohort")
        manifest = {
            "track": self.track,
            "suite": self.cohort.suite,
            "population": self.cohort.population,
            "cohort_digest": self.cohort.digest,
            "task_key": key,
            "task_digest": task.digest,
            "image": self.cohort.image,
            "docker_runtime": docker_runtime_manifest(),
            "extraction": self.cohort.extraction,
            "worker_sha256": hashlib.sha256(WORKER.read_bytes()).hexdigest(),
            "assembly_sha256": hashlib.sha256(
                Path(__file__).with_name("native_assembly.py").read_bytes()
            ).hexdigest(),
            "supervisor_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "timeout_seconds": self.timeout,
            "startup_timeout_seconds": self.startup_timeout,
            "timing_policy": NATIVE_TIMING_POLICY,
            "startup_recheck_policy": NATIVE_STARTUP_RECHECK_POLICY,
            "output_limit": self.output_limit,
            "payload_limit": MAX_PAYLOAD_BYTES,
            "result_limit": MAX_RESULT_BYTES,
            "memory_bytes": self.memory_bytes,
            "cpus": self.cpus,
            "pids_limit": self.pids_limit,
            "tmpfs_bytes": self.tmpfs_bytes,
            "thread_policy": THREAD_POLICY,
            "result_channel": "isolated-ephemeral-host-bind-v1",
            "exit_policy": NATIVE_EXIT_POLICY,
            "release_eligible": False,
            "integrity_limit": "same_process_candidate_can_inspect_or_tamper_with_test",
        }
        if self.cohort.exception_policy != "conservative_unattributed_v1":
            manifest["exception_policy"] = self.cohort.exception_policy
        if self.cohort.namespace_policy != "shared_globals_v1":
            manifest["namespace_policy"] = self.cohort.namespace_policy
        return {}, manifest

    def evaluate(self, task: JudgeTask, completion: str) -> Judgment:
        _, manifest = self.configuration(task)
        digest = identity(manifest)
        validate_native_cohort(self.cohort, self.tasks, cache=self.cache)
        payload = native_payload(
            task, completion, self.cohort.extraction, namespace_policy=self.cohort.namespace_policy
        )
        if self.cohort.exception_policy != "conservative_unattributed_v1":
            payload["exception_policy"] = self.cohort.exception_policy
        evidence = {
            "manifest": manifest,
            "completion_sha256": payload["completion_sha256"],
            "extraction_method": payload["extraction_method"],
        }
        if "completion_digest_encoding" in payload:
            evidence["completion_digest_encoding"] = payload["completion_digest_encoding"]
        if "extraction_error" in payload:
            return Judgment(
                "candidate_error", digest, {**evidence, "detail": payload["extraction_error"]}
            )
        evidence["code_sha256"] = payload["code_sha256"]
        wire = canonical(payload)
        if len(wire) > MAX_PAYLOAD_BYTES:
            return Judgment("candidate_error", digest, {**evidence, "reason": "payload_limit"})
        first = self._execute(wire, digest, evidence)
        if first.outcome != "infrastructure_error" or not retryable_native_startup(first.evidence):
            return first
        second = self._execute(wire, digest, evidence)
        prior = {key: value for key, value in first.evidence.items() if key != "manifest"}
        return Judgment(
            second.outcome,
            second.judge_digest,
            {**second.evidence, "native_startup_recheck": prior},
        )

    def _execute(self, wire: bytes, digest: str, evidence: dict) -> Judgment:
        name = "graybench-native-" + uuid.uuid4().hex
        evidence = {
            **evidence,
            "native_container": name,
            "native_payload_sha256": hashlib.sha256(wire).hexdigest(),
        }
        output = [bytearray(), bytearray()]
        total = [0]
        lock = threading.Lock()
        exceeded = threading.Event()
        readiness_observed = threading.Event()
        execution_observed = threading.Event()
        capture_failed = threading.Event()
        ready_at = None
        execution_started_at = None
        process = None
        readers = []
        writer = None
        timed_out = False
        started = False
        startup_timed_out = False
        launch_error = None
        cleanup_verified = False
        exit_state = None
        with tempfile.TemporaryDirectory(prefix="graybench-native-") as directory:
            root = Path(directory)
            try:
                runtime = bind_local_docker(self.docker, root)
            except DockerRuntimeError:
                return Judgment(
                    "infrastructure_error", digest, {**evidence, "reason": "docker_launch"}
                )
            docker_env = runtime.environment()
            source_dir, result_dir = root / "source", root / "result"
            source_dir.mkdir()
            result_dir.mkdir()
            shutil.copyfile(WORKER, source_dir / "native_worker.py")
            prepare_readonly_bind_tree(source_dir)
            if os.name == "posix":
                result_dir.chmod(0o733)
            command = native_command(
                docker=runtime.executable,
                image=self.cohort.image,
                name=name,
                mount_dir=source_dir,
                result_dir=result_dir,
                memory_bytes=self.memory_bytes,
                cpus=self.cpus,
                pids_limit=self.pids_limit,
                tmpfs_bytes=self.tmpfs_bytes,
                handshake=True,
            )

            def drain(stream, buffer, is_stdout):
                nonlocal ready_at, execution_started_at
                read = getattr(stream, "read1", stream.read)
                try:
                    chunk = stream.readline(len(WORKER_READY)) if is_stdout else read(8192)
                    if is_stdout and chunk == WORKER_READY:
                        ready_at = time.monotonic()
                        readiness_observed.set()
                        chunk = stream.readline(len(EXECUTION_START))
                        if chunk == EXECUTION_START:
                            execution_started_at = time.monotonic()
                            execution_observed.set()
                            chunk = read(8192)
                    while chunk:
                        with lock:
                            remaining = max(0, self.output_limit - total[0])
                            taken = chunk[:remaining]
                            buffer.extend(taken)
                            total[0] += len(taken)
                            overflow = len(chunk) > remaining
                        if overflow:
                            exceeded.set()
                            if process.poll() is None:
                                process.kill()
                            return
                        chunk = read(8192)
                except (OSError, ValueError):
                    capture_failed.set()
                finally:
                    if is_stdout:
                        readiness_observed.set()
                        execution_observed.set()
                    stream.close()

            def send():
                try:
                    with process.stdin as stream:
                        stream.write(wire)
                        stream.flush()
                except OSError:
                    pass

            try:
                startup_deadline = time.monotonic() + self.startup_timeout
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=docker_env,
                )
                readers = [
                    threading.Thread(target=drain, args=(stream, buffer, index == 0), daemon=True)
                    for index, (stream, buffer) in enumerate(
                        zip((process.stdout, process.stderr), output, strict=True)
                    )
                ]
                for reader in readers:
                    reader.start()
                ready_or_eof = readiness_observed.wait(
                    timeout=max(0, startup_deadline - time.monotonic())
                )
                if (
                    ready_at is not None
                    and time.monotonic() < startup_deadline
                    and process.poll() is None
                    and not exceeded.is_set()
                    and not capture_failed.is_set()
                ):
                    writer = threading.Thread(target=send, daemon=True)
                    writer.start()
                    marker_or_eof = execution_observed.wait(
                        timeout=max(0, startup_deadline - time.monotonic())
                    )
                    observed_at = execution_started_at
                    started = observed_at is not None and observed_at < startup_deadline
                    if started:
                        process.wait(timeout=max(0, observed_at + self.timeout - time.monotonic()))
                    else:
                        startup_timed_out = not marker_or_eof or observed_at is not None
                else:
                    startup_timed_out = not ready_or_eof or time.monotonic() >= startup_deadline
            except subprocess.TimeoutExpired:
                timed_out = True
            except OSError as exc:
                launch_error = type(exc).__name__
            finally:
                try:
                    if process is not None and process.poll() is None:
                        try:
                            process.kill()
                            process.wait(timeout=10)
                        except (OSError, subprocess.TimeoutExpired):
                            capture_failed.set()
                    if writer is not None:
                        writer.join(timeout=2)
                    elif process is not None:
                        process.stdin.close()
                    for reader in readers:
                        reader.join(timeout=2)
                    if any(reader.is_alive() for reader in readers) or (
                        writer is not None and writer.is_alive()
                    ):
                        capture_failed.set()
                finally:
                    if process is not None:
                        client_exited = type(process.poll()) is int
                        if (
                            client_exited
                            and process.returncode != 0
                            and started
                            and not timed_out
                            and not exceeded.is_set()
                        ):
                            # Inspect before removal; Docker forgets the exit state after rm.
                            exit_state = container_state(runtime.executable, name, docker_env)
                        try:
                            removed = subprocess.run(
                                [runtime.executable, "rm", "--force", name],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=15,
                                check=False,
                                env=docker_env,
                            )
                            cleanup_verified = client_exited and removed.returncode == 0
                        except (OSError, subprocess.TimeoutExpired):
                            pass

            if process is None:
                return Judgment(
                    "infrastructure_error",
                    digest,
                    {**evidence, "reason": "docker_launch", "exception": launch_error},
                )
            evidence = {
                **evidence,
                "exit_code": process.returncode,
                "stdout": output[0].decode("utf-8", errors="replace"),
                "stderr": output[1].decode("utf-8", errors="replace"),
                "output_bytes": total[0],
                "native_worker_ready": ready_at is not None,
                "native_payload_released": writer is not None,
                "native_execution_started": started,
                "native_cleanup_verified": cleanup_verified,
            }
            if launch_error is not None:
                return Judgment(
                    "infrastructure_error",
                    digest,
                    {**evidence, "reason": "docker_launch", "exception": launch_error},
                )
            if capture_failed.is_set():
                return Judgment(
                    "infrastructure_error",
                    digest,
                    {**evidence, "reason": "native_capture_incomplete"},
                )
            if not started:
                if exceeded.is_set():
                    reason = "native_startup_output_limit"
                elif startup_timed_out:
                    reason = "native_startup_timeout"
                else:
                    reason = "native_start_not_observed"
                return Judgment("infrastructure_error", digest, {**evidence, "reason": reason})
            if not cleanup_verified:
                return Judgment(
                    "infrastructure_error",
                    digest,
                    {**evidence, "reason": "native_cleanup_unverified"},
                )
            if timed_out:
                return Judgment("timeout", digest, {**evidence, "reason": "native_timeout"})
            if exceeded.is_set():
                return Judgment(
                    "candidate_error", digest, {**evidence, "reason": "native_output_limit"}
                )
            if process.returncode != 0:
                evidence["container_state"] = exit_state
                reason = candidate_exit_reason(process.returncode, exit_state)
                if reason is not None:
                    return Judgment("candidate_error", digest, {**evidence, "reason": reason})
                return Judgment(
                    "infrastructure_error", digest, {**evidence, "reason": "native_process_nonzero"}
                )
            return self._result(result_dir / "result.json", digest, evidence)

    def _result(self, path: Path, digest: str, evidence: dict) -> Judgment:
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RESULT_BYTES:
                raise ValueError("Native result is not one bounded regular file")
            data = path.read_bytes()
            if len(data) != info.st_size or len(data) > MAX_RESULT_BYTES:
                raise ValueError("Native result size changed after container exit")
            result = json.loads(data)
            if (
                not isinstance(result, dict)
                or result.get("completed") is not True
                or result.get("status")
                not in {"pass", "fail", "candidate_error", "infrastructure_error"}
                or not isinstance(result.get("phase"), str)
                or set(result) - {"completed", "status", "phase", "exception_type", "detail"}
            ):
                raise ValueError("Malformed native completion envelope")
            return Judgment(
                result["status"],
                digest,
                {
                    **evidence,
                    "worker_result": result,
                    "result_artifact": {
                        "name": "result.json",
                        "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "capture": "isolated-ephemeral-host-bind-v1",
                    },
                },
            )
        except FileNotFoundError:
            return Judgment(
                "candidate_error", digest, {**evidence, "reason": "missing_native_completion"}
            )
        except (OSError, ValueError, TypeError) as exc:
            return Judgment(
                "infrastructure_error",
                digest,
                {**evidence, "reason": "native_result_unverified", "exception": type(exc).__name__},
            )
