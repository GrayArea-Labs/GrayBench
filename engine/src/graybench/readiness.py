"""Check that this machine can plan and judge a run before any provider spend."""

import os
import subprocess
from pathlib import Path

from graybench.contracts import ModelSpec
from graybench.docker_runtime import local_docker_endpoint
from graybench.images import ImageError, default_lock_path, inspect_image, read_lock
from graybench.suites import get_suite, suite_names

OK = "ok"
PASSING = {OK, "skipped"}


def _check(name: str, status: str, detail: str, **extra) -> dict:
    return {"name": name, "status": status, "detail": detail, **extra}


def check_docker(docker: str = "docker", *, timeout: float = 20) -> dict:
    endpoint = local_docker_endpoint(docker, timeout=timeout)
    if endpoint is None:
        return _check("docker", "failed", "No local Docker socket or named pipe was found")
    try:
        version = subprocess.run(
            [docker, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _check("docker", "failed", f"Docker did not answer: {exc}", endpoint=endpoint)
    if version.returncode != 0 or not version.stdout.strip():
        detail = version.stderr.strip().splitlines()[-1:] or ["no server version"]
        return _check("docker", "failed", f"Docker server is unavailable: {detail[0]}")
    return _check("docker", OK, f"Docker server {version.stdout.strip()}", endpoint=endpoint)


def check_datasets(cache: Path | None) -> list[dict]:
    if cache is None:
        return [_check("datasets", "skipped", "Pass --cache to check the pinned datasets")]
    results = []
    for name in suite_names():
        spec = get_suite(name)
        try:
            tasks = spec.load(cache)
        except FileNotFoundError:
            results.append(
                _check(
                    f"dataset:{name}",
                    "missing",
                    f"Not in {cache}. Run `graybench inventory CACHE --download` once.",
                )
            )
        except (OSError, ValueError) as exc:
            results.append(_check(f"dataset:{name}", "failed", str(exc)))
        else:
            results.append(
                _check(
                    f"dataset:{name}",
                    OK,
                    f"{len(tasks)} tasks at {spec.pin['repo']}@{spec.pin['revision'][:12]}",
                )
            )
    return results


def check_images(lock: Path | None, docker: str = "docker") -> list[dict]:
    path = lock or default_lock_path()
    if not path.is_file():
        return [
            _check(
                "images",
                "skipped",
                f"No image lock at {path}. Run `graybench images build` to create one.",
            )
        ]
    try:
        images = read_lock(path).images
    except ImageError as exc:
        return [_check("images", "failed", str(exc))]
    results = []
    for name, image in sorted(images.items()):
        try:
            found = inspect_image(image.id, docker)
        except ImageError as exc:
            results.append(_check(f"image:{name}", "missing", str(exc), id=image.id))
            continue
        status = OK if found == image.id else "failed"
        results.append(_check(f"image:{name}", status, f"Present as {found}", id=image.id))
    return results or [_check("images", "skipped", f"{path} records no images")]


def check_credentials(model_spec: Path | None) -> list[dict]:
    if model_spec is None:
        return [_check("credentials", "skipped", "Pass --model-spec to check its API key")]
    try:
        spec = ModelSpec.model_validate_json(model_spec.read_bytes())
    except (OSError, ValueError) as exc:
        return [_check("credentials", "failed", f"Cannot read {model_spec}: {exc}")]
    variable = spec.credential_env
    if not variable:
        return [_check("credentials", OK, f"{spec.adapter} model {spec.model} needs no key")]
    # Report presence only; never read the value into the output.
    present = bool(os.environ.get(variable, "").strip())
    return [
        _check(
            f"credential:{variable}",
            OK if present else "missing",
            f"{variable} is {'set' if present else 'not set'} for {spec.adapter} {spec.model}",
        )
    ]


def readiness(
    *,
    docker: str = "docker",
    cache: Path | None = None,
    lock: Path | None = None,
    model_spec: Path | None = None,
) -> dict:
    checks = [
        check_docker(docker),
        *check_datasets(cache),
        *check_images(lock, docker),
        *check_credentials(model_spec),
    ]
    return {"ready": all(check["status"] in PASSING for check in checks), "checks": checks}
