
from qiskit.circuit import IfElseOp, Clbit, Qubit
from qiskit.circuit.library import UnitaryGate
from qiskit.circuit.exceptions import CircuitError

def gate_if_clbits(circuit, gate, qubits, condition_clbits):
    """
    Mutate the supplied circuit in place and return None.
    Preserve its registers, global phase and existing instruction prefix.
    Append operations whose full action on all wires is that gate if every listed classical bit is 1 and identity otherwise,
    up to one phase per assignment. The classical bits must remain unchanged.
    Use IfElseOp for a nonempty set of controls. With an empty list apply the gate unconditionally.
    Conditions may read classical bits in their containing circuit block.
    Nested conditionals and equivalent unitary decompositions are allowed.
    Use graph-supported Qiskit 2.4.2 values, finite numeric matrices, and register-backed bits.
    Measurements must be top-level.
    Apart from the exact single-instruction task, barriers and overall phases may be omitted from action comparisons.
    Comparison uses absolute tolerance 1e-10 with zero relative tolerance.
    The judge expands definitions without a direct matrix and conditional blocks to depth eight and visits at most 256 instructions.
    Conditions can use bit or register equality, Boolean or unsigned integer literals, casts, bit indexing, Boolean and bitwise operators, and comparisons.
    Each expression is bounded by 128 nodes and 64-bit unsigned integers.
    The graph message, state and cumulative output limits are each 16 MiB, with depth 128, up to 100,000 nodes and edges, and 512 KiB each for array and matrix storage.
    """
    if not isinstance(gate, UnitaryGate):
        raise CircuitError("gate must be a UnitaryGate instance")
    if not all(isinstance(qubit, Qubit) for qubit in qubits):
        raise CircuitError("qubits must be a list of Qubit instances")
    if not all(isinstance(clbit, Clbit) for clbit in condition_clbits):
        raise CircuitError("condition_clbits must be a list of Clbit instances")

    if not condition_clbits:
        circuit.append(gate, qubits)
        return

    condition = all(clbit for clbit in condition_clbits)

    ifelse_op = IfElseOp(
        then_branch=[gate],
        else_branch=[],
        condition=condition,
        condition_clbits=condition_clbits
    )

    circuit.append(ifelse_op, qubits)


import contextlib
from qiskit import QuantumCircuit
from qiskit.circuit import Gate
def check(candidate):
    from qiskit.circuit.library import CXGate
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import Sampler
    qc = QuantumCircuit(2, 3)
    qc.x(0)
    candidate(qc, CXGate(), [0, 1], [0, 2])
    qc.measure_all()
    sampler = Sampler(mode=AerSimulator())
    result = sampler.run([qc]).result()[0].data.meas.get_counts()
    assert result.get("01") == 1024, "Unexpected result value"

    qc = QuantumCircuit(2, 3)
    qc.x([0, 1])
    qc.measure([0, 1], [0, 2])
    qc.x(1)
    candidate(qc, CXGate(), [0, 1], [0, 2])
    qc.measure_all()

    result = sampler.run([qc]).result()[0].data.meas.get_counts()
    assert result.get("11") == 1024, "Unexpected result value"

check(gate_if_clbits)

check(gate_if_clbits)
print("REVIEW_PASS")
