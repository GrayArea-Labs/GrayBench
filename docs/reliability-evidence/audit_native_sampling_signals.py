import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from graybench.datasets import PINS, load_suite
from graybench.identity import canonical, identity
from graybench.qhe_population import offline_task_keys

RNG_MODULES = ("numpy.random", "random", "qiskit.quantum_info.random")
SAMPLING_METHODS = {"get_counts", "sample_counts", "sample_memory", "get_memory"}
SEED_KEYWORDS = {"seed", "seed_simulator", "seed_sampler", "random_seed"}
SAMPLER_CONSTRUCTORS = {"Sampler", "SamplerV2", "_Sampler", "BackendSampler", "BackendSamplerV2", "StatevectorSampler", "AerSimulator"}

def qualified(node, aliases):
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = qualified(node.value, aliases)
        return f"{base}.{node.attr}" if base else node.attr
    return ""

def flags(source):
    tree = ast.parse(source)
    aliases = {}
    for statement in ast.walk(tree):
        if isinstance(statement, ast.Import):
            for item in statement.names:
                aliases[item.asname or item.name.split(".")[0]] = item.name if item.asname else item.name.split(".")[0]
        if isinstance(statement, ast.ImportFrom) and statement.module:
            for item in statement.names:
                aliases[item.asname or item.name] = statement.module + "." + item.name
    found = {}
    for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
        name = qualified(call.func, aliases)
        leaf = name.rsplit(".", 1)[-1]
        categories = []
        if any(name.startswith(prefix + ".") for prefix in RNG_MODULES) or leaf.startswith("random_"):
            categories.append("random_api")
        if leaf in SAMPLING_METHODS:
            categories.append("sample_collection")
        if leaf in SAMPLER_CONSTRUCTORS:
            categories.append("simulator_or_sampler_constructor")
        if leaf in {"seed", "manual_seed"} or any(word.arg in SEED_KEYWORDS for word in call.keywords):
            categories.append("explicit_seed_expression")
        for category in categories:
            found.setdefault(category, set()).add(name)
    return {category: sorted(names) for category, names in sorted(found.items())}

def main(cache, output):
    suites = {}
    for suite in ("normal", "hard"):
        tasks = load_suite(suite, cache)
        keys = set(offline_task_keys(suite))
        scoped = [task for task in tasks if f"{suite}/{task.public.task_id}" in keys]
        assert len(scoped) == len(keys) == 143
        rows = []
        for task in scoped:
            checker = flags(task.upstream_test)
            reference_source = (
                task.public.prompt + "\n" + task.canonical_solution
                if suite == "normal" else task.canonical_solution
            )
            try:
                reference = flags(reference_source)
            except SyntaxError:
                reference = None
            if checker or reference or reference is None:
                rows.append({
                    "task_id": task.public.task_id,
                    "task_digest": task.digest,
                    "checker_sha256": sha256(task.upstream_test.encode()).hexdigest(),
                    "checker_indicators": checker,
                    "reference_source_indicators": reference,
                })
        schedules = {field:Counter(category for row in rows for category in row[field] or {})
                     for field in ("checker_indicators","reference_source_indicators")}
        suites[suite] = {
            "tasks": len(scoped),
            "offline_roster_sha256":identity(sorted(keys)),
            "checker_flagged":sum(bool(row["checker_indicators"]) for row in rows),
            "reference_flagged":sum(bool(row["reference_source_indicators"]) for row in rows),
            "reference_source_parse_unavailable":[row["task_id"] for row in rows if row["reference_source_indicators"] is None],
            "indicator_counts":schedules,
            "rows": rows,
        }
    for record in suites.values():
        numbered = {row["task_id"]:row for row in record["rows"]}
        assert "sample_collection" in numbered["qiskitHumanEval/66"]["checker_indicators"]
        assert "explicit_seed_expression" in numbered["qiskitHumanEval/63"]["checker_indicators"]
    result={"schema":"graybench_pinned_native_sampling_signal_inventory_v1","dataset_pins":PINS,
            "scope":"Bounded static syntax screen of explicit API names in pinned checkers and reference source",
            "suites":suites,"provider_requests":0,"candidate_executions":0}
    with output.open("xb") as file:
        file.write(canonical(result))
    print(json.dumps({suite:{k:v for k,v in row.items() if k!="rows"} for suite,row in suites.items()},sort_keys=True))

if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))