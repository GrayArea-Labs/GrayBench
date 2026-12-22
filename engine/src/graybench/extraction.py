"""One predeclared extraction rule; no repair, oracle-guided selection, or helper injection."""

import ast
import re
import warnings
from dataclasses import dataclass
from threading import Lock
from typing import get_args

from graybench.contracts import ExtractionPolicy, PublicTask

EXTRACTION_POLICIES = get_args(ExtractionPolicy)
PYTHON_BACKTICK_POLICY = "unique_entrypoint_fence_v6"
SINGLE_FENCE_GUARD_POLICY = "unique_entrypoint_fence_v7"
TRAILING_EMPTY_FENCE_POLICY = "unique_entrypoint_fence_v8"
WILDCARD_ORDER_POLICY = "unique_entrypoint_fence_v9"
TRAILING_EMPTY_FENCE_POLICIES = frozenset({TRAILING_EMPTY_FENCE_POLICY, WILDCARD_ORDER_POLICY})
SINGLE_FENCE_GUARD_POLICIES = frozenset({SINGLE_FENCE_GUARD_POLICY}) | TRAILING_EMPTY_FENCE_POLICIES
PYTHON_BACKTICK_POLICIES = frozenset({PYTHON_BACKTICK_POLICY}) | SINGLE_FENCE_GUARD_POLICIES
ENTRYPOINT_VALIDATION_POLICIES = PYTHON_BACKTICK_POLICIES | {"unique_entrypoint_fence_v5"}
BODY_NEWLINE_POLICIES = ENTRYPOINT_VALIDATION_POLICIES | {"unique_entrypoint_fence_v4"}
INDENTED_FENCE_POLICIES = BODY_NEWLINE_POLICIES | {"unique_entrypoint_fence_v3"}
UNIQUE_FENCE_POLICIES = INDENTED_FENCE_POLICIES | {"unique_entrypoint_fence_v2"}
PYTHON_FENCE_INFO = frozenset({"", "python", "py"})
_COMPILE_LOCK = Lock()
FENCE = re.compile(r"^```([^\n`]*)\r?\n(.*?)^```[ \t]*$", flags=re.MULTILINE | re.DOTALL)
FENCE_V2_MULTIBLOCK = re.compile(
    r"^```([^\n`]*)\r?\n(.*?)^```[ \t]*\r?$", flags=re.MULTILINE | re.DOTALL
)
FENCE_V3 = re.compile(
    r"^( {0,3})```([^\n`]*)\r?\n(.*?)^ {0,3}```[ \t]*\r?$",
    flags=re.MULTILINE | re.DOTALL,
)


@dataclass(frozen=True)
class Extracted:
    code: str
    method: str
    error: str | None = None
    public_prefix: str = ""


@dataclass(frozen=True)
class FenceBlock:
    info: str
    code: str
    start: int
    end: int


def _fence_blocks(text: str, pattern: re.Pattern, *, indented: bool) -> list[FenceBlock]:
    blocks = []
    for match in pattern.finditer(text):
        if indented:
            spaces = len(match[1])
            code = "\n".join(
                line[min(spaces, len(line) - len(line.lstrip(" "))) :]
                for line in match[3].split("\n")
            )
            info = match[2]
        else:
            code, info = match[2], match[1]
        blocks.append(FenceBlock(info, code, match.start(), match.end()))
    return blocks


def _class_declares_global(body: list[ast.stmt], name: str) -> bool:
    def declares(node: ast.AST) -> bool:
        if isinstance(node, ast.Global):
            return name in node.names
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            return False
        return any(declares(child) for child in ast.iter_child_nodes(node))

    return any(declares(statement) for statement in body)


def _entrypoint_bindings(
    node: ast.AST, name: str, *, active: bool = True, wildcards: bool = True
) -> int:
    """Count bindings in the module scope, including executed class-body globals."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        # The body has its own scope. Decorators, defaults, and annotations are
        # evaluated in the containing scope when the definition is constructed.
        evaluated = [*node.decorator_list, node.args, node.returns, *node.type_params]
        return int(active and node.name == name) + sum(
            _entrypoint_bindings(child, name, active=active, wildcards=wildcards)
            for child in evaluated
            if child is not None
        )
    if isinstance(node, ast.ClassDef):
        evaluated = [*node.decorator_list, *node.bases, *node.keywords, *node.type_params]
        body_active = _class_declares_global(node.body, name)
        return (
            int(active and node.name == name)
            + sum(
                _entrypoint_bindings(child, name, active=active, wildcards=wildcards)
                for child in evaluated
            )
            + sum(
                _entrypoint_bindings(child, name, active=body_active, wildcards=wildcards)
                for child in node.body
            )
        )
    if isinstance(node, ast.Lambda):
        return _entrypoint_bindings(node.args, name, active=active, wildcards=wildcards)
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        # Comprehension loop targets live in a local scope. Assignment
        # expressions in their element/filter expressions bind outside it.
        expressions = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        for generator in node.generators:
            expressions.extend([generator.iter, *generator.ifs])
        return sum(
            _entrypoint_bindings(child, name, active=active, wildcards=wildcards)
            for child in expressions
        )
    if isinstance(node, ast.Import):
        return int(active) * sum(
            (alias.asname or alias.name.split(".", 1)[0]) == name for alias in node.names
        )
    if isinstance(node, ast.ImportFrom):
        # A wildcard import may bind any public entry point; do not inspect or
        # execute the module to decide whether it happens to contain this one.
        return int(active) * sum(
            (wildcards and alias.name == "*") or (alias.asname or alias.name) == name
            for alias in node.names
        )
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        binding = int(active and node.name == name)
    elif isinstance(node, ast.MatchMapping):
        binding = int(active and node.rest == name)
    else:
        binding = 0
    return (
        binding
        + int(
            active
            and isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Store)
            and node.id == name
        )
        + sum(
            _entrypoint_bindings(child, name, active=active, wildcards=wildcards)
            for child in ast.iter_child_nodes(node)
        )
    )


def _policy_bindings(tree: ast.AST, name: str, policy: ExtractionPolicy) -> int:
    """Count entry-point bindings that can replace the selected definition at run time."""
    bindings = _entrypoint_bindings(tree, name)
    if policy != WILDCARD_ORDER_POLICY or not isinstance(tree, ast.Module):
        return bindings
    # A later module-level definition replaces anything an earlier wildcard
    # import bound, so only wildcard imports after the last one stay ambiguous.
    last = max(
        (
            index
            for index, statement in enumerate(tree.body)
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == name
        ),
        default=None,
    )
    if last is None:
        return bindings
    replaced = sum(
        _entrypoint_bindings(statement, name)
        - _entrypoint_bindings(statement, name, wildcards=False)
        for statement in tree.body[:last]
    )
    return bindings - replaced


def _select_fenced_candidate(
    text: str, task: PublicTask, fences: list[FenceBlock], policy: ExtractionPolicy
) -> Extracted:
    definition = re.compile(
        rf"(?m)^[ \t]*(?:(?:async[ \t]+)?def|class)[ \t]+{re.escape(task.entry_point)}\b"
    )
    assignment = re.compile(
        rf"(?m)^[ \t]*{re.escape(task.entry_point)}\b[ \t]*(?:[+\-*/%@&|^=]|<<|>>|:)"
    )
    if len(fences) > 1 or policy in SINGLE_FENCE_GUARD_POLICIES:
        outside = "".join(
            text[end:start]
            for end, start in zip(
                (0, *(fence.end for fence in fences)),
                (*(fence.start for fence in fences), len(text)),
                strict=True,
            )
        )
        if definition.search(outside) or assignment.search(outside):
            return Extracted(
                "", "rejected", "Expected one unambiguous entry-point Python code block"
            )
    if len(fences) == 1:
        if fences[0].info.strip().lower() not in PYTHON_FENCE_INFO:
            return Extracted("", "rejected", "Expected one unambiguous Python code block")
        return Extracted(fences[0].code, "single_fence")
    matches = []
    for fence in fences:
        if fence.info.strip().lower() not in PYTHON_FENCE_INFO:
            if policy in INDENTED_FENCE_POLICIES:
                try:
                    mislabeled_tree = ast.parse(fence.code)
                except (SyntaxError, ValueError, UnicodeError, RecursionError):
                    ambiguous = bool(definition.search(fence.code) or assignment.search(fence.code))
                else:
                    ambiguous = bool(_policy_bindings(mislabeled_tree, task.entry_point, policy))
                if ambiguous:
                    return Extracted(
                        "", "rejected", "Expected one unambiguous entry-point Python code block"
                    )
            continue
        code = fence.code
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError, UnicodeError, RecursionError):
            if definition.search(code) or assignment.search(code):
                return Extracted(
                    "", "rejected", "Expected one unambiguous entry-point Python code block"
                )
            continue
        definitions = sum(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == task.entry_point
            for node in tree.body
        )
        bindings = _policy_bindings(tree, task.entry_point, policy)
        if bindings and (definitions != 1 or bindings != 1):
            return Extracted(
                "", "rejected", "Expected one unambiguous entry-point Python code block"
            )
        if definitions == 1:
            matches.append(code)
    if len(matches) != 1:
        return Extracted("", "rejected", "Expected one unambiguous entry-point Python code block")
    return Extracted(matches[0], policy)


def _compiles(code: str) -> bool:
    # Python 3.12 warning filters are process-wide. Serialize the syntax probes.
    with _COMPILE_LOCK, warnings.catch_warnings(action="ignore", category=SyntaxWarning):
        try:
            compile(code, "<extracted-python>", "exec", dont_inherit=True, optimize=0)
        except (SyntaxError, ValueError, RecursionError):
            return False
    return True


def public_prompt_prefix(task: PublicTask) -> str:
    """Return the exact public preamble before a function-completion stub."""
    definition = next(
        node
        for node in ast.parse(task.prompt).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == task.entry_point
    )
    return "".join(task.prompt.splitlines(keepends=True)[: definition.lineno - 1])


def extract(
    text: str,
    task: PublicTask,
    policy: ExtractionPolicy = "raw_or_single_python_fence_v1",
) -> Extracted:
    result = _extract_candidate(text, task, policy)
    if policy not in ENTRYPOINT_VALIDATION_POLICIES or result.error:
        return result

    # Check the assembled program so a Normal suffix cannot add a second
    # binding after the public function body. Syntax failures remain observable
    # at compilation in the worker, as with the earlier chat policies.
    try:
        bindings = _policy_bindings(ast.parse(result.code), task.entry_point, policy)
    except SyntaxError:
        return result
    except (ValueError, UnicodeError, RecursionError):
        return Extracted("", "rejected", "Invalid Python source")
    if bindings > 1:
        return Extracted("", "rejected", "Expected one unambiguous entry point")
    return result


def _extract_candidate(text: str, task: PublicTask, policy: ExtractionPolicy) -> Extracted:
    if policy not in EXTRACTION_POLICIES:
        raise ValueError("Unknown extraction policy")
    if policy == "exact_prompt_suffix_v1":
        if task.prompt_format != "function_completion":
            return Extracted(
                "", "rejected", "Exact prompt suffix requires a function-completion task"
            )
        try:
            text.encode("utf-8")
            code = task.prompt + text
            ast.parse(code)
        except (SyntaxError, ValueError, UnicodeError, RecursionError):
            return Extracted("", "rejected", "Invalid exact prompt suffix")
        return Extracted(code, policy)
    if policy in UNIQUE_FENCE_POLICIES:
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            return Extracted("", "rejected", "Response is not UTF-8 encodable")
    if "```" in text:
        if policy in PYTHON_BACKTICK_POLICIES:
            raw = _compilable_raw_answer(text, task, policy)
            if raw is not None:
                return raw
        fence_pattern = (
            FENCE_V3
            if policy in INDENTED_FENCE_POLICIES
            else FENCE_V2_MULTIBLOCK
            if policy == "unique_entrypoint_fence_v2" and text.count("```") > 2
            else FENCE
        )
        fences = _fence_blocks(text, fence_pattern, indented=policy in INDENTED_FENCE_POLICIES)
        if policy == "raw_or_single_python_fence_v1" and (
            len(fences) != 1 or fences[0].info.strip().lower() not in PYTHON_FENCE_INFO
        ):
            return Extracted("", "rejected", "Expected one unambiguous Python code block")
        marker_count = text.count("```")
        if policy in PYTHON_BACKTICK_POLICIES and marker_count != 2 * len(fences):
            # Compiling a block establishes that its backticks belong to
            # Python strings or comments and are part of the candidate.
            marker_count -= sum(
                fence.code.count("```")
                for fence in fences
                if "```" in fence.code
                and fence.info.strip().lower() in PYTHON_FENCE_INFO
                and _compiles(_assemble_candidate(fence.code, "single_fence", task, policy).code)
            )
        if (
            policy in TRAILING_EMPTY_FENCE_POLICIES
            and fences
            and marker_count == 2 * len(fences) + 1
            and re.fullmatch(r"\s*```\s*", text[fences[-1].end :])
        ):
            marker_count -= 1
        if marker_count != 2 * len(fences):
            return Extracted("", "rejected", "Ambiguous fence delimiters")
        if not fences or (len(fences) > 1 and policy not in UNIQUE_FENCE_POLICIES):
            return Extracted("", "rejected", "Expected one unambiguous Python code block")
        selected = _select_fenced_candidate(text, task, fences, policy)
        if selected.error:
            return selected
        code, method = selected.code, selected.method
    else:
        code, method = text, "raw"
    return _assemble_candidate(code, method, task, policy)


def _compilable_raw_answer(
    text: str, task: PublicTask, policy: ExtractionPolicy
) -> Extracted | None:
    raw = _assemble_candidate(text, "raw", task, policy)
    if raw.error or not _compiles(raw.code):
        return None
    if raw.method == "raw":
        return raw
    # A Normal suffix starts inside the provided function. Otherwise a quoted
    # Markdown reply could compile as a top-level string after the prompt.
    first_statement_line = next(
        (line for line in text.split("\n") if line.strip() and not line.lstrip().startswith("#")),
        "",
    )
    return raw if first_statement_line.startswith((" ", "\t")) else None


def _assemble_candidate(
    code: str, method: str, task: PublicTask, policy: ExtractionPolicy
) -> Extracted:
    if not code.strip():
        return Extracted(code, method, "Empty answer")
    if task.prompt_format == "function_completion":
        # Full definitions are accepted only if they are syntactically present, not guessed.
        try:
            tree = ast.parse(code)
            full = any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == task.entry_point
                for node in tree.body
            )
        except SyntaxError:
            full = False
        except (ValueError, UnicodeError, RecursionError):
            if policy in UNIQUE_FENCE_POLICIES:
                return Extracted("", "rejected", "Invalid Python source")
            raise
        if not full:
            suffix = code
            code = task.prompt + suffix
            method += "+prompt"
            if (
                policy in BODY_NEWLINE_POLICIES
                and task.suite == "normal"
                and suffix.startswith((" ", "\t"))
                and not task.prompt.endswith(("\n", "\r"))
                and not _compiles(code)
            ):
                separated = task.prompt + "\n" + suffix
                if _compiles(separated):
                    code = separated
                    method += "+newline"
        else:
            # Execute the given public prefix separately so a generated future import remains
            # legal. No test/reference imports or inferred helper definitions enter this namespace.
            return Extracted(code, method, public_prefix=public_prompt_prefix(task))
    return Extracted(code, method)
