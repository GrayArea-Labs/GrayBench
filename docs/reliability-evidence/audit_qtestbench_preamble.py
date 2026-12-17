import ast
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path

from graybench.identity import canonical

folder, cache = map(Path, sys.argv[1:])
slots, plan, _ = run_path(str(folder / "replay-qtestbench.py"))["inputs"](folder, cache)
plan_bytes = (folder / "plan.json").read_bytes()
assert plan_bytes == canonical(plan)
authors = {"archived_answers": Counter(), "references": Counter()}
task_prefixes = {}
suffixes = {}


def parsed(source):
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None


def imports(tree):
    return (
        {ast.dump(node) for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))}
        if tree is not None
        else set()
    )


for record, _, completion, payload, _ in slots.values():
    if record["arm"] != "graybench_native":
        continue
    group = "references" if record["answer_id"] == "reference" else "archived_answers"
    counts = authors[group]
    assert "extraction_error" not in payload
    before, after = parsed(completion), parsed(payload["code"])
    counts["total"] += 1
    if "prompt" in payload["extraction_method"]:
        counts["prompt_concatenation"] += 1
        suffixes[record["task_key"]] = {
            "archive_label": record["oracle_label"],
            "original_ast_valid": before is not None,
            "assembled_ast_valid": after is not None,
            "method": payload["extraction_method"],
        }
        continue
    prefix = ast.parse(payload["public_prefix"])
    counts["standalone_module"] += 1
    if prefix.body:
        counts["nonempty_preamble_statements"] += 1
    else:
        counts["empty_preamble_ast"] += 1
    if imports(prefix) - imports(before):
        counts["preamble_import_statement_absent_at_source_top_level"] += 1
    if before is not None and after is not None and ast.dump(before) == ast.dump(after):
        counts["candidate_ast_unchanged"] += 1
    else:
        counts["candidate_ast_changed_or_unparseable"] += 1
    task_prefixes[record["task_key"]] = {
        "statements": len(prefix.body),
        "import_statements": len(imports(prefix)),
        "public_preamble_sha256": sha256(payload["public_prefix"].encode()).hexdigest(),
    }
assert authors["archived_answers"]["total"] == 199 and authors["references"]["total"] == 10
assert len(task_prefixes) == 10 and len(suffixes) == 1
receipt = {
    "schema": "graybench_qtestbench_current_native_preamble_audit_v1",
    "plan_sha256": sha256(plan_bytes).hexdigest(),
    "counts": authors,
    "preambles_by_task": task_prefixes,
    "prompt_concatenations": suffixes,
    "provider_requests": 0,
    "candidate_executions": 0,
}
with (folder / "assembly-preamble-audit.json").open("xb") as stream:
    stream.write(canonical(receipt))
print(json.dumps({"counts": authors, "prompt_concatenations": suffixes}, sort_keys=True))
