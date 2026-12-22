"""A local lock file that maps image names to immutable sha256 image IDs.

The lock is machine state. Each machine builds or pins its own images, so the
file stays out of version control.
"""

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

IMAGE_ID = re.compile(r"^sha256:[0-9a-f]{64}$")
IMAGE_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
LOCK_SCHEMA = "graybench-images-lock-v1"
LOCK_ENV = "GRAYBENCH_IMAGES_LOCK"
DEFAULT_LOCK = "images.lock.json"
# verify_runtime.py starts both images and runs their probes; it takes minutes, not hours.
VERIFY_TIMEOUT = 1800
EVALUATOR = "evaluator"
PARSER = "qpy-parser"
DEFAULT_TAGS = {EVALUATOR: "graybench-evaluator:local", PARSER: "graybench-qpy-parser:local"}


class ImageError(ValueError):
    """An image reference or lock file cannot be used."""


class LockedImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(pattern=IMAGE_ID.pattern)]
    tag: str | None = None
    source: Literal["build", "pin"]
    recorded_at: str
    verification: dict | None = None


class ImageLock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_: Literal["graybench-images-lock-v1"] = Field(default=LOCK_SCHEMA, alias="schema")
    images: dict[str, LockedImage] = {}


def default_lock_path() -> Path:
    """Use GRAYBENCH_IMAGES_LOCK, otherwise images.lock.json in the current directory."""
    return Path(os.environ.get(LOCK_ENV) or DEFAULT_LOCK).resolve()


def read_lock(path: Path | None) -> ImageLock:
    path = path or default_lock_path()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return ImageLock()
    except OSError as exc:
        raise ImageError(f"Cannot read image lock {path}: {exc}") from exc
    try:
        return ImageLock.model_validate_json(raw)
    except ValidationError as exc:
        raise ImageError(f"Image lock {path} is invalid: {exc}") from exc


def write_lock(path: Path | None, lock: ImageLock) -> Path:
    path = path or default_lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    text = json.dumps(lock.model_dump(mode="json", by_alias=True), indent=2, sort_keys=True)
    temporary.write_text(text + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def resolve_image(reference: str, lock_path: Path | None) -> str:
    """Return a sha256 ID unchanged, or look up a lock name such as 'evaluator'."""
    if reference.startswith("sha256:"):
        if not IMAGE_ID.fullmatch(reference):
            raise ImageError(f"Image ID {reference!r} must be sha256: and 64 hex digits")
        return reference
    path = lock_path or default_lock_path()
    lock = read_lock(path)
    if reference not in lock.images:
        known = ", ".join(sorted(lock.images)) or "none"
        raise ImageError(
            f"Image {reference!r} is not in the image lock {path} (known: {known}). "
            "Run `graybench images build` or `graybench images pin`."
        )
    return lock.images[reference].id


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def source_root(root: Path | None) -> Path:
    """Find the repository checkout that holds engine/runtime."""
    root = (root or Path(__file__).resolve().parents[3]).resolve()
    if not (root / "engine" / "runtime" / "Dockerfile.pinned").is_file():
        raise ImageError(
            f"{root} is not a GrayBench checkout with engine/runtime/Dockerfile.pinned. "
            "Pass --repo with the repository root."
        )
    return root


def _stream(command: list[str], cwd: Path) -> None:
    """Run a command and copy its output to stderr, keeping stdout for JSON."""
    print("$ " + " ".join(command), file=sys.stderr, flush=True)
    with subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as process:
        for line in process.stdout:
            sys.stderr.write(line)
        code = process.wait()
    if code != 0:
        raise ImageError(f"Command failed with exit code {code}: {' '.join(command)}")


def inspect_image(reference: str, docker: str = "docker", *, timeout: float = 60) -> str:
    try:
        result = subprocess.run(
            [docker, "image", "inspect", reference, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ImageError(f"Docker cannot inspect image {reference!r}: {exc}") from exc
    image_id = result.stdout.strip()
    if result.returncode != 0 or not IMAGE_ID.fullmatch(image_id):
        raise ImageError(f"Docker cannot inspect image {reference!r}: {result.stderr.strip()}")
    return image_id


def verify_runtime(
    root: Path, evaluator: str, parser: str | None, docker: str = "docker"
) -> tuple[int, dict]:
    """Run engine/runtime/verify_runtime.py and return its exit code and report."""
    command = [sys.executable, str(root / "engine" / "runtime" / "verify_runtime.py"), evaluator]
    if parser is not None:
        command += ["--parser-image", parser]
    command += ["--docker", docker]
    print("$ " + " ".join(command), file=sys.stderr, flush=True)
    try:
        result = subprocess.run(
            command,
            cwd=root / "engine",
            capture_output=True,
            text=True,
            check=False,
            timeout=VERIFY_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise ImageError(f"verify_runtime.py did not finish in {VERIFY_TIMEOUT} s") from exc
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        report = {"status": "runtime_probe_failed", "stdout_tail": result.stdout[-1000:]}
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode, report


def _verification(code: int, report: dict) -> dict:
    return {"status": report.get("status"), "exit_code": code, "verified_at": _now()}


def build_images(
    *,
    lock_path: Path | None,
    root: Path | None,
    docker: str = "docker",
    no_cache: bool = False,
    evaluator_tag: str = DEFAULT_TAGS[EVALUATOR],
    parser_tag: str = DEFAULT_TAGS[PARSER],
    verify: bool = True,
) -> dict:
    """Build both targets of engine/runtime/Dockerfile.pinned and record their IDs."""
    root = source_root(root)
    dockerfile = root / "engine" / "runtime" / "Dockerfile.pinned"
    base = [docker, "build", "--load", "--platform", "linux/amd64", "--provenance=false"]
    evaluator_build = [*base, *(["--no-cache"] if no_cache else [])]
    # The parser build always reuses the evaluator layers built just before it.
    for command, target, tag in (
        (evaluator_build, "evaluator", evaluator_tag),
        (base, "qpy-parser", parser_tag),
    ):
        _stream([*command, "--target", target, "-f", str(dockerfile), "-t", tag, str(root)], root)
    ids = {
        EVALUATOR: inspect_image(evaluator_tag, docker),
        PARSER: inspect_image(parser_tag, docker),
    }
    verification = None
    if verify:
        code, report = verify_runtime(root, ids[EVALUATOR], ids[PARSER], docker)
        verification = _verification(code, report)
        if code != 0:
            raise ImageError(
                f"verify_runtime.py reported {report.get('status')!r} (exit {code}); "
                "the lock was not updated. See engine/runtime/README.md."
            )
    lock = read_lock(lock_path)
    stamp = _now()
    for name, tag in ((EVALUATOR, evaluator_tag), (PARSER, parser_tag)):
        lock.images[name] = LockedImage(
            id=ids[name], tag=tag, source="build", recorded_at=stamp, verification=verification
        )
    path = write_lock(lock_path, lock)
    return {"state": "built", "lock": str(path), "images": ids, "verification": verification}


def pin_image(name: str, reference: str, *, lock_path: Path | None, docker: str = "docker") -> dict:
    """Record an image that already exists locally under a lock name."""
    if not IMAGE_NAME.fullmatch(name):
        raise ImageError("Image names use lowercase letters, digits and hyphens")
    image_id = inspect_image(reference, docker)
    lock = read_lock(lock_path)
    lock.images[name] = LockedImage(
        id=image_id,
        tag=None if reference.startswith("sha256:") else reference,
        source="pin",
        recorded_at=_now(),
    )
    path = write_lock(lock_path, lock)
    return {"state": "pinned", "lock": str(path), "name": name, "id": image_id}


def verify_images(*, lock_path: Path | None, root: Path | None, docker: str = "docker") -> dict:
    """Check that each locked image exists and that the pair passes verify_runtime.py."""
    path = lock_path or default_lock_path()
    lock = read_lock(path)
    if EVALUATOR not in lock.images:
        raise ImageError(f"The image lock {path} has no {EVALUATOR!r} image")
    for name, image in lock.images.items():
        if inspect_image(image.id, docker) != image.id:
            raise ImageError(f"Docker reports a different ID for {name!r}")
    parser = lock.images.get(PARSER)
    code, report = verify_runtime(
        source_root(root), lock.images[EVALUATOR].id, parser.id if parser else None, docker
    )
    result = {
        "state": "verified" if code == 0 else "failed",
        "lock": str(path),
        "images": {name: image.id for name, image in lock.images.items()},
        "verification": _verification(code, report),
        "report": report,
    }
    if code != 0:
        raise ImageError(
            f"verify_runtime.py reported {report.get('status')!r} (exit {code}): "
            + json.dumps(report, sort_keys=True)
        )
    return result


def show_images(*, lock_path: Path | None) -> dict:
    path = lock_path or default_lock_path()
    lock = read_lock(path)
    return {
        "lock": str(path),
        "exists": path.is_file(),
        "images": {
            name: image.model_dump(mode="json") for name, image in sorted(lock.images.items())
        },
    }
