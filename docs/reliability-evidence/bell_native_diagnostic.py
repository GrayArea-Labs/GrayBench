"""Trusted pinned-reference host experiment; never an isolated or model score.

Two arms preserve exact payloads and native worker behavior. The profiled arm
adds a return-value observer; it is explicitly not uninstrumented execution.
"""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def load_worker(path):
    spec = importlib.util.spec_from_file_location("bell_original_native_worker", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def profiled(payload, run_payload):
    """Observe existing entry-point execution without invoking or replacing it."""
    if sys.getprofile() is not None:
        raise ValueError("An existing profiler must not be overwritten")
    calls, returns = [], []

    def observe(frame, event, arg):
        if frame.f_code.co_filename == "<candidate>" and frame.f_code.co_name == payload.get(
            "entry_point"
        ):
            if event == "call":
                calls.append(None)
            elif event == "return":
                try:
                    returns.append({"json": encoded(arg).decode()})
                except (TypeError, ValueError) as exc:
                    returns.append({"capture_error": type(exc).__name__})

    sys.setprofile(observe)
    try:
        result = run_payload(payload)
    finally:
        sys.setprofile(None)
    return {"worker_result": result, "calls": len(calls), "returns": returns}


def runtime():
    """Record installed versions and relevant installed files, excluding bytecode."""
    packages = dict(
        sorted((dist.metadata["Name"], dist.version) for dist in importlib.metadata.distributions())
    )
    files = {}
    for name in ("qiskit", "qiskit-aer", "qiskit-ibm-runtime"):
        distribution = importlib.metadata.distribution(name)
        files[name] = {
            str(item).replace("\\", "/"): digest(distribution.locate_file(item).read_bytes())
            for item in sorted(distribution.files, key=str)
            if item.suffix != ".pyc" and "__pycache__" not in item.parts
        }
    return {
        "python": platform.python_version(),
        "executable": str(Path(sys.executable).resolve()),
        "executable_sha256": digest(Path(sys.executable).read_bytes()),
        "implementation": platform.python_implementation(),
        "compiler": platform.python_compiler(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": packages,
        "installed_files": files,
    }


def worker_path():
    return Path(__file__).resolve().parents[2] / "engine/src/graybench/native_worker.py"


def minimal_environment():
    # No provider credentials are forwarded. This is still a host process, not a sandbox.
    names = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "TEMP", "TMP", "SYSTEMDRIVE"}
    return {name: value for name, value in os.environ.items() if name.upper() in names}


def inspect_runtime(python):
    result = subprocess.run(
        [str(python), "-I", str(Path(__file__).resolve()), "runtime"],
        capture_output=True,
        timeout=60,
        check=True,
        env=minimal_environment(),
    )
    observed = json.loads(result.stdout)
    required = {"qiskit": "2.4.2", "qiskit-aer": "0.17.0", "qiskit-ibm-runtime": "0.45.0"}
    if observed["python"].split(".")[:2] != ["3", "12"] or any(
        observed["packages"].get(name) != version for name, version in required.items()
    ):
        raise ValueError("Pinned Python/Qiskit/Aer/Runtime versions differ")
    return observed


def make_plan(cache, python):
    from graybench.native_assembly import native_payload
    from graybench.provenance import source_manifest

    spec = importlib.util.spec_from_file_location(
        "original_bell_diagnostic", Path(__file__).with_name("bell_sampling_diagnostic.py")
    )
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    tasks = original.tasks_at(cache)
    payloads = []
    for task in tasks:
        extraction = (
            "exact_prompt_suffix_v1"
            if task.public.suite == "normal"
            else "raw_or_single_python_fence_v1"
        )
        payload = native_payload(task, task.canonical_solution, extraction)
        if "extraction_error" in payload:
            raise ValueError("Pinned reference extraction failed")
        payloads.append(
            {
                "suite": task.public.suite,
                "number": int(task.public.task_id.split("/")[-1]),
                "payload": payload,
            }
        )
    roster = [
        {"arm": arm, "repeat": repeat, "suite": item["suite"], "number": item["number"]}
        for arm in ("native", "profiled")
        for repeat in (1, 2, 3)
        for item in payloads
    ]
    return {
        "schema": "bell-reference-host-v2",
        "purpose": "trusted original reference calibration; not model scoring",
        "source": source_manifest(),
        "script_sha256": digest(Path(__file__).read_bytes()),
        "parent_diagnostic_sha256": digest(
            Path(__file__).with_name("bell_sampling_diagnostic.py").read_bytes()
        ),
        "worker_sha256": digest(worker_path().read_bytes()),
        "root_lock_sha256": digest(
            (
                Path(__file__).resolve().parents[2]
                / "engine"
                / "runtime"
                / "evaluator-requirements.lock"
            ).read_bytes()
        ),
        "runtime": inspect_runtime(python),
        "timeout_seconds": 120,
        "payloads": payloads,
        "roster": roster,
        "isolation": "none; fresh Windows host process using -I",
        "runtime_qualified": False,
        "publication_eligible": False,
        "independent_human_admission": False,
    }


def execute(command, raw, directory, timeout):
    """Retain launch failures and partial timeout output without selecting retries."""
    try:
        process = subprocess.run(
            command,
            input=raw,
            capture_output=True,
            timeout=timeout,
            cwd=directory,
            env=minimal_environment(),
            check=False,
        )
        return {
            "stdout": process.stdout,
            "stderr": process.stderr,
            "returncode": process.returncode,
            "execution": "exited",
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "stdout": exc.stdout or b"",
            "stderr": exc.stderr or b"",
            "returncode": None,
            "execution": "timeout",
        }
    except OSError as exc:
        return {
            "stdout": b"",
            "stderr": str(exc).encode("utf-8"),
            "returncode": None,
            "execution": "launch_error",
            "launch_error": {"type": type(exc).__name__, "detail": str(exc)},
        }


def snapshot_artifacts(directory):
    """Bind regular files and directories, including interpreter-created caches."""
    files, directories = {}, []
    pending = [directory]
    while pending:
        parent = pending.pop()
        for path in parent.iterdir():
            name = path.relative_to(directory).as_posix()
            if path.is_symlink() or path.is_junction():
                raise ValueError(f"Linked process artifact: {name}")
            if path.is_dir():
                directories.append(name)
                pending.append(path)
            elif path.is_file():
                raw = path.read_bytes()
                files[name] = {"sha256": digest(raw), "bytes": len(raw)}
            else:
                raise ValueError(f"Unsupported process artifact: {name}")
    return files, sorted(directories)


def run_experiment(cache, python, directory):
    plan = make_plan(cache, python)
    directory.mkdir(parents=True, exist_ok=False)
    write_new(directory / "plan.json", encoded(plan))
    payloads = {(item["suite"], item["number"]): item["payload"] for item in plan["payloads"]}
    records = []
    for index, item in enumerate(plan["roster"]):
        case = (
            directory
            / f"{index:02d}-{item['arm']}-{item['suite']}-{item['number']}-r{item['repeat']}"
        )
        case.mkdir()
        raw = encoded(payloads[(item["suite"], item["number"])])
        write_new(case / "payload.json", raw)
        command = (
            [str(python), "-I", str(worker_path()), str(case / "result.json")]
            if item["arm"] == "native"
            else [
                str(python),
                "-I",
                str(Path(__file__).resolve()),
                "worker",
                str(worker_path()),
                str(case / "result.json"),
            ]
        )
        started = datetime.now(UTC).isoformat()
        before = time.monotonic()
        process = execute(command, raw, case, plan["timeout_seconds"])
        write_new(case / "stdout.txt", process.pop("stdout"))
        write_new(case / "stderr.txt", process.pop("stderr"))
        files, directories = snapshot_artifacts(case)
        record = {
            **item,
            "directory": case.name,
            "started_utc": started,
            "wall_seconds": time.monotonic() - before,
            **process,
            "files": files,
            "directories": directories,
        }
        write_new(case / "process.json", encoded(record))
        records.append(record)
        print(
            f"{index + 1}/{len(plan['roster'])} "
            f"{item['arm']} {item['suite']}/{item['number']}: {record['execution']}",
            flush=True,
        )
    if inspect_runtime(python) != plan["runtime"]:
        raise ValueError("Installed runtime changed during experiment; retain incomplete evidence")
    write_new(
        directory / "report.json",
        encoded({"plan_sha256": digest(encoded(plan)), "records": records}),
    )


def verify_files(directory):
    """Check every planned slot and saved byte without stochastic re-execution."""
    plan_raw = (directory / "plan.json").read_bytes()
    plan = json.loads(plan_raw)
    report = json.loads((directory / "report.json").read_bytes())
    if report["plan_sha256"] != digest(plan_raw) or len(report["records"]) != len(plan["roster"]):
        raise ValueError("Incomplete or rebound experiment")
    results = []
    for index, (item, record) in enumerate(zip(plan["roster"], report["records"], strict=True)):
        name = f"{index:02d}-{item['arm']}-{item['suite']}-{item['number']}-r{item['repeat']}"
        if any(record[key] != value for key, value in item.items()) or record["directory"] != name:
            raise ValueError("Experiment roster differs")
        case = directory / name
        if case.is_symlink() or case.is_junction():
            raise ValueError("Linked process directory")
        files, directories = snapshot_artifacts(case)
        process_raw = encoded(record)
        if files.pop("process.json", None) != {
            "sha256": digest(process_raw),
            "bytes": len(process_raw),
        }:
            raise ValueError("Process record differs")
        if files.keys() != record["files"].keys() or directories != record.get("directories", []):
            raise ValueError("Unexpected or missing process artifact")
        if files != record["files"]:
            raise ValueError("Process artifact differs")
        payload = next(
            row["payload"]
            for row in plan["payloads"]
            if row["suite"] == item["suite"] and row["number"] == item["number"]
        )
        if (case / "payload.json").read_bytes() != encoded(payload):
            raise ValueError("Reference payload differs")
        observed, result_error = None, "MissingResult"
        if "result.json" in record["files"]:
            try:
                observed = json.loads((case / "result.json").read_bytes())
                result_error = None
            except (ValueError, UnicodeDecodeError) as exc:
                result_error = type(exc).__name__
        results.append(
            {
                **item,
                "execution": record["execution"],
                "returncode": record["returncode"],
                "result": observed,
                "result_error": result_error,
            }
        )
    return {"plan_sha256": digest(plan_raw), "processes": len(results), "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["runtime", "worker", "run", "verify"])
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_args()
    if args.mode == "runtime":
        print(encoded(runtime()).decode())
    elif args.mode == "worker":
        worker, output = map(Path, args.arguments)
        result = profiled(json.loads(sys.stdin.buffer.read()), load_worker(worker).run_payload)
        write_new(output, encoded(result))
    elif args.mode == "run":
        cache, python, directory = (Path(value).resolve() for value in args.arguments)
        run_experiment(cache, python, directory)
    else:
        cache, python, directory = (Path(value).resolve() for value in args.arguments)
        expected = make_plan(cache, python)
        if json.loads((directory / "plan.json").read_bytes()) != expected:
            raise ValueError("Current source/runtime differs from frozen plan")
        print(encoded(verify_files(directory)).decode())


if __name__ == "__main__":
    main()
