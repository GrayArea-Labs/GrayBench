"""Offline revisions for the IBM Runtime metadata tasks in the extended QHE population."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from textwrap import dedent, indent
from typing import TYPE_CHECKING

from graybench.datasets import JudgeTask

if TYPE_CHECKING:
    from graybench.ibm_snapshot import BackendSnapshot, IbmSnapshot


@dataclass(frozen=True)
class _Revision:
    entry: str
    arguments: str
    instructions: str
    imports: str
    reference: str
    test: str

    def apply(self, source: JudgeTask) -> JudgeTask:
        number = source.public.task_id.rsplit("/", 1)[-1]
        if source.public.entry_point != self.entry or source.public.family_id != f"qhe/{number}":
            raise ValueError("Unexpected Qiskit HumanEval task identity")
        signature = f"def {self.entry}({self.arguments}):\n"
        body = indent(self.reference.strip() + "\n", "    ")
        test = self.test
        if source.public.suite == "normal":
            prompt = self.imports + signature + indent(f'"""{self.instructions}"""\n', "    ")
            reference = body
        else:
            prompt = (
                self.instructions + f"\n\nImplement `{self.entry}({self.arguments})` in Python."
                " Include any required imports."
            )
            reference = self.imports + signature + body
            test += f"\ncheck({self.entry})\n"
        return source.model_copy(
            update={
                "public": source.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": test,
            }
        )


def _record_test(cases, check, *, helpers=""):
    return helpers + f"\n_cases = {cases!r}\n\n" + dedent(check).lstrip()


def _connections(backend: BackendSnapshot) -> dict:
    return {
        "name": backend.name,
        "num_qubits": backend.num_qubits,
        "coupling_map": [list(edge) for edge in backend.coupling_map],
    }


# The Native check builds SDK types with their normal configuration and property accessors.
# The fixture client serves only the calibration passed in through the frozen test.
_SDK_BACKENDS = dedent(
    """
    from copy import deepcopy
    from datetime import datetime

    from qiskit.circuit import Measure
    from qiskit.circuit.library import CXGate
    from qiskit.transpiler import CouplingMap, InstructionProperties, Target
    from qiskit_ibm_runtime import IBMBackend
    from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2
    from qiskit_ibm_runtime.models import QasmBackendConfiguration

    class _CalibrationClient:
        def __init__(self, properties):
            self.calibration = properties

        def backend_properties(self, backend_name, *, datetime=None, calibration_id=None):
            assert backend_name == self.calibration["backend_name"]
            assert datetime is None and calibration_id is None
            return deepcopy(self.calibration)

    def _sdk_backend(record, kind, captured_at):
        width = record["num_qubits"]
        edges = record["coupling_map"]
        rates = record.get("readout_errors", [None] * width)
        config = dict(
            backend_name=record["name"], backend_version="0.0.0", n_qubits=width,
            basis_gates=["cx", "measure"], gates=[], local=True, simulator=False,
            conditional=False, open_pulse=False, memory=False, max_shots=4096,
            coupling_map=deepcopy(edges), online_date=datetime.fromisoformat(captured_at),
        )
        calibration = dict(
            backend_name=record["name"], backend_version="0.0.0",
            last_update_date=captured_at, gates=[], general=[],
            qubits=[
                [] if rate is None else [
                    dict(name="readout_error", date=captured_at, unit="", value=rate)
                ]
                for rate in rates
            ],
        )
        if kind == "fake":
            class _SnapshotFakeBackend(FakeBackendV2):
                def _get_conf_dict_from_json(self):
                    return deepcopy(config)

            backend = _SnapshotFakeBackend()
            backend._props_dict = deepcopy(calibration)
        else:
            backend = IBMBackend(
                QasmBackendConfiguration.from_dict(config),
                service=None,
                api_client=_CalibrationClient(calibration),
            )
        backend._target = Target(num_qubits=width)
        backend._target.add_instruction(
            Measure(), {(q,): InstructionProperties(error=rate) for q, rate in enumerate(rates)}
        )
        if edges:
            backend._target.add_instruction(CXGate(), {tuple(edge): None for edge in edges})
        backend._coupling_map = CouplingMap(edges)
        for q in range(backend._coupling_map.size(), width):
            backend._coupling_map.add_physical_qubit(q)
        return backend
    """
)


def _coupling_revision(snapshot: IbmSnapshot, protected: bool) -> _Revision:
    records = [_connections(backend) for backend in snapshot.backends[:2]]
    records += [
        {"name": "fixture_directed", "num_qubits": 5, "coupling_map": [[3, 0], [1, 3], [0, 1]]},
        {"name": "fixture_no_edges", "num_qubits": 2, "coupling_map": []},
    ]
    helpers = dedent(
        """
        from copy import deepcopy

        def _assert_edge_types(actual):
            assert type(actual) is list, "Expected an ordered list of directed connections"
            assert all(
                type(edge) is list and len(edge) == 2 and all(type(q) is int for q in edge)
                for edge in actual
            ), "Expected pairs of physical qubit indices"
        """
    )
    if protected:
        instructions = (
            "Return the two-qubit connections of the supplied backend snapshot dictionary. "
            "Its coupling_map field lists directed edges in recorded order. Return a list of "
            "two-integer lists in the same order, including an empty list for no connections."
        )
        reference = "return backend['coupling_map']"
        imports = ""
        check = """
        def check(candidate):
            for record in _cases:
                expected = record["coupling_map"]
                actual = candidate(deepcopy(record))
                _assert_edge_types(actual)
                assert actual == expected, "Directed edge, order or multiplicity differs"
        """
    else:
        instructions = (
            "Return the directed two-qubit connections of the supplied offline SDK backend, "
            "preserving the recorded edge order. For FakeBackendV2 return a Qiskit CouplingMap. "
            "For IBMBackend return a list of two-integer lists. An edgeless backend has no "
            "connections."
        )
        imports = "from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2\n\n"
        reference = dedent(
            """
            if isinstance(backend, FakeBackendV2):
                return backend.coupling_map
            return backend.configuration().coupling_map
            """
        )
        check = """
        def check(candidate):
            for record in _cases:
                expected = record["coupling_map"]
                for kind in ("fake", "ibm"):
                    actual = candidate(_sdk_backend(record, kind, _captured_at))
                    if kind == "fake":
                        assert type(actual) is CouplingMap, "Expected a CouplingMap for fake V2"
                        actual = [list(edge) for edge in actual.get_edges()]
                    _assert_edge_types(actual)
                    assert actual == expected, "Directed edge, order or multiplicity differs"
        """
        helpers += _SDK_BACKENDS + f"\n_captured_at = {snapshot.captured_at.isoformat()!r}\n"
    return _Revision(
        "two_qubit_conections",
        "backend",
        instructions,
        imports,
        reference,
        _record_test(records, check, helpers=helpers),
    )


def _readout_revision(snapshot: IbmSnapshot, protected: bool) -> _Revision:
    records = [
        {**_connections(backend), "readout_errors": list(backend.readout_errors)}
        for backend in snapshot.backends[:2]
    ]
    records += [
        {
            "name": "fixture_missing_zero",
            "num_qubits": 4,
            "coupling_map": [[2, 1]],
            "readout_errors": [None, 0.27, 0.0, 0.19],
        },
        {
            "name": "fixture_missing_readout",
            "num_qubits": 2,
            "coupling_map": [[0, 1]],
            "readout_errors": [None, None],
        },
    ]
    cases = [
        (record, min((v for v in record["readout_errors"] if v is not None), default=None))
        for record in records
    ]
    instructions = (
        "Return the smallest available readout error probability across qubits. "
        "Skip missing calibration values, include 0.0, and return None if every value is missing."
    )
    assert_error = dedent(
        """
        if expected is None:
            assert result is None, "No calibrated readout error is available"
        else:
            assert isinstance(result, Real) and not isinstance(result, bool), (
                "Return the probability, not the qubit index or a boolean"
            )
            assert result == expected, "Incorrect minimum readout error"
        """
    )
    imports = ""
    helpers = "from numbers import Real\n"
    if protected:
        instructions += (
            " The backend snapshot dictionary contains readout_errors, a list indexed by "
            "physical qubit with None for missing values."
        )
        reference = (
            "errors = (rate for rate in backend['readout_errors'] if rate is not None)\n"
            "return min(errors, default=None)"
        )
        check = dedent(
            """
            def check(candidate):
                from copy import deepcopy

                for record, expected in _cases:
                    result = candidate(deepcopy(record))
            """
        ) + indent(assert_error, " " * 8)
    else:
        instructions += (
            " The supplied backend is an offline FakeBackendV2 or IBMBackend. A fake backend "
            "exposes readout errors in its measure target and an IBMBackend exposes them "
            "through properties(). Missing IBMBackend readout errors raise BackendPropertyError."
        )
        imports = (
            "from qiskit_ibm_runtime.fake_provider.fake_backend import FakeBackendV2\n"
            "from qiskit_ibm_runtime.models.exceptions import BackendPropertyError\n\n"
        )
        reference = dedent(
            """
            errors = []
            if isinstance(backend, FakeBackendV2):
                for qubit in range(backend.num_qubits):
                    prop = backend.target["measure"].get((qubit,))
                    if prop is not None and prop.error is not None:
                        errors.append(prop.error)
            else:
                properties = backend.properties()
                for qubit in range(backend.configuration().num_qubits):
                    try:
                        errors.append(properties.readout_error(qubit))
                    except BackendPropertyError:
                        continue
            return min(errors, default=None)
            """
        )
        helpers += _SDK_BACKENDS + f"\n_captured_at = {snapshot.captured_at.isoformat()!r}\n"
        check = dedent(
            """
            def check(candidate):
                for record, expected in _cases:
                    for kind in ("fake", "ibm"):
                        result = candidate(_sdk_backend(record, kind, _captured_at))
            """
        ) + indent(assert_error, " " * 12)
    return _Revision(
        "qubit_with_least_readout_error",
        "backend",
        instructions,
        imports,
        reference,
        _record_test(cases, check, helpers=helpers),
    )


def _rz_revision(snapshot: IbmSnapshot, protected: bool) -> _Revision:
    records = [
        {
            "name": backend.name,
            "operations": list(backend.operations),
            "rz_errors": list(backend.rz_errors),
        }
        for backend in snapshot.backends[:2]
    ]
    cases = []
    for record in records:
        calibrated = [
            (error, -qubit)
            for qubit, error in enumerate(record["rz_errors"])
            if error is not None and "rz" in record["operations"]
        ]
        best = max(calibrated, default=None)
        cases.append((record["name"], (-best[1], best[0]) if best else None))
    records += [
        {"name": "fixture_rz_tie", "operations": ["rz"], "rz_errors": [None, 0.4, 0.04, 0.4]},
        {"name": "fixture_rz_zero", "operations": ["rz"], "rz_errors": [None, 0.0]},
        {"name": "fixture_rz_missing", "operations": ["rz"], "rz_errors": [None, None]},
        {"name": "fixture_no_rz", "operations": ["x"], "rz_errors": [0.72, None]},
    ]
    cases += [
        ("fixture_rz_tie", (1, 0.4)),
        ("fixture_rz_zero", (1, 0.0)),
        ("fixture_rz_missing", None),
        ("fixture_no_rz", None),
        ("fixture_unknown", None),
    ]
    container = "list" if protected else "tuple"
    output = "[qubit, error]" if protected else "(qubit, error)"
    instructions = (
        "Look up backend_name in the supplied list of backend snapshots. Each dictionary "
        "has name, operations (supported instruction names) and rz_errors (probabilities "
        "indexed by physical qubit, with None for missing data). RZ acts on one qubit. "
        f"Return the {container} {output} for the maximum calibrated RZ error and choose "
        "the lowest qubit index in a tie. Return None for an unknown backend, an unsupported "
        "RZ instruction or a backend without a calibrated RZ error."
    )
    reference = dedent(
        f"""
        for record in backends:
            if record["name"] != backend_name or "rz" not in record["operations"]:
                continue
            calibrated = (
                (q, rate) for q, rate in enumerate(record["rz_errors"]) if rate is not None
            )
            best = max(calibrated, key=lambda item: item[1], default=None)
            if best is not None:
                qubit, error = best
                return {output}
        return None
        """
    )
    check = f"""
    def check(candidate):
        from copy import deepcopy
        from numbers import Real

        for name, expected in _cases:
            result = candidate(name, deepcopy(_backends))
            if expected is None:
                assert result is None, "No RZ error is available for the requested backend"
                continue
            assert type(result) is {container} and len(result) == 2, "Expected a qubit and error"
            assert type(result[0]) is int, "RZ acts on one qubit"
            assert isinstance(result[1], Real) and not isinstance(result[1], bool)
            assert (result[0], result[1]) == expected, "Wrong maximum RZ error or qubit"
    """
    return _Revision(
        "find_highest_rz_error_rate",
        "backend_name, backends",
        instructions,
        "",
        reference,
        _record_test(cases, check, helpers=f"_backends = {records!r}\n"),
    )


def _jobs_revision(snapshot: IbmSnapshot) -> _Revision:
    def job(name, created):
        return {"job_id": name, "creation_date": created}

    recent = job("fixture_job_recent", "2026-02-12T10:00:00-05:00")
    start = job("fixture_job_start", "2025-12-31T04:00:00-08:00")
    end = job("fixture_job_as_of", "2026-03-31T18:00:00+06:00")
    too_old = job("fixture_job_before_start", "2025-12-31T23:59:59+12:00")
    too_new = job("fixture_job_future", "2026-03-31T05:00:01-07:00")
    cases = [
        (
            "2026-03-31T12:00:00+00:00",
            [[too_old, recent], [], [start, too_new], [end]],
            [recent, start, end],
        ),
        ("2026-01-01T05:30:00+05:30", [[recent], [too_old, start]], [too_old, start]),
        ("2026-03-31T12:00:00+00:00", [[], [too_old, too_new]], []),
    ]
    if observation := snapshot.observed_job:
        observed = job("observed_ibm_job", observation.created_at.isoformat())
        cutoff = observation.observed_at - timedelta(days=90)
        expected = [observed] if cutoff <= observation.created_at else []
        cases.append((observation.observed_at.isoformat(), [[observed]], expected))
    instructions = (
        "Return the jobs submitted in the last 90 days from the supplied benchmark job "
        "history. The pages argument is a list of pages, each a list of job dictionaries "
        "with job_id and creation_date. Both creation_date and the supplied as_of are "
        "ISO 8601 timestamp strings with explicit UTC offsets. Compare instants and "
        "include both endpoints from as_of minus 90 days through as_of. Return all "
        "matching job dictionaries unchanged in their order within and across pages."
    )
    reference = dedent(
        """
        end = datetime.fromisoformat(as_of)
        start = end - timedelta(days=90)
        return [
            job for page in pages for job in page
            if start <= datetime.fromisoformat(job["creation_date"]) <= end
        ]
        """
    )
    check = """
    def check(candidate):
        from copy import deepcopy

        for as_of, pages, expected in _cases:
            result = candidate(deepcopy(pages), as_of)
            assert type(result) is list and all(type(job) is dict for job in result)
            assert result == expected, "Wrong jobs, cutoff or page order"
    """
    return _Revision(
        "find_recent_jobs",
        "pages, as_of",
        instructions,
        "from datetime import datetime, timedelta\n\n",
        reference,
        _record_test(cases, check),
    )


def _inventory_revision(snapshot: IbmSnapshot) -> _Revision:
    def record(name, width, operations, *, operational=True, simulator=False):
        return dict(
            name=name,
            num_qubits=width,
            operations=list(operations),
            operational=operational,
            simulator=simulator,
        )

    fleet = [
        record(
            backend.name, backend.num_qubits, backend.operations, operational=backend.operational
        )
        for backend in reversed(snapshot.backends)
    ]
    captured_expected = [
        dict(
            backend_name=backend.name,
            num_qubits=backend.num_qubits,
            instructions=list(backend.operations),
        )
        for backend in sorted(snapshot.backends, key=lambda backend: backend.name)
        if backend.operational and backend.num_qubits >= 20
    ]
    authored = [
        record("fixture_z_boundary", 20, ["rz", "x", "measure"]),
        record("fixture_simulator", 48, ["cx", "measure"], simulator=True),
        record("fixture_unavailable", 80, ["cz"], operational=False),
        record("fixture_bad_width", "50", ["measure"]),
        record("fixture_bad_instruction", 42, ["x", None]),
        record("fixture_bad_status", 24, ["x"], operational="online"),
        record("fixture_too_small", 19, ["measure"]),
        record("fixture_a_large", 41, ["cz", "rz", "sx"]),
        dict(name="fixture_incomplete", num_qubits=50, operations=["measure"]),
    ]
    cases = [
        (fleet, captured_expected),
        (
            authored,
            [
                dict(
                    backend_name="fixture_a_large", num_qubits=41, instructions=["cz", "rz", "sx"]
                ),
                dict(
                    backend_name="fixture_z_boundary",
                    num_qubits=20,
                    instructions=["rz", "x", "measure"],
                ),
            ],
        ),
        ([], []),
    ]
    instructions = (
        "From the supplied list of backend dictionaries, select operational physical devices "
        "with at least 20 qubits. The fields are name (nonempty string), num_qubits (integer), "
        "operational and simulator (booleans), and operations (a list of nonempty instruction "
        "names). Ignore records with a missing or invalid field. Return dictionaries with "
        "backend_name, num_qubits and instructions, preserving the order of each device's "
        "instruction names. Sort the result by backend_name."
    )
    reference = dedent(
        """
        devices = []
        for row in backends:
            name = row.get("name")
            width = row.get("num_qubits")
            operations = row.get("operations")
            if (
                type(name) is str and name and type(width) is int and width >= 20
                and row.get("operational") is True and row.get("simulator") is False
                and type(operations) is list and all(type(op) is str and op for op in operations)
            ):
                devices.append(dict(backend_name=name, num_qubits=width, instructions=operations))
        return sorted(devices, key=lambda row: row["backend_name"])
        """
    )
    check = """
    def check(candidate):
        from copy import deepcopy

        for backends, expected in _cases:
            result = candidate(deepcopy(backends))
            assert type(result) is list and all(type(row) is dict for row in result)
            assert all(
                set(row) == {"backend_name", "num_qubits", "instructions"}
                and type(row["num_qubits"]) is int and type(row["instructions"]) is list
                for row in result
            ), "Wrong backend inventory fields"
            assert result == expected, "Wrong device filtering, order or instruction names"
    """
    return _Revision(
        "backend_info", "backends", instructions, "", reference, _record_test(cases, check)
    )


def _compact_topology(backend: BackendSnapshot, width: int) -> dict | None:
    if backend.pending_jobs is None or not backend.coupling_map:
        return None
    gates = [
        gate for gate in backend.operations if gate in {"id", "rz", "sx", "x", "cx", "cz", "ecr"}
    ]
    if not {"rz", "sx"} <= set(gates) or not {"cx", "cz", "ecr"} & set(gates):
        return None

    # Take a connected window of the calibrated topology, yielding a small circuit whose
    # entire unitary can be checked. Relabel its physical qubits in sorted original order.
    neighbors = {}
    for left, right in backend.coupling_map:
        neighbors.setdefault(left, set()).add(right)
        neighbors.setdefault(right, set()).add(left)
    for start in sorted(neighbors):
        window = [start]
        for vertex in window:
            for neighbor in sorted(neighbors[vertex]):
                if neighbor not in window and len(window) < width:
                    window.append(neighbor)
            if len(window) == width:
                break
        if len(window) >= 3:
            break
    else:
        return None
    physical = {qubit: local for local, qubit in enumerate(sorted(window))}
    return {
        "name": f"{backend.name}_window",
        "num_qubits": len(window),
        "coupling_map": [
            [physical[a], physical[b]]
            for a, b in backend.coupling_map
            if a in physical and b in physical
        ],
        "basis_gates": gates,
        "operational": backend.operational,
        "pending_jobs": backend.pending_jobs,
        "simulator": False,
    }


_SELECT_BACKEND = dedent(
    """
    eligible = (row for row in backends if row["operational"] and not row["simulator"])
    chosen = min(eligible, key=lambda row: (row["pending_jobs"], row["name"]), default=None)
    if chosen is None:
        return None
    """
).lstrip()


_PRESET_CASES = dedent(
    """
    from copy import deepcopy

    from qiskit import QuantumCircuit
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator
    from qiskit.transpiler import PassManager, StagedPassManager, TranspileLayout

    def _input_circuit(probe):
        if probe == "level3":
            # On the four-qubit CX window with seed 17, levels 0/1/2 have
            # depths 43/42/27 respectively. Level 3 has depth 23.
            circuit = QuantumCircuit(4)
            circuit.cx(1, 2)
            circuit.swap(0, 2)
            circuit.swap(3, 0)
            circuit.swap(1, 3)
            circuit.ccx(0, 2, 3)
            circuit.cx(0, 1)
            circuit.cz(0, 2)
        elif probe == "asymmetric":
            circuit = QuantumCircuit(3)
            circuit.h(2)
            circuit.ry(0.43, 1)
            circuit.cx(2, 0)
            circuit.cx(1, 2)
            circuit.rz(0.24, 0)
        else:
            circuit = QuantumCircuit(2)
            circuit.h(1)
            circuit.cx(1, 0)
            circuit.t(0)
        return circuit

    def _wire_instructions(circuit):
        wires = {}
        for instruction in circuit.data:
            qubits = tuple(circuit.find_bit(qubit).index for qubit in instruction.qubits)
            for qubit in qubits:
                wires.setdefault(qubit, []).append((instruction.operation, qubits))
        return wires

    def _check_compiled(compiled, original, selected, *, trivial):
        invalid_return = (AttributeError, IndexError, KeyError, TypeError, ValueError, QiskitError)
        width = selected["num_qubits"]
        assert type(compiled) is QuantumCircuit and compiled.num_qubits == width, (
            "Expected a physical circuit of the selected backend width"
        )
        assert compiled.num_clbits == original.num_clbits
        assert type(compiled.layout) is TranspileLayout, "Expected the compiled qubit layout"
        # Compare the complete action, allowing only a global phase. In Qiskit's
        # little-endian tensor order the appended ancillas are the high qubits.
        expected = Operator(original)
        padding = width - original.num_qubits
        if padding:
            expected = Operator(QuantumCircuit(padding)).tensor(expected)
        if trivial:
            identity = list(range(original.num_qubits))
            try:
                initial = compiled.layout.initial_index_layout(filter_ancillas=True)
                final = compiled.layout.final_index_layout()
            except invalid_return as exc:
                raise AssertionError("Invalid returned layout") from exc
            assert initial == identity
            assert final == identity, "Trivial layout cannot route"
            assert _wire_instructions(compiled) == _wire_instructions(original), (
                "Input instructions were changed"
            )
            try:
                actual = Operator(compiled)
            except (TypeError, ValueError, QiskitError) as exc:
                raise AssertionError("Invalid returned circuit") from exc
            assert actual.equiv(expected), "Wrong action on the physical wires"
        else:
            edges = {tuple(edge) for edge in selected["coupling_map"]}
            for instruction in compiled.data:
                assert instruction.operation.name in selected["basis_gates"], (
                    "Operation is outside the selected backend basis"
                )
                qubits = tuple(compiled.find_bit(qubit).index for qubit in instruction.qubits)
                assert len(qubits) == 1 or qubits in edges, "Gate uses an unsupported direction"
            try:
                actual = Operator.from_circuit(compiled)
            except invalid_return as exc:
                raise AssertionError("Invalid returned circuit or layout") from exc
            assert actual.equiv(expected), "Wrong compiled circuit action"
    """
)


def _manager_revision(snapshot: IbmSnapshot, protected: bool, *, trivial: bool) -> _Revision:
    def authored(name, width, jobs, *, operational=True, simulator=False):
        edges = [[0, 2], [2, 0], [1, 2], [2, 1], [1, 3], [3, 1]]
        if width == 5:
            edges += [[3, 4], [4, 3]]
        return dict(
            name=name,
            num_qubits=width,
            pending_jobs=jobs,
            operational=operational,
            simulator=simulator,
            coupling_map=edges,
            basis_gates=["rz", "sx", "x", "cx"],
        )

    chosen = authored("fixture_a", 4, 2)
    contender = authored("fixture_z", 5, 2)
    offline = authored("fixture_offline", 5, 0, operational=False)
    simulator = authored("fixture_simulator", 5, 0, simulator=True)
    cases = [
        ([contender, offline, simulator, chosen], chosen, "asymmetric" if trivial else "level3"),
        ([authored("fixture_a", 4, 6), contender], contender, "two_qubit"),
        ([offline, simulator], None, "two_qubit"),
    ]
    captured = []
    for backend in snapshot.backends:
        if not backend.operational:
            continue
        window = _compact_topology(backend, 4 + len(captured))
        if window is not None:
            captured.append(window)
        if len(captured) == 2:
            break
    if captured:
        selected = sorted(captured, key=lambda row: (row["pending_jobs"], row["name"]))[0]
        cases.insert(0, (captured, selected, "asymmetric"))

    instructions = (
        "Use the supplied list of backend snapshots to select the operational physical "
        "device with the fewest pending jobs. Break ties by lexicographically smallest name. "
        "Each dictionary has name, num_qubits, operational, simulator, pending_jobs, "
        "coupling_map (ordered directed edges), and basis_gates. The physical indices "
        "describe compact, relabeled windows of captured devices and authored fixtures. "
        "Return None when no "
        "operational physical device is available."
    )
    if trivial:
        entry = "trivial_layout"
        imports = (
            "from qiskit.transpiler import CouplingMap, PassManager, StagedPassManager\n"
            "from qiskit.transpiler.passes import (\n"
            "    ApplyLayout, EnlargeWithAncilla, FullAncillaAllocation, TrivialLayout,\n"
            ")\n\n"
        )
        reference = (
            _SELECT_BACKEND
            + dedent(
                """
            coupling = CouplingMap(chosen["coupling_map"])
            layout = PassManager([
                TrivialLayout(coupling), FullAncillaAllocation(coupling),
                EnlargeWithAncilla(), ApplyLayout(),
            ])
            manager = StagedPassManager(layout=layout)
            """
            ).lstrip()
        )
        instructions += (
            " Set up a StagedPassManager with a PassManager layout stage for the selected "
            "coupling map. Use a trivial layout that maps logical qubit i to physical qubit i. "
            "Apply the layout with idle ancillas to reach the selected width. Retain the "
            "input instructions and their order on each wire without routing or changing the basis."
        )
    else:
        entry = "generate_pass_manager_obj"
        imports = "from qiskit.transpiler import CouplingMap, generate_preset_pass_manager\n\n"
        reference = (
            _SELECT_BACKEND
            + dedent(
                """
            manager = generate_preset_pass_manager(
                optimization_level=3, coupling_map=CouplingMap(chosen["coupling_map"]),
                basis_gates=chosen["basis_gates"], seed_transpiler=17,
            )
            """
            ).lstrip()
        )
        instructions += (
            " Use Qiskit's preset pass manager at optimization level 3 with transpiler "
            "seed 17, the selected device's coupling map and basis gates, and the default "
            "layout, routing, translation and optimization methods."
        )

    if protected:
        instructions += (
            " Run the manager on the supplied circuit. Return a dictionary with backend_name "
            "and circuit (the resulting QuantumCircuit with its Qiskit layout)."
        )
        reference += 'return {"backend_name": chosen["name"], "circuit": manager.run(circuit)}\n'
        prefix = dedent(
            """
            def check(candidate):
                for catalog, selected, probe in _cases:
                    circuit = _input_circuit(probe)
                    result = candidate(deepcopy(catalog), circuit.copy())
                    if selected is None:
                        assert result is None, "Expected no result when every device is unavailable"
                        continue
                    assert type(result) is dict and set(result) == {"backend_name", "circuit"}
                    assert result["backend_name"] == selected["name"], "Wrong device chosen"
                    compiled = result["circuit"]
            """
        )
        arguments = "backends, circuit"
    else:
        instructions += " Return the configured StagedPassManager."
        reference += "return manager\n"
        prefix = dedent(
            """
            def check(candidate):
                for catalog, selected, probe in _cases:
                    circuit = _input_circuit(probe)
                    result = candidate(deepcopy(catalog))
                    if selected is None:
                        assert result is None, "Expected no result when every device is unavailable"
                        continue
                    assert isinstance(result, StagedPassManager), "Expected a StagedPassManager"
            """
        )
        if trivial:
            prefix += (
                "        assert isinstance(result.layout, PassManager), 'Expected a layout stage'\n"
            )
        prefix += (
            "        try:\n"
            "            compiled = result.run(circuit.copy())\n"
            "        except QiskitError as exc:\n"
            "            raise AssertionError('Returned manager could not compile the circuit') "
            "from exc\n"
        )
        arguments = "backends"
    check = prefix + f"        _check_compiled(compiled, circuit, selected, trivial={trivial!r})\n"
    if not trivial:
        check += (
            '        if probe == "level3":\n'
            '            assert compiled.depth() <= 23, "Expected level-3 optimization"\n'
        )
    return _Revision(
        entry,
        arguments,
        instructions,
        imports,
        reference,
        _record_test(cases, check, helpers=_PRESET_CASES),
    )


def revised_service_task(source: JudgeTask, snapshot: IbmSnapshot, *, protected: bool) -> JudgeTask:
    """Derive one metadata-dependent task from the original pinned suite record."""
    match source.public.task_id:
        case "qiskitHumanEval/43":
            revision = _manager_revision(snapshot, protected, trivial=False)
        case "qiskitHumanEval/97":
            revision = _coupling_revision(snapshot, protected)
        case "qiskitHumanEval/98":
            revision = _readout_revision(snapshot, protected)
        case "qiskitHumanEval/129":
            revision = _rz_revision(snapshot, protected)
        case "qiskitHumanEval/133":
            revision = _jobs_revision(snapshot)
        case "qiskitHumanEval/134":
            revision = _inventory_revision(snapshot)
        case "qiskitHumanEval/146":
            revision = _manager_revision(snapshot, protected, trivial=True)
        case _:
            raise ValueError("Expected a metadata-dependent Qiskit HumanEval task")
    return revision.apply(source)
