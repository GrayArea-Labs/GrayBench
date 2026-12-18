from qiskit_ibm_runtime.fake_provider import FakeKyoto
from qiskit.circuit.library import GraphState
import networkx as nx
from qiskit.circuit import QuantumCircuit

from qiskit import QuantumCircuit
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.transpiler import CouplingMap
from qiskit.circuit.library import HGate, CZGate

def get_graph_state():
    # Create a fake backend with the same coupling map as FakeKyoto
    coupling_map = CouplingMap.from_heavy_hex(7)  # FakeKyoto has a 7x7 heavy hex coupling map
    backend = GenericBackendV2(num_qubits=127, coupling_map=coupling_map)

    # Create a quantum circuit with 127 qubits
    qc = QuantumCircuit(127)

    # Apply Hadamard gate to each qubit
    for qubit in range(127):
        qc.h(qubit)

    # Apply CZ gate for each undirected edge in the coupling map
    for edge in backend.coupling_map.get_edges():
        qc.cz(edge[0], edge[1])

    # Remove classical bits
    qc.remove_final_measurements()

    # Ensure the circuit has at most 1024 standard gates
    if len(qc.data) > 1024:
        raise ValueError("Circuit has more than 1024 standard gates")

    # Check that all rotation angles satisfy the condition
    for instruction in qc.data:
        if instruction.operation.name in ['rx', 'ry', 'rz']:
            theta = instruction.operation.params[0]
            for k in range(4):
                if abs(abs(theta) - k * 0.5 * 3.141592653589793) <= 1e-10:
                    break
            else:
                raise ValueError("Rotation angle does not satisfy the condition")

    return qc


def check(candidate):
    from collections import OrderedDict
    from qiskit.transpiler.passes import UnitarySynthesis
    from qiskit.transpiler import PassManager
    gr_state_circ_can = candidate()
    assert isinstance(gr_state_circ_can, QuantumCircuit), f"Expected QuantumCircuit instance, got {type(gr_state_circ_can).__name__}"
    gr_state_circ_exp_ops = OrderedDict([("cz", 144), ("h", 127)])
    basis_gates = ["cz", "h"]
    pm = PassManager([UnitarySynthesis(basis_gates)])
    gr_state_circ_can_ops = pm.run(gr_state_circ_can.decompose()).count_ops()
    assert gr_state_circ_can_ops == gr_state_circ_exp_ops, f"Expected {gr_state_circ_exp_ops}, got {gr_state_circ_can_ops}"


check(get_graph_state)
print("REVIEW_PASS")
