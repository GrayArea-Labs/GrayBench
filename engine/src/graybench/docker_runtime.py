"""Bind Docker subprocesses and SDK calls to one local-only runtime."""

import hashlib
import json
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from graybench.fs_paths import executable_on_absolute_path

CONTEXT_HOST = "{{json .Endpoints.docker.Host}}"
PROXY_VARIABLES = {"HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY"}
# Containers receive OMP_NUM_THREADS=1 and RAYON_NUM_THREADS=1. Without the Rayon
# setting, Qiskit sizes its Rust pool to the host CPUs, which can exceed --pids-limit.
THREAD_POLICY = "omp-1-rayon-1-v1"


class DockerRuntimeError(OSError):
    """A local judge runtime could not be prepared."""


def _local_endpoint(value):
    return (
        isinstance(value, str)
        and any(
            value.startswith(prefix) and len(value) > len(prefix)
            for prefix in ("unix:///", "npipe:////./pipe/")
        )
        and not any(ord(character) < 32 for character in value)
    )


def local_docker_endpoint(docker, *, timeout=15):
    if isinstance(docker, DockerRuntime):
        return docker.endpoint
    context, host = os.environ.get("DOCKER_CONTEXT"), os.environ.get("DOCKER_HOST")
    if host and not _local_endpoint(host):
        return None
    if host and not context:
        return host
    command = [docker, "context", "inspect", "--format", CONTEXT_HOST]
    if context:
        command.extend(("--", context))
    try:
        lookup = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=True
        )
        endpoint = json.loads(lookup.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return endpoint if _local_endpoint(endpoint) and (not host or host == endpoint) else None


@dataclass(frozen=True)
class DockerRuntime:
    executable: str
    endpoint: str
    config: Path

    def __post_init__(self):
        if not _local_endpoint(self.endpoint):
            raise DockerRuntimeError("A local Docker socket or named pipe is required")

    def environment(self):
        # The empty config prevents automatic Docker proxy injection into containers.
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("DOCKER_") and key.upper() not in PROXY_VARIABLES
        }
        return {**env, "DOCKER_HOST": self.endpoint, "DOCKER_CONFIG": str(self.config)}


def resolve_docker_executable(docker: str) -> str:
    """Resolve a bare name on absolute PATH entries, never the working directory.

    Windows CreateProcess searches the Python and current directories before PATH.
    """
    if os.path.dirname(docker):
        return docker
    executable = executable_on_absolute_path(docker)
    if executable is None:
        raise DockerRuntimeError("Docker executable is not on an absolute PATH entry")
    return executable


def bind_local_docker(docker, directory: Path, *, timeout=15):
    if isinstance(docker, DockerRuntime):
        return docker
    docker = resolve_docker_executable(docker)
    endpoint = local_docker_endpoint(docker, timeout=timeout)
    if endpoint is None:
        raise DockerRuntimeError("A local Docker socket or named pipe is required")
    config = directory.resolve() / "docker-cli-config"
    try:
        config.mkdir()
        (config / "config.json").write_bytes(b"{}")
    except OSError as error:
        raise DockerRuntimeError("Could not prepare isolated Docker client config") from error
    return DockerRuntime(docker, endpoint, config)


def prepare_readonly_bind_tree(directory: Path) -> None:
    """Set container-readable modes below the private host staging parent."""
    if os.name != "posix":
        return
    for path in (directory, *directory.rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            path.chmod(0o755)
        elif stat.S_ISREG(mode):
            path.chmod(0o644)
        else:
            raise DockerRuntimeError("Unexpected non-regular entry in the staged bind")


def docker_runtime_manifest():
    return {
        "policy": "local-endpoint-cached-image-empty-config-v1",
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
