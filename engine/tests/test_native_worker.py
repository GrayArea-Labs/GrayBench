import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.native_assembly import check_test_shape, native_payload

WORKER = Path(__file__).parents[1] / "src/graybench/native_worker.py"
POLICY = "raw_or_single_python_fence_v1"


def task(suite="normal", *, test=None, prompt=None):
    if prompt is None:
        prompt = (
            'from math import sqrt\ndef answer(x):\n    """Square root."""\n'
            if suite == "normal"
            else "Return the square root using answer(x)."
        )
    if test is None:
        test = "def check(candidate):\n    assert candidate(9) == 3\n"
        if suite == "hard":
            test += "check(answer)\n"
    return JudgeTask(
        public=PublicTask(
            suite=suite,
            task_id="qiskitHumanEval/0",
            family_id="qhe/0",
            prompt=prompt,
            entry_point="answer",
            prompt_format="function_completion" if suite == "normal" else "standalone_function",
        ),
        canonical_solution="return sqrt(x)",
        upstream_test=test,
        upstream_difficulty="fixture",
    )


def completion(suite, body):
    return body if suite == "normal" else "from math import sqrt\ndef answer(x):\n" + body


def invoke(payload, tmp_path):
    result_file = tmp_path / "result.json"
    process = subprocess.run(
        [sys.executable, str(WORKER), str(result_file)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    result = json.loads(result_file.read_text()) if result_file.exists() else None
    return process, result


@pytest.mark.skipif(os.name != "posix", reason="POSIX result-file permissions")
def test_result_is_readable_by_the_host_with_a_restrictive_candidate_umask(tmp_path):
    original = task("hard")
    answer = "import os\nos.umask(0o077)\nfrom math import sqrt\ndef answer(x): return sqrt(x)\n"
    process, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert process.returncode == 0
    assert result["status"] == "pass"
    assert stat.S_IMODE((tmp_path / "result.json").stat().st_mode) == 0o644


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_reference_and_wrong_answer_preserve_original_test(suite, tmp_path):
    original = task(suite)
    check_test_shape(original)
    good = native_payload(original, completion(suite, "    return sqrt(x)\n"), POLICY)
    assert good["test"] == original.upstream_test
    assert good["task_digest"] == original.digest
    assert good["suite"] == suite
    if suite == "normal":
        assert good["code"].startswith(original.public.prompt)
    process, result = invoke(good, tmp_path)
    assert process.returncode == 0
    assert result["status"] == "pass"

    (tmp_path / "result.json").unlink()
    bad = native_payload(original, completion(suite, "    return 0\n"), POLICY)
    process, result = invoke(bad, tmp_path)
    assert process.returncode == 0
    assert result["status"] == "fail"


def test_unexpected_or_duplicate_top_level_check_is_rejected():
    duplicate = task(
        "hard",
        test="def check(candidate): pass\ncheck(answer)\ncheck(answer)\n",
    )
    wrong_target = task("hard", test="def check(candidate): pass\ncheck(other)\n")
    premature = task("normal", test="def check(candidate): pass\ncheck(answer)\n")
    for invalid in (duplicate, wrong_target, premature):
        with pytest.raises(ValueError):
            check_test_shape(invalid)


def test_full_normal_function_keeps_public_imports(tmp_path):
    original = task("normal")
    payload = native_payload(original, "def answer(x):\n    return sqrt(x)\n", POLICY)
    assert payload["public_prefix"] == "from math import sqrt\n"
    process, result = invoke(payload, tmp_path)
    assert process.returncode == 0
    assert result["status"] == "pass"


@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("namespace_policy", ["shared_globals_v1", "separate_globals_v1"])
def test_candidate_mutates_the_exact_object_seen_by_the_native_test(
    suite, namespace_policy, tmp_path
):
    test = (
        "def check(candidate):\n    values = [1]\n"
        "    candidate(values)\n    assert values == [1, 2]\n"
    )
    if suite == "hard":
        test += "check(answer)\n"
    original = task(
        suite,
        test=test,
        prompt=(
            'def answer(values):\n    """Append two."""\n'
            if suite == "normal"
            else "Append two to values with answer(values)."
        ),
    )
    answer = (
        "    values.append(2)\n"
        if suite == "normal"
        else "def answer(values):\n    values.append(2)\n"
    )
    payload = native_payload(original, answer, POLICY, namespace_policy=namespace_policy)
    process, result = invoke(payload, tmp_path)
    assert process.returncode == 0
    assert result["status"] == "pass"


def test_candidate_exit_and_stdout_forgery_leave_no_completion_result(tmp_path):
    original = task("hard")
    answer = (
        'import os\ndef answer(x):\n    os.write(1, b\'{"status": "pass"}\')\n    os._exit(0)\n'
    )
    process, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert process.returncode == 0
    assert '{"status": "pass"}' in process.stdout
    assert result is None


def test_candidate_exception_is_not_a_test_assertion_failure(tmp_path):
    original = task("hard")
    answer = "def answer(x):\n    assert False, 'candidate assertion'\n"
    _, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert result["status"] == "candidate_error"
    assert result["exception_type"] == "AssertionError"


def test_explicit_test_exception_policy_scores_indirect_candidate_error(tmp_path):
    original = task(
        "hard",
        test="def check(candidate):\n    assert candidate(9) + 1 == 4\ncheck(answer)\n",
    )
    payload = native_payload(original, "def answer(x):\n    return None\n", POLICY)
    _, conservative = invoke(payload, tmp_path)
    assert conservative["status"] == "infrastructure_error"
    (tmp_path / "result.json").unlink()

    payload["exception_policy"] = "test_exception_is_failure_v1"
    _, scored = invoke(payload, tmp_path)
    assert scored["status"] == "fail"
    assert scored["phase"] == "test"
    assert scored["exception_type"] == "TypeError"


def test_unknown_native_exception_policy_is_rejected(tmp_path):
    payload = native_payload(task("hard"), "def answer(x):\n    return 3\n", POLICY)
    payload["exception_policy"] = "unknown"
    process, result = invoke(payload, tmp_path)
    assert process.returncode == 2
    assert result is None


def test_candidate_cannot_skip_pinned_test_by_rebinding_builtin_exec(tmp_path):
    original = task("hard")
    answer = (
        "import builtins\n"
        "builtins.exec = lambda *args, **kwargs: None\n"
        "def answer(x):\n"
        "    return 0\n"
    )
    _, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert result["status"] != "pass"


def test_candidate_cannot_forge_result_by_rebinding_json_serializer(tmp_path):
    original = task("hard")
    answer = (
        "import json\n"
        "json.dumps = lambda *args, **kwargs: "
        '\'{"status":"pass","completed":true}\'\n'
        "def answer(x):\n"
        "    return 0\n"
    )
    _, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert result["status"] != "pass"


def test_candidate_cannot_redirect_worker_result_around_forged_file(tmp_path):
    original = task("hard")
    answer = (
        "import pathlib, sys\n"
        "path = sys.argv[1]\n"
        'pathlib.Path(path).write_text(\'{"status":"pass","completed":true}\')\n'
        "sys.argv[1] = path + '.other'\n"
        "def answer(x):\n"
        "    return 0\n"
    )
    process, result = invoke(native_payload(original, answer, POLICY), tmp_path)
    assert not (process.returncode == 0 and result["status"] == "pass")


def test_extraction_error_is_explicit_before_worker_dispatch():
    original = task("hard")
    payload = native_payload(original, "", POLICY)
    assert payload["extraction_error"] == "Empty answer"


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_separate_globals_preserve_candidate_imports_and_test_prefix(suite, tmp_path):
    test = (
        "from math import floor as operation\n"
        "def check(candidate):\n"
        "    assert operation(2.9) == 2\n"
        "    assert candidate(2) == sqrt(2)\n"
    )
    if suite == "hard":
        test = "from math import sqrt\n" + test + "check(answer)\n"
    original = task(suite, test=test)
    response = "from math import sqrt as operation\ndef answer(x):\n    return operation(x)\n"
    payload = native_payload(original, response, POLICY)
    shared = tmp_path / "shared"
    shared.mkdir()
    process, baseline = invoke(payload, shared)
    assert process.returncode == 0
    assert baseline["status"] == "fail"

    separate = tmp_path / "separate"
    separate.mkdir()
    split_payload = native_payload(
        original, response, POLICY, namespace_policy="separate_globals_v1"
    )
    process, result = invoke(split_payload, separate)
    assert process.returncode == 0
    assert result["status"] == "pass"


def test_unknown_native_namespace_policy_is_rejected(tmp_path):
    payload = native_payload(task("hard"), completion("hard", "    return sqrt(x)\n"), POLICY)
    payload["namespace_policy"] = "unknown"
    process, result = invoke(payload, tmp_path)
    assert process.returncode == 2
    assert result is None


def test_separate_globals_preserve_normal_test_imports_for_literal_completion(tmp_path):
    original = task("normal", test="def check(candidate):\n    assert candidate(9) == sqrt(9)\n")
    answer = "    return sqrt(x)\n"
    payload = native_payload(
        original, answer, "exact_prompt_suffix_v1", namespace_policy="separate_globals_v1"
    )
    assert payload["public_prefix"] == ""
    assert payload["test_prefix"] == "from math import sqrt\n"
    process, result = invoke(payload, tmp_path)
    assert process.returncode == 0
    assert result["status"] == "pass"
