"""Command registration for the experiment driver and the image lock."""

from pathlib import Path

from graybench.experiment import ExperimentError, load_experiment
from graybench.images import (
    DEFAULT_TAGS,
    EVALUATOR,
    PARSER,
    ImageError,
    build_images,
    pin_image,
    show_images,
    verify_images,
)
from graybench.run_driver import DriverError, experiment_status, run_experiment

DRIVER_COMMANDS = {"run", "status", "images"}


def add_driver_commands(commands) -> None:
    run = commands.add_parser(
        "run", help="Plan, create, dispatch, judge and export one experiment file; resumable"
    )
    run.add_argument("experiment", type=Path, help="Experiment TOML file")
    run.add_argument(
        "--dispatch", choices=("live", "batch"), help="Override the experiment's dispatch mode"
    )
    run.add_argument(
        "--confirm-spend",
        action="store_true",
        help="Allow provider requests, including billable generations or batch submissions",
    )
    run.add_argument(
        "--wait", action="store_true", help="Poll batch jobs until every shard is terminal"
    )
    run.add_argument(
        "--poll-interval",
        type=float,
        default=60.0,
        metavar="SECONDS",
        help="Seconds between batch polls with --wait (default: 60)",
    )
    run.add_argument(
        "--max-steps", type=int, help="Pass a step limit to campaign-run for live dispatch"
    )
    status = commands.add_parser(
        "status", help="Show an experiment's saved progress, results and next step"
    )
    status.add_argument("experiment", type=Path, help="Experiment TOML file")

    images = commands.add_parser("images", help="Build, pin, verify and show local runtime images")
    actions = images.add_subparsers(dest="images_action", required=True)
    build = actions.add_parser(
        "build", help="Build the evaluator and QPY parser images and record their IDs"
    )
    pin = actions.add_parser("pin", help="Record an existing local image under a lock name")
    pin.add_argument("name", help="Lock name, for example evaluator or qpy-parser")
    pin.add_argument("reference", help="Local image tag or sha256 ID")
    verify = actions.add_parser("verify", help="Check the locked images with verify_runtime.py")
    show = actions.add_parser("show", help="Print the image lock")
    for action in (build, pin, verify, show):
        action.add_argument(
            "--lock",
            type=Path,
            help="Lock file (default: $GRAYBENCH_IMAGES_LOCK or ./images.lock.json)",
        )
    for action in (build, pin, verify):
        action.add_argument("--docker", default="docker")
    for action in (build, verify):
        action.add_argument("--repo", type=Path, help="GrayBench repository root")
    build.add_argument("--no-cache", action="store_true", help="Rebuild the evaluator from scratch")
    build.add_argument("--evaluator-tag", default=DEFAULT_TAGS[EVALUATOR])
    build.add_argument("--parser-tag", default=DEFAULT_TAGS[PARSER])
    build.add_argument(
        "--skip-verify", action="store_true", help="Record the IDs without verify_runtime.py"
    )


def run_driver_command(args) -> dict:
    try:
        if args.command == "images":
            return _images(args)
        experiment = load_experiment(args.experiment)
        if args.command == "status":
            return experiment_status(experiment)
        if args.max_steps is not None and args.max_steps < 1:
            raise DriverError("--max-steps must be positive")
        if args.poll_interval < 0:
            raise DriverError("--poll-interval must not be negative")
        return run_experiment(
            experiment,
            dispatch=args.dispatch,
            confirm_spend=args.confirm_spend,
            wait=args.wait,
            poll_interval=args.poll_interval,
            max_steps=args.max_steps,
        )
    except (ExperimentError, ImageError, DriverError) as exc:
        raise SystemExit(f"graybench {args.command}: {exc}") from exc


def _images(args) -> dict:
    action = args.images_action
    if action == "show":
        return show_images(lock_path=args.lock)
    if action == "pin":
        return pin_image(args.name, args.reference, lock_path=args.lock, docker=args.docker)
    if action == "verify":
        return verify_images(lock_path=args.lock, root=args.repo, docker=args.docker)
    return build_images(
        lock_path=args.lock,
        root=args.repo,
        docker=args.docker,
        no_cache=args.no_cache,
        evaluator_tag=args.evaluator_tag,
        parser_tag=args.parser_tag,
        verify=not args.skip_verify,
    )
