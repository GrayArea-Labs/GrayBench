"""Relevant execution provenance without environment variables, credentials, or user files."""

import hashlib
import importlib.metadata
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from graybench.checkout_provenance import capture_checkout
from graybench.identity import identity

# path -> ((size, mtime_ns, inode), sha256). A plan build calls source_manifest()
# hundreds of times; any edit to a file changes its key, so the result stays exact.
_FILE_DIGESTS: dict[str, tuple[tuple[int, int, int], str]] = {}


def _file_digest(path: Path) -> str:
    info = path.stat()
    key = (info.st_size, info.st_mtime_ns, info.st_ino)
    name = str(path)
    cached = _FILE_DIGESTS.get(name)
    if cached is not None and cached[0] == key:
        return cached[1]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    _FILE_DIGESTS[name] = (key, digest)
    return digest


def source_manifest() -> dict:
    root = Path(__file__).parent
    prefix = len(root.as_posix()) + 1
    files = {p.as_posix()[prefix:]: _file_digest(p) for p in sorted(root.rglob("*.py"))}
    return {"files": files, "digest": identity(files)}


def environment() -> dict:
    source = source_manifest()
    result = {
        "observed_at": datetime.now(UTC).isoformat(),
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "compiler": platform.python_compiler(),
            "build": list(platform.python_build()),
        },
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "cpu": {"description": platform.processor() or None, "logical_count": os.cpu_count()},
        "packages": dict(
            sorted(
                (d.metadata["Name"], d.version)
                for d in importlib.metadata.distributions()
                if d.metadata["Name"]
            )
        ),
        "source": source,
        "engine_checkout": capture_checkout(source, package=Path(__file__).parent),
        "gpu": {"status": "unavailable"},
        "executable_architecture_bits": 64 if sys.maxsize > 2**32 else 32,
    }
    try:
        query = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,uuid,driver_version,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        result["gpu"] = {
            "status": "observed",
            "source": "nvidia-smi",
            "fields": ["name", "uuid", "driver_version", "memory_total_mib"],
            "rows": [line.strip() for line in query.stdout.splitlines()],
        }
    except (OSError, subprocess.SubprocessError):
        pass
    return result
