"""Development task-82 semantic track with separate candidate, parser and oracle containers."""

import base64
import re
import tempfile
from pathlib import Path

from graybench.artifacts import MAX_ARTIFACT_BYTES, ArtifactUnsupported
from graybench.candidate_exit import EXIT_CAPTURE, EXIT_CAPTURE_FIELD
from graybench.contracts import ExtractionPolicy
from graybench.docker_runtime import bind_local_docker
from graybench.extraction import EXTRACTION_POLICIES, Extracted, extract
from graybench.file_evidence import (
    FILE_EVIDENCE,
    FILE_EVIDENCE_FIELD,
    FILE_HEADER_POLICIES,
    FILE_NAME,
    FILE_RECIPES,
    ORACLE_ID,
    qpy_header_error,
)
from graybench.identity import identity
from graybench.judge import Judgment, ProtectedJudge
from graybench.judgment_evidence import completion_binding
from graybench.provenance import source_manifest
from graybench.qpy_decoder import decode_qpy
from graybench.sandbox import (
    Candidate,
    CandidateError,
    CandidateInterfaceError,
    SandboxInfrastructureError,
)
from graybench.value_wire import encode


class QpyFileJudge:
    def __init__(
        self,
        *,
        image,
        track="task82-file-semantic-v1",
        parser_image=None,
        docker="docker",
        candidate_timeout=120,
        parser_timeout=30,
        timeout=30,
        output_limit=1048576,
        extraction: ExtractionPolicy = "raw_or_single_python_fence_v1",
    ):
        if not isinstance(track, str) or track not in FILE_RECIPES:
            raise ValueError("Unknown task 82 file semantic track")
        if extraction not in EXTRACTION_POLICIES:
            raise ValueError("Unknown extraction policy")
        self.extraction = extraction
        parser_image = image if parser_image is None else parser_image
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", parser_image):
            raise ValueError("QPY parser requires an immutable runtime image")
        self.image, self.docker = image, docker
        self.track = track
        self.parser_image = parser_image
        self.candidate_timeout, self.parser_timeout = (
            float(candidate_timeout),
            float(parser_timeout),
        )
        self.output_limit = output_limit
        self.oracle = ProtectedJudge(
            image=image, docker=docker, timeout=timeout, output_limit=output_limit
        )

    def configuration(self, task):
        if (
            task.public.family_id != "qhe/82"
            or task.public.entry_point != "create_binary_serialization"
        ):
            raise ValueError("This explicit semantic track requires task 82")
        manifest = {
            "track": self.track,
            "source": source_manifest(),
            "task_digest": task.digest,
            "source_task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "image": self.image,
            "parser_image": self.parser_image,
            "candidate_timeout": self.candidate_timeout,
            "parser_timeout": self.parser_timeout,
            "output_limit": self.output_limit,
            "extraction_policy": self.extraction,
            EXIT_CAPTURE_FIELD: EXIT_CAPTURE,
            FILE_EVIDENCE_FIELD: FILE_EVIDENCE,
            "oracle": self.oracle.manifest(ORACLE_ID),
            "artifact": {"name": FILE_NAME, "max_bytes": MAX_ARTIFACT_BYTES},
            "return_value": "ignored as in upstream check",
            "release_eligible": False,
        }
        header_policy = FILE_HEADER_POLICIES[self.track]
        if header_policy is not None:
            manifest["artifact_header_policy"] = header_policy
        return {}, manifest

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        digest = identity(manifest)
        try:
            completion.encode("utf-8")
        except UnicodeEncodeError:
            # A lone surrogate cannot reach the candidate process.
            extracted = Extracted("", "rejected", "Response is not UTF-8 encodable")
        else:
            extracted = extract(completion, task.public, self.extraction)
        evidence = {
            "manifest": manifest,
            "extraction_method": extracted.method,
            **completion_binding(completion),
        }

        phase = "extraction"

        def finish(outcome, **extra):
            return Judgment(outcome, digest, {**evidence, "phase": phase, **extra})

        if extracted.error:
            return finish("candidate_error", detail=extracted.error)
        phase = "candidate"
        try:
            with tempfile.TemporaryDirectory(prefix="graybench-qpy-runtime-") as directory:
                runtime = bind_local_docker(self.docker, Path(directory))
                with Candidate(
                    extracted.code,
                    public_prefix=extracted.public_prefix,
                    image=self.image,
                    docker=runtime,
                    timeout=self.candidate_timeout,
                    output_limit=self.output_limit,
                ) as candidate:
                    candidate.call_encoded(
                        task.public.entry_point, encode(()), encode({}), discard_result=True
                    )
                    phase = "capture"
                    artifact = candidate.capture_artifact(FILE_NAME)
                    evidence["candidate_active_seconds"] = candidate.active_seconds
                    evidence["candidate_bootstrap_seconds"] = candidate.bootstrap_seconds
                    evidence.update(
                        artifact=artifact.manifest,
                        artifact_bytes_base64=base64.b64encode(artifact.data).decode(),
                    )
                    phase = "artifact_captured"
                header_error = qpy_header_error(self.track, artifact.data)
                if header_error is not None:
                    phase = "artifact_header"
                    return finish("fail", detail=header_error)
                phase = "parser"
                wire, parser_evidence = decode_qpy(
                    artifact.data,
                    image=self.parser_image,
                    docker=runtime,
                    timeout=self.parser_timeout,
                    output_limit=self.output_limit,
                )
                evidence["parser"] = parser_evidence
                phase = "oracle"
                judgment = self.oracle.evaluate(wire, oracle=ORACLE_ID, docker_runtime=runtime)
                return finish(judgment.outcome, oracle_evidence=judgment.evidence)
        except SandboxInfrastructureError as exc:
            return finish("infrastructure_error", runtime_failure=exc.evidence)
        except FileNotFoundError as exc:
            # Missing required output is a scored failure only during artifact capture.
            return finish("fail" if phase == "capture" else "infrastructure_error", detail=str(exc))
        except (CandidateInterfaceError, ArtifactUnsupported) as exc:
            return finish("unsupported", phase=phase, detail=str(exc))
        except CandidateError as exc:
            # Parser rejection/crash is unresolved until malformed files can be distinguished
            # from parser/interface limitations. It never becomes an automatic wrong answer.
            return finish(
                "candidate_error" if phase == "candidate" else "unsupported",
                phase=phase,
                detail=str(exc),
                **(
                    {"candidate_exit": exc.exit_diagnostic}
                    if exc.exit_diagnostic is not None
                    else {}
                ),
            )
        except TimeoutError as exc:
            return finish(
                "timeout" if phase == "candidate" else "unsupported", phase=phase, detail=str(exc)
            )
        except Exception as exc:
            return finish(
                "infrastructure_error", phase=phase, exception=type(exc).__name__, detail=str(exc)
            )
