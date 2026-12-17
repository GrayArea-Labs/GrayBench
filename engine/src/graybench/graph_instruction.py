"""Fixed mutable Python instruction components, including raw definition references."""

from dataclasses import dataclass
from functools import cache

from graybench.circuit_wire import WireError, fields, integer
from graybench.graph_scientific import node, validate_attributes
from graybench.graph_symbolic import name_value

ATTRS = tuple(
    (key, key)
    for key in ("_name", "_num_qubits", "_num_clbits", "_params", "_label", "_definition")
)

CONTROL_ATTRS = ATTRS + tuple(
    (key, key) for key in ("base_gate", "_num_ctrl_qubits", "_ctrl_state", "_open_ctrl")
)

STATE_PREPARATION_ATTRS = ATTRS + tuple(
    (key, key) for key in ("_params_arg", "_inverse", "_from_label", "_from_int")
)
INITIALIZE_ATTRS = ATTRS + (("_stateprep", "_stateprep"),)
DELAY_ATTRS = ATTRS + (("_unit", "_unit"),)
IF_ELSE_ATTRS = ATTRS + (("_condition", "_condition"),)
UNIFORM_ROTATION_ATTRS = ATTRS + (("rot_axes", "rot_axes"),)


def validate_pauli_parameters(params, qubits, clbits):
    if (
        type(params) is not list
        or len(params) != 1
        or type(params[0]) is not str
        or not params[0]
        or len(params[0]) != qubits
        or clbits != 0
        or any(letter not in "IXYZ" for letter in params[0])
    ):
        raise WireError("Pauli gate needs one IXYZ label matching its qubit count")


def attributes(selector, values=()):
    from qiskit.circuit import ControlledGate

    # The pinned converters add these fields to otherwise plain instances.
    # Preserve absence as well as presence; do not invent converter metadata.
    optional = {"gate": "condition", "instruction": "_condition"}.get(selector)
    if optional is not None and optional in values:
        return ATTRS + ((optional, optional),)
    if selector in ("uc_pauli_rot", "ucrx", "ucry", "ucrz"):
        return UNIFORM_ROTATION_ATTRS
    if selector == "state_preparation":
        return STATE_PREPARATION_ATTRS
    if selector == "initialize":
        return INITIALIZE_ATTRS
    if selector == "delay":
        return DELAY_ATTRS
    if selector in ("if_else", "while_loop"):
        return IF_ELSE_ATTRS
    return CONTROL_ATTRS if issubclass(classes()[selector], ControlledGate) else ATTRS


@cache
def classes():
    from qiskit.circuit import (
        Barrier,
        BreakLoopOp,
        ContinueLoopOp,
        ControlledGate,
        Delay,
        ForLoopOp,
        Gate,
        IfElseOp,
        Instruction,
        WhileLoopOp,
    )
    from qiskit.circuit.library import (
        C4XGate,
        DiagonalGate,
        GraphStateGate,
        HamiltonianGate,
        Initialize,
        LinearFunction,
        MCXGate,
        PauliGate,
        StatePreparation,
        UCRXGate,
        UCRYGate,
        UCRZGate,
        UnitaryGate,
        get_standard_gate_name_mapping,
    )
    from qiskit.circuit.library.generalized_gates.uc_pauli_rot import UCPauliRotGate

    result = {
        "gate": Gate,
        "instruction": Instruction,
        "controlled": ControlledGate,
        "mcx": MCXGate,
        "standard:c4x": C4XGate,
        "barrier": Barrier,
        "linear_function": LinearFunction,
        "state_preparation": StatePreparation,
        "initialize": Initialize,
        "delay": Delay,
        "unitary": UnitaryGate,
        "diagonal": DiagonalGate,
        "graph_state": GraphStateGate,
        "hamiltonian": HamiltonianGate,
        "pauli": PauliGate,
        "uc_pauli_rot": UCPauliRotGate,
        "ucrx": UCRXGate,
        "ucry": UCRYGate,
        "ucrz": UCRZGate,
        "if_else": IfElseOp,
        "for_loop": ForLoopOp,
        "while_loop": WhileLoopOp,
        "break_loop": BreakLoopOp,
        "continue_loop": ContinueLoopOp,
    }
    expected = {key for key, _ in ATTRS}
    for name, template in get_standard_gate_name_mapping().items():
        if set(vars(template)) in (expected, {key for key, _ in CONTROL_ATTRS}):
            result["standard:" + name] = template.base_class
    return result


@dataclass(frozen=True)
class InstructionCodec:
    kind: str = "python_instruction"
    immutable: bool = False

    def matches(self, value):
        return type(value) in classes().values()

    def state(self, value, ref):
        selector = next(key for key, cls in classes().items() if type(value) is cls)
        attrs = attributes(selector, vars(value))
        if set(vars(value)) != {key for key, _ in attrs}:
            raise WireError("Extra or missing instruction fields require another codec")
        return {
            "class": selector,
            "attributes": ref(vars(value)),
            **{key: ref(vars(value)[key]) for key, _ in attrs},
        }

    def validate(self, state, index):
        if (
            type(state) is not dict
            or type(state.get("class")) is not str
            or state["class"] not in classes()
        ):
            raise WireError("Unknown fixed instruction class")
        attrs = attributes(state["class"], state)
        fields(state, {"class", "attributes"} | {key for key, _ in attrs})
        validate_attributes(state, index, attrs)
        if attrs is DELAY_ATTRS:
            name_value(state["_unit"])
        if attrs is UNIFORM_ROTATION_ATTRS:
            name_value(state["rot_axes"])
        if attrs is STATE_PREPARATION_ATTRS:
            for key in ("_inverse", "_from_label", "_from_int"):
                if type(state[key]) is not bool:
                    raise WireError("Invalid raw state-preparation flag")
        if attrs is INITIALIZE_ATTRS:
            preparation = node(state["_stateprep"], index, {"python_instruction"})
            if (
                type(preparation["state"]) is not dict
                or preparation["state"].get("class") != "state_preparation"
            ):
                raise WireError("Invalid initialize state preparation role")
        if attrs is CONTROL_ATTRS:
            count = integer(state["_num_ctrl_qubits"], 512)
            integer(state["_ctrl_state"], (1 << count) - 1)
            if type(state["_open_ctrl"]) is not bool:
                raise WireError("Invalid raw open-control flag")
            current, seen = state, set()
            for _ in range(32):
                if "base_gate" not in current:
                    break
                base = node(current["base_gate"], index, {"python_instruction", "public_singleton"})
                handle = current["base_gate"]["ref"]
                if handle in seen:
                    raise WireError("Cyclic controlled base graph is unsupported")
                seen.add(handle)
                current = base["state"]
                if type(current) is not dict:
                    raise WireError("Invalid controlled base state")
            else:
                raise WireError("Controlled base nesting exceeds limit")
        name_value(state["_name"])
        integer(state["_num_qubits"], 512)
        integer(state["_num_clbits"], 512)
        params = node(state["_params"], index, {"list", "qiskit_frozen_list"})
        if state["class"] == "pauli":
            validate_pauli_parameters(params["state"], state["_num_qubits"], state["_num_clbits"])
        if state["_definition"] is not None:
            node(state["_definition"], index, {"quantum_circuit"})
        if state["_label"] is not None:
            name_value(state["_label"])

    def tokens(self, state):
        return (state["attributes"],) + tuple(
            state[key] for key, _ in attributes(state["class"], state)
        )

    def allocate(self, state, index):
        return object.__new__(classes()[state["class"]])

    def prepare(self, state, resolve, index):
        return resolve(state["attributes"]["ref"])

    def apply(self, target, prepared):
        object.__setattr__(target, "__dict__", prepared)

    def validate_update(self, previous, state):
        if previous["class"] != state["class"]:
            raise WireError("Instruction class cannot change")

    def array_bytes(self, state):
        return 0

    def matrix_refs(self, state):
        return ()
