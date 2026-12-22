"""Graph and circuit_v5 decoders agree with Qiskit on operands, registers and layouts."""

import copy
import io
import time
from types import SimpleNamespace

import pytest
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import CircuitInstruction, ClassicalRegister, QuantumRegister
from qiskit.circuit.library import CXGate
from qiskit.converters import circuit_to_dag, dag_to_circuit
from qiskit.transpiler import CouplingMap

from graybench.circuit_wire import (
    InvalidCircuitOperands,
    WireError,
    decode_circuit,
    encode_circuit,
)
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_wire import GraphArena, GraphLimits
from graybench.sandbox import Candidate, CandidateError, CandidateReturnError


def arena(side, anchored):
    anchors = {"anchors": PublicAnchorRegistry.capture()} if anchored else {}
    return GraphArena(side=side, session="operands", limits=GraphLimits(), **anchors)


def records(value, key):
    if isinstance(value, dict):
        if key in value and "qubits" in value:
            yield value
        for item in value.values():
            yield from records(item, key)
    elif isinstance(value, list):
        for item in value:
            yield from records(item, key)


def receive(snapshot, anchored):
    judge = arena("judge", anchored)
    return judge.commit(judge.prepare(snapshot, sequence=1))["value"]


@pytest.mark.parametrize("anchored", [False, True], ids=["packed", "retained"])
@pytest.mark.parametrize("qubits", [[1, 1], [0], []], ids=["duplicate", "one", "none"])
def test_graph_decoder_rejects_bad_gate_operands(anchored, qubits):
    circuit = QuantumCircuit(2)
    circuit.cx(0, 1)
    snapshot = arena("candidate", anchored).snapshot({"value": circuit}, sequence=1)
    gate = next(record for record in records(snapshot, "name") if record["name"] == "cx")
    gate["qubits"] = qubits
    with pytest.raises(WireError):
        receive(snapshot, anchored)


@pytest.mark.parametrize("anchored", [False, True], ids=["packed", "retained"])
def test_graph_encoder_rejects_circuit_data_with_repeated_operands(anchored):
    # CircuitData.append skips the duplicate check that QuantumCircuit.append applies.
    circuit = QuantumCircuit(2)
    circuit._data.append(CircuitInstruction(CXGate(), [circuit.qubits[1], circuit.qubits[1]]))
    with pytest.raises(InvalidCircuitOperands):
        arena("candidate", anchored).snapshot({"value": circuit}, sequence=1)


def scripted_candidate(response):
    """A sandbox Candidate whose worker returns one fixed graph response."""
    candidate = Candidate.__new__(Candidate)
    candidate.process = SimpleNamespace(stdin=io.BytesIO())
    candidate.readers, candidate.deadline = [], time.monotonic() + 30
    candidate.protocol, candidate.sequence = 4, 1
    candidate.candidate_authorized = True
    candidate.graph_call_return_policy = None
    candidate._receive = lambda: response
    return candidate


def worker_error(phase, error, detail):
    return {"protocol": 4, "sequence": 1, "error": error, "phase": phase, "detail": detail}


def test_an_invalid_circuit_report_scores_a_failed_return():
    candidate = scripted_candidate(
        worker_error(
            "invalid_circuit", "InvalidCircuitOperands", "Retained instruction repeats an operand"
        )
    )
    with pytest.raises(CandidateReturnError, match="repeats an operand"):
        candidate._exchange(b"{}")


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        ("InvalidCircuitOperands", "invented detail"),
        ("WireError", "Packed gate repeats an operand"),
    ],
)
def test_an_unknown_invalid_circuit_report_is_not_a_failed_return(error, detail):
    candidate = scripted_candidate(worker_error("invalid_circuit", error, detail))
    with pytest.raises(CandidateError) as raised:
        candidate._exchange(b"{}")
    assert not isinstance(raised.value, CandidateReturnError)


@pytest.mark.parametrize(
    "index,qubits",
    [(0, [0, 0]), (0, [0]), (1, [0, 1])],
    ids=["barrier-duplicate", "barrier-short", "delay-wide"],
)
def test_graph_decoder_rejects_bad_directive_operands(index, qubits):
    circuit = QuantumCircuit(2)
    circuit.barrier()
    circuit.delay(10, 0)
    # A DAG round trip drops the Python operation caches, so both become packed directives.
    circuit = dag_to_circuit(circuit_to_dag(circuit))
    snapshot = arena("candidate", False).snapshot({"value": circuit}, sequence=1)
    directives = list(records(snapshot, "directive"))
    assert [record["directive"] for record in directives] == ["barrier", "delay"]
    directives[index]["qubits"] = qubits
    with pytest.raises(WireError):
        receive(snapshot, False)


def test_graph_decoder_keeps_valid_operands():
    circuit = QuantumCircuit(3)
    circuit.cx(2, 0)
    circuit.barrier(0, 2)
    for anchored in (False, True):
        snapshot = arena("candidate", anchored).snapshot({"value": circuit}, sequence=1)
        remote = receive(copy.deepcopy(snapshot), anchored)
        assert remote == circuit


def test_circuit_v5_restores_owning_registers():
    qreg, creg = QuantumRegister(2, "q"), ClassicalRegister(2, "c")
    circuit = QuantumCircuit(qreg, creg)
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.measure(qreg, creg)
    decoded = decode_circuit(encode_circuit(circuit))
    assert decoded == circuit
    assert decoded.qregs[0] == QuantumRegister(2, "q")
    assert decoded.cregs[0] == ClassicalRegister(2, "c")
    assert decoded.qubits[0]._register == decoded.qregs[0]


def test_circuit_v5_keeps_alias_registers_as_aliases():
    qreg = QuantumRegister(2, "q")
    circuit = QuantumCircuit(qreg)
    circuit.add_register(QuantumRegister(name="pair", bits=[qreg[1], qreg[0]]))
    decoded = decode_circuit(encode_circuit(circuit))
    assert decoded.qregs[0] == qreg
    assert decoded.qregs[1] == QuantumRegister(name="pair", bits=list(decoded.qregs[0])[::-1])
    assert decoded.qregs[1] != QuantumRegister(2, "pair")


def test_circuit_v5_refuses_an_alias_it_would_decode_as_its_owner():
    owner = QuantumRegister(2, "q")
    circuit = QuantumCircuit(QuantumRegister(name="q", bits=list(owner)))
    with pytest.raises(WireError, match="explicit codec"):
        encode_circuit(circuit)


def test_circuit_v5_keeps_an_absent_final_layout():
    source = QuantumCircuit(3)
    source.cx(0, 1)
    transpiled = transpile(source, initial_layout=[2, 0, 1], optimization_level=0)
    assert transpiled.layout.final_layout is None
    decoded = decode_circuit(encode_circuit(transpiled))
    assert decoded.layout.final_layout is None
    assert decoded.layout == transpiled.layout


def test_circuit_v5_keeps_a_routed_final_layout():
    source = QuantumCircuit(3)
    source.cx(0, 2)
    routed = transpile(
        source,
        coupling_map=CouplingMap.from_line(3),
        initial_layout=[0, 1, 2],
        optimization_level=1,
        seed_transpiler=1,
    )
    assert routed.layout.final_layout is not None
    decoded = decode_circuit(encode_circuit(routed))
    assert decoded.layout == routed.layout
    assert decoded.layout.routing_permutation() == routed.layout.routing_permutation()


def test_circuit_v5_still_decodes_saved_identity_routing_records():
    source = QuantumCircuit(2)
    source.cx(0, 1)
    record = encode_circuit(transpile(source, initial_layout=[1, 0], optimization_level=0))
    record["layout"]["routing"] = [0, 1]
    decoded = decode_circuit(record)
    assert decoded.layout.routing_permutation() == [0, 1]


def test_circuit_v5_restores_an_empty_owning_register():
    circuit = QuantumCircuit(QuantumRegister(0, "empty"), QuantumRegister(2, "q"))
    decoded = decode_circuit(encode_circuit(circuit))
    assert decoded.qregs == [QuantumRegister(0, "empty"), QuantumRegister(2, "q")]
    generated = QuantumCircuit(QuantumRegister(0))
    assert decode_circuit(encode_circuit(generated)).qregs == generated.qregs


def test_circuit_v5_refuses_an_empty_alias_register():
    circuit = QuantumCircuit(QuantumRegister(name="empty", bits=[]))
    with pytest.raises(WireError, match="explicit codec"):
        encode_circuit(circuit)
