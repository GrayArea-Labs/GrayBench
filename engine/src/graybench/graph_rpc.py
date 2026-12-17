"""Closed protocol4 roots and basic value-exception contract."""

from typing import Literal

from graybench.circuit_wire import WireError, fields

RETURN_REQUIRED = "return-required-v1"
RETURN_OR_VALUE_ERROR = "return-or-value-error-v1"
EXCEPTION_POLICY_MODES = {
    RETURN_REQUIRED: ("none", "positional-batch-v1"),
    RETURN_OR_VALUE_ERROR: ("none",),
}
BACKEND_RANKING_NAME = "backend-ranking-name-v1"
BACKEND_RANKING_COST = "backend-ranking-cost-v1"
MATPLOTLIB_FIGURE = "matplotlib-figure-v1"
QISKIT_COUPLING_MAP = "qiskit-coupling-map-v1"
GraphCallReturnPolicy = Literal[
    "backend-ranking-name-v1",
    "backend-ranking-cost-v1",
    "matplotlib-figure-v1",
    "qiskit-coupling-map-v1",
]
PAIR_REQUIRED = "Expected a plain pair for the backend ranking"
CIRCUITS_REQUIRED = "Expected a plain dictionary of compiled circuits"
NAME_REQUIRED = "Expected a plain string for the backend name"
FIGURE_REQUIRED = "Expected a Matplotlib Figure"
COUPLING_MAP_REQUIRED = "Expected a Qiskit CouplingMap"

EXCEPTIONS = {
    cls.__name__: cls
    for cls in (
        ValueError,
        TypeError,
        RuntimeError,
        AssertionError,
        KeyError,
        IndexError,
        ZeroDivisionError,
        OverflowError,
        NotImplementedError,
    )
}


def validate_call_exception_policy(policy, *, protocol, batch_mode):
    if policy is not None and (
        not isinstance(policy, str)
        or protocol != 4
        or batch_mode not in EXCEPTION_POLICY_MODES.get(policy, ())
    ):
        raise ValueError("Invalid graph exception policy or call mode")


class GraphReturnContractError(ValueError):
    """A return is already ruled out by the selected oracle's exact type checks."""


def validate_call_return_policy(policy, *, protocol, batch_mode):
    if policy is not None and (
        policy
        not in (BACKEND_RANKING_NAME, BACKEND_RANKING_COST, MATPLOTLIB_FIGURE, QISKIT_COUPLING_MAP)
        or protocol != 4
        or batch_mode != "none"
    ):
        raise ValueError("A graph return contract needs a known policy and individual graph calls")


def check_call_return(value, policy, *, expected_type=None):
    if policy == MATPLOTLIB_FIGURE:
        if not issubclass(type(value), expected_type):
            raise GraphReturnContractError(FIGURE_REQUIRED)
        return
    if policy == QISKIT_COUPLING_MAP:
        if type(value) is not expected_type:
            raise GraphReturnContractError(COUPLING_MAP_REQUIRED)
        return
    if type(value) not in (tuple, list) or len(value) != 2:
        raise GraphReturnContractError(PAIR_REQUIRED)
    claim, circuits = value
    if type(circuits) is not dict:
        raise GraphReturnContractError(CIRCUITS_REQUIRED)
    if policy == BACKEND_RANKING_NAME and type(claim) is not str:
        raise GraphReturnContractError(NAME_REQUIRED)


def known_return_contract_error(policy, detail):
    if policy == MATPLOTLIB_FIGURE:
        return detail == FIGURE_REQUIRED
    if policy == QISKIT_COUPLING_MAP:
        return detail == COUPLING_MAP_REQUIRED
    return detail in (PAIR_REQUIRED, CIRCUITS_REQUIRED) or (
        policy == BACKEND_RANKING_NAME and detail == NAME_REQUIRED
    )


def exception_name(exc):
    name = type(exc).__name__
    if (
        EXCEPTIONS.get(name) is not type(exc)
        or vars(exc)
        or exc.__cause__ is not None
        or exc.__context__ is not None
        or exc.__suppress_context__
    ):
        raise WireError("Exception metadata or class requires a further graph capability")
    return name


def validate_roots(wire, names):
    if type(wire) is not dict:
        raise WireError("Expected graph envelope")
    fields(wire.get("roots"), names)


def validate_arguments(roots):
    if type(roots["args"]) is not tuple or type(roots["kwargs"]) is not dict:
        raise WireError("Invalid call argument roots")
    if any(type(key) is not str for key in roots["kwargs"]):
        raise WireError("Invalid keyword argument name")


def validate_root_shapes(wire, *, response=False, raised=None):
    """Call only after arena.prepare validated records, before any live commit."""
    index = {record["id"]: record for record in wire["nodes"]}
    roots = wire["roots"]

    def require(name, kind):
        token = roots[name]
        if type(token) is not dict or set(token) != {"ref"}:
            raise WireError("Call root must reference a graph node")
        if index[token["ref"]]["kind"] != kind:
            raise WireError("Invalid graph call root kind")
        return index[token["ref"]]["state"]

    require("args", "tuple")
    kwargs = require("kwargs", "dict")
    if any(type(key) is not str for key, _ in kwargs):
        raise WireError("Invalid keyword argument name")
    if response:
        if raised is None:
            if roots["exception_args"] is not None:
                raise WireError("Unexpected exception arguments")
        else:
            require("exception_args", "tuple")
            if roots["result"] is not None:
                raise WireError("Exception response cannot have a result")
