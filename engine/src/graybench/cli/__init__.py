"""The graybench command line.

Each module in this package registers one group of commands with ``register``
and maps each command name to its handler in ``HANDLERS``. A handler takes the
parsed arguments and the parser and returns the JSON result that ``main``
prints.
"""

import argparse
import json
import sys

from graybench.cli import (
    admission,
    analysis,
    batch,
    campaign,
    environment,
    holdout,
    ledger,
    native,
    protected,
    reference,
    saved_answers,
)

# Evidence scripts under docs/reliability-evidence import these helpers.
from graybench.cli._common import (
    _comparison_setup,
    _comparison_tasks,
    _load_analysis_setup,
    _sentinel_controls,
)
from graybench.cli.batch import _batch_pair_tasks
from graybench.driver_cli import DRIVER_COMMANDS, add_driver_commands, run_driver_command

__all__ = [
    "HANDLERS",
    "build_parser",
    "main",
    "_batch_pair_tasks",
    "_comparison_setup",
    "_comparison_tasks",
    "_load_analysis_setup",
    "_sentinel_controls",
]

# Registration order sets the order of commands in --help.
GROUPS = (
    environment,
    campaign,
    native,
    protected,
    reference,
    saved_answers,
    ledger,
    analysis,
    admission,
    holdout,
)

HANDLERS = {}
for _group in GROUPS:
    _overlap = HANDLERS.keys() & _group.HANDLERS.keys()
    if _overlap:
        raise RuntimeError(f"Commands registered twice: {sorted(_overlap)}")
    HANDLERS.update(_group.HANDLERS)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="graybench", description="GrayBench 3 replacement engine (development)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    batch.register(commands)
    add_driver_commands(commands)
    for group in GROUPS:
        group.register(commands)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in DRIVER_COMMANDS:
        result = run_driver_command(args)
    elif args.command == "batch":
        result = batch.run_batch_command(args)
    else:
        result = HANDLERS[args.command](args, parser)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    if args.command == "doctor" and result.get("readiness", {}).get("ready") is False:
        print("error: A readiness check failed", file=sys.stderr)
        raise SystemExit(1)
    if (
        args.command in {"saved-answer-verify", "external-answer-verify"}
        and result["evidence_complete"] is not True
    ):
        # The report stays visible, but a truncated verdict file must not pass a script.
        print("error: Judgment evidence is incomplete", file=sys.stderr)
        raise SystemExit(1)
