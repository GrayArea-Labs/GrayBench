import os
from pathlib import Path

import pytest

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask, load_suite
from graybench.upstream import UpstreamJudge

IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
DOCKER = os.environ.get("GRAYBENCH_DOCKER", "docker")
pytestmark = pytest.mark.skipif(not IMAGE, reason="Set immutable GRAYBENCH_TEST_IMAGE")


def task(test, suite="hard", prompt="Implement answer(x)."):
    return JudgeTask(
        public=PublicTask(
            suite=suite,
            task_id="fixture",
            family_id="fixture",
            prompt=prompt,
            entry_point="answer",
            prompt_format="standalone_function" if suite == "hard" else "function_completion",
        ),
        canonical_solution="PRIVATE_REFERENCE_NOT_FOR_CANDIDATE",
        upstream_test=test,
        upstream_difficulty="fixture",
    )


def test_upstream_judge_calls_check_once_and_preserves_candidate_state():
    test = """def check(candidate):
    assert candidate(3) == 4
    assert candidate(5) == 7
check(answer)
"""
    code = """count=0
def answer(x):
    global count
    count+=1
    return x+count
"""
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(task(test), code)
    assert result.outcome == "pass", result
    assert result.evidence["calls"] == 2
    assert result.evidence["candidate_active_seconds"] > 0
    assert "active-wall" in result.evidence["manifest"]["candidate_timing"]


def test_upstream_wrong_answer_fails():
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task("def check(candidate):\n    assert candidate(3)==4"), "def answer(x): return 0"
    )
    assert result.outcome == "fail", result


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_v2_protected_judge_selects_unique_function_without_running_examples(suite):
    private = task(
        "def check(candidate):\n    assert candidate(3)==4\ncheck(answer)",
        suite=suite,
        prompt=(
            'from math import sqrt\ndef answer(x):\n    """Add one."""\n'
            if suite == "normal"
            else "Implement answer(x) adding one."
        ),
    )
    response = (
        "```python\ndef answer(x): return x+1\n```\n"
        "Example:\n```python\nraise RuntimeError('example must not execute')\n```\n"
        "Result:\n```\n┌───┐\n```"
    )
    old = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(private, response)
    assert old.outcome == "candidate_error"
    revised = UpstreamJudge(
        image=IMAGE, docker=DOCKER, extraction="unique_entrypoint_fence_v2"
    ).evaluate(private, response)
    assert revised.outcome == "pass", revised
    assert revised.evidence["extraction_method"] == "unique_entrypoint_fence_v2"
    assert revised.judge_digest != old.judge_digest


def test_v2_hard_still_requires_its_own_imports():
    response = "```python\ndef answer(x): return sqrt(x)\n```\n```python\nprint(answer(9))\n```"
    private = task("def check(candidate):\n    assert candidate(9)==3\ncheck(answer)")
    result = UpstreamJudge(
        image=IMAGE, docker=DOCKER, extraction="unique_entrypoint_fence_v2"
    ).evaluate(private, response)
    assert result.outcome == "candidate_error", result
    assert result.evidence["extraction_method"] == "unique_entrypoint_fence_v2"


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_v3_protected_judge_accepts_unique_function_with_indented_example(suite):
    private = task(
        "def check(candidate):\n    assert candidate(3)==4\ncheck(answer)",
        suite=suite,
        prompt=(
            'from math import sqrt\ndef answer(x):\n    """Add one."""\n'
            if suite == "normal"
            else "Implement answer(x) adding one."
        ),
    )
    response = (
        "```python\ndef answer(x): return x+1\n```\n"
        "Example:\n   ```bash\n   python example.py\n   ```\n"
    )
    old = UpstreamJudge(
        image=IMAGE, docker=DOCKER, extraction="unique_entrypoint_fence_v2"
    ).evaluate(private, response)
    assert old.outcome == "candidate_error"
    revised = UpstreamJudge(
        image=IMAGE, docker=DOCKER, extraction="unique_entrypoint_fence_v3"
    ).evaluate(private, response)
    assert revised.outcome == "pass", revised
    assert revised.evidence["extraction_method"] == "unique_entrypoint_fence_v3"
    assert revised.judge_digest != old.judge_digest


@pytest.mark.parametrize(
    "code,outcome",
    [
        ("def answer(x): return 'x'*10000", "unsupported"),
        ("def answer(x):\n    while True: print('x'*1000)", "candidate_error"),
    ],
)
def test_wire_overflow_is_separate_from_diagnostic_overflow(code, outcome):
    result = UpstreamJudge(image=IMAGE, docker=DOCKER, output_limit=4096).evaluate(
        task("def check(candidate):\n    assert candidate(3)==4"), code
    )
    assert result.outcome == outcome, result


@pytest.mark.parametrize(
    "code,expected",
    [
        ("def answer(x): return object()", "unsupported"),
        ("def answer(x): raise ValueError('bad input')", "candidate_error"),
        (
            "import os\ndef answer(x):\n"
            '    os.write(1, b\'{"protocol":3,"sequence":1,"error":"ValueError",'
            '"detail":"fake codec failure","phase":"encoding"}\\n\')\n'
            "    return 0",
            "unsupported",
        ),
    ],
)
def test_codec_diagnostics_are_unscored_and_never_prove_correctness(code, expected):
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task("def check(candidate):\n    assert candidate(3)==4"), code
    )
    assert result.outcome == expected, result


def test_upstream_reference_and_tests_are_not_mounted_with_candidate():
    test = """def check(candidate):
    files, source = candidate(0)
    assert 'task.json' not in files
    assert 'upstream_process.py' not in files
    assert 'PRIVATE_REFERENCE_NOT_FOR_CANDIDATE' not in source
"""
    code = """import os
def answer(x):
    return os.listdir('/input'), open('/input/worker.py').read()
"""
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(task(test), code)
    assert result.outcome == "pass", result


def test_upstream_forged_stdout_is_not_a_judgment():
    code = """import os
def answer(x): return 0
print('GRAYBENCH_RESULT={"passed":true}',flush=True)
os._exit(0)
"""
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task("def check(candidate):\n    assert candidate(3)==4"), code
    )
    assert result.outcome == "infrastructure_error", result
    assert result.evidence["termination_source"] == "host_error"
    assert result.evidence["runtime_failure"]["docker_client_exit_code"] == 0
    assert "candidate_exits" not in result.evidence


def test_upstream_mutation_is_explicitly_unsupported_until_alias_bridge_exists():
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task("def check(candidate):\n    a=[1]\n    candidate(a)\n    assert a==[2]"),
        "def answer(a): a[0]=2",
    )
    assert result.outcome == "unsupported", result


def test_normal_public_imports_are_preserved():
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task(
            "def check(candidate):\n    assert candidate(9)==sqrt(9)",
            suite="normal",
            prompt='from math import sqrt\ndef answer(x):\n    """Return square root."""\n',
        ),
        "    return sqrt(x)\n",
    )
    assert result.outcome == "pass", result


@pytest.mark.parametrize("kind", ["circuit", "instruction"])
def test_valid_long_label_is_unscored_codec_capacity(kind):
    code = """from qiskit import QuantumCircuit
from qiskit.circuit import Gate
def answer():
    gate = Gate('custom', 1, [], label='x' * 5000)
    circuit = QuantumCircuit(1)
    circuit.append(gate, [0])
    return RETURN_VALUE
""".replace("RETURN_VALUE", "circuit" if kind == "circuit" else "gate")
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(
        task("def check(candidate):\n    assert candidate().num_qubits == 1"), code
    )
    assert result.outcome == "unsupported", result


CAUGHT_CALL_TEST = """def check(candidate):
    assert candidate(1) == 2
    try:
        candidate(0)
        assert False, 'must not pass'
    except Exception:
        pass
    try:
        candidate(2)
    except BaseException:
        pass
"""


@pytest.mark.parametrize(
    "code,outcome",
    [
        (
            "import os\ndef answer(x):\n    if x == 0: os._exit(3)\n    return x + 1",
            "candidate_error",
        ),
        ("def answer(x):\n    if x == 0: return object()\n    return x + 1", "unsupported"),
        ("def answer(x):\n    while x == 0: pass\n    return x + 1", "timeout"),
    ],
)
def test_protocol3_bridge_failure_cannot_be_caught_as_a_pass(code, outcome):
    result = UpstreamJudge(image=IMAGE, docker=DOCKER, candidate_timeout=30).evaluate(
        task(CAUGHT_CALL_TEST), code
    )
    assert result.outcome == outcome, result
    assert result.evidence["calls"] == 2
    assert len(result.evidence["transcript"]) == 2
    assert result.evidence["manifest"]["protocol"] == "upstream-proxy-v2"


@pytest.mark.skipif(not CACHE, reason="Pinned source cache not supplied")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_task145_zero_width_failure_is_not_a_protocol3_pass(suite):
    item = load_suite(suite, Path(CACHE))[145]
    body = (
        "    if n == 0:\n"
        "        import os\n"
        "        os._exit(3)\n"
        "    qc = QuantumCircuit(n)\n"
        "    qc.compose(QFT(n, approximation_degree=0, inverse=True).decompose(), inplace=True)\n"
        "    return qc\n"
    )
    code = (
        "\n" + body
        if suite == "normal"
        else "from qiskit import QuantumCircuit\nfrom qiskit.circuit.library import QFT\n"
        "def qft_inverse(n):\n" + body
    )
    result = UpstreamJudge(image=IMAGE, docker=DOCKER).evaluate(item, code)
    assert result.outcome == "candidate_error", result
    assert [step["response_data"]["outcome"] for step in result.evidence["transcript"]] == [
        *["returned"] * 6,
        "candidate_error",
    ]
