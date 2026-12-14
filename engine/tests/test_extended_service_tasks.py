import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from graph_control_support import run_graph_control

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask, load_suite
from graybench.extraction import extract
from graybench.ibm_snapshot import BackendSnapshot, IbmSnapshot, ObservedRuntimeJob
from graybench.native_assembly import check_test_shape, native_payload
from graybench.native_worker import run_payload
from graybench.upstream import UpstreamJudge

ENTRIES = {
    43: "generate_pass_manager_obj",
    97: "two_qubit_conections",
    98: "qubit_with_least_readout_error",
    129: "find_highest_rz_error_rate",
    133: "find_recent_jobs",
    134: "backend_info",
    146: "trivial_layout",
}
EXTRACTION = "unique_entrypoint_fence_v7"


@pytest.fixture(scope="module")
def snapshot():
    return IbmSnapshot(
        captured_at=datetime(2026, 12, 11, 20, tzinfo=UTC),
        backends=(
            BackendSnapshot(
                name="ibm_test_zeta",
                num_qubits=5,
                operational=True,
                pending_jobs=1,
                coupling_map=((1, 0), (4, 1), (4, 3), (0, 2), (2, 0)),
                readout_errors=(0.3, 0.08, 0.19, 0.04, 0.33),
                rz_errors=(0.1, None, 0.23, 0.08, 0.15),
                operations=("rz", "sx", "x", "ecr", "measure"),
            ),
            BackendSnapshot(
                name="ibm_test_alpha",
                num_qubits=20,
                operational=True,
                pending_jobs=9,
                coupling_map=tuple((i, i + 1) for i in range(19)),
                readout_errors=(0.19, 0.13) + (0.27,) * 18,
                rz_errors=(0.0,) * 20,
                operations=("cz", "rz", "sx", "x", "reset", "measure"),
            ),
        ),
    )


def source_task(number, suite):
    return JudgeTask(
        public=PublicTask(
            suite=suite,
            task_id=f"qiskitHumanEval/{number}",
            family_id=f"qhe/{number}",
            entry_point=ENTRIES[number],
            prompt="Original prompt",
            prompt_format="function_completion" if suite == "normal" else "standalone_function",
        ),
        canonical_solution="Original reference",
        upstream_test="Original test",
        upstream_difficulty="fixture",
    )


def revise(number, suite, snapshot, protected):
    from graybench import extended_service_tasks

    task_id = f"qiskitHumanEval/{number}"
    if cache := os.environ.get("GRAYBENCH_TEST_CACHE"):
        source = next(
            task for task in load_suite(suite, Path(cache)) if task.public.task_id == task_id
        )
    else:
        source = source_task(number, suite)
    task = extended_service_tasks.revised_service_task(source, snapshot, protected=protected)
    check_test_shape(task)
    return task


def native_result(task, completion):
    payload = native_payload(task, completion, EXTRACTION, namespace_policy="separate_globals_v1")
    assert "code" in payload, payload
    return run_payload(payload)


@pytest.mark.parametrize("number", ENTRIES)
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_native_reference_uses_the_revised_prompt_and_checker(number, suite, snapshot):
    task = revise(number, suite, snapshot, protected=False)
    assert task.public.task_id == f"qiskitHumanEval/{number}"
    assert task.public.family_id == f"qhe/{number}"
    assert task.public.entry_point == ENTRIES[number]
    assert "ibm_test_zeta" not in task.public.prompt
    result = native_result(task, task.canonical_solution)
    assert result["status"] == "pass", result


def protected_result(task, completion):
    candidate = extract(completion, task.public, EXTRACTION)
    assert candidate.error is None, candidate
    namespace = {}
    exec(candidate.public_prefix, namespace)
    exec(candidate.code, namespace)
    # The production Protected worker removes the Hard suite's explicit check call.
    judge_task = task
    if task.public.suite == "hard":
        check_source, _ = task.upstream_test.rsplit("\ncheck(", 1)
        judge_task = task.model_copy(update={"upstream_test": check_source})
    judge = UpstreamJudge(image="sha256:" + "0" * 64, protocol=4, graph_transport="delta-v1")
    return run_graph_control(judge_task, judge, namespace[task.public.entry_point])


@pytest.mark.parametrize("number", ENTRIES)
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_protected_reference_crosses_the_delta_graph(number, suite, snapshot):
    task = revise(number, suite, snapshot, protected=True)
    calls = protected_result(task, task.canonical_solution)
    assert len(calls) >= 2


NATIVE_ALTERNATIVES = {
    97: """from qiskit.transpiler import CouplingMap
from qiskit_ibm_runtime import IBMBackend

def two_qubit_conections(backend):
    edges = backend.configuration().coupling_map
    if isinstance(backend, IBMBackend):
        return [list(edge) for edge in edges]
    return backend.target.build_coupling_map() or CouplingMap()
""",
    98: """def qubit_with_least_readout_error(backend):
    values = sorted(property.value
                    for properties in backend.properties().qubits
                    for property in properties
                    if property.name == 'readout_error')
    return values[0] if values else None
""",
}
PROTECTED_ALTERNATIVES = {
    97: """def two_qubit_conections(backend):
    return [list(pair) for pair in backend['coupling_map']]
""",
    98: """def qubit_with_least_readout_error(backend):
    lowest = None
    for rate in backend['readout_errors']:
        if rate is not None and (lowest is None or rate < lowest):
            lowest = rate
    return lowest
""",
}


def alternative(number, protected):
    if number in NATIVE_ALTERNATIVES:
        return (PROTECTED_ALTERNATIVES if protected else NATIVE_ALTERNATIVES)[number]
    if number == 129:
        output = "[best_qubit, best_error]" if protected else "(best_qubit, best_error)"
        return f"""def find_highest_rz_error_rate(backend_name, backends):
    for backend in backends:
        if backend['name'] != backend_name or 'rz' not in backend['operations']:
            continue
        best_qubit, best_error = None, -1
        for qubit, error in enumerate(backend['rz_errors']):
            if error is not None and error > best_error:
                best_qubit, best_error = qubit, error
        if best_qubit is not None:
            return {output}
    return None
"""
    if number == 133:
        return """from datetime import datetime

def find_recent_jobs(pages, as_of):
    end = datetime.fromisoformat(as_of).timestamp()
    jobs = []
    for page in pages:
        for row in page:
            age = end - datetime.fromisoformat(row['creation_date']).timestamp()
            if 0 <= age <= 90 * 86400:
                jobs.append(row.copy())
    return jobs
"""
    if number == 134:
        return """def backend_info(backends):
    result = []
    for row in backends:
        name, width, ops = row.get('name'), row.get('num_qubits'), row.get('operations')
        if (type(name) is str and name and type(width) is int and width >= 20
                and row.get('operational') is True and row.get('simulator') is False
                and type(ops) is list and all(type(op) is str and op for op in ops)):
            result.append(dict(backend_name=name, num_qubits=width, instructions=list(ops)))
    result.sort(key=lambda row: row['backend_name'])
    return result
"""
    # Build a Target independently from the connection list in 43 and use
    # SetLayout to perform the exact logical-to-physical assignment in 146.
    body = (
        """from qiskit.transpiler import CouplingMap, Target, generate_preset_pass_manager

def make_manager(chosen):
    target = Target.from_configuration(chosen['basis_gates'],
        num_qubits=chosen['num_qubits'], coupling_map=CouplingMap(chosen['coupling_map']))
    return generate_preset_pass_manager(3, target=target, seed_transpiler=17)
"""
        if number == 43
        else """from qiskit.transpiler import CouplingMap, PassManager, StagedPassManager
from qiskit.transpiler.passes import (
    SetLayout, ApplyLayout, EnlargeWithAncilla, FullAncillaAllocation,
)

def make_manager(chosen, width):
    layout = PassManager([SetLayout(list(range(width))),
        FullAncillaAllocation(CouplingMap(chosen['coupling_map'])),
        EnlargeWithAncilla(), ApplyLayout()])
    return StagedPassManager(layout=layout)
"""
    )
    if number == 146 and not protected:
        body = (
            body.replace("SetLayout", "TrivialLayout")
            .replace("def make_manager(chosen, width):", "def make_manager(chosen):")
            .replace(
                "TrivialLayout(list(range(width)))",
                "TrivialLayout(CouplingMap(chosen['coupling_map']))",
            )
        )
    signature = "backends, circuit" if protected else "backends"
    call = "make_manager(chosen)"
    if number == 146 and protected:
        call = "make_manager(chosen, circuit.num_qubits)"
    output = (
        f"{{'backend_name': chosen['name'], 'circuit': {call}.run(circuit)}}" if protected else call
    )
    return (
        body
        + f"""
def {ENTRIES[number]}({signature}):
    eligible = sorted((b for b in backends if b['operational'] and not b['simulator']),
                      key=lambda b: (b['pending_jobs'], b['name']))
    if not eligible:
        return None
    chosen = eligible[0]
    return {output}
"""
    )


def wrong_answer(number, protected, answer):
    if number == 43:
        return answer.replace("generate_preset_pass_manager(3,", "generate_preset_pass_manager(2,")
    if number == 97:
        if protected:
            return answer.replace("backend['coupling_map']]", "backend['coupling_map'][::-1]]")
        return answer.replace("backend.target.build_coupling_map() or CouplingMap()", "edges")
    if number == 98:
        if protected:
            return answer.replace("if rate is not None", "if rate")
        return answer.replace("values[0]", "values[-1]")
    if number == 129:
        return answer.replace("error > best_error", "error >= best_error")
    if number == 133:
        return answer.replace("for page in pages:", "for page in pages[:1]:")
    if number == 134:
        return answer.replace("width >= 20", "width > 20")
    if protected:
        return answer.replace(
            "SetLayout(list(range(width)))", "SetLayout(list(reversed(range(width))))"
        )
    return answer.replace("b['pending_jobs'], b['name']", "-b['pending_jobs'], b['name']")


@pytest.mark.parametrize("number", ENTRIES)
@pytest.mark.parametrize("protected", [False, True], ids=["native", "protected"])
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_task_checker_accepts_independent_alternative_and_rejects_wrong_control(
    number, protected, snapshot, suite
):
    task = revise(number, suite, snapshot, protected)
    good = alternative(number, protected)
    wrong = wrong_answer(number, protected, good)
    assert good != wrong
    if protected:
        protected_result(task, good)
        with pytest.raises(AssertionError):
            protected_result(task, wrong)
    else:
        accepted = native_result(task, good)
        assert accepted["status"] == "pass", accepted
        rejected = native_result(task, wrong)
        assert rejected["status"] == "fail", rejected


@pytest.mark.parametrize("number", [43, 146])
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_native_manager_with_too_few_qubits_is_a_scored_failure(number, suite, snapshot):
    task = revise(number, suite, snapshot, protected=False)
    invalid = (
        alternative(number, False)
        .replace("chosen['coupling_map']", "[(0, 1), (1, 0)]")
        .replace("num_qubits=chosen['num_qubits']", "num_qubits=2")
    )
    result = native_result(task, invalid)
    assert result["status"] == "fail", result
    assert "Returned manager could not compile the circuit" in result["detail"]


@pytest.mark.parametrize(
    ("before", "after"),
    [("age <= 90", "age < 90"), ("0 <= age", "age"), (".timestamp()", "")],
)
def test_authored_job_history_rejects_wrong_date_boundaries(snapshot, before, after):
    task = revise(133, "hard", snapshot, protected=True)
    original = alternative(133, True)
    if before == ".timestamp()":
        after = ".replace(tzinfo=None).timestamp()"
    with pytest.raises(AssertionError, match="Wrong jobs"):
        protected_result(task, original.replace(before, after))


@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("protected", [False, True])
def test_observed_job_adds_a_hidden_case_without_changing_the_prompt(snapshot, suite, protected):
    job = ObservedRuntimeJob(
        created_at=datetime(2026, 12, 14, 19, 0, tzinfo=UTC),
        observed_at=datetime(2026, 12, 14, 19, 1, tzinfo=UTC),
    )
    observed = snapshot.model_copy(update={"observed_job": job})
    baseline = revise(133, suite, snapshot, protected=protected)
    task = revise(133, suite, observed, protected=protected)
    assert baseline.public == task.public
    assert baseline.canonical_solution == task.canonical_solution
    assert "observed_job" not in snapshot.model_dump(mode="json")
    assert observed.digest != snapshot.digest
    assert "observed_ibm_job" in task.upstream_test
    if protected:
        protected_result(task, alternative(133, True))
    else:
        assert native_result(task, task.canonical_solution)["status"] == "pass"


def test_trivial_layout_rejects_rewriting_the_input_gate_sequence(snapshot):
    task = revise(146, "hard", snapshot, protected=True)
    original = alternative(146, True)
    wrong = original.replace(
        "    return {'backend_name': chosen['name'],",
        "    circuit.x(0)\n    circuit.x(0)\n    return {'backend_name': chosen['name'],",
    )
    assert wrong != original
    with pytest.raises(AssertionError, match="Input instructions were changed"):
        protected_result(task, wrong)
