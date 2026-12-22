"""Untrusted protocol4 worker; emits state, never a verdict."""

import contextlib
import json
import sys
from pathlib import Path

from graybench.circuit_wire import InvalidCircuitOperands, WireError, fields
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import validate_transport
from graybench.graph_rpc import (
    MATPLOTLIB_FIGURE,
    QISKIT_COUPLING_MAP,
    RETURN_OR_VALUE_ERROR,
    RETURN_REQUIRED,
    check_call_return,
    exception_name,
    validate_arguments,
    validate_call_exception_policy,
    validate_call_return_policy,
    validate_root_shapes,
    validate_roots,
)
from graybench.graph_wire import GraphArena, GraphLimits


def _read_request(line):
    # An interrupted host connection may leave a partial line before EOF.
    # Use a reserved exit status so it cannot be mistaken for a candidate error.
    if not line.endswith("\n"):
        raise SystemExit(125)
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        raise SystemExit(125) from None


def _positional_batch_cases(args, kwargs):
    if type(args) is not tuple or len(args) != 1 or type(kwargs) is not dict or kwargs:
        raise WireError("Invalid positional batch argument roots")
    cases = args[0]
    if (
        type(cases) is not tuple
        or not 1 <= len(cases) <= 1024
        or any(type(case) is not tuple for case in cases)
    ):
        raise WireError("Invalid positional batch cases")
    return cases


def execute_positional_batch(entry_point, args, kwargs):
    """Validate every case before invoking the candidate's ordinary function."""
    return tuple(entry_point(*case) for case in _positional_batch_cases(args, kwargs))


def main():
    channel = sys.stdout
    config = json.loads(Path("/input/graph_config.json").read_text())
    registry = PublicAnchorRegistry.capture()
    registry.validate_manifest(config["anchors"])
    arena = GraphArena(
        side="candidate",
        session=config["session"],
        limits=GraphLimits.from_record(config["limits"]),
        anchors=registry,
    )
    transport = validate_transport(config["transport"], limits=arena.limits)
    batch_mode = config.get("graph_batch", "none")
    if batch_mode not in ("none", "positional-batch-v1"):
        raise WireError("Unknown graph batch mode")
    exception_policy = config.get("graph_call_exception_policy")
    return_policy = config.get("graph_call_return_policy")
    validate_call_exception_policy(exception_policy, protocol=4, batch_mode=batch_mode)
    validate_call_return_policy(return_policy, protocol=4, batch_mode=batch_mode)
    expected_type = None
    if return_policy == MATPLOTLIB_FIGURE:
        # Bind the runtime class before candidate execution and startup authorization.
        from matplotlib.figure import Figure

        expected_type = Figure
    elif return_policy == QISKIT_COUPLING_MAP:
        from qiskit.transpiler import CouplingMap

        expected_type = CouplingMap
    if transport["mode"] == "delta-v1":
        arena = DeltaGraphArena(arena, wire_limit=transport["wire_bytes"])
    namespace = {"__name__": "candidate"}
    with contextlib.redirect_stdout(sys.stderr):
        prefix = Path("/input/public_prefix.py")
        if prefix.exists():
            exec(compile(prefix.read_text(encoding="utf-8"), "public_prefix.py", "exec"), namespace)
    print(
        json.dumps({"protocol": 4, "runtime_ready": True, "anchors": registry.manifest()}),
        file=channel,
        flush=True,
    )
    if _read_request(sys.stdin.readline()) != {"protocol": 4, "start": True}:
        raise SystemExit(125)
    with contextlib.redirect_stdout(sys.stderr):
        source = Path("/input/candidate.py").read_text(encoding="utf-8")
        exec(compile(source, "candidate.py", "exec"), namespace)
    print(json.dumps({"protocol": 4, "ready": True}), file=channel, flush=True)
    sequence = 0
    for line in sys.stdin:
        phase = "decoding"
        request = _read_request(line)
        try:
            batch = request.get("batch", False)
            fields(
                request,
                {"protocol", "session", "sequence", "entry_point", "graph", "discard_result"}
                | ({"batch"} if batch else set()),
            )
            sequence += 1
            if (
                type(request["sequence"]) is not int
                or request["sequence"] != sequence
                or type(request["protocol"]) is not int
                or request["protocol"] != 4
                or request["session"] != config["session"]
                or type(request["entry_point"]) is not str
                or type(request["discard_result"]) is not bool
                or type(batch) is not bool
                or (batch and batch_mode != "positional-batch-v1")
            ):
                raise WireError("Invalid graph call request")
            validate_roots(request["graph"], {"args", "kwargs"})
            with contextlib.redirect_stdout(sys.stderr):
                prepared = arena.prepare(request["graph"], sequence=sequence)
                expanded = (
                    prepared.snapshot if isinstance(arena, DeltaGraphArena) else request["graph"]
                )
                validate_root_shapes(expanded)
                roots = arena.commit(prepared)
                validate_arguments(roots)
                # Keep invalid transport input outside candidate exception handling.
                cases = _positional_batch_cases(roots["args"], roots["kwargs"]) if batch else ()
                phase = "execution"
                result, raised, raised_args = None, None, None
                try:
                    entry_point = namespace[request["entry_point"]]
                    result = (
                        tuple(entry_point(*case) for case in cases)
                        if batch
                        else entry_point(*roots["args"], **roots["kwargs"])
                    )
                    if request["discard_result"]:
                        result = None
                except BaseException as exc:
                    if exception_policy == RETURN_OR_VALUE_ERROR and issubclass(
                        type(exc), ValueError
                    ):
                        # The oracle observes only whether ValueError was raised.
                        raised, raised_args = "ValueError", ()
                    elif exception_policy in (
                        RETURN_REQUIRED,
                        RETURN_OR_VALUE_ERROR,
                    ) and isinstance(exc, Exception):
                        raise RuntimeError(
                            "Candidate call raised before returning a value"
                        ) from None
                    else:
                        phase = "encoding"
                        raised = exception_name(exc)
                        raised_args = exc.args
                if return_policy is not None and raised is None and not request["discard_result"]:
                    phase = "return_contract"
                    check_call_return(result, return_policy, expected_type=expected_type)
                phase = "encoding"
                outgoing = arena.snapshot(
                    {**roots, "result": result, "exception_args": raised_args}, sequence=sequence
                )
            response = {"protocol": 4, "sequence": sequence, "graph": outgoing, "exception": raised}
        except BaseException as exc:
            if phase == "encoding" and isinstance(exc, InvalidCircuitOperands):
                # The candidate returned or left a circuit that append rejects.
                phase = "invalid_circuit"
            response = {
                "protocol": 4,
                "sequence": request.get("sequence"),
                "error": type(exc).__name__,
                "phase": phase,
                "detail": str(exc)[:4096],
            }
        print(json.dumps(response, allow_nan=False), file=channel, flush=True)


if __name__ == "__main__":
    main()
