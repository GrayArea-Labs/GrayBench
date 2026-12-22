"""Closed singleton state; allocation is private, public binding is explicit."""

from dataclasses import dataclass
from functools import cache

from graybench.circuit_wire import WireError
from graybench.graph_instruction import InstructionCodec, attributes


def singleton_factories():
    from qiskit.circuit.library import C4XGate, get_standard_gate_name_mapping

    # C4X is a fixed public singleton but is absent from Qiskit's name map.
    factories = {**get_standard_gate_name_mapping(), "c4x": C4XGate()}
    return {name: value for name, value in sorted(factories.items()) if not value.mutable}


@cache
def singleton_classes():
    return {name: type(value) for name, value in singleton_factories().items()}


@dataclass(frozen=True)
class SingletonCodec(InstructionCodec):
    kind: str = "public_singleton"

    def matches(self, value):
        return type(value) in singleton_classes().values()

    def state(self, value, ref):
        factory = next(k for k, cls in singleton_classes().items() if type(value) is cls)
        attrs = attributes("standard:" + factory)
        if set(vars(value)) != {key for key, _ in attrs}:
            raise WireError("Extra or missing singleton fields require another codec")
        return {
            "factory": factory,
            "attributes": ref(vars(value)),
            **{key: ref(vars(value)[key]) for key, _ in attrs},
        }

    def validate(self, state, index):
        if (
            type(state) is not dict
            or type(state.get("factory")) is not str
            or state["factory"] not in singleton_classes()
        ):
            raise WireError("Unknown fixed singleton factory")
        converted = dict(state)
        converted["class"] = "standard:" + converted.pop("factory")
        super().validate(converted, index)

    def tokens(self, state):
        return (state["attributes"],) + tuple(
            state[key] for key, _ in attributes("standard:" + state["factory"])
        )

    def allocate(self, state, index):
        return object.__new__(singleton_classes()[state["factory"]])

    def validate_update(self, previous, state):
        if previous["factory"] != state["factory"]:
            raise WireError("Singleton runtime class cannot change")


SEMANTIC_FIELDS = (
    "_name",
    "_num_qubits",
    "_num_clbits",
    "_num_ctrl_qubits",
    "_ctrl_state",
    "_open_ctrl",
)
DEFINITION_DEPTH = 64


class SingletonSemantics:
    """Read the gate meaning that trusted checks see through each public factory.

    Labels and cache objects may still follow peer data. Name, width, parameters,
    control fields, base gate and definition content must not.
    """

    def __init__(self):
        self._factories = tuple(singleton_factories().items())
        self._keys = {id(value): name for name, value in self._factories}

    def observe(self):
        try:
            return tuple((name, self._gate(value, 0)) for name, value in self._factories)
        except WireError:
            raise
        except Exception as exc:
            raise WireError(
                f"Public gate singleton state cannot be read: {type(exc).__name__}"
            ) from exc

    def _gate(self, gate, depth):
        if depth > DEFINITION_DEPTH:
            raise WireError("Public gate definition nesting exceeds limit")
        attrs = vars(gate)
        base = attrs.get("base_gate")
        return (
            type(gate).__module__,
            type(gate).__qualname__,
            tuple(_plain(attrs.get(key)) for key in SEMANTIC_FIELDS),
            tuple(_plain(value) for value in attrs.get("_params", ())),
            None if base is None else self._operation(base, depth + 1),
            self._circuit(attrs.get("_definition"), depth + 1),
        )

    def _operation(self, operation, depth):
        key = self._keys.get(id(operation))
        if key is not None:
            # Each factory is observed once at the top level.
            return ("factory", key)
        state = self._gate(operation, depth)
        definition = vars(operation).get("_definition")
        if definition is not None and state[-1] == self._circuit(_recomputed(operation), depth + 1):
            # A lazily cached standard definition has the same meaning as no cache.
            state = (*state[:-1], None)
        return state

    def _circuit(self, circuit, depth):
        if circuit is None:
            return None
        return (
            circuit.num_qubits,
            circuit.num_clbits,
            _plain(circuit.global_phase),
            tuple(
                (
                    self._operation(item.operation, depth),
                    tuple(circuit.find_bit(bit).index for bit in item.qubits),
                    tuple(circuit.find_bit(bit).index for bit in item.clbits),
                )
                for item in circuit._data
            ),
        )


def _recomputed(operation):
    import copy

    try:
        fresh = copy.deepcopy(operation)
        if fresh is operation:
            return None
        vars(fresh)["_definition"] = None
        type(fresh)._define(fresh)
        return vars(fresh)["_definition"]
    except Exception:
        return None


def _plain(value):
    if value is None or type(value) in (bool, int, float, complex, str):
        return (type(value).__name__, repr(value))
    if hasattr(value, "tobytes") and hasattr(value, "dtype"):
        return ("array", str(value.dtype), tuple(value.shape), value.tobytes())
    return (type(value).__module__, type(value).__qualname__, repr(value))
