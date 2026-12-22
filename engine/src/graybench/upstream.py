"""Bidirectional isolated upstream-test bridge, with explicit unsupported interface outcomes."""

import ast
import hashlib
import json
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from io import BufferedReader
from pathlib import Path

from graybench.candidate_exit import EXIT_CAPTURE, EXIT_CAPTURE_FIELD
from graybench.contracts import ExtractionPolicy
from graybench.datasets import JudgeTask
from graybench.docker_runtime import (
    THREAD_POLICY,
    DockerRuntimeError,
    bind_local_docker,
    docker_runtime_manifest,
    prepare_readonly_bind_tree,
)
from graybench.extraction import EXTRACTION_POLICIES, Extracted, extract
from graybench.graph_rpc import validate_call_exception_policy, validate_call_return_policy
from graybench.identity import canonical, identity
from graybench.judge import Judgment, ProtectedJudge
from graybench.judgment_evidence import completion_binding
from graybench.sandbox import (
    Candidate,
    CandidateError,
    CandidateInterfaceError,
    CandidateReturnError,
    SandboxInfrastructureError,
)
from graybench.trusted_observation import BOUND_POLICIES, POLICIES, POLICY_FIELD
from graybench.upstream_evidence import (
    CAPTURE,
    REJECTED_ARTIFACT,
    capture_judgment,
    validate_terminal_observation,
)

FILES = (
    "upstream_process.py",
    "value_wire.py",
    "circuit_wire.py",
    "scientific_wire.py",
    "symbolic_wire.py",
    "preparation_wire.py",
    "instruction_wire.py",
    "operator_wire.py",
    "primitive_wire.py",
)
OBSERVATION_VALIDATOR = "trusted_observation.py"


def read_judge_lines(pipe, limit, put, stopping, exceeded) -> None:
    """Queue judge stdout lines until EOF or the cumulative byte limit.

    The pipe is unbuffered, and readline on it issues one read per byte. A buffered
    reader cut a 4 MB line from 2.36 s to 0.07 s of trusted judge wait.
    """
    count = 0
    with BufferedReader(pipe, buffer_size=64 * 1024) as output:
        while not stopping.is_set():
            try:
                line = output.readline(limit + 1)
            except (OSError, ValueError):
                line = b""
            count += len(line)
            if count > limit:
                exceeded.set()
                put(None)
                return
            if not line:
                put(None)
                return
            put(line)


class UpstreamJudge:
    def __init__(
        self,
        *,
        image: str,
        docker="docker",
        timeout=120,
        candidate_timeout=120,
        output_limit=1024 * 1024,
        protocol=3,
        graph_transport="snapshot-v1",
        graph_state_limit=None,
        graph_limits=None,
        graph_batch="none",
        graph_call_exception_policy=None,
        graph_call_return_policy=None,
        trusted_observation_policy=None,
        result_policy=None,
        extraction: ExtractionPolicy = "raw_or_single_python_fence_v1",
    ):
        if type(protocol) is not int or protocol not in (3, 4):
            raise ValueError("Unknown upstream bridge protocol")
        if extraction not in EXTRACTION_POLICIES:
            raise ValueError("Unknown extraction policy")
        self.extraction = extraction
        self.protocol = protocol
        if result_policy is not None:
            from graybench.value_wire import CIRCUIT_RECORD

            if protocol != 3 or result_policy != CIRCUIT_RECORD:
                raise ValueError("Circuit result records require protected value protocol 3")
        self.result_policy = result_policy
        if trusted_observation_policy is not None and (
            protocol != 4 or trusted_observation_policy not in POLICIES
        ):
            raise ValueError("Trusted shot observations require a known graph protocol 4 policy")
        self.trusted_observation_policy = trusted_observation_policy
        from graybench.graph_limits import STANDARD_GRAPH_PROFILE, GraphLimits, transport_record

        if graph_batch not in ("none", "positional-batch-v1"):
            raise ValueError("Unknown graph batch mode")
        validate_call_exception_policy(
            graph_call_exception_policy, protocol=protocol, batch_mode=graph_batch
        )
        validate_call_return_policy(
            graph_call_return_policy, protocol=protocol, batch_mode=graph_batch
        )
        if protocol != 4 and (
            graph_transport != "snapshot-v1"
            or graph_state_limit is not None
            or graph_limits is not None
            or graph_batch != "none"
        ):
            raise ValueError("Graph transport settings require protocol4")
        if graph_limits is not None and type(graph_limits) is not GraphLimits:
            raise ValueError("Expected an explicit GraphLimits resource contract")
        self.graph_batch = graph_batch
        self.graph_call_exception_policy = graph_call_exception_policy
        self.graph_call_return_policy = graph_call_return_policy
        self.graph_transport = (
            transport_record(
                graph_transport,
                output_limit,
                graph_state_limit,
                resource_profile=(
                    graph_limits.resource_profile if graph_limits else STANDARD_GRAPH_PROFILE
                ),
            )
            if protocol == 4
            else None
        )
        self.graph_limits = None
        if protocol == 4:
            self.graph_limits = graph_limits or GraphLimits(
                message_bytes=self.graph_transport["state_bytes"]
            )
            if self.graph_limits.message_bytes != self.graph_transport["state_bytes"]:
                raise ValueError("Graph resource and transport state limits differ")
        # Use the same immutable-image/resource validation as the fixed-oracle judge.
        ProtectedJudge(image=image, docker=docker, timeout=timeout, output_limit=output_limit)
        self.image, self.docker, self.timeout = image, docker, float(timeout)
        self.candidate_timeout, self.limit = float(candidate_timeout), output_limit

    def configuration(self, task: JudgeTask) -> tuple[dict, dict]:
        """Describe exact private judge input and runtime without executing a candidate."""
        prefix = ""
        if task.public.suite == "normal":
            tree = ast.parse(task.public.prompt)
            definition = next(
                n
                for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name == task.public.entry_point
            )
            prefix = "".join(task.public.prompt.splitlines(keepends=True)[: definition.lineno - 1])
        # Canonical solutions never enter either mount through this task payload.
        payload = {
            "test": task.upstream_test,
            "prefix": prefix,
            "entry_point": task.public.entry_point,
        }
        if self.protocol == 4:
            payload["graph_limits"] = self.graph_limits.record()
            payload["graph_transport"] = dict(self.graph_transport)
            if self.graph_batch != "none":
                payload["graph_batch"] = self.graph_batch
            if self.graph_call_exception_policy is not None:
                payload["graph_call_exception_policy"] = self.graph_call_exception_policy
            if self.graph_call_return_policy is not None:
                payload["graph_call_return_policy"] = self.graph_call_return_policy
        if self.trusted_observation_policy is not None:
            payload[POLICY_FIELD] = self.trusted_observation_policy
        if self.result_policy is not None:
            payload["result_policy"] = self.result_policy
        source = Path(__file__).parent
        files = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in FILES}
        for name in (
            "upstream.py",
            "sandbox.py",
            "worker.py",
            "extraction.py",
            "container_control.py",
            "artifacts.py",
            "upstream_evidence.py",
        ):
            files[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        if self.protocol == 4:
            from graybench.graph_runtime import GRAPH_FILES

            for name in (
                *GRAPH_FILES,
                "graph_runtime.py",
                "graph_worker.py",
                "upstream_graph_process.py",
            ):
                files[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        if self.trusted_observation_policy is not None:
            files[OBSERVATION_VALIDATOR] = hashlib.sha256(
                (source / OBSERVATION_VALIDATOR).read_bytes()
            ).hexdigest()
        if self.trusted_observation_policy in BOUND_POLICIES:
            files["identity.py"] = hashlib.sha256((source / "identity.py").read_bytes()).hexdigest()
        manifest = {
            "files": files,
            "image": self.image,
            "docker_runtime": docker_runtime_manifest(),
            "task_payload": identity(payload),
            "judge_timeout": self.timeout,
            "candidate_timeout": self.candidate_timeout,
            "candidate_timing": "active-wall-v3-after-runtime-bootstrap",
            "candidate_startup": "runtime-ready-host-start-candidate-ready-v1",
            "candidate_workspace": "isolated-local-tmpfs-volume-v1-256MiB",
            "output_limit": self.limit,
            # Both the judge and candidate containers use these limits.
            "memory_bytes": 4 * 1024**3,
            "memory_swap_bytes": 4 * 1024**3,
            "thread_policy": THREAD_POLICY,
            "extraction_policy": self.extraction,
            "trusted_judgment_capture": CAPTURE,
            EXIT_CAPTURE_FIELD: EXIT_CAPTURE,
            **({"result_policy": self.result_policy} if self.result_policy is not None else {}),
            **(
                {POLICY_FIELD: self.trusted_observation_policy}
                if self.trusted_observation_policy is not None
                else {}
            ),
            "protocol": "upstream-graph-v4" if self.protocol == 4 else "upstream-proxy-v2",
            **(
                {
                    "graph_roots": "args-kwargs-result-exception_args-v1",
                    "graph_bootstrap": "qiskit-public-anchors-before-user-code-v1",
                    "graph_singleton_semantics": "unchanged-per-call-v1",
                    "graph_session_policy": "random-per-attempt-v1",
                    "graph_exceptions": "basic-builtin-type-and-args-v1",
                    **(
                        {"graph_call_exception_policy": self.graph_call_exception_policy}
                        if self.graph_call_exception_policy is not None
                        else {}
                    ),
                    **(
                        {"graph_call_return_policy": self.graph_call_return_policy}
                        if self.graph_call_return_policy is not None
                        else {}
                    ),
                    "graph_limits": payload["graph_limits"],
                    "graph_depth_rule": "longest-path-v1",
                    "graph_transport": payload["graph_transport"],
                    "wire_output_accounting": "cumulative-per-process-including-bootstrap-v1",
                    **(
                        {"graph_batch": self.graph_batch, "batch_case_limit": 1024}
                        if self.graph_batch != "none"
                        else {}
                    ),
                }
                if self.protocol == 4
                else {}
            ),
        }
        return payload, manifest

    def evaluate(self, task: JudgeTask, completion: str) -> Judgment:
        try:
            completion.encode("utf-8")
        except UnicodeEncodeError:
            # A lone surrogate cannot reach the candidate process.
            extracted = Extracted("", "rejected", "Response is not UTF-8 encodable")
        else:
            extracted = extract(completion, task.public, self.extraction)
        payload, manifest = self.configuration(task)
        source = Path(__file__).parent
        digest = identity(manifest)
        if extracted.error:
            return Judgment(
                "candidate_error",
                digest,
                {
                    "detail": extracted.error,
                    "extraction_method": extracted.method,
                    "manifest": manifest,
                    "termination_source": "host_error",
                    **completion_binding(completion),
                    "public_task_digest": task.public.digest,
                },
            )
        graph_session = uuid.uuid4().hex if self.protocol == 4 else None
        runtime_payload = (
            {**payload, "graph_session": graph_session} if self.protocol == 4 else payload
        )
        name = "graybench-upstream-" + uuid.uuid4().hex
        messages = queue.Queue(maxsize=2)
        stopping, exceeded = threading.Event(), threading.Event()
        stderr = bytearray()
        process, candidate = None, None
        readers = []
        transcript = []
        candidate_exits = []
        start = time.monotonic()
        judge_wait = 0.0

        def put(item):
            while not stopping.is_set():
                try:
                    messages.put(item, timeout=0.1)
                    return
                except queue.Full:
                    pass

        def read_stdout():
            read_judge_lines(process.stdout, self.limit, put, stopping, exceeded)

        def read_stderr():
            while not stopping.is_set():
                chunk = process.stderr.read(8192)
                if not chunk:
                    return
                remaining = max(0, self.limit - len(stderr))
                stderr.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    exceeded.set()
                    put(None)
                    return

        def finish(outcome, evidence, *, terminal=None):
            if candidate is not None:
                try:
                    candidate.close()
                except SandboxInfrastructureError as exc:
                    outcome = "infrastructure_error"
                    evidence = {**evidence, "runtime_failure": exc.evidence}
                    terminal = None
            return Judgment(
                outcome,
                digest,
                {
                    **evidence,
                    "manifest": manifest,
                    "termination_source": "trusted_judgment"
                    if terminal is not None
                    else "host_error",
                    **(
                        {
                            "graph_session": graph_session,
                            "runtime_task_payload_digest": identity(runtime_payload),
                        }
                        if self.protocol == 4
                        else {}
                    ),
                    "transcript": transcript,
                    **({"candidate_exits": candidate_exits} if candidate_exits else {}),
                    "judge_wait_seconds": judge_wait,
                    "candidate_active_seconds": candidate.active_seconds if candidate else None,
                    "candidate_bootstrap_seconds": candidate.bootstrap_seconds
                    if candidate
                    else None,
                    "wall_seconds": time.monotonic() - start,
                    "completion_sha256": hashlib.sha256(completion.encode()).hexdigest(),
                    "extracted_code_sha256": hashlib.sha256(extracted.code.encode()).hexdigest(),
                    "extraction_method": extracted.method,
                    "public_task_digest": task.public.digest,
                    **(
                        {
                            "trusted_judgment": terminal[0],
                            "trusted_judgment_artifact": terminal[1],
                        }
                        if terminal is not None
                        else {}
                    ),
                },
            )

        with tempfile.TemporaryDirectory(prefix="graybench-upstream-") as directory:
            root = Path(directory)
            try:
                runtime = bind_local_docker(self.docker, root)
            except DockerRuntimeError as error:
                return finish("infrastructure_error", {"detail": str(error)})
            docker_env = runtime.environment()
            staged = root / "judge"
            staged.mkdir()
            (staged / "task.json").write_bytes(canonical(runtime_payload))
            for filename in FILES:
                shutil.copyfile(source / filename, staged / filename)
            if self.protocol == 4:
                from graybench.graph_runtime import stage_graph

                stage_graph(staged)
                shutil.copyfile(
                    source / "upstream_graph_process.py", staged / "upstream_process.py"
                )
                if self.trusted_observation_policy is not None:
                    shutil.copyfile(
                        source / OBSERVATION_VALIDATOR, staged / "graybench" / OBSERVATION_VALIDATOR
                    )
                if self.trusted_observation_policy in BOUND_POLICIES:
                    shutil.copyfile(source / "identity.py", staged / "graybench" / "identity.py")
            prepare_readonly_bind_tree(staged)
            args = [
                runtime.executable,
                "run",
                "--rm",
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
                "128",
                "--memory",
                "4g",
                "--memory-swap",
                "4g",
                "--cpus",
                "1",
                "--user",
                "65534:65534",
                "--tmpfs",
                "/tmp:rw,nosuid,size=256m",
                "--mount",
                f"type=bind,source={staged},target=/judge,readonly",
                "--workdir",
                "/tmp",
                "--env",
                "HOME=/tmp",
                "--env",
                "MPLCONFIGDIR=/tmp/matplotlib",
                "--env",
                "MPLBACKEND=Agg",
                "--env",
                "OMP_NUM_THREADS=1",
                "--env",
                "RAYON_NUM_THREADS=1",
                self.image,
                "python",
                "-u",
                "/judge/upstream_process.py",
            ]
            try:
                process = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                    env=docker_env,
                )
                readers = [
                    threading.Thread(target=read_stdout, daemon=True),
                    threading.Thread(target=read_stderr, daemon=True),
                ]
                for reader in readers:
                    reader.start()
                sequence = 0
                stopped = None
                while True:
                    waiting = time.monotonic()
                    try:
                        raw = messages.get(timeout=max(0.001, self.timeout - judge_wait))
                    except queue.Empty:
                        return finish("infrastructure_error", {"detail": "trusted judge timed out"})
                    judge_wait += time.monotonic() - waiting
                    if raw is None or exceeded.is_set():
                        return finish(
                            "infrastructure_error",
                            {
                                "detail": "judge exited or exceeded output",
                                "stderr": stderr.decode(errors="replace"),
                            },
                        )
                    message = json.loads(raw)
                    if type(message) is not dict:
                        raise ValueError("Invalid trusted message envelope")
                    if message.get("kind") == "judgment":
                        terminal = capture_judgment(raw, limit=self.limit)
                        message, artifact = terminal
                        try:
                            validate_terminal_observation(
                                self.trusted_observation_policy, message, transcript
                            )
                        except ValueError as exc:
                            return finish(
                                "infrastructure_error",
                                {
                                    "detail": str(exc),
                                    REJECTED_ARTIFACT: artifact,
                                },
                            )
                        return finish(message["outcome"], message["evidence"], terminal=terminal)
                    sequence += 1
                    if message.get("kind") != "call" or message.get("sequence") != sequence:
                        raise ValueError("Invalid trusted call")
                    batch = message.get("batch", False)
                    if type(batch) is not bool or (
                        batch and self.graph_batch != "positional-batch-v1"
                    ):
                        raise ValueError("Undeclared graph batch call")
                    if sequence > 1000:
                        return finish("unsupported", {"detail": "call count exceeds bridge limit"})
                    if stopped is not None:
                        # The trusted proxy keeps the first failure and never calls again.
                        return finish(
                            "infrastructure_error",
                            {"detail": "trusted judge called a stopped candidate", **stopped},
                        )
                    try:
                        if candidate is None:
                            exception_policy = self.graph_call_exception_policy
                            return_policy = self.graph_call_return_policy
                            candidate = Candidate(
                                extracted.code,
                                public_prefix=extracted.public_prefix,
                                image=self.image,
                                docker=runtime,
                                timeout=self.candidate_timeout,
                                output_limit=self.limit,
                                **(
                                    {
                                        "protocol": 4,
                                        "graph_session": graph_session,
                                        "graph_manifest": message["graph"]["anchors"],
                                        "graph_transport": self.graph_transport["mode"],
                                        "graph_state_limit": self.graph_transport["state_bytes"],
                                        "graph_limits": self.graph_limits,
                                        "graph_batch": self.graph_batch,
                                        **(
                                            {"graph_call_exception_policy": exception_policy}
                                            if exception_policy is not None
                                            else {}
                                        ),
                                        **(
                                            {"graph_call_return_policy": return_policy}
                                            if return_policy is not None
                                            else {}
                                        ),
                                    }
                                    if self.protocol == 4
                                    else {}
                                ),
                            )
                        if self.protocol == 4:
                            returned = candidate.call_graph(
                                task.public.entry_point, message["graph"], batch=batch
                            )
                        else:
                            returned = candidate.call_encoded(
                                task.public.entry_point, message["args"], message["kwargs"]
                            )
                        response = {
                            "sequence": sequence,
                            "outcome": "returned",
                            "response": returned,
                        }
                    except CandidateInterfaceError as exc:
                        response = {
                            "sequence": sequence,
                            "outcome": "unsupported",
                            "detail": str(exc),
                        }
                    except CandidateReturnError as exc:
                        response = {"sequence": sequence, "outcome": "fail", "detail": str(exc)}
                    except CandidateError as exc:
                        if exc.exit_diagnostic is not None:
                            candidate_exits.append(
                                {"sequence": sequence, "diagnostic": exc.exit_diagnostic}
                            )
                        response = {
                            "sequence": sequence,
                            "outcome": "candidate_error",
                            "detail": str(exc),
                        }
                    except TimeoutError as exc:
                        response = {"sequence": sequence, "outcome": "timeout", "detail": str(exc)}
                    if response["outcome"] != "returned":
                        stopped = {
                            "stopped_sequence": sequence,
                            "stopped_outcome": response["outcome"],
                        }
                    transcript.append(
                        {
                            "call": identity(message),
                            "response": identity(response),
                            "call_data": message,
                            "response_data": response,
                        }
                    )
                    data = canonical(response) + b"\n"
                    # A correct trusted proxy is already waiting for this response. A writer
                    # thread still bounds failure if the judge crashes before consuming it.
                    errors = []

                    def send(data=data, errors=errors):
                        try:
                            process.stdin.write(data)
                            process.stdin.flush()
                        except OSError as exc:
                            errors.append(exc)

                    sender = threading.Thread(target=send, daemon=True)
                    readers.append(sender)
                    sender.start()
                    sender.join(timeout=max(0.001, self.timeout - judge_wait))
                    if sender.is_alive() or errors:
                        return finish(
                            "infrastructure_error", {"detail": "judge response pipe failed"}
                        )
            except SandboxInfrastructureError as exc:
                return finish("infrastructure_error", {"runtime_failure": exc.evidence})
            except (OSError, ValueError, TypeError) as exc:
                return finish(
                    "infrastructure_error", {"exception": type(exc).__name__, "detail": str(exc)}
                )
            finally:
                stopping.set()
                if candidate is not None:
                    candidate.close()
                try:
                    subprocess.run(
                        [runtime.executable, "rm", "--force", name],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=15,
                        env=docker_env,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if process is not None:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=10)
                    for reader in readers:
                        reader.join(timeout=2)
                    for stream in (process.stdin, process.stdout, process.stderr):
                        stream.close()
