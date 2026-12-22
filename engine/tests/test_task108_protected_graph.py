"""All-return-value Choi checks and a frozen, separately selected condition."""

import importlib.util
import os
from functools import partial
from pathlib import Path

import pytest

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_campaign import validate_cohort
from graybench.providers import Ollama

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = "sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd"
RECIPE = "qhe108-choi-values-graph-v1"
RETURN_REQUIRED_RECIPE = "qhe108-choi-values-graph-v2"
SUBSYSTEM_RECIPE = "qhe108-choi-values-graph-v3"
GUARDED_RECIPE = "qhe108-choi-values-graph-v4"


def controls_module():
    path = (
        Path(__file__).resolve().parents[2] / "docs/reliability-evidence/task108_protected_graph.py"
    )
    spec = importlib.util.spec_from_file_location("task108_controls", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def candidate(task, completion):
    namespace = {}
    code = task.public.prompt + completion if task.public.suite == "normal" else completion
    exec(compile(code, "<authored-task108-control>", "exec"), namespace)
    return namespace[task.public.entry_point]


def checker(task):
    namespace = {}
    exec(compile(task.upstream_test, "<authored-task108-oracle>", "exec"), namespace)
    return namespace["check"]


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
def test_task108_plan_freezes_all_value_condition_before_generation(model):
    sources = tuple(load_suite(suite, Path(CACHE))[108] for suite in ("normal", "hard"))
    setup = build_setup("choi-development", model, sources, IMAGE, evaluation_recipe=RECIPE)
    restored = CampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored.output_limit == 16 * 1024 * 1024
    tasks = restored.tasks(Path(CACHE))
    validate_cohort(restored.protocol, tasks, restored.judge())
    payload, _ = restored.judge().configuration(tasks[0])
    assert payload["graph_limits"]["array_bytes"] == 4 * 1024 * 1024
    assert payload["graph_transport"]["mode"] == "delta-v1"
    for source, task in zip(sources, tasks, strict=True):
        assert task.public.prompt_format == source.public.prompt_format
        assert task.public.family_id == source.public.family_id
        assert task.canonical_solution == source.canonical_solution
        key = f"{task.public.suite}/{task.public.task_id}"
        assert (
            setup.protocol.request_digests[key] == Ollama().prepare(model, task.public, None).digest
        )
        assert (
            setup.protocol.request_digests[key]
            != Ollama().prepare(model, source.public, None).digest
        )
        assert task.upstream_test != source.upstream_test
        assert "1e-8" in task.public.prompt
        assert "adjoint" in task.public.prompt


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
def test_task108_return_required_recipe_keeps_requests_and_versions_the_judge(model):
    cache = Path(CACHE)
    sources = tuple(load_suite(suite, cache)[108] for suite in ("normal", "hard"))
    original = build_setup("choi-original", model, sources, IMAGE, evaluation_recipe=RECIPE)
    changed = build_setup(
        "choi-return-required", model, sources, IMAGE, evaluation_recipe=RETURN_REQUIRED_RECIPE
    )
    restored = CampaignSetup.model_validate_json(changed.model_dump_json())
    tasks = restored.tasks(cache)
    assert restored.protocol.request_digests == original.protocol.request_digests
    assert restored.protocol.judge_digest != original.protocol.judge_digest
    for task in tasks:
        payload, manifest = restored.judge().configuration(task)
        assert payload["graph_call_exception_policy"] == "return-required-v1"
        assert manifest["inner"]["graph_call_exception_policy"] == "return-required-v1"
    assert "graph_call_exception_policy" not in original.judge().configuration(tasks[0])[0]


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_task108_subsystem_recipe_keeps_the_qubit_partition(suite, model):
    pytest.importorskip("qiskit")
    from qiskit.quantum_info import Choi

    cache = Path(CACHE)
    source = load_suite(suite, cache)[108]
    previous = build_setup(
        "choi-returns", model, (source,), IMAGE, evaluation_recipe=RETURN_REQUIRED_RECIPE
    )
    current = build_setup(
        "choi-subsystems", model, (source,), IMAGE, evaluation_recipe=SUBSYSTEM_RECIPE
    )
    (prior,), (revised,) = previous.tasks(cache), current.tasks(cache)
    validate_cohort(current.protocol, (revised,), current.judge())
    assert current.output_limit == previous.output_limit
    assert current.protocol.request_digests != previous.protocol.request_digests
    assert "input_dims() and output_dims() must each be" in revised.public.prompt
    payload, _ = current.judge().configuration(revised)
    assert payload["graph_call_exception_policy"] == "return-required-v1"

    def with_subsystems(a, b, changed_return=None, side=None):
        first, second = Choi(a), Choi(b)
        values = [first, first.adjoint(), first.compose(second)]
        size = first.dim[0]
        qubits = (2,) * (size.bit_length() - 1)
        return tuple(
            Choi(
                value.data,
                input_dims=(size,) if index == changed_return and side == "input" else qubits,
                output_dims=(size,) if index == changed_return and side == "output" else qubits,
            )
            for index, value in enumerate(values)
        )

    checker(revised)(with_subsystems)
    for index in range(3):
        for side in ("input", "output"):
            grouped = partial(with_subsystems, changed_return=index, side=side)
            checker(prior)(grouped)
            with pytest.raises(AssertionError, match="Incorrect qubit subsystem dimensions"):
                checker(revised)(grouped)


@pytest.mark.skipif(
    not CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned image and cache required",
)
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_task108_return_required_recipe_scores_only_invocation_exceptions(suite):
    from graybench.task108_revision import ChoiValuesJudge, revised_task

    source = load_suite(suite, Path(CACHE))[108]
    task = revised_task(source)
    image = os.environ["GRAYBENCH_TEST_IMAGE"]
    judge = ChoiValuesJudge(image=image, track=RETURN_REQUIRED_RECIPE)
    header = "" if suite == "normal" else "def initialize_adjoint_and_compose(data1, data2):\n"
    throwing = header + "    raise AttributeError('authored control')\n"
    assert ChoiValuesJudge(image=image).evaluate(task, throwing).outcome == "unsupported"
    raised = judge.evaluate(task, throwing)
    assert raised.outcome == "candidate_error"
    assert "raised before returning" in raised.evidence["inner"]["detail"]
    encoding = judge.evaluate(task, header + "    return object()\n")
    assert encoding.outcome == "unsupported"
    probes = controls_module().probes(source)
    correct = next(probe for probe in probes if probe.expectation == "pass")
    assert judge.evaluate(task, correct.completion).outcome == "pass"


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
def test_task108_all_returns_oracle_rejects_wrong_values_and_accepts_equivalent_constructions():
    pytest.importorskip("qiskit")
    from graybench.task108_revision import revised_task

    source = load_suite("normal", Path(CACHE))[108]
    task = revised_task(source)
    namespace = {}
    exec(compile(task.upstream_test, "<authored-task108-oracle>", "exec"), namespace)
    from qiskit.quantum_info import Choi, SuperOp

    def direct(a, b):
        first, second = Choi(a), Choi(b)
        return first, first.adjoint(), first.compose(second)

    # A different representation and explicit matrix product, not an oracle helper.
    def via_superop(a, b):
        first, second = SuperOp(Choi(a)), SuperOp(Choi(b))
        return (
            Choi(first),
            Choi(SuperOp(first.data.conj().T)),
            Choi(SuperOp(second.data @ first.data)),
        )

    namespace["check"](direct)
    namespace["check"](via_superop)
    for wrong in (
        lambda a, b: (Choi(a * 0), direct(a, b)[1], direct(a, b)[2]),
        lambda a, b: (Choi(a), direct(a, b)[1], Choi(a)),
        lambda a, b: (Choi(a), Choi(a.conj().T), direct(a, b)[2]),
        lambda a, b: (Choi(a), direct(a, b)[1], Choi(b).compose(Choi(a))),
    ):
        with pytest.raises(AssertionError):
            namespace["check"](wrong)


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
def test_predeclared_authored_controls_match_both_public_formats():
    pytest.importorskip("qiskit")
    from graybench.task108_revision import revised_task

    module = controls_module()
    outcomes = []
    for suite in ("normal", "hard"):
        source = load_suite(suite, Path(CACHE))[108]
        task = revised_task(source)
        for probe in module.probes(source):
            try:
                checker(task)(candidate(task, probe.completion))
            except AssertionError:
                outcome = "fail"
            else:
                outcome = "pass"
            assert outcome == probe.expectation, (suite, probe.name)
            outcomes.append(outcome)
    assert outcomes.count("pass") == 8
    assert outcomes.count("fail") == 20


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
@pytest.mark.parametrize(
    "name", ["direct", "superop-product", "mutate-inputs", "ignore-data2", "zero-first"]
)
def test_choi_graph_roundtrip_keeps_complete_values_and_mutated_input_contract(name):
    pytest.importorskip("qiskit")
    from graybench.graph_anchors import PublicAnchorRegistry
    from graybench.graph_delta import DeltaGraphArena
    from graybench.graph_rpc import validate_root_shapes
    from graybench.graph_wire import GraphArena, GraphLimits
    from graybench.task108_revision import ChoiValuesJudge, revised_task

    source = load_suite("normal", Path(CACHE))[108]
    task = revised_task(source)
    probe = next(probe for probe in controls_module().probes(source) if probe.name == name)
    authored = candidate(task, probe.completion)
    anchors = PublicAnchorRegistry.capture()
    payload, _ = ChoiValuesJudge(image=IMAGE).configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    sender = DeltaGraphArena(
        GraphArena(side="judge", session="task108", anchors=anchors, limits=limits),
        wire_limit=limits.message_bytes,
    )
    receiver = DeltaGraphArena(
        GraphArena(side="candidate", session="task108", anchors=anchors, limits=limits),
        wire_limit=limits.message_bytes,
    )
    calls, widths = 0, set()
    sent_bytes, returned_bytes, first_nodes = 0, 0, set()

    def proxy(first, second):
        nonlocal calls, sent_bytes, returned_bytes, first_nodes
        import json

        calls += 1
        widths.add(first.shape[0])
        outgoing = sender.snapshot({"args": (first, second), "kwargs": {}}, sequence=calls)
        sent_bytes += len(json.dumps(outgoing, allow_nan=False).encode())
        incoming = receiver.commit(receiver.prepare(outgoing, sequence=calls))
        result = authored(*incoming["args"])
        returned = receiver.snapshot(
            {**incoming, "result": result, "exception_args": None}, sequence=calls
        )
        returned_bytes += len(json.dumps(returned, allow_nan=False).encode())
        prepared = sender.prepare(returned, sequence=calls)
        validate_root_shapes(prepared.snapshot, response=True, raised=None)
        nodes = {node["id"] for node in prepared.snapshot["nodes"]}
        if calls == 1:
            first_nodes = nodes
        assert first_nodes <= nodes
        for key in ("args", "kwargs"):
            assert returned["roots"][key] == outgoing["roots"][key]
        return sender.commit(prepared)["result"]

    if probe.expectation == "pass":
        checker(task)(proxy)
        assert calls == 19
        assert widths == {4, 16, 64}
        assert sent_bytes + 8192 < limits.message_bytes
        assert returned_bytes + 8192 < limits.message_bytes
    else:
        with pytest.raises(AssertionError):
            checker(task)(proxy)


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
@pytest.mark.parametrize("field", ["upstream_test", "canonical_solution"])
def test_changed_source_or_revised_checker_cannot_reuse_condition(field):
    from graybench.task108_revision import revised_task

    for suite in ("normal", "hard"):
        source = load_suite(suite, Path(CACHE))[108]
        revised = revised_task(source)
        assert revised_task(revised).digest == revised.digest
        for task in (source, revised):
            with pytest.raises(ValueError, match="exact pinned QHE task-108"):
                revised_task(task.model_copy(update={field: "changed"}))


@pytest.mark.parametrize(
    "options", [{"protocol": 3}, {"graph_transport": "snapshot-v1"}, {"graph_batch": "enabled"}]
)
def test_choi_condition_rejects_other_transport_conditions(options):
    from graybench.task108_revision import ChoiValuesJudge

    with pytest.raises(ValueError, match="requires"):
        ChoiValuesJudge(image=IMAGE, **options)


@pytest.mark.skipif(
    not CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned image and cache required",
)
def test_isolated_choi_controls_match_predeclared_outcomes():
    module = controls_module()
    judge = module.Task108GraphJudge(image=os.environ["GRAYBENCH_TEST_IMAGE"])
    for suite in ("normal", "hard"):
        source = load_suite(suite, Path(CACHE))[108]
        for probe in module.probes(source):
            result = judge.evaluate(source, probe.completion)
            assert result.outcome == probe.expectation, (suite, probe.name, result.evidence)


def non_iterable_returns():
    from qiskit.quantum_info import Choi

    return (lambda a, b: None, lambda a, b: Choi(a), lambda a, b: 3)


@pytest.mark.skipif(not CACHE, reason="Pinned source cache required")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_task108_guarded_recipe_fails_wrong_return_types(suite, model):
    pytest.importorskip("qiskit")
    from qiskit.quantum_info import Choi

    cache = Path(CACHE)
    source = load_suite(suite, cache)[108]
    previous = build_setup(
        "choi-subsystems", model, (source,), IMAGE, evaluation_recipe=SUBSYSTEM_RECIPE
    )
    current = build_setup("choi-guarded", model, (source,), IMAGE, evaluation_recipe=GUARDED_RECIPE)
    (prior,), (revised,) = previous.tasks(cache), current.tasks(cache)
    validate_cohort(current.protocol, (revised,), current.judge())
    assert current.protocol.request_digests == previous.protocol.request_digests
    assert current.protocol.judge_digest != previous.protocol.judge_digest
    assert revised.public == prior.public
    payload, _ = current.judge().configuration(revised)
    assert payload["graph_call_exception_policy"] == "return-required-v1"

    def correct(a, b):
        first, second = Choi(a), Choi(b)
        qubits = (2,) * (first.dim[0].bit_length() - 1)
        return tuple(
            Choi(value.data, input_dims=qubits, output_dims=qubits)
            for value in (first, first.adjoint(), first.compose(second))
        )

    checker(revised)(correct)
    for wrong in non_iterable_returns():
        # v3 raised TypeError, which the judge scored as infrastructure_error.
        with pytest.raises(TypeError):
            checker(prior)(wrong)
        with pytest.raises(AssertionError, match="Expected exactly three Choi values"):
            checker(revised)(wrong)


@pytest.mark.skipif(
    not CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned image and cache required",
)
def test_task108_guarded_recipe_scores_non_iterable_return_as_fail():
    from graybench.task108_revision import ChoiValuesJudge, revised_task

    source = load_suite("hard", Path(CACHE))[108]
    image = os.environ["GRAYBENCH_TEST_IMAGE"]
    answer = (
        "from qiskit.quantum_info import Choi\n"
        "def initialize_adjoint_and_compose(data1, data2):\n"
        "    return Choi(data1)\n"
    )
    previous = ChoiValuesJudge(image=image, track=SUBSYSTEM_RECIPE)
    result = previous.evaluate(revised_task(source, track=SUBSYSTEM_RECIPE), answer)
    assert result.outcome == "infrastructure_error", result.evidence
    guarded = ChoiValuesJudge(image=image, track=GUARDED_RECIPE)
    result = guarded.evaluate(revised_task(source, track=GUARDED_RECIPE), answer)
    assert result.outcome == "fail", result.evidence
