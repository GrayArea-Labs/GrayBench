"""Run the engine regression with pinned datasets and verified Docker images enabled.

Reuses local dataset and Docker caches by default so repeat runs are fast, sets
GRAYBENCH_TEST_CACHE, GRAYBENCH_TEST_IMAGE, and GRAYBENCH_TEST_PARSER_IMAGE, and runs
pytest with -rs and slow-test durations so skipped coverage and slow cases are visible.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_DIR.parent
DOCKERFILE = ENGINE_DIR / "runtime" / "Dockerfile.pinned"
VERIFY_RUNTIME = ENGINE_DIR / "runtime" / "verify_runtime.py"
DEFAULT_CACHE = REPO_ROOT / "data" / "datasets"
EVALUATOR_TAG = "graybench-evaluator:full-regression"
PARSER_TAG = "graybench-qpy-parser:full-regression"


def parse_args() -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(os.environ.get("GRAYBENCH_TEST_CACHE", str(DEFAULT_CACHE))),
        help=f"Dataset cache directory (default: {DEFAULT_CACHE}, or GRAYBENCH_TEST_CACHE)",
    )
    parser.add_argument(
        "--image",
        default=os.environ.get("GRAYBENCH_TEST_IMAGE"),
        help="Prebuilt immutable evaluator sha256:... ID (requires --parser-image too)",
    )
    parser.add_argument(
        "--parser-image",
        default=os.environ.get("GRAYBENCH_TEST_PARSER_IMAGE"),
        help="Prebuilt immutable parser sha256:... ID (requires --image too)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Pass --no-cache to Docker builds (slower; off by default to reuse cached layers)",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Do not download missing dataset files; still verify pinned SHA-256 hashes",
    )
    parser.add_argument(
        "--skip-verify-images",
        action="store_true",
        help="Skip verify_runtime.py package fingerprint and layer checks before pytest",
    )
    parser.add_argument("--docker", default=os.environ.get("GRAYBENCH_DOCKER", "docker"))
    parser.add_argument(
        "--workers",
        default="1",
        help=(
            "pytest-xdist workers, a number or 'auto' (default: 1). Parallel Docker tests "
            "can hit the 30 s container startup timeout on a loaded machine"
        ),
    )
    parser.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="Optional pytest arguments after -- (default: full suite with -rs --durations=20)",
    )
    args = parser.parse_args()
    extra = list(args.pytest_args)
    if extra and extra[0] == "--":
        extra = extra[1:]
    if bool(args.image) != bool(args.parser_image):
        parser.error("--image and --parser-image must be supplied together (or neither)")
    return args, extra


def run_checked(command: list[str], *, cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def capture_checked(command: list[str], *, cwd: Path) -> str:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def prepare_datasets(cache: Path, *, skip_download: bool) -> None:
    cache = cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "graybench.cli",
        "inventory",
        str(cache),
    ]
    if not skip_download:
        command.append("--download")
    result = subprocess.run(command, cwd=ENGINE_DIR, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr[-4000:] + "\n")
        sys.stderr.write(result.stdout[-2000:] + "\n")
        raise SystemExit(f"Dataset inventory failed (exit {result.returncode})")
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit("Dataset inventory did not return JSON") from exc
    print(
        f"Dataset cache verified: {report.get('task_count')} tasks, "
        f"dataset_digest={report.get('dataset_digest')} at {cache}",
        flush=True,
    )


def image_id(tag: str, docker: str) -> str:
    return capture_checked([docker, "image", "inspect", tag, "--format", "{{.Id}}"], cwd=REPO_ROOT)


def prepare_images(args: argparse.Namespace) -> tuple[str, str]:
    if args.image and args.parser_image:
        evaluator, parser_image = args.image, args.parser_image
        print(f"Using supplied images: evaluator={evaluator} parser={parser_image}", flush=True)
        return evaluator, parser_image

    print(f"Building evaluator image ({EVALUATOR_TAG}) from {DOCKERFILE} ...", flush=True)
    build = [
        args.docker,
        "build",
        "--load",
        "--platform",
        "linux/amd64",
        "--provenance=false",
    ]
    if args.no_cache:
        build.append("--no-cache")
    run_checked(
        [
            *build,
            "--target",
            "evaluator",
            "-f",
            str(DOCKERFILE),
            "-t",
            EVALUATOR_TAG,
            str(REPO_ROOT),
        ],
        cwd=REPO_ROOT,
    )
    print(f"Building parser image ({PARSER_TAG}) on the same evaluator layers ...", flush=True)
    # Do not pass --no-cache to the parser build: it must reuse the evaluator layers
    # just built above so parser_layers starts with the evaluator's exact layers.
    parser_build = [part for part in build if part != "--no-cache"]
    run_checked(
        [
            *parser_build,
            "--target",
            "qpy-parser",
            "-f",
            str(DOCKERFILE),
            "-t",
            PARSER_TAG,
            str(REPO_ROOT),
        ],
        cwd=REPO_ROOT,
    )
    evaluator = image_id(EVALUATOR_TAG, args.docker)
    parser_image = image_id(PARSER_TAG, args.docker)
    print(f"Built images: evaluator={evaluator} parser={parser_image}", flush=True)
    return evaluator, parser_image


def verify_images(evaluator: str, parser_image: str, docker: str) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFY_RUNTIME),
            evaluator,
            "--parser-image",
            parser_image,
            "--docker",
            docker,
        ],
        cwd=ENGINE_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout + "\n" + result.stderr + "\n")
        raise SystemExit(
            f"verify_runtime.py failed (exit {result.returncode}); "
            "rebuild the matched pair or see engine/runtime/README.md"
        )
    report = json.loads(result.stdout)
    parser = report.get("parser", {})
    print(
        f"Runtime images verified: {report.get('status')}, "
        f"layers {parser.get('evaluator_layer_count')} -> {parser.get('parser_layer_count')}",
        flush=True,
    )


def main() -> None:
    args, extra = parse_args()
    prepare_datasets(args.cache, skip_download=args.skip_download)
    evaluator, parser_image = prepare_images(args)
    if not args.skip_verify_images:
        verify_images(evaluator, parser_image, args.docker)

    env = dict(os.environ)
    env["GRAYBENCH_TEST_CACHE"] = str(args.cache.resolve())
    env["GRAYBENCH_TEST_IMAGE"] = evaluator
    env["GRAYBENCH_TEST_PARSER_IMAGE"] = parser_image

    test_args = extra if extra else ["-rs", "--durations=20"]
    if args.workers != "1":
        test_args = ["-n", args.workers, *test_args]
    command = [sys.executable, "-u", "-m", "pytest", *test_args]
    print("Running: " + " ".join(command), flush=True)
    print(
        "Enabled: GRAYBENCH_TEST_CACHE, GRAYBENCH_TEST_IMAGE, GRAYBENCH_TEST_PARSER_IMAGE "
        "(run with -rs to see remaining skip reasons)",
        flush=True,
    )
    completed = subprocess.run(command, cwd=ENGINE_DIR, env=env)
    raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main()
