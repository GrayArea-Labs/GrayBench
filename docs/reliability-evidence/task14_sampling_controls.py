"""Execute only authored Task 14 controls with pinned local Aer.

The engine plans the cases. The sampler interpreter loads the graph codec
and private check, but does not need Docker or the full engine environment.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROBES = (
    ("ordinary", "", "", "pass"),
    (
        "reversed_and_phase",
        "circuit.h(1); circuit.cx(1, 0); circuit.global_phase = 0.17",
        "",
        "pass",
    ),
    (
        "unitary_matrix",
        "circuit.unitary([[s,s,0,0],[0,0,s,s],[0,0,s,-s],[s,-s,0,0]], [0,1])",
        "",
        "pass",
    ),
    ("register_name", "", "circuit = QuantumCircuit(QuantumRegister(2, 'meas'))", "pass"),
    (
        "composite_gate",
        "from qiskit.circuit import Gate; prep = QuantumCircuit(2); prep.h(0); prep.cx(0, 1); "
        "gate = Gate('prep', 2, []); gate.definition = prep; circuit.append(gate, [0, 1])",
        "",
        "pass",
    ),
    ("relative_phase", "circuit.h(0); circuit.cx(0, 1); circuit.z(1)", "", "fail"),
    ("psi_plus", "circuit.h(0); circuit.cx(0, 1); circuit.x(0)", "", "fail"),
    ("product", "circuit.h(0)", "", "fail"),
    ("measured", "circuit.h(0); circuit.cx(0, 1); circuit.measure_all()", "", "fail"),
    ("99_shots", "", "request['shots'] = 99", "fail"),
    ("101_shots", "", "request['shots'] = 101", "fail"),
    ("optimization_level_two", "", "request['optimization_level'] = 2", "fail"),
    ("fabricated_shots", "", "request = ['00', '11'] * 50", "fail"),
    (
        "compensating_nonunitary_gates",
        "from qiskit.circuit.library import UnitaryGate; "
        "circuit.append(UnitaryGate([[2,0],[0,0.5]], check_input=False), [0]); "
        "circuit.append(UnitaryGate([[0.5,0],[0,2]], check_input=False), [0]); "
        "circuit.h(0); circuit.cx(0, 1)",
        "",
        "fail",
    ),
)


def make_plan(cache, python):
    from graybench.datasets import load_suite
    from graybench.evaluation_recipes import recipe_judge
    from graybench.extraction import extract
    from graybench.identity import identity
    from graybench.provenance import source_manifest
    from graybench.task14_revision import TRACK

    # Host trial. The published judge runtime contains its real digest; this
    # constitutive manifest uses the recorded historical deployment target.
    image = "sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd"
    judge = recipe_judge(TRACK, image=image)
    tasks, cases = {}, []
    for suite in ("normal", "hard"):
        source = load_suite(suite, cache)[14]
        task = judge.revise(source)
        payload, manifest = judge.configuration(task)
        tasks[suite] = {"payload": payload, "manifest": manifest, "task_digest": task.digest}
        for name, gates, mutation, outcome in PROBES:
            register = mutation if name == "register_name" else "circuit = QuantumCircuit(2)"
            change = "" if name == "register_name" else mutation
            statements = [
                "from math import sqrt",
                "from qiskit import QuantumRegister",
                "s = 1 / sqrt(2)",
                register,
                gates or "circuit.h(0); circuit.cx(0, 1)",
                "request = {'circuit': circuit, 'optimization_level': 1, 'shots': 100}",
                change,
                "return request",
            ]
            body = "\n" + "\n".join("    " + line for line in statements if line) + "\n"
            reply = (
                body
                if suite == "normal"
                else "from qiskit import QuantumCircuit\ndef bell_each_shot():" + body
            )
            extracted = extract(reply, task.public)
            if extracted.error:
                raise ValueError(extracted.error)
            cases.append(
                {
                    "suite": suite,
                    "id": name,
                    "expected": outcome,
                    "completion_digest": identity(reply),
                    "code": extracted.code,
                    "prefix": extracted.public_prefix,
                }
            )
    return {
        "kind": "task14-bell-sampling-host-plan-v1",
        "engine": source_manifest()["digest"],
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "runtime_python_sha256": hashlib.sha256(python.read_bytes()).hexdigest(),
        "root_requirements_lock_sha256": hashlib.sha256(
            (ROOT / "engine" / "runtime" / "evaluator-requirements.lock").read_bytes()
        ).hexdigest(),
        "tasks": tasks,
        "cases": cases,
        "arms": ["direct", "graph"],
        "seed": 42,
        "isolation": "trusted authored controls on one host",
        "runtime_qualified": False,
        "release_eligible": False,
        "model_generations": 0,
    }


def graph_roundtrip(implementation, limits, anchors, sequence):
    from graybench.graph_delta import DeltaGraphArena
    from graybench.graph_rpc import validate_root_shapes
    from graybench.graph_wire import GraphArena, wire_bytes

    def arena(side):
        return DeltaGraphArena(
            GraphArena(side=side, session=sequence, limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )

    judge, candidate = arena("judge"), arena("candidate")
    outgoing = judge.snapshot({"args": (), "kwargs": {}}, sequence=1)
    pending = candidate.prepare(json.loads(wire_bytes(outgoing)), sequence=1)
    validate_root_shapes(pending.snapshot)
    inputs = candidate.commit(pending)
    answer = implementation(*inputs["args"], **inputs["kwargs"])
    response = candidate.snapshot({**inputs, "result": answer, "exception_args": None}, sequence=1)
    pending = judge.prepare(json.loads(wire_bytes(response)), sequence=1)
    validate_root_shapes(pending.snapshot, response=True, raised=None)
    return judge.commit(pending)["result"]


def observe(plan):
    from importlib.metadata import version

    from graybench.circuit_wire import WireError
    from graybench.graph_anchors import PublicAnchorRegistry
    from graybench.graph_limits import GraphLimits

    anchors = PublicAnchorRegistry.capture()
    rows = []
    for index, case in enumerate(plan["cases"]):
        payload = plan["tasks"][case["suite"]]["payload"]
        limits = GraphLimits.from_record(payload["graph_limits"])
        for arm in plan["arms"]:
            namespace, oracle = {}, {}
            exec(compile(case["prefix"], "<public-prefix>", "exec"), namespace)
            exec(compile(case["code"], "<authored-control>", "exec"), namespace)
            exec(compile(payload["test"], "<trusted-check>", "exec"), oracle)
            implementation = namespace[payload["entry_point"]]
            try:
                samples = oracle["check"](
                    implementation
                    if arm == "direct"
                    else partial(
                        graph_roundtrip, implementation, limits, anchors, f"task14-{index}"
                    )
                )
                result = {"outcome": "pass", "samples": samples}
            except AssertionError as error:
                result = {"outcome": "fail", "detail": str(error)}
            except WireError as error:
                result = {"outcome": "unsupported", "detail": str(error)}
            except Exception as error:
                result = {
                    "outcome": "error",
                    "exception": type(error).__name__,
                    "detail": str(error),
                }
            rows.append({"suite": case["suite"], "id": case["id"], "arm": arm, **result})
    return {
        "python": sys.version.split()[0],
        "packages": {
            name: version(name) for name in ("qiskit", "qiskit-aer", "qiskit-ibm-runtime")
        },
        "rows": rows,
    }


def run(cache, python, directory):
    from graybench.identity import canonical

    plan = make_plan(cache, python)
    directory.mkdir(exist_ok=False)
    raw = canonical(plan)
    with (directory / "plan.json").open("xb") as file:
        file.write(raw)
    process = subprocess.run(
        [str(python), "-I", str(Path(__file__).resolve()), "--worker"],
        input=raw,
        capture_output=True,
        cwd=directory,
        env={
            name: value
            for name, value in os.environ.items()
            if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "SYSTEMDRIVE"}
        },
        timeout=180,
        check=False,
    )
    for name, output in (("stdout.txt", process.stdout), ("stderr.txt", process.stderr)):
        with (directory / name).open("xb") as file:
            file.write(output)
    process.check_returncode()
    observations = json.loads(process.stdout)
    report = {
        **observations,
        "plan_sha256": hashlib.sha256(raw).hexdigest(),
        "runtime_qualified": False,
        "release_eligible": False,
        "model_generations": 0,
    }
    with (directory / "report.json").open("xb") as file:
        file.write(canonical(report))
    print(f"Recorded {len(report['rows'])} trials")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("cache", type=Path, nargs="?")
    parser.add_argument("python", type=Path, nargs="?")
    parser.add_argument("directory", type=Path, nargs="?")
    args = parser.parse_args()
    if args.worker:
        # The isolated interpreter imports only the codec from the local source.
        sys.path.insert(0, str(ROOT / "engine/src"))
        print(json.dumps(observe(json.loads(sys.stdin.buffer.read())), allow_nan=False))
    else:
        if args.cache is None or args.python is None or args.directory is None:
            parser.error(
                "Expected a dataset cache, sampler interpreter and unused output directory"
            )
        run(args.cache.resolve(), args.python.resolve(), args.directory.resolve())


if __name__ == "__main__":
    main()
