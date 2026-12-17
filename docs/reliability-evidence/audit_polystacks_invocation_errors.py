"""Re-run archived checker errors and retain only their classes and evidence bindings."""

import argparse
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from runpy import run_path

REPLAY = Path(__file__).with_name("replay_polystacks_test_invocation.py")
ERRORS = {
    "AssertionError",
    "AttributeError",
    "CircuitError",
    "ImportError",
    "IndentationError",
    "IndexError",
    "KeyError",
    "ModuleNotFoundError",
    "NameError",
    "OSError",
    "RuntimeError",
    "SyntaxError",
    "TypeError",
    "ValueError",
}
EXCEPTION_LINE = re.compile(rb"^([A-Za-z_.]+(?:Error|Exception))(?:: ([^\n]*))?$", re.M)


def repeat(invoke, program, original, case, entry_point):
    if sha256(program).hexdigest() != original["payload_sha256"]:
        raise ValueError("Diagnostic program differs from its archived payload")
    stderr = b""

    def capture(frame, event, _value):
        # Observe bounded host-side stderr after invoke has finished with the container.
        nonlocal stderr
        if frame.f_code is invoke.__code__ and event == "return":
            stderr = frame.f_locals.get("err", b"")

    prior = sys.getprofile()
    sys.setprofile(capture)
    try:
        observed = invoke(program)
    finally:
        sys.setprofile(prior)
    errors = EXCEPTION_LINE.findall(stderr)
    klass, message = errors[-1] if errors else (b"", b"")
    label = klass.decode().rsplit(".", 1)[-1]
    if label not in ERRORS:
        label = "unclassified"
    if label == "TypeError" and case["wrapper"] == "archived_zero_argument_wrapper":
        signature = re.escape(entry_point.encode()) + rb"\(\) "
        mismatch = (
            rb"(?:takes 0 positional arguments but .+ (?:was|were) given"
            rb"|got an unexpected keyword argument)"
        )
        if re.match(signature + mismatch, message):
            label = "zero_argument_wrapper_call"
    return {
        "case": original["case"],
        "source_outcome": original["outcome"],
        "repeat_outcome": observed["outcome"],
        "error_class": label,
        "same_stderr_sha256": original["stderr_sha256"] == observed["stderr_sha256"],
    }


def audit(archive, plan_path, verdict_path, verdict_sha):
    replay = run_path(str(REPLAY))
    plan, programs = replay["build_plan"](archive)
    if replay["encoded"](plan) != plan_path.read_bytes():
        raise ValueError("Diagnostic plan differs from the archived inputs")
    raw = verdict_path.read_bytes()
    summary = replay["summarize"](plan, raw)
    if summary["verdicts_sha256"] != verdict_sha:
        raise ValueError("Verdict evidence differs from the saved digest")
    cases = {case["id"]: case for case in plan["cases"]}
    tasks = {row["id"]: row for row in replay["jsonl"]((archive / replay["SUITE"]).read_bytes())}
    selected = []
    for row in replay["jsonl"](raw):
        if row["arm"] != "explicit_check":
            continue
        case = cases[row["case"]]
        failed_reference = case["kind"] == "reference" and row["outcome"] != "pass"
        opus_error = case["model"] == plan["full_model"] and row["outcome"] == "execution_error"
        if failed_reference or opus_error:
            selected.append(row)

    def one(row):
        case = cases[row["case"]]
        return repeat(
            replay["invoke"],
            programs[row["case"], row["arm"]],
            row,
            case,
            tasks[case["task_id"]]["entry_point"],
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(one, selected))
    groups = {
        "opus": [row for row in rows if cases[row["case"]]["kind"] == "candidate"],
        "reference": [row for row in rows if cases[row["case"]]["kind"] == "reference"],
    }
    return {
        "schema": "graybench_polystacks_invocation_error_attribution_v1",
        "plan_sha256": summary["plan_sha256"],
        "source_verdicts_sha256": verdict_sha,
        "diagnostic_runner_sha256": sha256(
            Path(__file__).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "provider_requests": 0,
        "repeated_executions": len(rows),
        "groups": {
            key: {
                "same_outcome": sum(
                    row["source_outcome"] == row["repeat_outcome"] for row in group
                ),
                "same_stderr_sha256": sum(row["same_stderr_sha256"] for row in group),
                "error_classes": dict(Counter(row["error_class"] for row in group)),
                "changed": [row for row in group if row["source_outcome"] != row["repeat_outcome"]],
            }
            for key, group in groups.items()
        },
        "records": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("verdicts", type=Path)
    parser.add_argument("--verdict-sha256", required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            audit(args.archive, args.plan, args.verdicts, args.verdict_sha256),
            indent=2,
            sort_keys=True,
        )
    )
