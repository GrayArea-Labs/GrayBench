"""Replay sealed private holdout evidence and freeze a compact comparison manifest."""

import argparse
import hashlib
from contextlib import ExitStack, closing
from pathlib import Path

from graybench.bundle_signature import (
    MAX_SIGNATURE_BYTES,
    MAX_SIGNER_POLICY_BYTES,
    read_regular_file,
    verify_openssh_signature,
)
from graybench.comparison import HOLDOUT_METHOD
from graybench.fs_paths import executable_on_absolute_path
from graybench.holdout_campaign import replay_campaign_admission
from graybench.holdout_comparison import replay_holdout_comparison
from graybench.identity import canonical, identity
from graybench.ledger import Ledger
from graybench.ledger_bundle import verified_ledger_bundle_snapshot
from verify_comparison_timestamp import load_plan, verify_preregistration

NAMESPACE = "graybench-holdout-release-v1@github.com"
TIMESTAMP_TOOL = Path(__file__).with_name("verify_comparison_timestamp.py")
ENGINE = Path(__file__).resolve().parents[2] / "engine"
MIB = 1024**2


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def _check_release_timing(timing):
    if timing["ordering"] != "timestamp_bound_before_recorded_attempts" or any(
        row["attempts"] == 0 for row in timing["runs"]
    ):
        raise ValueError("Release evidence requires a verified timestamp before both runs")


def _release_record(plan, report, verified, bundles, timing, records):
    return {
        "format": "graybench-private-holdout-release-evidence-v1",
        "track": plan.left.track,
        "scope": "admitted private holdout comparison",
        "engine_source_digest": plan.analysis_source,
        "engine_dependencies": {
            name: sha256(read_regular_file(ENGINE / name, limit=8 * MIB, label=name))
            for name in ("uv.lock", "pyproject.toml")
        },
        "verification_sources": {
            "release_manifest_tool_sha256": sha256(Path(__file__).read_bytes()),
            "timestamp_tool_sha256": sha256(TIMESTAMP_TOOL.read_bytes()),
        },
        "evaluator_image": verified.preflight.plan.image,
        "admission": verified.binding.model_dump(mode="json"),
        "comparison_plan_sha256": sha256(records["plan"]),
        "comparison_report_sha256": sha256(records["report"]),
        "commitment_sha256": sha256(records["commitment"]),
        "request_audit_digest": plan.request_audit.digest,
        "request_controls_comparison": plan.request_audit.controls_comparison,
        "extraction_policy": plan.left.extraction,
        "repeats": plan.left.repeats,
        "timestamp": {
            "ordering": timing["ordering"],
            "verification_sha256": sha256(canonical(timing)),
            **timing["timestamp"],
        },
        "runs": [
            {
                "adapter": protocol.model.adapter,
                "requested_model": protocol.model.model,
                "model_identity_digest": identity(summary["model_identity"]),
                "protocol_digest": protocol.digest,
                "generation_checkout": summary.get("generation_checkout"),
                "ledger_bundle_manifest_sha256": bundle["manifest_sha256"],
                "ledger_chain_head": bundle["chain_head"],
                "attempts": timing_row["attempts"],
                "outcome_counts": summary["outcome_counts"],
            }
            for protocol, summary, bundle, timing_row in zip(
                (plan.left, plan.right), report["runs"], bundles, timing["runs"], strict=True
            )
        ],
        "suites": report["holdout_by_suite"],
        "combined_effect": report["comparison"],
        "provider_requests": 0,
        "publication_eligible": False,
    }


def build_release_record(args):
    raw_plan = read_regular_file(args.comparison_plan, limit=8 * MIB, label="Comparison plan")
    plan = load_plan(raw_plan)
    if plan.method != HOLDOUT_METHOD or plan.holdout_runs is None:
        raise ValueError("Release evidence requires a frozen private holdout comparison")
    verified = replay_campaign_admission(
        args.holdout,
        args.cache,
        args.report,
        args.target,
        args.controls,
        args.preflight,
        args.evidence,
        args.admission,
        args.allowed_signers,
        args.review,
        development=args.development,
    )
    a, b = (row.run_id for row in plan.holdout_runs)
    with ExitStack() as files:
        left, left_bundle = files.enter_context(verified_ledger_bundle_snapshot(args.left_bundle))
        right, right_bundle = files.enter_context(
            verified_ledger_bundle_snapshot(args.right_bundle)
        )
        with closing(Ledger(left, readonly=True)) as x, closing(Ledger(right, readonly=True)) as y:
            report = replay_holdout_comparison(verified, plan, x, a, y, b)
        if report["status"] != "development_only" or any(
            not run["complete"] for run in report["runs"]
        ):
            raise ValueError("Release evidence requires two complete scored runs")
        raw_report = read_regular_file(
            args.comparison_report, limit=128 * MIB, label="Comparison report"
        )
        if canonical(report) != raw_report:
            raise ValueError("Saved comparison report differs from the sealed ledger replay")
        commitment = read_regular_file(
            args.commitment, limit=64 * 1024, label="Timestamp commitment"
        )
        receipt = read_regular_file(args.receipt, limit=MIB, label="Timestamp response")
        trust = read_regular_file(args.trusted_ca, limit=MIB, label="Timestamp trust policy")
        query = (
            read_regular_file(args.query, limit=MIB, label="Timestamp query")
            if args.query is not None
            else None
        )
        executable = args.openssl or executable_on_absolute_path("openssl")
        if executable is None:
            raise ValueError("Supply an absolute OpenSSL executable path")
        timing = verify_preregistration(
            raw_plan, commitment, receipt, trust, executable, left, a, right, b, query=query
        )
        _check_release_timing(timing)
        return _release_record(
            plan,
            report,
            verified,
            (left_bundle, right_bundle),
            timing,
            {"plan": raw_plan, "report": raw_report, "commitment": commitment},
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "verify"))
    for name in (
        "holdout",
        "cache",
        "report",
        "target",
        "controls",
        "preflight",
        "evidence",
        "admission",
        "allowed_signers",
        "comparison_plan",
        "comparison_report",
        "left_bundle",
        "right_bundle",
        "commitment",
        "receipt",
        "trusted_ca",
        "manifest",
    ):
        parser.add_argument(name, type=Path)
    parser.add_argument("--development", type=Path, action="append", default=[])
    parser.add_argument(
        "--review",
        nargs=3,
        type=Path,
        action="append",
        required=True,
        metavar=("STATEMENT", "NOTES", "SIGNATURE"),
    )
    parser.add_argument("--openssl")
    parser.add_argument("--query", type=Path, help="Bind the original query to the release")
    parser.add_argument("--approval", nargs=3, metavar=("SIGNATURE", "ALLOWED_SIGNERS", "SIGNER"))
    args = parser.parse_args()
    if args.approval is not None and args.command != "verify":
        parser.error("An optional release signature is verified against an existing manifest")
    raw = canonical(build_release_record(args))
    result = {"manifest_sha256": sha256(raw), "verified": args.command == "verify"}
    if args.command == "freeze":
        with args.manifest.open("xb") as stream:
            stream.write(raw)
    elif read_regular_file(args.manifest, limit=8 * MIB, label="Release manifest") != raw:
        raise ValueError("Saved release manifest differs from the verified replay")
    if args.approval is not None:
        signature, policy, signer = args.approval
        result["signature_verification"] = verify_openssh_signature(
            raw,
            read_regular_file(
                Path(signature), limit=MAX_SIGNATURE_BYTES, label="Release signature"
            ),
            read_regular_file(Path(policy), limit=MAX_SIGNER_POLICY_BYTES, label="Release signers"),
            signer=signer,
            namespace=NAMESPACE,
        )
    print(canonical({**result, "publication_eligible": False, "provider_requests": 0}).decode())


if __name__ == "__main__":
    main()
