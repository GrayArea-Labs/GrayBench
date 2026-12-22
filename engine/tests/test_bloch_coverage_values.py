import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_bloch_coverage_revisions import IMAGE, circuit_fixture
from test_bloch_coverage_revisions import pinned as pinned

from graybench import value_wire
from graybench.bloch_coverage_revisions import (
    EQUATOR_VALUE_RECIPE,
    SPHERE_VALUE_RECIPE,
    SPHERE_VALUE_RECIPE_V2,
)
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import WireError, encode_circuit, pack_circuit
from graybench.evaluation_recipes import recipe_judge
from graybench.identity import canonical
from graybench.mixed_task_conditions import TASK_CONDITIONS, RecipeCondition, task_key
from graybench.providers import adapter
from graybench.upstream import FILES, UpstreamJudge
from graybench.value_wire import decode_circuit_result, encode

RECIPES = {109: EQUATOR_VALUE_RECIPE, 111: SPHERE_VALUE_RECIPE}


@pytest.mark.parametrize(
    ("number", "gates", "failure"),
    [
        (109, "qc.h(0); qc.rz(a/2+a/3, 0)", None),
        (109, "qc.h(0); qc.rz(a/2+a/2, 0)", None),
        (109, "qc.h(0); qc.rz((a/2+a/3)*6-4*a, 0)", None),
        (109, "qc.ry(a/2+a/3, 0)", "equator"),
        (111, "qc.rx(a/2+a/3, 0); qc.ry(a + b/2+b/3, 0)", None),
        (111, "qc.rx(a/2+a/3 + b, 0); qc.ry(2*a*(1/2+1/3)+2*b, 0)", "independent"),
        (111, "qc.rz(a/2+a/3, 0); qc.rz(b, 0)", "rotation sequence"),
        (111, "qc.u(a, b, 0, 0); qc.global_phase = a", "numeric global phase"),
    ],
)
def test_circuit_value_condition_scores_rational_parameterizations(
    pinned, number, gates, failure, monkeypatch
):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    revised = judge.revise(tasks[number])
    payload, manifest = judge.configuration(revised)
    assert payload["result_policy"] == manifest["inner"]["result_policy"] == "circuit-record-v1"
    assert "graph_transport" not in payload
    assert manifest["release_eligible"] is False
    monkeypatch.syspath_prepend(str(Path(value_wire.__file__).parent))
    checker = {}
    exec(compile(revised.upstream_test, "<trusted-affine-check>", "exec"), checker)
    value = encode(circuit_fixture(gates)())
    if failure is None:
        checker["check"](lambda: decode_circuit_result(value))
    else:
        with pytest.raises(AssertionError, match=failure):
            checker["check"](lambda: decode_circuit_result(value))


def test_value_encoder_cannot_silently_drop_circuit_inputs():
    from qiskit import QuantumCircuit
    from qiskit.circuit.classical import types

    circuit = QuantumCircuit(1)
    circuit.add_input("unbound", types.Bool())
    with pytest.raises(WireError, match="classical variables"):
        encode_circuit(circuit)


def test_value_conditions_reconstruct_with_exact_private_policy(pinned, model):
    cache, tasks = pinned
    sources = tuple(tasks[number] for number in RECIPES)
    routes = {task_key(tasks[n]): RecipeCondition(recipe=recipe) for n, recipe in RECIPES.items()}
    setup = build_setup("Affine circuit values", model, sources, IMAGE, task_conditions=routes)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, original in zip(restored.tasks(cache), sources, strict=True):
        assert task.source == original
        assert "lossless graph replay" not in task.public.prompt
        payload, manifest = restored.judge().configuration(task)
        assert payload["result_policy"] == manifest["inner"]["result_policy"] == "circuit-record-v1"
        assert manifest["source_task_digest"] == original.digest
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        assert canonical(original.canonical_solution)[1:-1] not in request
        assert b"circuit-record-v1" not in request
        judge = recipe_judge(task.condition.recipe, image=IMAGE)
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))


def test_circuit_record_policy_keeps_compressed_values_and_rejects_other_graph_settings():
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(1, metadata={"padding": "z" * 32768})
    record = encode_circuit(circuit)
    compressed = pack_circuit(record)
    assert compressed["kind"] == "compressed_circuit_v1"
    reconstructed, original = decode_circuit_result(compressed)
    assert reconstructed == circuit
    assert original == record
    with pytest.raises(WireError, match="Unknown circuit codec"):
        decode_circuit_result(pack_circuit({**record, "kind": "other"}))
    with pytest.raises(ValueError, match="require protected value protocol 3"):
        UpstreamJudge(image=IMAGE, protocol=4, result_policy="circuit-record-v1")


def test_circuit_record_policy_rejects_invalid_native_construction():
    from qiskit import QuantumCircuit

    record = encode_circuit(QuantumCircuit(1, 1))
    record["cregs"][0][0] = record["qregs"][0][0]
    with pytest.raises(WireError, match="Invalid native circuit construction"):
        decode_circuit_result(record)


@pytest.mark.parametrize(
    ("gates", "outcome"),
    [("qc.h(0); qc.rz(a/2+a/3, 0)", "pass"), ("qc.ry(a/2+a/3, 0)", "fail")],
)
def test_staged_value_judge_receives_original_symbolic_record(pinned, gates, outcome, tmp_path):
    _, tasks = pinned
    judge = recipe_judge(EQUATOR_VALUE_RECIPE, image=IMAGE)
    payload, _ = judge.configuration(judge.revise(tasks[109]))
    for name in FILES:
        shutil.copyfile(Path(value_wire.__file__).with_name(name), tmp_path / name)
    (tmp_path / "task.json").write_bytes(canonical(payload))
    record = encode(circuit_fixture(gates)())
    native, retained = decode_circuit_result(record)
    assert encode(native) != record
    assert retained == record
    response = {
        "sequence": 1,
        "outcome": "returned",
        "response": {"value": record, "args_after": encode(()), "kwargs_after": encode({})},
    }
    bootstrap = (
        "from pathlib import Path\n"
        "import upstream_process as worker\n"
        "worker.Path = lambda source: Path(Path(source).name)\n"
        "worker.main()\n"
    )
    terminal = subprocess.run(
        [sys.executable, "-B", "-c", bootstrap],
        cwd=tmp_path,
        input=canonical(response) + b"\n",
        capture_output=True,
        timeout=30,
        check=True,
    )
    events = [json.loads(line) for line in terminal.stdout.splitlines()]
    assert len(events) == 2
    assert events[0] == {"kind": "call", "sequence": 1, "args": encode(()), "kwargs": encode({})}
    assert events[1]["kind"] == "judgment"
    assert events[1]["outcome"] == outcome
    assert events[1]["evidence"]["calls"] == 1


def sphere_check(judge, task, gates, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(value_wire.__file__).parent))
    checker = {}
    exec(compile(judge.revise(task).upstream_test, "<trusted-affine-check>", "exec"), checker)
    value = encode(circuit_fixture(gates)())
    checker["check"](lambda: decode_circuit_result(value))


# Issue 52 counterexample. H then R(a, b) covers the sphere, but the checker's
# fixed-axis rule leaves three parameter-dependent rotations. V2 states the rule.
@pytest.mark.parametrize(
    ("gates", "failure"),
    [
        ("qc.h(0); qc.r(a, b, 0)", "rotation sequence"),
        ("qc.ry(a, 0); qc.rz(b, 0)", None),
        ("qc.r(a, b, 0)", None),
        ("qc.u(a, b, 0, 0)", None),
    ],
)
def test_sphere_contract_v2_states_the_rule_with_the_same_verdicts(
    pinned, gates, failure, monkeypatch
):
    _, tasks = pinned
    for recipe in (SPHERE_VALUE_RECIPE, SPHERE_VALUE_RECIPE_V2):
        judge = recipe_judge(recipe, image=IMAGE)
        if failure is None:
            sphere_check(judge, tasks[111], gates, monkeypatch)
        else:
            with pytest.raises(AssertionError, match=failure):
                sphere_check(judge, tasks[111], gates, monkeypatch)


def test_sphere_contract_v2_changes_only_the_public_rule(pinned):
    _, tasks = pinned
    old = recipe_judge(SPHERE_VALUE_RECIPE, image=IMAGE)
    new = recipe_judge(SPHERE_VALUE_RECIPE_V2, image=IMAGE)
    before, after = old.revise(tasks[111]), new.revise(tasks[111])
    assert before.upstream_test == after.upstream_test
    assert before.digest != after.digest
    assert "independent fixed-axis rotation representation" in before.public.prompt
    for text in ("RZ(-phi) then RX(theta) then RZ(phi)", "H followed by R(a, b)"):
        assert text in after.public.prompt
        assert text not in before.public.prompt
        assert text in new.configuration(after)[1]["public_contract"]
    assert new.revise(after) == after


def test_condition_map_selects_the_stated_sphere_rule():
    path = Path(__file__).parents[1] / "examples/qhe-protected-development-conditions.json"
    conditions = TASK_CONDITIONS.validate_json(path.read_bytes())
    for suite in ("normal", "hard"):
        assert conditions[f"{suite}/qiskitHumanEval/111"].recipe == SPHERE_VALUE_RECIPE_V2
