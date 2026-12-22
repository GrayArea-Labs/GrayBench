import ast
import os
from pathlib import Path

import pytest

from graybench.contracts import PublicTask
from graybench.datasets import load_suite
from graybench.extraction import extract


def normal():
    return PublicTask(
        suite="normal",
        task_id="test",
        family_id="test",
        prompt='from math import sqrt\ndef answer(x):\n    """Square root."""\n',
        entry_point="answer",
        prompt_format="function_completion",
    )


def test_body_completion_keeps_exact_public_prompt():
    result = extract("    return sqrt(x)\n", normal())
    assert result.code == normal().prompt + "    return sqrt(x)\n"
    assert result.public_prefix == ""


def test_exact_prompt_suffix_is_distinct_from_chat_code_condition():
    suffix = "    return sqrt(x)\n"
    literal = extract(suffix, normal(), policy="exact_prompt_suffix_v1")
    assert literal.error is None
    assert literal.code == normal().prompt + suffix
    assert literal.method == "exact_prompt_suffix_v1"
    assert literal.public_prefix == ""
    for valid in (
        "\ndef answer(x):\n    return sqrt(x)\n",
        "\nanswer = lambda x: sqrt(x)\n",
        "\n    pass\n\ndef other(x): return sqrt(x)\nglobals()['answer'] = other\n",
        "\nimport math\n",
        "    def helper(value): return sqrt(value)\n    return helper(x)\n",
    ):
        result = extract(valid, normal(), policy="exact_prompt_suffix_v1")
        assert result.error is None
        assert result.code == normal().prompt + valid
    for malformed in (
        "```python\n    return sqrt(x)\n```",
        "explanation followed by code",
    ):
        assert extract(malformed, normal(), policy="exact_prompt_suffix_v1").error
    assert extract("\ndef answer(x): return x\n", normal()).error is None


def test_exact_prompt_suffix_preserves_even_an_empty_response():
    for response in ("", "\n", "  \n"):
        result = extract(response, normal(), policy="exact_prompt_suffix_v1")
        assert result.error is None
        assert result.code == normal().prompt + response


def test_exact_prompt_suffix_is_not_a_hard_suite_answer_format(task):
    result = extract("def answer(x): return x", task, policy="exact_prompt_suffix_v1")
    assert result.error == "Exact prompt suffix requires a function-completion task"


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_CACHE"), reason="Pinned cache required")
def test_pinned_normal_canonical_suffixes_fit_exact_prompt_condition():
    tasks = load_suite("normal", Path(os.environ["GRAYBENCH_TEST_CACHE"]))
    for task in tasks:
        result = extract(
            task.canonical_solution,
            task.public,
            policy="exact_prompt_suffix_v1",
        )
        assert result.error is None, (task.public.task_id, result.error)
        assert result.code == task.public.prompt + task.canonical_solution


def test_full_function_keeps_public_imports_and_future_import_semantics():
    result = extract(
        "from __future__ import annotations\ndef answer(x):\n    return sqrt(x)", normal()
    )
    namespace = {}
    exec(compile(result.public_prefix, "prefix", "exec"), namespace)
    exec(compile(result.code, "candidate", "exec"), namespace)
    assert namespace["answer"](9) == 3


def test_multiple_answers_are_not_selected_using_tests(task):
    result = extract(
        "```python\ndef answer(x): return 1\n```\n```python\ndef answer(x): return 2\n```", task
    )
    assert result.error is not None


def test_helpers_are_not_discarded(task):
    code = "def helper(x): return x+1\ndef answer(x): return helper(x)"
    assert extract(code, task).code == code


def test_no_hidden_import_help_for_hard_suite(task):
    result = extract("def answer(x): return sqrt(x)", task)
    assert result.public_prefix == ""


def test_empty_answer_is_explicit(task):
    assert extract("", task).error == "Empty answer"


def test_v2_selects_unique_entrypoint_not_example_or_diagram(task):
    response = (
        "Here is the function.\n"
        "```python\nfrom math import sqrt\ndef answer(x):\n    return sqrt(x)\n```\n"
        "Example:\n```python\nprint(answer(9))\n```\n"
        "Output:\n```\n┌───┐\n```"
    )
    assert extract(response, task).error == "Expected one unambiguous Python code block"
    result = extract(response, task, policy="unique_entrypoint_fence_v2")
    assert result.error is None
    assert result.method == "unique_entrypoint_fence_v2"
    assert result.code == "from math import sqrt\ndef answer(x):\n    return sqrt(x)\n"
    assert result.public_prefix == ""


def test_v2_multifence_accepts_crlf_without_changing_v1(task):
    response = (
        "```python\r\ndef answer(x): return x + 1\r\n```\r\n"
        "```python\r\nprint(answer(2))\r\n```\r\n"
    )
    assert extract(response, task).error is not None
    result = extract(response, task, policy="unique_entrypoint_fence_v2")
    assert result.error is None
    assert result.code == "def answer(x): return x + 1\r\n"


def test_v2_rejects_multiple_entrypoint_blocks(task):
    response = "```python\ndef answer(x): return 1\n```\n```python\ndef answer(x): return 2\n```"
    assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_rejects_alternative_assignment_to_entrypoint(task):
    response = "```python\ndef answer(x): return 1\n```\n```python\nanswer = lambda x: 2\n```"
    assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_rejects_two_definitions_in_one_block(task):
    response = (
        "```python\ndef answer(x): return 1\ndef answer(x): return 2\n```\n"
        "```python\nprint(answer(3))\n```"
    )
    assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_rejects_unmatched_or_nested_fences(task):
    for response in (
        "```python\ndef answer(x): return x\n```\n```python\nprint(answer(1))",
        "```python\ndef answer(x): return x\n```python\n```",
    ):
        assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_rejects_malformed_alternative_entrypoint(task):
    for alternative in (
        "def answer(x) return x + 1",
        "def answer x:",
        "answer +=",
        "class answer",
    ):
        response = f"```python\ndef answer(x): return x\n```\n```python\n{alternative}\n```"
        assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_classifies_nul_containing_answer_as_candidate_format_error(task):
    response = "```python\ndef answer(x): return x\x00\n```\n```python\nprint('example')\n```"
    result = extract(response, task, policy="unique_entrypoint_fence_v2")
    assert result.method == "rejected"
    assert result.error is not None


def test_v2_classifies_surrogate_answer_as_candidate_format_error(task):
    response = "```python\ndef answer(x): return x\ud800\n```\n```python\nprint('example')\n```"
    result = extract(response, task, policy="unique_entrypoint_fence_v2")
    assert result.method == "rejected"
    assert result.error is not None


def test_v2_classifies_unencodable_raw_and_single_fence_as_candidate_format_error(task):
    for response in (
        "def answer(x): return x\ud800",
        "```python\ndef answer(x): return x\ud800\n```",
    ):
        result = extract(response, task, policy="unique_entrypoint_fence_v2")
        assert result.method == "rejected"
        assert result.error is not None


def test_v2_classifies_parser_value_error_in_normal_raw_and_single_fence(monkeypatch):
    parse = ast.parse

    def value_error_for_nul(source, *args, **kwargs):
        if "\x00" in source:
            raise ValueError("embedded null")
        return parse(source, *args, **kwargs)

    monkeypatch.setattr("graybench.extraction.ast.parse", value_error_for_nul)
    for response in (
        "    return sqrt(x)\x00\n",
        "```python\n    return sqrt(x)\x00\n```",
    ):
        result = extract(response, normal(), policy="unique_entrypoint_fence_v2")
        assert result.method == "rejected"
        assert result.error is not None


def test_v2_rejects_hidden_entrypoint_bindings(task):
    alternatives = (
        "match 1:\n    case answer: pass",
        "try: pass\nexcept Exception as answer: pass",
        "@(answer := lambda x: x + 1)\ndef helper(): pass",
        "class Helper:\n    global answer\n    answer = lambda x: x + 1",
        "class Outer:\n    class Inner:\n        global answer\n        answer = 2",
        "values = [(answer := x) for x in range(3)]",
        "from math import *",
    )
    for alternative in alternatives:
        response = f"```python\ndef answer(x): return x\n```\n```python\n{alternative}\n```"
        assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None


def test_v2_ignores_bindings_local_to_example_blocks(task):
    examples = (
        "values = [answer for answer in range(3)]",
        "helper = lambda: (answer := 1)",
        "class Helper:\n    answer = 1",
        "class Helper:\n    def answer(self): pass",
        "def helper(answer): return answer",
    )
    for example in examples:
        response = f"```python\ndef answer(x): return x\n```\n```python\n{example}\n```"
        result = extract(response, task, policy="unique_entrypoint_fence_v2")
        assert result.error is None
        assert result.code == "def answer(x): return x\n"


def test_v2_does_not_supply_hard_imports(task):
    response = "```python\ndef answer(x): return sqrt(x)\n```\n```python\nprint(answer(9))\n```"
    result = extract(response, task, policy="unique_entrypoint_fence_v2")
    assert result.error is None
    assert result.public_prefix == ""
    assert "from math" not in result.code


def test_v2_keeps_raw_and_single_fence_behavior():
    for response in ("    return sqrt(x)\n", "```python\n    return sqrt(x)\n```"):
        old = extract(response, normal())
        new = extract(response, normal(), policy="unique_entrypoint_fence_v2")
        assert (new.code, new.public_prefix, new.error) == (
            old.code,
            old.public_prefix,
            old.error,
        )


def test_v3_accepts_unique_function_with_indented_non_python_example(task):
    response = (
        "Here is the implementation.\n"
        "```python\ndef answer(x): return x + 1\n```\n"
        "Run it with:\n   ```bash\n   python example.py\n   ```\n"
    )
    assert extract(response, task, policy="unique_entrypoint_fence_v2").error is not None
    result = extract(response, task, policy="unique_entrypoint_fence_v3")
    assert result.error is None
    assert result.method == "unique_entrypoint_fence_v3"
    assert result.code == "def answer(x): return x + 1\n"


def test_v3_removes_only_opening_fence_indentation(task):
    response = (
        "  ```python\r\n"
        "  def answer(x):\r\n"
        "      return x + 1\r\n"
        " ```\r\n"
        "```bash\r\npython example.py\r\n```\r\n"
    )
    result = extract(response, task, policy="unique_entrypoint_fence_v3")
    assert result.error is None
    assert result.code == "def answer(x):\r\n    return x + 1\r\n"
    assert result.public_prefix == ""


def test_v3_deindent_preserves_vertical_tab_inside_source_line(task):
    source = 'def answer(x): return "a\x0b  b"\n'
    response = f"  ```python\n  {source}  ```"
    result = extract(response, task, policy="unique_entrypoint_fence_v3")
    assert result.error is None
    assert result.code == source


def test_v3_rejects_indented_competing_definition(task):
    response = (
        "```python\ndef answer(x): return x + 1\n```\n"
        "  ```python\n  def answer(x): return x + 2\n  ```\n"
    )
    result = extract(response, task, policy="unique_entrypoint_fence_v3")
    assert result.error == "Expected one unambiguous entry-point Python code block"


def test_v3_rejects_mislabeled_competing_entrypoint(task):
    for alternative in ("def answer(x): return 2", "answer = lambda x: 2"):
        response = f"```python\ndef answer(x): return 1\n```\n```bash\n{alternative}\n```\n"
        assert extract(response, task, policy="unique_entrypoint_fence_v2").error is None
        result = extract(response, task, policy="unique_entrypoint_fence_v3")
        assert result.error == "Expected one unambiguous entry-point Python code block"


def test_v3_rejects_unrecognized_four_space_fence(task):
    response = (
        "```python\ndef answer(x): return x + 1\n```\n    ```bash\n    python example.py\n    ```\n"
    )
    result = extract(response, task, policy="unique_entrypoint_fence_v3")
    assert result.error == "Ambiguous fence delimiters"


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize(
    "frame",
    ("{}", "```python\n{}```\n", "```python\n{}```\n```python\nprint(1)\n```\n"),
    ids=("raw", "single-fence", "with-example"),
)
@pytest.mark.parametrize(
    "second_binding",
    ("def answer(x): return 0\n", "answer = lambda x: 0\n"),
    ids=("definition", "assignment"),
)
def test_v5_rejects_competing_bindings_across_frames(task, suite, frame, second_binding):
    public = normal() if suite == "normal" else task
    response = frame.format("def answer(x): return x\n" + second_binding)
    result = extract(response, public, policy="unique_entrypoint_fence_v5")
    assert result.error is not None
    assert result.method == "rejected"


def test_v5_checks_an_assembled_normal_suffix_for_a_second_definition():
    response = "    return sqrt(x)\n\ndef answer(x): return 0\n"
    assert extract(response, normal(), policy="unique_entrypoint_fence_v4").error is None
    assert extract(response, normal(), policy="unique_entrypoint_fence_v5").error is not None


def test_v5_keeps_a_unique_function_and_helpers(task):
    source = "class Helper:\n    def answer(self): return 1\n\ndef answer(x): return x\n"
    for response in (
        source,
        f"```python\n{source}```\n",
        f"```python\n{source}```\n```python\nprint(1)\n```\n",
    ):
        result = extract(response, task, policy="unique_entrypoint_fence_v5")
        assert result.error is None
        assert result.code == source


def test_v5_keeps_normal_suffix_assembly_and_syntax_failure_handling(task):
    normal_task = normal()
    normal_task = normal_task.model_copy(update={"prompt": normal_task.prompt.rstrip("\n")})
    suffix = "    return sqrt(x)\n"
    result = extract(suffix, normal_task, policy="unique_entrypoint_fence_v5")
    assert result.code == normal_task.prompt + "\n" + suffix
    assert result.method == "raw+prompt+newline"
    malformed = "def answer(x) return x"
    assert extract(malformed, task, policy="unique_entrypoint_fence_v5") == extract(
        malformed, task, policy="unique_entrypoint_fence_v4"
    )


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("body", ('    return "```"\n', "    # ```\n    return x\n"))
def test_v6_preserves_literal_backticks_in_raw_python(task, suite, body):
    public = normal() if suite == "normal" else task
    source = "def answer(x):\n" + body
    original = extract(source, public, policy="unique_entrypoint_fence_v5")
    assert original.error == "Ambiguous fence delimiters"
    result = extract(source, public, policy="unique_entrypoint_fence_v6")
    assert result.error is None
    assert result.method == "raw"
    assert result.code == source
    assert result.public_prefix == ("from math import sqrt\n" if suite == "normal" else "")


def test_v6_preserves_backticks_in_an_indented_normal_completion():
    task = normal()
    task = task.model_copy(update={"prompt": task.prompt.rstrip("\n")})
    suffix = '    return "```"\n'
    result = extract(suffix, task, policy="unique_entrypoint_fence_v6")
    assert result.error is None
    assert result.method == "raw+prompt+newline"
    assert result.code == task.prompt + "\n" + suffix


def test_v6_keeps_fence_selection_and_duplicate_binding_rejection(task):
    fenced = "Here is a solution.\n```python\ndef answer(x): return x\n```\n"
    assert extract(fenced, task, policy="unique_entrypoint_fence_v6") == extract(
        fenced, task, policy="unique_entrypoint_fence_v5"
    )
    duplicate = 'def answer(x): return "```"\ndef answer(x): return x\n'
    assert extract(duplicate, task, policy="unique_entrypoint_fence_v6").error == (
        "Expected one unambiguous entry point"
    )


def test_v6_preserves_literal_backticks_inside_a_python_fence(task):
    source = 'def answer(x):\n    return "```"\n'
    response = f"Here is a solution.\n```python\n{source}```\n"
    result = extract(response, task, policy="unique_entrypoint_fence_v6")
    assert result.error is None
    assert result.code == source
    assert result.method == "single_fence"
    unmatched = response + "Unclosed ``` after the code"
    assert extract(unmatched, task, policy="unique_entrypoint_fence_v6").error


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("outside", ("def answer(x): return 0\n", "answer = lambda x: 0\n"))
@pytest.mark.parametrize("frame", ("{}\n{}", "{1}\n{0}"), ids=("before", "after"))
def test_v7_rejects_competing_entrypoint_outside_one_fence(task, suite, outside, frame):
    public = normal() if suite == "normal" else task
    fenced = "```python\ndef answer(x): return x\n```\n"
    response = frame.format(outside, fenced)
    assert extract(response, public, "unique_entrypoint_fence_v6").error is None
    for suffix in ("", "\n```text\nExample output\n```\n"):
        result = extract(response + suffix, public, "unique_entrypoint_fence_v7")
        assert result.error == "Expected one unambiguous entry-point Python code block"


@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_v7_preserves_unambiguous_raw_and_fenced_answers(task, suite):
    public = normal() if suite == "normal" else task
    code = 'def answer(x):\n    return "```"\n'
    for response in (code, f"The result is computed below.\n```python\n{code}```\n"):
        assert extract(response, public, "unique_entrypoint_fence_v7") == extract(
            response, public, "unique_entrypoint_fence_v6"
        )


@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_v8_accepts_stray_trailing_empty_fence_at_eof(task, suite):
    public = normal() if suite == "normal" else task
    code = "def answer(x):\n    return x\n"
    response = f"```python\n{code}```\n```"
    assert (
        extract(response, public, "unique_entrypoint_fence_v7").error
        == "Ambiguous fence delimiters"
    )
    res = extract(response, public, "unique_entrypoint_fence_v8")
    assert res.error is None
    assert res.code == code
    assert res.method == "single_fence"


def test_v8_still_rejects_unclosed_or_nonempty_trailing_fence(task):
    unclosed = "```python\ndef answer(x):\n    return x\n"
    assert (
        extract(unclosed, task, "unique_entrypoint_fence_v8").error == "Ambiguous fence delimiters"
    )
    nonempty = "```python\ndef answer(x):\n    return x\n```\n```\nprint(1)\n"
    assert (
        extract(nonempty, task, "unique_entrypoint_fence_v8").error == "Ambiguous fence delimiters"
    )


WILDCARD_BEFORE = "from math import *\n\ndef answer(x): return x+1\n"
OLD_ENTRYPOINT_POLICIES = tuple(f"unique_entrypoint_fence_v{n}" for n in range(5, 9))


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("frame", ("{}", "```python\n{}```\n", "Answer:\n```python\n{}```\n```"))
def test_v9_accepts_wildcard_import_before_the_definition(task, suite, frame):
    public = normal() if suite == "normal" else task
    response = frame.format(WILDCARD_BEFORE)
    result = extract(response, public, "unique_entrypoint_fence_v9")
    assert result.error is None
    assert result.code == WILDCARD_BEFORE
    namespace = {}
    exec(compile(result.public_prefix + result.code, "candidate", "exec"), namespace)
    assert namespace["answer"](1) == 2


@pytest.mark.parametrize("policy", OLD_ENTRYPOINT_POLICIES)
def test_v5_through_v8_keep_their_wildcard_rejection(task, policy):
    # Issue 46 counterexample: frozen policies keep their recorded verdict.
    result = extract(f"```python\n{WILDCARD_BEFORE}```\n", task, policy)
    assert result.error == "Expected one unambiguous entry point"


@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize(
    "response",
    (
        "def answer(x): return x+1\nfrom math import *\n",
        "```python\ndef answer(x): return x+1\nfrom os.path import *\n```\n",
        "```python\nfrom math import *\ndef answer(x): return x+1\nfrom cmath import *\n```\n",
        "```python\nfrom math import *\n\ndef answer(x): return x+1\nanswer = answer\n```\n",
        "```python\nfrom math import *\ndef answer(x): return x+1\ndef answer(x): return x\n```\n",
        "```python\nif True:\n    def answer(x): return x+1\nfrom math import *\n```\n",
    ),
    ids=("raw-after", "fence-after", "after-last", "trailing-rebind", "two-defs", "conditional"),
)
def test_v9_rejects_wildcard_after_the_definition_and_other_rebindings(task, suite, response):
    public = normal() if suite == "normal" else task
    result = extract(response, public, "unique_entrypoint_fence_v9")
    assert result.method == "rejected"
    assert result.error is not None


def test_v9_rejects_wildcard_without_a_module_level_definition(task):
    response = "```python\nfrom math import *\nclass answer:\n    pass\n```\n"
    assert extract(response, task, "unique_entrypoint_fence_v9").error is not None


def test_v9_keeps_wildcard_rejection_in_a_mislabeled_competing_fence(task):
    response = (
        "```python\nfrom math import *\ndef answer(x): return x+1\n```\n"
        "```text\nfrom os.path import *\n```\n"
    )
    result = extract(response, task, "unique_entrypoint_fence_v9")
    assert result.error == "Expected one unambiguous entry-point Python code block"


@pytest.mark.parametrize("suite", ("normal", "hard"))
def test_v9_matches_v8_without_wildcard_imports(task, suite):
    public = normal() if suite == "normal" else task
    code = 'def answer(x):\n    return "```"\n'
    for response in (
        code,
        f"The result is computed below.\n```python\n{code}```\n",
        f"```python\n{code}```\n```",
        "    return sqrt(x)\n",
        "def answer(x): return x\nanswer = lambda x: 0\n",
        "```python\ndef answer(x): return 1\n```\n```python\ndef answer(x): return 2\n```",
        "def answer(x): return 0\n```python\ndef answer(x): return x\n```\n",
    ):
        assert extract(response, public, "unique_entrypoint_fence_v9") == extract(
            response, public, "unique_entrypoint_fence_v8"
        )
