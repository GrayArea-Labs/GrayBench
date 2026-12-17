"""Verify a comparison plan's external timestamp against recorded ledger attempts."""

import argparse
import hashlib
import os
import re
import subprocess
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from graybench.binary_comparison import (
    BinaryComparisonPlan,
    load_binary_json,
    validate_binary_plan,
)
from graybench.bundle_signature import read_regular_file
from graybench.comparison import ComparisonPlan, capture_holdout_run, validate_plan
from graybench.fs_paths import executable_on_absolute_path
from graybench.identity import canonical
from graybench.ledger import Ledger

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TIME = re.compile(
    r"([A-Z][a-z]{2}) +([0-9]{1,2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:\.([0-9]{1,6}))? ([0-9]{4}) GMT"
)
ACCURACY = re.compile(
    r"(0x[0-9a-fA-F]+|unspecified) seconds, (0x[0-9a-fA-F]+|unspecified) millis, "
    r"(0x[0-9a-fA-F]+|unspecified) micros"
)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def describe_timestamp(text):
    def value(field):
        matches = [
            line.split(": ", 1)[1] for line in text.splitlines() if line.startswith(field + ": ")
        ]
        if len(matches) != 1:
            raise ValueError(f"Cannot identify the timestamp {field}")
        return matches[0]

    if value("Hash Algorithm") != "sha256":
        raise ValueError("The comparison timestamp must commit with SHA-256")
    time_match = TIME.fullmatch(value("Time stamp"))
    if time_match is None or time_match[1] not in MONTHS:
        raise ValueError("Unsupported OpenSSL UTC timestamp representation")
    month, day, hour, minute, second, fraction, year = time_match.groups()
    signed = datetime(
        int(year),
        MONTHS.index(month) + 1,
        int(day),
        int(hour),
        int(minute),
        int(second),
        int((fraction or "").ljust(6, "0")),
        tzinfo=UTC,
    )
    accuracy_text = value("Accuracy")
    if accuracy_text == "unspecified":
        accuracy = None
    else:
        matched = ACCURACY.fullmatch(accuracy_text)
        if matched is None:
            raise ValueError("Unsupported OpenSSL timestamp accuracy representation")
        seconds, millis, micros = [
            0 if component == "unspecified" else int(component, 16)
            for component in matched.groups()
        ]
        if (matched[2] != "unspecified" and not 1 <= millis <= 999) or (
            matched[3] != "unspecified" and not 1 <= micros <= 999
        ):
            raise ValueError("Invalid timestamp accuracy")
        accuracy = seconds * 1_000_000 + millis * 1000 + micros
    return signed, accuracy, value("Policy OID")


def verify_timestamp(committed_bytes, receipt, trusted_ca, executable, *, query=None):
    executable_path = Path(executable)
    if not executable_path.is_absolute() or not executable_path.is_file():
        raise ValueError("OpenSSL must be an absolute executable path")
    imprint = sha256(committed_bytes)
    with TemporaryDirectory(prefix="graybench-timestamp-") as directory:
        scratch = Path(directory)
        (scratch / "receipt.tsr").write_bytes(receipt)
        (scratch / "trusted.pem").write_bytes(trusted_ca)
        (scratch / "empty.cnf").write_bytes(b"")
        environment = {
            name: value
            for name, value in os.environ.items()
            if not name.upper().startswith("OPENSSL_")
            and name.upper() not in {"SSL_CERT_FILE", "SSL_CERT_DIR"}
        }
        environment.update(LC_ALL="C", OPENSSL_CONF=str(scratch / "empty.cnf"))

        def run(*args):
            try:
                return subprocess.run(
                    [str(executable_path), "ts", *args],
                    cwd=scratch,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ValueError("OpenSSL timestamp verification could not run") from exc

        decoded = run("-reply", "-in", "receipt.tsr", "-text")
        if decoded.returncode != 0:
            raise ValueError("OpenSSL could not read the timestamp response")
        signed, accuracy, policy = describe_timestamp(decoded.stdout.decode("utf-8"))
        verification = (
            "-verify",
            "-in",
            "receipt.tsr",
            "-CAfile",
            "trusted.pem",
            "-attime",
            str(int(signed.replace(microsecond=0).timestamp())),
        )
        if query is not None:
            verification += ("-crl_check_all",)
        result = run(*verification, "-digest", imprint)
        if result.returncode != 0:
            raise ValueError("Timestamp certificate or imprint did not verify")
        query_evidence = {}
        if query is not None:
            (scratch / "query.tsq").write_bytes(query)
            decoded_query = run("-query", "-in", "query.tsq", "-text")
            fields, separator, _extension_text = decoded_query.stdout.partition(b"\nExtensions:")
            nonce = [line for line in fields.splitlines() if line.startswith(b"Nonce:")]
            if (
                decoded_query.returncode != 0
                or not separator
                or len(nonce) != 1
                or not re.fullmatch(rb"Nonce: 0x[0-9a-fA-F]+", nonce[0])
            ):
                raise ValueError("Timestamp query must contain a nonce")
            result = run(*verification, "-queryfile", "query.tsq")
            if result.returncode != 0:
                raise ValueError("Timestamp query imprint or nonce did not verify")
            query_evidence = {
                "query_sha256": sha256(query),
                "nonce_and_revocation_verified": True,
            }
    return {
        "scheme": "rfc3161-sha256",
        "imprint_sha256": imprint,
        "receipt_sha256": sha256(receipt),
        "trusted_ca_sha256": sha256(trusted_ca),
        "signed_utc_time": signed.isoformat(),
        "accuracy_microseconds": accuracy,
        "policy": policy,
        **query_evidence,
    }


def ledger_snapshot(path, run, expected, *, holdout_run=None):
    with closing(Ledger(path, readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        checked = ledger.verify()
        manifest = ledger.protocol_manifest_digest(run)
        if manifest != expected.digest:
            raise ValueError("Recorded run differs from the timestamped protocol")
        if holdout_run is not None:
            actual = capture_holdout_run(ledger, run)
            if actual != holdout_run:
                raise ValueError("Run differs from the frozen holdout run identity")
            creation = actual.creation_event_digest
        else:
            created = ledger.db.execute(
                "SELECT e.digest FROM events e JOIN blobs b ON e.payload=b.digest "
                "WHERE json_extract(CAST(b.content AS TEXT), '$.kind')='run_created' "
                "AND json_extract(CAST(b.content AS TEXT), '$.run_id')=?",
                (run,),
            ).fetchall()
            if len(created) != 1:
                raise ValueError("Cannot bind the run creation event")
            creation = created[0]["digest"]
        stamps = [
            datetime.fromisoformat(row["started_at"])
            for row in ledger.db.execute(
                "SELECT a.started_at FROM attempts a JOIN samples s ON a.sample_id=s.id "
                "WHERE s.run_id=?",
                (run,),
            )
        ]
        if any(stamp.tzinfo is None for stamp in stamps):
            raise ValueError("Recorded attempts require timezone-aware clocks")
        first = min(stamps).astimezone(UTC) if stamps else None
        return {
            "run_id": run,
            "protocol_digest": manifest,
            "creation_event_digest": creation,
            **(
                {"execution_context_digest": actual.execution_context_digest}
                if holdout_run is not None
                else {}
            ),
            "ledger_chain_head": checked["chain_head"],
            "attempts": len(stamps),
            "first_recorded_attempt_utc": first.isoformat() if first is not None else None,
        }


def load_plan(plan_bytes):
    record = load_binary_json(plan_bytes)
    if not isinstance(record, dict):
        raise ValueError("Comparison plan must be a JSON object")
    if record.get("method") == "paired-binary-exact-mcnemar-v1":
        plan = BinaryComparisonPlan.model_validate_json(plan_bytes)
        validate_binary_plan(plan)
    else:
        plan = ComparisonPlan.model_validate_json(plan_bytes)
        validate_plan(plan)
    if canonical(plan.model_dump(mode="json")) != plan_bytes:
        raise ValueError("Use the exact canonical comparison plan")
    return plan


def comparison_snapshots(plan, left, a, right, b):
    if a == b:
        raise ValueError("A timestamped comparison requires two distinct run identities")
    runs = getattr(plan, "holdout_runs", None) or (None, None)
    return [
        ledger_snapshot(left, a, plan.left, holdout_run=runs[0]),
        ledger_snapshot(right, b, plan.right, holdout_run=runs[1]),
    ]


def commitment_record(plan, plan_bytes, runs):
    return {
        "format": "graybench-comparison-commitment-v1",
        "plan_sha256": sha256(plan_bytes),
        "plan_digest": plan.digest,
        "runs": [
            {
                key: row[key]
                for key in (
                    "run_id", "protocol_digest", "creation_event_digest", "execution_context_digest"
                )
                if key in row
            }
            for row in runs
        ],
    }


def freeze_preregistration(plan_bytes, left, a, right, b):
    plan = load_plan(plan_bytes)
    runs = comparison_snapshots(plan, left, a, right, b)
    if any(run["attempts"] for run in runs):
        raise ValueError("Freeze the comparison commitment before recording any attempts")
    return commitment_record(plan, plan_bytes, runs)


def verify_preregistration(
    plan_bytes, commitment_bytes, receipt, trusted_ca, executable, left, a, right, b, *, query=None
):
    plan = load_plan(plan_bytes)
    runs = comparison_snapshots(plan, left, a, right, b)
    if canonical(commitment_record(plan, plan_bytes, runs)) != commitment_bytes:
        raise ValueError("Comparison commitment differs from the exact plan or selected runs")
    stamp = verify_timestamp(commitment_bytes, receipt, trusted_ca, executable, query=query)
    first = min(
        (
            datetime.fromisoformat(row["first_recorded_attempt_utc"])
            for row in runs
            if row["first_recorded_attempt_utc"] is not None
        ),
        default=None,
    )
    return {
        "method": "comparison-timestamp-verification-v1",
        "plan_digest": plan.digest,
        "timestamp": stamp,
        **timestamp_ordering(stamp, first, event="attempt", plural="attempts"),
        "runs": runs,
        "ordering_basis": "trusted timestamp compared against verified ledger clock records",
        "publication_eligible": False,
    }


def timestamp_ordering(stamp, first, *, event, plural):
    signed = datetime.fromisoformat(stamp["signed_utc_time"])
    accuracy = stamp["accuracy_microseconds"]
    latest = signed + timedelta(microseconds=accuracy) if accuracy is not None else None
    if first is None:
        ordering = f"no_recorded_{plural}"
    elif signed >= first:
        ordering = f"signed_time_at_or_after_recorded_{event}"
    elif latest is None:
        ordering = "timestamp_accuracy_unspecified"
    elif latest >= first:
        ordering = f"timestamp_accuracy_overlaps_recorded_{event}"
    else:
        ordering = f"timestamp_bound_before_recorded_{plural}"
    return {
        "latest_utc_within_timestamp_accuracy": latest.isoformat() if latest is not None else None,
        "ordering": ordering,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "verify"))
    parser.add_argument("plan", type=Path)
    parser.add_argument("left_ledger", type=Path)
    parser.add_argument("left_run")
    parser.add_argument("right_ledger", type=Path)
    parser.add_argument("right_run")
    parser.add_argument("commitment", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--query", type=Path, help="Verify the original timestamp query and nonce")
    parser.add_argument("--trusted-ca", type=Path)
    parser.add_argument("--openssl")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan = read_regular_file(args.plan, limit=8 * 1024**2, label="Comparison plan")
    ledgers = (args.left_ledger, args.left_run, args.right_ledger, args.right_run)
    if args.command == "freeze":
        if args.query is not None:
            parser.error("--query is only used during verification")
        commitment = freeze_preregistration(plan, *ledgers)
        with args.commitment.open("xb") as stream:
            stream.write(canonical(commitment))
        print(canonical(commitment).decode("utf-8"))
        return
    if args.receipt is None or args.trusted_ca is None:
        parser.error("Verification requires --receipt and --trusted-ca")
    executable = args.openssl or executable_on_absolute_path("openssl")
    if executable is None:
        parser.error("Supply --openssl with the absolute path to OpenSSL")
    query = (
        read_regular_file(args.query, limit=1024**2, label="Timestamp query")
        if args.query is not None
        else None
    )
    report = verify_preregistration(
        plan,
        read_regular_file(args.commitment, limit=64 * 1024, label="Comparison commitment"),
        read_regular_file(args.receipt, limit=1024**2, label="Timestamp response"),
        read_regular_file(args.trusted_ca, limit=1024**2, label="TSA trust policy"),
        executable,
        *ledgers,
        query=query,
    )
    if args.output is not None:
        with args.output.open("xb") as stream:
            stream.write(canonical(report))
    print(canonical(report).decode("utf-8"))


if __name__ == "__main__":
    main()
