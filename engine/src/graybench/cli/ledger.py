"""Ledger verification, summaries, audits, result reports and bundles."""

import sqlite3
from contextlib import closing
from pathlib import Path

from graybench.bundle_signature import BundleSignature
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import (
    export_ledger_bundle,
    verify_ledger_bundle,
)
from graybench.response_audit import report_responses
from graybench.results_report import export_report


def register(commands):
    verify = commands.add_parser("verify-ledger", help="Verify artifact hashes and event chain")
    verify.add_argument("path", type=Path)
    bundle = commands.add_parser(
        "ledger-bundle", help="Export a verified snapshot of all ledger runs"
    )
    bundle.add_argument("ledger", type=Path)
    bundle.add_argument("output", type=Path)
    bundle_verify = commands.add_parser(
        "ledger-bundle-verify", help="Verify and replay a ledger bundle"
    )
    bundle_verify.add_argument("directory", type=Path)
    bundle_verify.add_argument("--expected-manifest-digest")
    bundle_verify.add_argument("--signature", type=Path, help="Detached OpenSSH manifest signature")
    bundle_verify.add_argument("--allowed-signers", type=Path, help="Trusted OpenSSH signers file")
    bundle_verify.add_argument("--signer", help="Expected signer principal")
    summary = commands.add_parser("summary", help="Report completeness before computing a score")
    summary.add_argument("path", type=Path)
    summary.add_argument("run_id")
    response_audit = commands.add_parser(
        "response-audit", help="Audit provider finishes and judgment stages on a retained run"
    )
    response_audit.add_argument("path", type=Path)
    response_audit.add_argument("run_id")
    report = commands.add_parser(
        "report", help="Export a run as rows in the published results.csv format, or Markdown"
    )
    report.add_argument("path", type=Path, help="Ledger")
    report.add_argument("run_id")
    report.add_argument("output", type=Path, help="File to write")
    report.add_argument("--format", choices=("csv", "markdown"), default="csv")
    report.add_argument("--model-name", help="Display name for the model column")
    report.add_argument(
        "--cache", type=Path, help="Dataset cache; fills the function column from pinned tasks"
    )


def _cmd_ledger_bundle(args, parser):
    try:
        if args.command == "ledger-bundle":
            result = export_ledger_bundle(args.ledger, args.output)
        else:
            inputs = (args.signature, args.allowed_signers, args.signer)
            required = [value is not None for value in inputs]
            if any(required) and not all(required):
                parser.error("--signature, --allowed-signers and --signer are required together")
            signature = BundleSignature(*inputs) if all(required) else None
            result = verify_ledger_bundle(
                args.directory,
                expected_manifest_digest=args.expected_manifest_digest,
                signature=signature,
            )
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return result


def _cmd_report(args, parser):
    if not args.path.is_file():
        parser.error("Ledger does not exist")
    with closing(Ledger(args.path, readonly=True)) as ledger:
        try:
            result = export_report(
                ledger,
                args.run_id,
                args.output,
                fmt=args.format,
                model_name=args.model_name,
                cache=args.cache,
            )
        except (OSError, ValueError, StateError) as exc:
            parser.error(str(exc))
    return result


def _cmd_verify_ledger(args, parser):
    if not args.path.is_file():
        parser.error("Ledger does not exist")
    with closing(Ledger(args.path, readonly=True)) as ledger:
        if args.command == "verify-ledger":
            result = ledger.verify()
        elif args.command == "summary":
            result = ledger.summary(args.run_id)
        else:
            result = report_responses(ledger, args.run_id)
    return result


HANDLERS = {
    "ledger-bundle": _cmd_ledger_bundle,
    "ledger-bundle-verify": _cmd_ledger_bundle,
    "report": _cmd_report,
    "verify-ledger": _cmd_verify_ledger,
    "summary": _cmd_verify_ledger,
    "response-audit": _cmd_verify_ledger,
}
