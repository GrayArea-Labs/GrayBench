"""Host-owned isolation and strict parsing for candidate-submitted JSON values.

No response from this module is a verdict. The trusted semantic oracle is a
separate process and may only conclude pass/fail from declared value semantics.
"""

import hashlib
import math
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

from graybench.docker_runtime import (
    THREAD_POLICY,
    bind_local_docker,
    docker_runtime_manifest,
    prepare_readonly_bind_tree,
)
from graybench.identity import canonical, identity
from graybench.judgment_evidence import completion_binding
from graybench.protected_value_contract import (
    FRESH_CANDIDATE_TIME_FLOOR_PER_CASE,
    FRESH_CASE_CONTAINERS_V3,
    FRESH_CASE_EXECUTIONS,
    HOST_MANAGED_REMOVAL,
    MAX_FRESH_TIMEOUT_SECONDS,
    NS_PER_SECOND,
    SEPARATE_TIMING_CASE_EXECUTIONS,
    SHARED_CASE_WORKER,
    CaseExecution,
    ProtectedValueContract,
    TrustedCaseError,
    ValueCall,
    decode_value_response,
    fresh_candidate_budgets_ns,
    retryable_startup_capture,
    validate_value,
)
from graybench.protected_value_contract import (
    value_payload as value_payload,
)

WORKER = Path(__file__).with_name("protected_value_worker.py")
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
READY_MARKER = b"graybench-protected-value-worker-ready-v1\n"
FRESH_CLEANUP_GRACE = 10.0
FRESH_STARTUP_TIMEOUT = 15.0


@dataclass(frozen=True)
class ValueExecution:
    outcome: str
    values: tuple[object, ...]
    evidence: dict


def parse_value_response(
    wire: bytes, contract: ProtectedValueContract, *, expected_count: int
) -> tuple[object, ...]:
    values = decode_value_response(wire, expected_count=expected_count)
    for value in values:
        validate_value(value, contract.result)
    return values


def value_command(
    *,
    docker: str,
    image: str,
    source_dir: Path,
    memory_bytes: int,
    cpus: float,
    pids_limit: int,
    tmpfs_bytes: int,
    name: str,
    ready_before_payload: bool = False,
    auto_remove: bool = True,
) -> list[str]:
    return [
        docker,
        "run",
        "--pull=never",
        "-i",
        *(["--rm"] if auto_remove else []),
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
        f"type=bind,source={source_dir.resolve()},target=/worker,readonly",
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
        "/worker/protected_value_worker.py",
        *(["--ready-before-payload"] if ready_before_payload else []),
    ]


class ValueRunner:
    def __init__(
        self,
        *,
        image: str,
        docker: str = "docker",
        timeout: float = 120.0,
        output_limit: int = 1024 * 1024,
        memory_bytes: int = 2 * 1024**3,
        cpus: float = 2.0,
        pids_limit: int = 64,
        tmpfs_bytes: int = 64 * 1024**2,
        case_execution: CaseExecution = SHARED_CASE_WORKER,
    ):
        if (
            re.fullmatch(r"sha256:[0-9a-f]{64}", image) is None
            or not math.isfinite(timeout)
            or timeout <= 0
            or (
                case_execution in SEPARATE_TIMING_CASE_EXECUTIONS
                and timeout > MAX_FRESH_TIMEOUT_SECONDS
            )
            or type(output_limit) is not int
            or not 1024 <= output_limit <= 16 * 1024**2
            or type(memory_bytes) is not int
            or memory_bytes < 128 * 1024**2
            or not math.isfinite(cpus)
            or cpus <= 0
            or type(pids_limit) is not int
            or pids_limit < 2
            or type(tmpfs_bytes) is not int
            or tmpfs_bytes < 1024**2
            or case_execution not in get_args(CaseExecution)
        ):
            raise ValueError("Invalid protected value runtime identity")
        self.image, self.docker, self.timeout, self.output_limit = (
            image,
            docker,
            timeout,
            output_limit,
        )
        self.memory_bytes, self.cpus, self.pids_limit = memory_bytes, cpus, pids_limit
        self.tmpfs_bytes = tmpfs_bytes
        self.case_execution = case_execution

    def manifest(self, contract: ProtectedValueContract) -> dict:
        return {
            "track": contract.track,
            "case_execution": self.case_execution,
            "contract_digest": contract.digest,
            "worker_sha256": hashlib.sha256(WORKER.read_bytes()).hexdigest(),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "image": self.image,
            "docker_runtime": docker_runtime_manifest(),
            "timeout_seconds": self.timeout,
            "output_limit": self.output_limit,
            "payload_limit": MAX_PAYLOAD_BYTES,
            "memory_bytes": self.memory_bytes,
            "cpus": self.cpus,
            "pids_limit": self.pids_limit,
            "tmpfs_bytes": self.tmpfs_bytes,
            "thread_policy": THREAD_POLICY,
            "origin_claim": "candidate_submitted_value_only",
            "release_eligible": False,
            **(
                {"cleanup_grace_seconds": FRESH_CLEANUP_GRACE}
                if self.case_execution in FRESH_CASE_EXECUTIONS
                else {}
            ),
            **(
                {
                    "startup_timeout_seconds": FRESH_STARTUP_TIMEOUT,
                    "candidate_time_floor_per_case_seconds": FRESH_CANDIDATE_TIME_FLOOR_PER_CASE,
                    "payload_release_policy": "after_observed_ready_v1",
                }
                if self.case_execution in SEPARATE_TIMING_CASE_EXECUTIONS
                else {}
            ),
            **(
                {
                    "startup_recheck_limit": 1,
                    "container_cleanup_policy": HOST_MANAGED_REMOVAL,
                }
                if self.case_execution == FRESH_CASE_CONTAINERS_V3
                else {}
            ),
        }

    def local_image_ready(self) -> bool:
        try:
            with tempfile.TemporaryDirectory(prefix="graybench-image-check-") as directory:
                runtime = bind_local_docker(self.docker, Path(directory))
                lookup = subprocess.run(
                    [runtime.executable, "image", "inspect", "--format", "{{.Id}}", self.image],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=False,
                    env=runtime.environment(),
                )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return lookup.returncode == 0 and lookup.stdout.strip() == self.image.encode("ascii")

    def execute(
        self, contract: ProtectedValueContract, completion: str, calls: tuple[ValueCall, ...]
    ) -> ValueExecution:
        manifest = self.manifest(contract)
        evidence = {
            "manifest": manifest,
            "origin_claim": "candidate_submitted_value_only",
            **completion_binding(completion),
        }
        fresh = self.case_execution in FRESH_CASE_EXECUTIONS
        if fresh:
            evidence["manifest_digest"] = identity(manifest)
            evidence["case_receipts"] = []

        def rejected(outcome, reason):
            if fresh:
                evidence["execution_outcome"] = outcome
            return ValueExecution(outcome, (), {**evidence, "reason": reason})

        try:
            payload = value_payload(contract, completion, calls)
            if fresh:
                envelope_bytes = len(canonical({**payload, "calls": []}))
                payload_bytes = envelope_bytes + max(
                    len(canonical(call)) for call in payload["calls"]
                )
            else:
                wire = canonical(payload)
                payload_bytes = len(wire)
        except TrustedCaseError:
            return rejected("infrastructure_error", "invalid_frozen_case")
        except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
            return rejected("candidate_error", type(exc).__name__)
        if payload_bytes > MAX_PAYLOAD_BYTES:
            return rejected("candidate_error", "payload_limit")
        if fresh:
            separate_timing = self.case_execution in SEPARATE_TIMING_CASE_EXECUTIONS
            setup_time = FRESH_STARTUP_TIMEOUT if separate_timing else self.timeout
            deadline = time.monotonic() + setup_time
            try:
                # Only the empty CLI configuration lives here. Case and process
                # teardown are handled in _execute, with receipts preserved.
                config = tempfile.TemporaryDirectory(
                    prefix="graybench-value-runtime-", ignore_cleanup_errors=True
                )
            except OSError:
                return rejected("infrastructure_error", "docker_runtime_unavailable")
            with config as directory:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return rejected("infrastructure_error", "aggregate_deadline_before_runtime")
                try:
                    runtime = bind_local_docker(
                        self.docker, Path(directory), timeout=min(15, remaining)
                    )
                except OSError:
                    return rejected("infrastructure_error", "docker_runtime_unavailable")
                return self._execute_fresh(
                    contract, payload, evidence, runtime, None if separate_timing else deadline
                )
        evidence["payload_sha256"] = hashlib.sha256(wire).hexdigest()
        return self._execute(contract, wire, len(calls), evidence)

    def _execute_fresh(self, contract, payload, evidence, runtime, deadline):
        calls = payload["calls"]
        remaining = self.output_limit
        per_case_ns, remaining_candidate_ns = (
            fresh_candidate_budgets_ns(self.timeout, len(calls)) if deadline is None else (0, 0)
        )
        values = []

        def finish(outcome, reason=None):
            if reason is not None:
                evidence["reason"] = reason
            evidence["execution_outcome"] = outcome
            return ValueExecution(outcome, tuple(values) if outcome == "returned" else (), evidence)

        def execute_case(wire, capture):
            if self.case_execution == FRESH_CASE_CONTAINERS_V3:
                name = "graybench-protected-value-" + uuid.uuid4().hex
                capture = {**capture, "worker_name": name}
            try:
                return self._execute(
                    contract,
                    wire,
                    1,
                    capture,
                    deadline=deadline,
                    output_limit=remaining,
                    docker_runtime=runtime,
                    **(
                        {"candidate_budget_ns": min(per_case_ns, remaining_candidate_ns)}
                        if deadline is None
                        else {}
                    ),
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                return ValueExecution(
                    "infrastructure_error",
                    (),
                    {**capture, "reason": "case_host_error", "error_type": type(exc).__name__},
                )

        for call in calls:
            if deadline is not None and time.monotonic() >= deadline:
                return finish("infrastructure_error", "aggregate_deadline_between_cases")
            if remaining <= 0:
                return finish("candidate_error", "aggregate_output_limit")
            wire = canonical({**payload, "calls": [call]})
            capture = {
                "manifest": evidence["manifest"],
                "payload_sha256": hashlib.sha256(wire).hexdigest(),
            }
            executed = execute_case(wire, capture)
            startup_failure = None
            if (
                self.case_execution == FRESH_CASE_CONTAINERS_V3
                and executed.outcome == "infrastructure_error"
                and retryable_startup_capture(executed.evidence)
            ):
                startup_failure = {
                    key: value
                    for key, value in executed.evidence.items()
                    if key not in {"manifest", "manifest_digest"}
                }
                executed = execute_case(wire, capture)
            receipt = {
                "call": call,
                "call_digest": identity(call),
                "outcome": executed.outcome,
                "capture": {
                    key: value
                    for key, value in executed.evidence.items()
                    if key not in {"manifest", "manifest_digest"}
                },
            }
            if startup_failure is not None:
                receipt["capture"]["startup_recheck"] = startup_failure
            if executed.outcome == "returned":
                value = executed.values[0]
                receipt.update(value=value, value_digest=identity(value))
                values.append(value)
            evidence["case_receipts"].append(receipt)
            remaining -= executed.evidence.get("output_bytes", 0)
            remaining_candidate_ns -= executed.evidence.get("candidate_elapsed_ns", 0)
            if executed.outcome != "returned":
                return finish(executed.outcome, "case_execution_stopped")
        return finish("returned")

    def _execute(
        self,
        contract: ProtectedValueContract,
        wire: bytes,
        count: int,
        evidence: dict,
        *,
        deadline: float | None = None,
        output_limit: int | None = None,
        docker_runtime=None,
        candidate_budget_ns: int | None = None,
    ) -> ValueExecution:
        if output_limit is None:
            output_limit = self.output_limit
        fresh = self.case_execution in FRESH_CASE_EXECUTIONS
        separate_timing = candidate_budget_ns is not None
        recover_startup = self.case_execution == FRESH_CASE_CONTAINERS_V3
        name = evidence.get("worker_name") if recover_startup else None
        if name is None:
            name = "graybench-protected-value-" + uuid.uuid4().hex
        worker_cleanup = "unverified"
        client_exited_before_cleanup = False
        client_killed_by_host = False
        if recover_startup:
            evidence = {**evidence, "worker_name": name}
        output = [bytearray(), bytearray()]
        total = [0]
        lock = threading.Lock()
        exceeded = threading.Event()
        worker_started = threading.Event()
        capture_failed = threading.Event()
        payload_sent = threading.Event()
        process = None
        readers = []
        writer = None
        waiter = None
        timed_out = False
        startup_timed_out = False
        ready_ns = exit_ns = None
        candidate_deadline = None
        ready_or_exited = threading.Event()
        exited = threading.Event()
        if separate_timing:
            startup_deadline = time.monotonic_ns() + round(FRESH_STARTUP_TIMEOUT * NS_PER_SECOND)

        def remaining_seconds(deadline_ns):
            return max(0, deadline_ns - time.monotonic_ns()) / NS_PER_SECOND

        def wait_for_exit():
            nonlocal exit_ns
            try:
                process.wait()
            except OSError:
                capture_failed.set()
            finally:
                exit_ns = time.monotonic_ns()
                exited.set()
                ready_or_exited.set()

        with tempfile.TemporaryDirectory(prefix="graybench-protected-value-") as directory:
            root = Path(directory)
            try:
                runtime = bind_local_docker(
                    self.docker if docker_runtime is None else docker_runtime, root
                )
            except OSError as error:
                return ValueExecution(
                    "infrastructure_error", (), {**evidence, "reason": str(error)}
                )
            docker_env = runtime.environment()
            source_dir = root / "worker"
            source_dir.mkdir()
            shutil.copyfile(WORKER, source_dir / "protected_value_worker.py")
            prepare_readonly_bind_tree(source_dir)
            command = value_command(
                docker=runtime.executable,
                image=self.image,
                source_dir=source_dir,
                memory_bytes=self.memory_bytes,
                cpus=self.cpus,
                pids_limit=self.pids_limit,
                tmpfs_bytes=self.tmpfs_bytes,
                name=name,
                ready_before_payload=separate_timing,
                auto_remove=not recover_startup,
            )

            def drain(stream, buffer, is_stderr):
                nonlocal client_killed_by_host, ready_ns
                marker_tail = b"\n"
                marker_prefix = b"\n" + READY_MARKER.rstrip(b"\n")
                read = getattr(stream, "read1", stream.read) if fresh else stream.read
                try:
                    while chunk := read(8192):
                        marker_found = False
                        if fresh and is_stderr and not worker_started.is_set():
                            sample = marker_tail + chunk
                            if marker_prefix + b"\n" in sample or marker_prefix + b"\r\n" in sample:
                                worker_started.set()
                                marker_found = True
                            marker_tail = sample[-(len(marker_prefix) + 1) :]
                        with lock:
                            remaining = max(0, output_limit - total[0])
                            buffer.extend(chunk[:remaining])
                            total[0] += min(len(chunk), remaining)
                            overflow = len(chunk) > remaining
                        if overflow:
                            exceeded.set()
                            if process.poll() is None:
                                client_killed_by_host = True
                                process.kill()
                            if (
                                separate_timing
                                or not fresh
                                or not is_stderr
                                or worker_started.is_set()
                            ):
                                return
                        elif separate_timing and marker_found:
                            ready_ns = time.monotonic_ns()
                            ready_or_exited.set()
                except (OSError, ValueError):
                    capture_failed.set()
                finally:
                    stream.close()

            def send():
                try:
                    try:
                        if candidate_deadline is not None and (
                            exceeded.is_set() or time.monotonic_ns() >= candidate_deadline
                        ):
                            return
                        process.stdin.write(wire)
                        process.stdin.flush()
                    finally:
                        process.stdin.close()
                except OSError:
                    pass
                else:
                    payload_sent.set()

            if separate_timing and not remaining_seconds(startup_deadline):
                return ValueExecution(
                    "infrastructure_error", (), {**evidence, "reason": "worker_startup_timeout"}
                )
            if deadline is not None and time.monotonic() >= deadline:
                return ValueExecution(
                    "infrastructure_error",
                    (),
                    {**evidence, "reason": "aggregate_deadline_before_container_launch"},
                )
            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=docker_env,
                )
                readers = [
                    threading.Thread(target=drain, args=(stream, buffer, index == 1), daemon=True)
                    for index, (stream, buffer) in enumerate(
                        zip((process.stdout, process.stderr), output, strict=True)
                    )
                ]
                for reader in readers:
                    reader.start()
                observed_ready = None
                if separate_timing:
                    waiter = threading.Thread(target=wait_for_exit, daemon=True)
                    waiter.start()
                    ready_or_exited.wait(timeout=remaining_seconds(startup_deadline))
                    observed_ready = ready_ns
                # The separately timed worker cannot parse or run the answer until the host
                # releases its input after observing readiness. An early exit cannot run code.
                if not separate_timing or (
                    observed_ready is not None
                    and observed_ready < startup_deadline
                    and not exited.is_set()
                    and not exceeded.is_set()
                ):
                    if separate_timing:
                        candidate_deadline = observed_ready + candidate_budget_ns
                    writer = threading.Thread(target=send, daemon=True)
                    writer.start()
                    if separate_timing:
                        exited.wait(timeout=remaining_seconds(candidate_deadline))
                        observed_exit = exit_ns
                        timed_out = observed_exit is None or observed_exit >= candidate_deadline
                    else:
                        timeout = (
                            self.timeout
                            if deadline is None
                            else max(0, deadline - time.monotonic())
                        )
                        process.wait(timeout=timeout)
                else:
                    startup_timed_out = (
                        observed_ready is not None and observed_ready >= startup_deadline
                    ) or (exit_ns is None or exit_ns >= startup_deadline)
            except subprocess.TimeoutExpired:
                timed_out = True
            except OSError as exc:
                return ValueExecution(
                    "infrastructure_error", (), {**evidence, "reason": type(exc).__name__}
                )
            finally:
                cleanup_deadline = time.monotonic() + FRESH_CLEANUP_GRACE if fresh else None

                def cleanup_time(limit):
                    if cleanup_deadline is None:
                        return limit
                    return min(limit, max(0, cleanup_deadline - time.monotonic()))

                try:
                    if process is not None and process.poll() is None:
                        client_killed_by_host = True
                        process.kill()
                        if waiter is None:
                            process.wait(timeout=cleanup_time(10))
                    if waiter is not None:
                        waiter.join(timeout=cleanup_time(10))
                    if writer is not None:
                        writer.join(timeout=cleanup_time(2))
                    elif process is not None:
                        process.stdin.close()
                    for reader in readers:
                        reader.join(timeout=cleanup_time(2))
                finally:
                    try:
                        if recover_startup and process is not None:
                            client_exited_before_cleanup = type(process.poll()) is int
                        removed = subprocess.run(
                            [runtime.executable, "rm", "--force", name],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=cleanup_time(15),
                            check=False,
                            env=docker_env,
                        )
                        if recover_startup and client_exited_before_cleanup:
                            if removed.returncode == 0:
                                worker_cleanup = "removed"
                            elif (
                                not client_killed_by_host
                                and process.returncode >= 0
                                and cleanup_time(15) > 0
                            ):
                                listed = subprocess.run(
                                    [
                                        runtime.executable,
                                        "container",
                                        "ls",
                                        "--all",
                                        "--filter",
                                        f"name=^/{name}$",
                                        "--format",
                                        "{{.Names}}",
                                    ],
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL,
                                    timeout=cleanup_time(15),
                                    check=False,
                                    env=docker_env,
                                )
                                if listed.returncode == 0 and not listed.stdout.strip():
                                    worker_cleanup = "absent"
                    except (OSError, subprocess.TimeoutExpired):
                        if fresh:
                            capture_failed.set()
        evidence = {
            **evidence,
            "exit_code": process.returncode,
            "stdout_sha256": hashlib.sha256(output[0]).hexdigest(),
            "stderr_sha256": hashlib.sha256(output[1]).hexdigest(),
            "stderr_excerpt": output[1][:4096].decode("utf-8", errors="replace"),
            "output_bytes": total[0],
            **({"output_truncated": exceeded.is_set()} if fresh else {}),
            "worker_started": worker_started.is_set() if fresh else READY_MARKER in output[1],
            "manifest_digest": identity(evidence["manifest"]),
        }
        if recover_startup:
            evidence["payload_writer_started"] = writer is not None
            evidence["worker_cleanup"] = worker_cleanup
            evidence["client_exited_before_cleanup"] = client_exited_before_cleanup
            evidence["client_killed_by_host"] = client_killed_by_host
        if (
            separate_timing
            and not startup_timed_out
            and ready_ns is not None
            and payload_sent.is_set()
        ):
            if timed_out:
                evidence["candidate_elapsed_ns"] = candidate_budget_ns
            elif exit_ns is not None and exit_ns >= ready_ns:
                evidence["candidate_elapsed_ns"] = exit_ns - ready_ns
        if fresh and (
            capture_failed.is_set()
            or (waiter is not None and waiter.is_alive())
            or (writer is not None and writer.is_alive())
            or any(reader.is_alive() for reader in readers)
        ):
            return ValueExecution(
                "infrastructure_error", (), {**evidence, "reason": "worker_capture_incomplete"}
            )
        if recover_startup and worker_cleanup == "unverified":
            return ValueExecution(
                "infrastructure_error", (), {**evidence, "reason": "worker_cleanup_unverified"}
            )
        if startup_timed_out:
            return ValueExecution(
                "infrastructure_error", (), {**evidence, "reason": "worker_startup_timeout"}
            )
        if separate_timing and "candidate_elapsed_ns" not in evidence:
            reason = (
                "worker_startup_output_limit"
                if exceeded.is_set()
                else "worker_payload_not_delivered"
            )
            return ValueExecution("infrastructure_error", (), {**evidence, "reason": reason})
        if timed_out:
            if fresh and not evidence["worker_started"]:
                return ValueExecution(
                    "infrastructure_error", (), {**evidence, "reason": "worker_startup_timeout"}
                )
            return ValueExecution("timeout", (), {**evidence, "reason": "candidate_timeout"})
        if exceeded.is_set():
            if fresh and not evidence["worker_started"]:
                return ValueExecution(
                    "infrastructure_error",
                    (),
                    {**evidence, "reason": "worker_startup_output_limit"},
                )
            return ValueExecution("candidate_error", (), {**evidence, "reason": "output_limit"})
        if process.returncode != 0:
            return ValueExecution(
                "candidate_error" if evidence["worker_started"] else "infrastructure_error",
                (),
                {
                    **evidence,
                    "reason": "candidate_nonzero_exit"
                    if evidence["worker_started"]
                    else "container_nonzero_before_worker",
                },
            )
        if fresh and not evidence["worker_started"]:
            return ValueExecution(
                "infrastructure_error", (), {**evidence, "reason": "container_exit_before_worker"}
            )
        try:
            values = parse_value_response(bytes(output[0]), contract, expected_count=count)
        except (ValueError, UnicodeError, RecursionError) as exc:
            return ValueExecution("candidate_error", (), {**evidence, "reason": type(exc).__name__})
        if fresh:
            evidence["stdout_text"] = bytes(output[0]).decode("utf-8")
        return ValueExecution("returned", values, evidence)
