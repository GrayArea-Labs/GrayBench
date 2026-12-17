"""Calibrate QHE 97 and 98 on pinned, credential-free IBM backend snapshots."""

import argparse
import json
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from graybench.datasets import load_suite
from graybench.native_assembly import native_payload
from graybench.provenance import source_manifest
from qiskit_ibm_runtime.fake_provider import FakeKyoto, FakeManilaV2

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
FIXTURES = (FakeKyoto, FakeManilaV2)
BACKENDS = ("fake-v2", "ibm-snapshot")
POLICY = "unique_entrypoint_fence_v7"

COUPLING_CONTROL = """from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2

def two_qubit_conections(backend):
    if isinstance(backend, FakeBackendV2):
        edges = [list(edge) for edge in backend.coupling_map.get_edges()]
        return CouplingMap(FAKE_EDGES)
    edges = [list(edge) for edge in backend.configuration().coupling_map]
    return IBM_EDGES
"""
WRONG_COUPLING_SHAPE = """from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2

def two_qubit_conections(backend):
    if isinstance(backend, FakeBackendV2):
        return [list(edge) for edge in backend.coupling_map.get_edges()]
    return CouplingMap(backend.configuration().coupling_map)
"""
READOUT_CONTROL = """from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2

def qubit_with_least_readout_error(backend):
    if isinstance(backend, FakeBackendV2):
        values = [backend.target["measure"][(q,)].error for q in range(backend.num_qubits)]
    else:
        calibration = backend.properties()
        values = [calibration.readout_error(q) for q in range(backend.num_qubits)]
    return RESULT
"""
WORKER = r"""
from copy import deepcopy
from hashlib import sha256
import json
from numbers import Real
from pathlib import Path
import sys
import qiskit
import qiskit_ibm_runtime
from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime import IBMBackend
from qiskit_ibm_runtime.fake_provider import FakeKyoto, FakeManilaV2

class SnapshotClient:
    def __init__(self, backend_name, properties):
        self.backend_name = backend_name
        self.properties = properties
    def backend_properties(self, backend_name, *, datetime=None, calibration_id=None):
        if backend_name != self.backend_name or datetime is not None or calibration_id is not None:
            raise ValueError("The fixture contains only one calibration snapshot")
        return deepcopy(self.properties)

case = json.load(sys.stdin)
fixture = {cls.__name__: cls for cls in (FakeKyoto, FakeManilaV2)}[case["fixture"]]
config = (Path(fixture.dirname) / fixture.conf_filename).read_bytes()
properties = (Path(fixture.dirname) / fixture.props_filename).read_bytes()
fake = fixture()
backend = fake
if case["backend_kind"] == "ibm-snapshot":
    configuration = fake.configuration()
    backend = IBMBackend(configuration, service=None, api_client=SnapshotClient(
        configuration.backend_name, json.loads(properties)
    ))
namespace = {}
exec(compile(case["code"], "<authored diagnostic control>", "exec"), namespace)
result = namespace[case["entry_point"]](backend)
if isinstance(result, CouplingMap):
    value = {"kind": "CouplingMap", "value": [list(edge) for edge in result.get_edges()]}
elif type(result) is list:
    value = {"kind": "list", "value": result}
elif isinstance(result, Real) and not isinstance(result, bool):
    value = {"kind": "number", "value": float(result)}
else:
    raise TypeError(f"Unexpected return type {type(result).__name__}")
value.update(
    backend_class=type(backend).__name__,
    configuration_sha256=sha256(config).hexdigest(),
    properties_sha256=sha256(properties).hexdigest(),
    qiskit=qiskit.__version__, runtime=qiskit_ibm_runtime.__version__,
)
print(json.dumps(value, allow_nan=False, sort_keys=True))
"""


def controls(task):
    yield "canonical", task.canonical_solution, True
    if task.public.task_id.endswith("/97"):
        for label, edges in (("copy-edges", "edges"), ("drop-edge", "edges[1:]")):
            yield (
                label,
                COUPLING_CONTROL.replace("FAKE_EDGES", edges).replace("IBM_EDGES", edges),
                label == "copy-edges",
            )
        yield "wrong-return-type", WRONG_COUPLING_SHAPE, False
    else:
        for label, result in (
            ("python-min", "min(values)"),
            ("maximum", "max(values)"),
            ("minimum-index", "min(range(len(values)), key=values.__getitem__)"),
        ):
            yield label, READOUT_CONTROL.replace("RESULT", result), label == "python-min"


def snapshot(fixture):
    config = (Path(fixture.dirname) / fixture.conf_filename).read_bytes()
    props = (Path(fixture.dirname) / fixture.props_filename).read_bytes()
    config_data, props_data = json.loads(config), json.loads(props)
    edges = config_data["coupling_map"]
    values = [
        next(prop["value"] for prop in q if prop["name"] == "readout_error")
        for q in props_data["qubits"]
    ]
    return {
        "configuration_sha256": sha256(config).hexdigest(),
        "properties_sha256": sha256(props).hexdigest(),
        "edges": edges,
        "qubits": len(values),
        "readout_min": min(values),
        "readout_max": max(values),
    }


def plan(cache):
    fixtures = {item.__name__: snapshot(item) for item in FIXTURES}
    assert len({d["readout_min"] for d in fixtures.values()}) == len(fixtures)
    assert len({len(d["edges"]) for d in fixtures.values()}) == len(fixtures)
    selected = []
    for suite in ("normal", "hard"):
        tasks = [
            t
            for t in load_suite(suite, cache)
            if t.public.task_id.rsplit("/", 1)[-1] in {"97", "98"}
        ]
        assert len(tasks) == 2
        for task in tasks:
            task_number = int(task.public.task_id.rsplit("/", 1)[-1])
            for label, completion, expected in controls(task):
                prepared = native_payload(task, completion, POLICY)
                assert "code" in prepared, (suite, task_number, label)
                for fixture, snap in fixtures.items():
                    for backend in BACKENDS:
                        if task_number == 97:
                            value = {
                                "kind": "CouplingMap" if backend == "fake-v2" else "list",
                                "value": snap["edges"],
                            }
                        else:
                            value = {"kind": "number", "value": snap["readout_min"]}
                        selected.append(
                            {
                                "suite": suite,
                                "task_id": task.public.task_id,
                                "task_digest": task.digest,
                                "label": label,
                                "expected_pass": expected,
                                "fixture": fixture,
                                "backend_kind": backend,
                                "code": prepared["code"],
                                "code_sha256": prepared["code_sha256"],
                                "completion_sha256": prepared["completion_sha256"],
                                "entry_point": task.public.entry_point,
                                "expected": value,
                                "configuration_sha256": snap["configuration_sha256"],
                                "properties_sha256": snap["properties_sha256"],
                            }
                        )
    assert len(selected) == 64
    return fixtures, selected


def evaluate(case):
    request = {k: case[k] for k in ("fixture", "backend_kind", "entry_point", "code")}
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--pids-limit",
        "64",
        "--memory",
        "2g",
        "--cpus",
        "2",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m",
        "--env",
        "HOME=/tmp",
        "--env",
        "OMP_NUM_THREADS=1",
        IMAGE,
        "python",
        "-I",
        "-B",
        "-c",
        WORKER,
    ]
    call = subprocess.run(
        command, input=json.dumps(request).encode(), capture_output=True, timeout=120
    )
    if call.returncode:
        raise RuntimeError(call.stderr.decode("utf-8", errors="replace"))
    observed = json.loads(call.stdout)
    for key in ("configuration_sha256", "properties_sha256"):
        assert observed[key] == case[key]
    assert observed["qiskit"] == "2.4.2" and observed["runtime"] == "0.45.0"
    backend_cls = case["fixture"] if case["backend_kind"] == "fake-v2" else "IBMBackend"
    assert observed["backend_class"] == backend_cls
    passed = {k: observed[k] for k in ("kind", "value")} == case["expected"]
    return {
        **{k: v for k, v in case.items() if k != "code"},
        "passed": passed,
        "observation": observed,
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("cache", type=Path)
    args.add_argument("output", type=Path)
    opts = args.parse_args()
    opts.output.mkdir()
    fixtures, cases = plan(opts.cache)
    driver_sha256 = sha256(Path(__file__).read_bytes()).hexdigest()
    worker_sha256 = sha256(WORKER.encode("utf-8")).hexdigest()
    (opts.output / "plan.json").write_text(
        json.dumps(
            {
                "image": IMAGE,
                "engine_source_digest": source_manifest()["digest"],
                "scope": "Authored control calibration with snapshot-backed SDK objects",
                "driver_sha256": driver_sha256,
                "worker_sha256": worker_sha256,
                "fixtures": fixtures,
                "cases": cases,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    results_path = opts.output / "controls.jsonl"
    with ThreadPoolExecutor(max_workers=4) as pool, results_path.open("x") as stream:
        for result in pool.map(evaluate, cases):
            stream.write(json.dumps(result, sort_keys=True) + "\n")
            stream.flush()
    results = [json.loads(line) for line in results_path.read_bytes().splitlines()]
    assert len(results) == 64
    matches = sum(r["expected_pass"] == r["passed"] for r in results)
    counts = Counter("accepted" if r["passed"] else "rejected" for r in results)
    summary = {
        "cases": len(results),
        "expected_matches": matches,
        "observed_counts": dict(counts),
        "hosted_requests": 0,
        "hardware_jobs": 0,
        "engine_source_digest": source_manifest()["digest"],
        "image": IMAGE,
        "plan_sha256": sha256((opts.output / "plan.json").read_bytes()).hexdigest(),
        "controls_sha256": sha256(results_path.read_bytes()).hexdigest(),
        "fixture_assets": {
            name: {k: snap[k] for k in ("configuration_sha256", "properties_sha256", "qubits")}
            for name, snap in fixtures.items()
        },
        "publication_eligible": False,
        "network": "none",
        "driver_sha256": driver_sha256,
        "worker_sha256": worker_sha256,
    }
    (opts.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True), flush=True)
    assert matches == 64 and counts == {"accepted": 32, "rejected": 32}


if __name__ == "__main__":
    main()
