"""Task 117 v3 honors a returned transpiler layout; v1 and v2 keep their verdicts."""

import os
from pathlib import Path

import pytest
from graph_control_support import run_graph_control
from test_task117_protected_graph import candidate, controls_module

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_campaign import validate_cohort
from graybench.evaluation_recipes import recipe_judge

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = "sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd"
V2 = "qhe117-unitary-basis-graph-v2"
V3 = "qhe117-unitary-basis-graph-v3"
LAYOUT_NAMES = ("transpile-default-level", "transpile-level-3", "borrowed-final-layout")


def sources():
    if not CACHE:
        pytest.skip("Pinned source cache required")
    return tuple(load_suite(suite, Path(CACHE))[117] for suite in ("normal", "hard"))


def graph_outcome(task, judge, completion):
    try:
        run_graph_control(task, judge, candidate(task, completion))
    except AssertionError:
        return "fail"
    return "pass"


def test_v3_discloses_layout_and_keeps_v2_task_unchanged():
    from graybench.task117_revision import (
        CHECK,
        CHECK_V3,
        REQUIREMENT,
        REQUIREMENT_V3,
        revised_task,
    )

    assert "final layout" not in REQUIREMENT
    assert "Operator.from_circuit" in REQUIREMENT_V3
    assert REQUIREMENT_V3.startswith(REQUIREMENT.split("Unused classical bits")[0])
    assert "from_circuit" not in CHECK and "from_circuit" in CHECK_V3
    for source in sources():
        v1, v2 = revised_task(source), recipe_judge(V2, image=IMAGE).revise(source)
        v3 = recipe_judge(V3, image=IMAGE).revise(source)
        assert v1 == v2
        assert v3.digest != v2.digest
        assert "Operator.from_circuit" in v3.public.prompt
        assert v3.upstream_test == CHECK_V3
        assert revised_task(v3, V3) == v3
        with pytest.raises(ValueError, match="exact pinned"):
            revised_task(v3)


def test_v3_plan_has_its_own_request_and_judge_identity(model):
    pinned = sources()
    old = build_setup("unitary-v2", model, pinned, IMAGE, evaluation_recipe=V2)
    setup = build_setup("unitary-v3", model, pinned, IMAGE, evaluation_recipe=V3)
    restored = CampaignSetup.model_validate_json(setup.model_dump_json())
    tasks = restored.tasks(Path(CACHE))
    validate_cohort(restored.protocol, tasks, restored.judge())
    payload, manifest = restored.judge().configuration(tasks[0])
    assert restored.output_limit == 16 * 1024 * 1024
    assert payload["graph_limits"]["depth"] == 128
    assert manifest["track"] == V3
    assert "Operator.from_circuit" in manifest["public_contract"]
    assert old.protocol.judge_digest != setup.protocol.judge_digest
    assert old.protocol.request_digests != setup.protocol.request_digests


@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_issue_42_counterexample_passes_v3_and_keeps_its_v2_verdict(suite):
    pytest.importorskip("qiskit")
    source = sources()[("normal", "hard").index(suite)]
    probes = {probe.name: probe for probe in controls_module().layout_probes(source)}
    # V2 scores the raw wires, so it ignores the layout in both directions.
    v2 = {
        "transpile-default-level": "fail",
        "transpile-level-3": "fail",
        "borrowed-final-layout": "pass",
    }
    for recipe in (V2, V3):
        judge = recipe_judge(recipe, image=IMAGE)
        task = judge.revise(source)
        for name in LAYOUT_NAMES:
            outcome = graph_outcome(task, judge, probes[name].completion)
            want = v2[name] if recipe == V2 else probes[name].expectation
            assert outcome == want, (recipe, name)


def test_v3_layout_counterexample_without_a_cache_uses_the_trusted_checker():
    pytest.importorskip("qiskit")
    import numpy as np
    from qiskit import QuantumCircuit, transpile
    from qiskit.quantum_info import Operator

    from graybench.task117_revision import CHECK, CHECK_V3

    swap = QuantumCircuit(2)
    swap.swap(0, 1)
    moved = transpile(swap, basis_gates=["rz", "sx", "x", "cx"], optimization_level=2)
    assert moved.size() == 0 and moved.layout.final_layout is not None
    assert Operator.from_circuit(moved).equiv(Operator(swap))

    def transpiled(unitary):
        qc = QuantumCircuit(2)
        qc.unitary(unitary, [0, 1])
        return transpile(qc, basis_gates=["rz", "sx", "x", "cx"], seed_transpiler=7)

    old, new = {"np": np}, {"np": np}
    exec(compile(CHECK, "<task117-v2-check>", "exec"), old)
    exec(compile(CHECK_V3, "<task117-v3-check>", "exec"), new)
    new["check"](transpiled)
    with pytest.raises(AssertionError, match="supplied unitary"):
        old["check"](transpiled)


@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_v3_predeclared_controls_match_through_the_graph_format(suite):
    pytest.importorskip("qiskit")
    source = sources()[("normal", "hard").index(suite)]
    judge = recipe_judge(V3, image=IMAGE)
    task = judge.revise(source)
    probes = controls_module().layout_probes(source)
    assert len(probes) == 43
    assert [probe.name for probe in probes[-3:]] == list(LAYOUT_NAMES)
    # The v2 roster is unchanged; v3 only appends the layout controls.
    assert probes[:-3] == controls_module().nested_probes(source)
    selected = [p for p in probes if p.name in (*LAYOUT_NAMES, "direct", "wrong-wires")]
    for probe in selected:
        assert graph_outcome(task, judge, probe.completion) == probe.expectation, probe.name


@pytest.mark.skipif(
    not CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned image and cache required",
)
def test_isolated_v3_layout_controls_match_predeclared_outcomes():
    module = controls_module()
    judge = module.Task117GraphJudge(image=os.environ["GRAYBENCH_TEST_IMAGE"], track=V3)
    for source in sources():
        for probe in module.layout_probes(source):
            if probe.name not in (*LAYOUT_NAMES, "direct", "constant-cx"):
                continue
            result = judge.evaluate(source, probe.completion)
            assert result.outcome == probe.expectation, (
                source.public.suite,
                probe.name,
                result.evidence,
            )
