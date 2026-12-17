"""Run one bounded IBM Open Plan hardware control job with trusted circuits."""

import argparse
import json
import logging
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from getpass import getpass
from hashlib import sha256
from importlib.metadata import version
from itertools import pairwise
from math import prod
from pathlib import Path
from time import sleep

import httpx
from graybench.ibm_snapshot import (
    _IAM_URL,
    IbmSnapshot,
    _IamToken,
    _request,
    _select_instance,
)
from qiskit import ClassicalRegister, QuantumCircuit, qpy
from qiskit.circuit.library import efficient_su2
from qiskit.quantum_info import Statevector
from qiskit.transpiler import CouplingMap
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2
from qiskit_ibm_transpiler import generate_ai_pass_manager

SHOTS = 256
RUNTIME_LIMIT_SECONDS = 60
ACCEPTANCE = 0.80


class ValidationFailure(ValueError):
    """Safe validation text from this runner."""


def now():
    return datetime.now(UTC).isoformat()


def save(path, data):
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


@contextmanager
def step(label):
    print(label, flush=True)
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - keep SDK authentication details out of logs.
        if isinstance(exc, ValidationFailure):
            print(str(exc), flush=True)
        status = getattr(exc, "status_code", None)
        print(f"{label} failed ({type(exc).__name__}, HTTP {status})", flush=True)
        raise SystemExit(2) from None


def service_for_open_plan():
    if not sys.stdin.isatty():
        raise RuntimeError("A terminal is required for hidden key entry")
    key = getpass("IBM Quantum API key: ")
    if not key:
        raise ValidationFailure("Missing IBM key")
    with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
        token = _request(
            client,
            _IamToken,
            "IAM token exchange",
            _IAM_URL,
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": key,
            },
        ).access_token
        crn, _ = _select_instance(client, token, None, key)
    return QiskitRuntimeService(channel="ibm_quantum_platform", token=key, instance=crn)


def measure(circuit, final_index):
    measured = circuit.copy()
    output = ClassicalRegister(len(final_index), "graybench")
    measured.add_register(output)
    measured.measure(final_index, output)
    return measured


def circuit_controls(backend, placement):
    manager = generate_preset_pass_manager(
        backend=backend,
        optimization_level=3,
        initial_layout=placement,
        seed_transpiler=1234,
    )
    prepared = QuantumCircuit(3, name="pass_manager_control")
    prepared.x(0)
    prepared.cx(0, 1)
    prepared.cx(1, 2)

    ansatz = efficient_su2(3, entanglement="circular", reps=1)
    angles = [3.141592653589793] + [0.0] * 11
    operator_input = ansatz.assign_parameters(angles)
    ideal = Statevector.from_instruction(operator_input).probabilities_dict()
    expected = max(ideal, key=ideal.get)
    if ideal[expected] < 1 - 1e-10:
        raise ValidationFailure(
            "The Task 122 reference binding must have a deterministic output"
        )
    ai = generate_ai_pass_manager(
        optimization_level=3,
        ai_optimization_level=3,
        coupling_map=CouplingMap.from_line(3),
        ai_layout_mode="keep",
        include_ai_synthesis=False,
        qiskit_transpile_options={
            "basis_gates": ["rz", "sx", "x", "cx"],
            "initial_layout": [0, 1, 2],
            "seed_transpiler": 1234,
        },
    ).run(ansatz)
    final_index = list(ai.layout.final_index_layout()) if ai.layout else [0, 1, 2]
    ai_bound = ai.assign_parameters(angles)
    ai_bound.name = "ai_ansatz_control"

    trivial = QuantumCircuit(3, name="trivial_layout_control")
    trivial.x(2)
    trivial.cx(2, 1)
    calibrate = QuantumCircuit(3, name="readout_control")
    return (
        [
            manager.run(measure(item, indices))
            for item, indices in (
                (calibrate, [0, 1, 2]),
                (prepared, [0, 1, 2]),
                (ai_bound, final_index),
                (trivial, [0, 1, 2]),
            )
        ],
        {"readout": "000", "task43": "111", "task122": expected, "task146": "110"},
    )


def path_of_three(observed):
    neighbors = {}
    for a, b in observed.coupling_map:
        neighbors.setdefault(a, set()).add(b)
        neighbors.setdefault(b, set()).add(a)
    paths = (
        (left, mid, right)
        for mid, adjacent in neighbors.items()
        for left in adjacent
        for right in adjacent
        if left < right
    )
    return list(
        min(
            paths,
            key=lambda path: (
                sum(
                    observed.readout_errors[q]
                    if observed.readout_errors[q] is not None
                    else 1.0
                    for q in path
                ),
                path,
            ),
        )
    )


def calibrated_placement(service, snapshot):
    """Choose a path from current readout and entangling-gate calibrations."""
    ranked = []
    for hardware in snapshot.backends:
        if not hardware.operational or hardware.pending_jobs is None:
            continue
        backend = service.backend(hardware.name)
        if backend.configuration().simulator or not backend.status().operational:
            continue
        properties = backend.properties()
        if properties is None:
            continue
        readout = {}
        for q in range(backend.num_qubits):
            measured = properties.qubit_property(q)
            errors = [
                measured.get(field, (None, None))[0]
                for field in (
                    "prob_meas0_prep1",
                    "prob_meas1_prep0",
                    "readout_error",
                )
            ]
            valid = [
                value
                for value in errors
                if isinstance(value, (int, float)) and 0 <= value <= 1
            ]
            if valid:
                readout[q] = max(valid)

        edge_error = {}
        for name in ("cz", "ecr", "cx"):
            if name not in backend.target.operation_names:
                continue
            for pair, metrics in backend.target[name].items():
                if pair is None or metrics is None or metrics.error is None:
                    continue
                if not all(q in readout for q in pair) or not 0 <= metrics.error <= 1:
                    continue
                edge = tuple(sorted(pair))
                edge_error[edge] = min(edge_error.get(edge, 1.0), metrics.error)
        neighbors = {}
        for left, right in edge_error:
            neighbors.setdefault(left, set()).add(right)
            neighbors.setdefault(right, set()).add(left)
        for mid, adjacent in neighbors.items():
            for left in sorted(adjacent):
                for right in sorted(adjacent):
                    if left >= right:
                        continue
                    path = (left, mid, right)
                    measure_errors = [readout[q] for q in path]
                    entangler_errors = [
                        edge_error[tuple(sorted(pair))] for pair in pairwise(path)
                    ]
                    estimate = prod(
                        1 - error for error in measure_errors + entangler_errors * 2
                    )
                    ranked.append(
                        (
                            -estimate,
                            hardware.pending_jobs,
                            backend.name,
                            path,
                            backend,
                            {
                                "worst_readout_error_by_path_qubit": measure_errors,
                                "native_entangler_error_by_path_edge": entangler_errors,
                                "estimated_survival": estimate,
                            },
                        )
                    )
    if not ranked:
        raise ValidationFailure(
            "The live fleet did not expose a calibrated three-qubit path"
        )
    _, _, _, path, backend, evidence = min(ranked, key=lambda row: row[:4])
    return backend, list(path), evidence


def run(snapshot, output, calibrated):
    if (output / "result.json").is_file():
        raise SystemExit("This validation already has a saved IBM result")
    tag = (
        "graybench-live-" + snapshot.digest[:20] + ("-calibrated" if calibrated else "")
    )
    intent_path = output / "intent.json"
    submitted_path = output / "submission.json"
    hardware = min(
        (
            item
            for item in snapshot.backends
            if item.operational and item.pending_jobs is not None
        ),
        key=lambda item: (item.pending_jobs, item.name),
    )
    with step("Authenticating the Open Plan instance"):
        service = service_for_open_plan()
        if intent_path.exists():
            previous = json.loads(intent_path.read_bytes())
            backend = service.backend(previous["backend"])
            placement, calibration = (
                previous["physical_path"],
                previous.get("placement_calibration"),
            )
        elif calibrated:
            backend, placement, calibration = calibrated_placement(service, snapshot)
        else:
            backend, placement, calibration = (
                service.backend(hardware.name),
                path_of_three(hardware),
                None,
            )
        if backend.configuration().simulator or not backend.status().operational:
            raise ValidationFailure(
                "The selected backend is not an operational physical QPU"
            )

    with step("Preparing the pinned reference circuits"):
        if intent_path.exists():
            intent = json.loads(intent_path.read_bytes())
            if (
                intent["snapshot_digest"] != snapshot.digest
                or intent["job_tag"] != tag
                or intent["backend"] != backend.name
            ):
                raise ValidationFailure(
                    "Existing hardware intent differs from this snapshot"
                )
        else:
            circuits, expected = circuit_controls(backend, placement)
            payload = output / "trusted-circuits.qpy"
            with payload.open("xb") as file:
                qpy.dump(circuits, file)
            intent = {
                "schema": "graybench-ibm-open-plan-hardware-control-v1",
                "at_utc": now(),
                "snapshot_digest": snapshot.digest,
                "plan": "open",
                "backend": backend.name,
                "physical_path": placement,
                "placement_calibration": calibration,
                "shots_per_circuit": SHOTS,
                "max_execution_seconds": RUNTIME_LIMIT_SECONDS,
                "minimum_expected_fraction": ACCEPTANCE,
                "job_tag": tag,
                "expected_bitstrings": list(expected.items()),
                "circuits_sha256": sha256(payload.read_bytes()).hexdigest(),
                "qiskit": version("qiskit"),
                "qiskit_ibm_runtime": version("qiskit-ibm-runtime"),
                "qiskit_ibm_transpiler": version("qiskit-ibm-transpiler"),
            }
    with step("Submitting or recovering the tagged QPU job"):
        if submitted_path.is_file():
            receipt = json.loads(submitted_path.read_bytes())
            job = service.job(receipt["job_id"])
        elif intent_path.exists():
            jobs = service.jobs(limit=2, job_tags=[tag], backend_name=backend.name)
            if len(jobs) != 1:
                raise RuntimeError(
                    "The prior submission requires reconciliation before retry"
                )
            job = jobs[0]
        else:
            save(intent_path, intent)
            sampler = SamplerV2(
                mode=backend,
                options={
                    "environment": {"job_tags": [tag]},
                    "max_execution_time": RUNTIME_LIMIT_SECONDS,
                },
            )
            job = sampler.run(circuits, shots=SHOTS)
        job_id = job.job_id()
        if not submitted_path.exists():
            save(
                submitted_path,
                {"job_id": job_id, "backend": backend.name, "observed_at_utc": now()},
            )

    with step("Waiting for the physical QPU result"):
        result = job.result(timeout=5400)
        job.wait_for_final_state(timeout=120)
        status = job.status()
        returned_backend = job.backend().name
        print(f"IBM reports job status {status} on {returned_backend}", flush=True)
        if status != "DONE" or returned_backend != backend.name:
            raise ValidationFailure("The job did not complete on the selected hardware")
        usage = job.metrics().get("usage", {}).get("quantum_seconds")
        if not usage:
            print("Waiting for the QPU usage record", flush=True)
            sleep(30)
            usage = job.metrics().get("usage", {}).get("quantum_seconds")
        print(f"IBM reports {usage!r} QPU seconds", flush=True)
        if (
            not isinstance(usage, (int, float))
            or not 0 < usage <= RUNTIME_LIMIT_SECONDS
        ):
            raise ValidationFailure(
                "The completed QPU job lacks bounded hardware usage"
            )
        planned = intent["expected_bitstrings"]
        if len(result) != len(planned):
            raise ValidationFailure("IBM returned a different number of circuits")
        checks = []
        for (name, expected), pub in zip(planned, result, strict=True):
            counts = pub.data.graybench.get_counts()
            actual = sum(counts.values())
            if actual != SHOTS:
                raise ValidationFailure(
                    "The quantum job returned a different shot count"
                )
            fraction = counts.get(expected, 0) / actual
            checks.append(
                {
                    "case": name,
                    "expected_bitstring": expected,
                    "counts": counts,
                    "expected_fraction": fraction,
                    "passed": fraction >= ACCEPTANCE,
                }
            )
        jobs = service.jobs(limit=2, job_tags=[tag], backend_name=backend.name)
        if (
            len(jobs) != 1
            or jobs[0].job_id() != job_id
            or jobs[0].creation_date is None
        ):
            raise ValidationFailure(
                "The physical job is missing from the authenticated history"
            )
        history_time = jobs[0].creation_date.astimezone(UTC).isoformat()
        save(
            output / "result.json",
            {
                "status": "DONE",
                "backend": backend.name,
                "job_id": job_id,
                "creation_date": history_time,
                "verified_at_utc": now(),
                "quantum_seconds": usage,
                "hardware_controls_passed": all(check["passed"] for check in checks),
                "controls": checks,
                "intent_sha256": sha256(intent_path.read_bytes()).hexdigest(),
            },
        )
        print("The QPU result and job-history evidence are saved", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--calibrated-placement", action="store_true")
    args = parser.parse_args()
    logging.getLogger("qiskit_ibm_runtime").setLevel(logging.CRITICAL)
    run(
        IbmSnapshot.model_validate_json(args.snapshot.read_bytes()),
        args.output,
        args.calibrated_placement,
    )


if __name__ == "__main__":
    main()
