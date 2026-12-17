"""Replay retained Polystacks answers with the archived template and its checker call."""

import argparse
import ast
import json
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryFile
from typing import Optional
from uuid import uuid4

AUDIT = Path(__file__).with_name("artifacts") / "polystacks-public-result-audit-2026-12-07.json"
SUITE = "quantum_eval/_data/benchmarks/humaneval/humaneval.jsonl"
VALIDATOR = "quantum_eval/validator.py"
RESCORE = "scripts/rescore_v11.py"
OPUS = "claude-opus-4-7"
EXTERNAL = {43, 97, 98, 122, 129, 133, 134, 146}
IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
MODE = ("archived_template", "explicit_check")
ARCHIVED_LABEL = {True: "pass", False: "fail", None: "null"}
RESULTS = {
    "pass",
    "assertion_failure",
    "execution_error",
    "no_marker",
    "timeout",
    "output_limit",
    "infrastructure_error",
    "extraction_empty",
}
DOCKER = ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock"]
TIMEOUT = 60
OUTPUT_LIMIT = 256 * 1024
FILE_LAUNCHER = """import os, pathlib, sys
p = pathlib.Path('/tmp/candidate.py')
p.write_bytes(sys.stdin.buffer.read())
os.execv(sys.executable, [sys.executable, '-I', '-B', str(p)])
"""


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode() + b"\n"


def jsonl(raw):
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def paths(archive):
    evidence = json.loads(AUDIT.read_bytes())
    pinned = evidence["inputs_sha256"]
    selected = [SUITE, VALIDATOR, RESCORE]
    selected += sorted(path for path in pinned if path.startswith("results/v11/"))
    files = {}
    for path in selected:
        content = (archive / path).read_bytes()
        if digest(content) != pinned[path]:
            raise ValueError(f"Published input does not match the pinned hash for {path}")
        files[path] = content
    return files, evidence["revision"]


def archived_preparation(files):
    validator = ast.parse(files[VALIDATOR])
    rescore = ast.parse(files[RESCORE])
    chosen = {"extract_code", "defines_entry_point_fn", "has_toplevel_return", "synthesise_wrapper"}
    # Load only the four audited pure preparation functions. Candidate source stays text.
    helpers = [
        node
        for node in (*validator.body, *rescore.body)
        if isinstance(node, ast.FunctionDef) and node.name in chosen
    ]
    if len(helpers) != len(chosen):
        raise ValueError("The archived preparation functions differ from their pinned shape")
    env = {"ast": ast, "Optional": Optional}
    exec(compile(ast.Module(body=helpers, type_ignores=[]), "pinned-preparation", "exec"), env)
    (template,) = (
        ast.literal_eval(node.value)
        for node in validator.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "TEST_CASE_CODE"
            for target in node.targets
        )
    )
    return env, template


def build_plan(archive):
    files, revision = paths(archive)
    prep, template = archived_preparation(files)
    tasks = {row["id"]: row for row in jsonl(files[SUITE])}
    expected = {f"qiskitHumanEval_{n}" for n in range(151)}
    if tasks.keys() != expected:
        raise ValueError("Unexpected published task roster")
    cases, programs = [], {}
    coverage = defaultdict(Counter)

    def add(model, task, code, kind, arms, *, label=None, wrapper=None):
        entry = task["entry_point"]
        if not entry.isidentifier() or "def check(" not in task["test_code"]:
            raise ValueError("Unexpected published checker shape")
        case_id = model + "/" + task["id"]
        variants = {}
        for arm in arms:
            test = task["test_code"] + (f"\ncheck({entry})\n" if arm == "explicit_check" else "")
            text = template.format(code=code, test_code=test).encode() if code else None
            programs[case_id, arm] = text
            variants[arm] = digest(text) if text is not None else None
        cases.append(
            {
                "id": case_id,
                "task_id": task["id"],
                "model": model,
                "kind": kind,
                "archived_label": label,
                "wrapper": wrapper,
                "payloads": variants,
            }
        )

    for name, content in files.items():
        if not name.startswith("results/"):
            continue
        header, *rows = jsonl(content)
        model = header["model"]
        # Use the archive filename's model ID for the explicitly selected full cohort.
        if name == f"results/v11/{OPUS}_humaneval.jsonl":
            full_model = model
        if len(rows) != 151 or {r["id"] for r in rows} != expected or model in coverage:
            raise ValueError(f"Unexpected model roster for {name}")
        for row in sorted(rows, key=lambda item: int(item["id"].rsplit("_", 1)[1])):
            if int(row["id"].rsplit("_", 1)[1]) in EXTERNAL:
                continue
            task = tasks[row["id"]]
            code = prep["extract_code"](row["generated_code"]) if row["generated_code"] else ""
            native = prep["defines_entry_point_fn"](code, task["entry_point"])
            if native != row["defines_entry_point"]:
                raise ValueError("Archived entry-point flag differs from the pinned extractor")
            coverage[model]["offline_rows"] += 1
            coverage[model]["defined_entry_point"] += native
            if not native and name != f"results/v11/{OPUS}_humaneval.jsonl":
                continue
            wrapper = "original_entry_point" if native else "as_extracted"
            if (
                code
                and not native
                and not prep["has_toplevel_return"](code)
                and "from __future__" not in code
            ):
                code = prep["synthesise_wrapper"](code, task["entry_point"])
                wrapper = "archived_zero_argument_wrapper"
            add(
                model,
                task,
                code,
                "candidate",
                MODE,
                label=ARCHIVED_LABEL[row["unit_test_pass"]],
                wrapper=wrapper,
            )

    selected_tasks = {case["task_id"] for case in cases}
    for task_id in sorted(selected_tasks, key=lambda item: int(item.rsplit("_", 1)[1])):
        task = tasks[task_id]
        add("reference", task, task["extracted_code"], "reference", ("explicit_check",))
    return {
        "schema": "graybench_polystacks_invocation_plan_v1",
        "published_revision": revision,
        "published_files_sha256": {name: digest(raw) for name, raw in files.items()},
        "runner_sha256": digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
        "image": IMAGE,
        "timeout_seconds": TIMEOUT,
        "output_limit_per_stream": OUTPUT_LIMIT,
        "excluded_external_ids": sorted(EXTERNAL),
        "full_model": full_model,
        "coverage": {model: dict(counts) for model, counts in coverage.items()},
        "cases": cases,
    }, programs


def invoke(program):
    if program is None:
        return {
            "outcome": "extraction_empty",
            "returncode": None,
            "stdout_sha256": None,
            "stderr_sha256": None,
        }
    name = "gb-polystacks-audit-" + uuid4().hex
    command = [
        "/usr/bin/prlimit",
        f"--fsize={OUTPUT_LIMIT}",
        "--",
        *DOCKER,
        "run",
        "--pull=never",
        "--rm",
        "-i",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--memory",
        "2g",
        "--memory-swap",
        "2g",
        "--cpus",
        "1",
        "--user",
        "65534:65534",
        "--log-driver",
        "none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,mode=1777,size=64m",
        "--workdir",
        "/tmp",
        "--env",
        "HOME=/tmp",
        "--env",
        "MPLBACKEND=Agg",
        "--env",
        "OMP_NUM_THREADS=1",
        "--env",
        "OPENBLAS_NUM_THREADS=1",
        IMAGE,
        "python",
        "-I",
        "-B",
        "-c",
        FILE_LAUNCHER,
    ]
    with TemporaryFile() as stdout, TemporaryFile() as stderr:
        try:
            done = subprocess.run(
                command, input=program, stdout=stdout, stderr=stderr, timeout=TIMEOUT
            )
            code = done.returncode
        except subprocess.TimeoutExpired:
            code = None
        finally:
            subprocess.run(
                [*DOCKER, "rm", "-f", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
        stdout.seek(0)
        stderr.seek(0)
        out, err = stdout.read(OUTPUT_LIMIT + 1), stderr.read(OUTPUT_LIMIT + 1)
    if code is None:
        outcome = "timeout"
    elif len(out) >= OUTPUT_LIMIT or len(err) >= OUTPUT_LIMIT:
        outcome = "output_limit"
    elif code in (125, 126, 127):
        outcome = "infrastructure_error"
    elif code != 0:
        outcome = "assertion_failure" if b"AssertionError" in err else "execution_error"
    elif b"__TEST_PASSED__" in out:
        outcome = "pass"
    else:
        outcome = "no_marker"
    return {
        "outcome": outcome,
        "returncode": code,
        "stdout_sha256": digest(out),
        "stderr_sha256": digest(err),
    }


def run(programs, output, workers):
    def one(job):
        case_id, arm = job
        program = programs[job]
        return {
            "case": case_id,
            "arm": arm,
            "payload_sha256": digest(program) if program else None,
            **invoke(program),
        }

    with output.open("xb") as sink, ThreadPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(one, programs):
            sink.write(json.dumps(row, sort_keys=True).encode() + b"\n")
            sink.flush()


def summarize(plan, raw):
    rows = jsonl(raw)
    expected = {
        (case["id"], arm): payload
        for case in plan["cases"]
        for arm, payload in case["payloads"].items()
    }
    results = {}
    for row in rows:
        key = (row["case"], row["arm"])
        if key in results or key not in expected or row["payload_sha256"] != expected[key]:
            raise ValueError("Verdict differs from the frozen case roster or payload")
        if row["outcome"] not in RESULTS:
            raise ValueError("Unknown replay outcome")
        results[key] = row["outcome"]
    if results.keys() != expected.keys():
        raise ValueError("The paired replay is incomplete")
    references = {
        case["task_id"]: results[case["id"], "explicit_check"]
        for case in plan["cases"]
        if case["kind"] == "reference"
    }
    totals = defaultdict(lambda: defaultdict(Counter))
    for case in plan["cases"]:
        if case["kind"] != "candidate":
            continue
        model = totals[case["model"]]
        old = results[case["id"], "archived_template"]
        new = results[case["id"], "explicit_check"]
        model["archived_scores"][case["archived_label"]] += 1
        model["archived_template"][old] += 1
        model["explicit_check"][new] += 1
        model["outcome_transitions"][f"{old} -> {new}"] += 1
        model["wrapper"][case["wrapper"]] += 1
        if references[case["task_id"]] == "pass":
            model["reference_pass_transitions"][f"{old} -> {new}"] += 1
    return {
        "schema": "graybench_polystacks_invocation_replay_v1",
        "plan_sha256": digest(encoded(plan)),
        "verdicts_sha256": digest(raw),
        "planned_arms": len(expected),
        "container_executions": len(expected)
        - sum(row["outcome"] == "extraction_empty" for row in rows),
        "publication_eligible": False,
        "provider_requests": 0,
        "references": dict(Counter(references.values())),
        "models": {
            key: {section: dict(counts) for section, counts in model.items()}
            for key, model in totals.items()
        },
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("action", choices=("plan", "run", "verify"))
    cli.add_argument("plan", type=Path)
    cli.add_argument("verdicts", type=Path, nargs="?")
    cli.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    args = cli.parse_args()
    plan, programs = build_plan(args.archive)
    if args.action == "plan":
        with args.plan.open("xb") as stream:
            stream.write(encoded(plan))
        print(
            json.dumps(
                {
                    "plan_sha256": digest(encoded(plan)),
                    "cases": len(plan["cases"]),
                    "arms": len(programs),
                    "full_model": plan["full_model"],
                }
            )
        )
        return
    if args.plan.read_bytes() != encoded(plan):
        raise ValueError("The saved plan differs from the independently rebuilt plan")
    if args.verdicts is None:
        cli.error("run and verify require a verdict file")
    if args.action == "run":
        run(programs, args.verdicts, args.workers)
    print(encoded(summarize(plan, args.verdicts.read_bytes())).decode(), end="")


if __name__ == "__main__":
    main()
