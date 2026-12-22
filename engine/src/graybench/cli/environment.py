"""Runtime readiness and dataset inventory."""

from pathlib import Path

from graybench.datasets import inventory, load_suite
from graybench.provenance import environment
from graybench.readiness import readiness


def register(commands):
    doctor = commands.add_parser("doctor", help="Record relevant runtime and source provenance")
    doctor.add_argument(
        "--check",
        action="store_true",
        help="Also check Docker, the pinned datasets, the image lock and the model's API key; "
        "exit 1 when one fails",
    )
    doctor.add_argument("--docker", default="docker")
    doctor.add_argument("--cache", type=Path, help="Dataset cache to check")
    doctor.add_argument("--lock", type=Path, help="Image lock to check")
    doctor.add_argument("--model-spec", type=Path, help="Model spec whose API key to check")
    catalog = commands.add_parser(
        "inventory", help="Import both pinned suites and emit review cards"
    )
    catalog.add_argument("cache", type=Path)
    catalog.add_argument("--download", action="store_true")


def _cmd_doctor(args, parser):
    result = environment()
    if args.check:
        result["readiness"] = readiness(
            docker=args.docker, cache=args.cache, lock=args.lock, model_spec=args.model_spec
        )
    return result


def _cmd_inventory(args, parser):
    tasks = load_suite("normal", args.cache, download=args.download) + load_suite(
        "hard", args.cache, download=args.download
    )
    result = inventory(tasks)
    return result


HANDLERS = {
    "doctor": _cmd_doctor,
    "inventory": _cmd_inventory,
}
