"""Run Protected Task 101 networkx probes in the standard and Extended 151 images.

Usage, from engine/: uv run --no-sync python ../docs/reliability-evidence/task101_networkx_probe.py
CACHE OUTPUT.json. The two image IDs below must exist locally. The script makes no
provider calls.
"""

import json
import sys
from pathlib import Path
from textwrap import indent
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge

CACHE = Path(sys.argv[1])
# networkx 3.3 in the standard evaluator, 2.8.5 in the December 17 Extended 151 image.
IMAGES = {
    "standard-3.3": "sha256:13408320302ed33f5e05051deb065c702320eec2e25341c08e4d3261d19800db",
    "extended-2.8.5": "sha256:cfeba419b028877d48698b9cb8170fb07f676dd99612b00e960dafa5561170c6",
}
HEAD = """import networkx as nx
from qiskit import QuantumCircuit
from qiskit_ibm_runtime.fake_provider import FakeKyoto
G = nx.Graph()
G.add_nodes_from(range(127))
G.add_edges_from(FakeKyoto().coupling_map.get_edges())
"""
LOOP = """qc = QuantumCircuit(127)
qc.h(range(127))
for i in range(127):
    for j in range(i + 1, 127):
        if {cell}:
            qc.cz(i, j)
return qc
"""
BODIES = {
    "to_numpy_array": HEAD + "adj = nx.to_numpy_array(G)\n" + LOOP.format(cell="adj[i, j]"),
    "to_numpy_matrix": HEAD + "adj = nx.to_numpy_matrix(G)\n" + LOOP.format(cell="adj[i, j]"),
    "todense_row_index": HEAD + "adj = nx.adjacency_matrix(G).todense()\n" + LOOP.format(cell="adj[i][j]"),
    "todense_pair_index": HEAD + "adj = nx.adjacency_matrix(G).todense()\n" + LOOP.format(cell="adj[i, j]"),
}
rows = {}
for suite in ("normal", "hard"):
    for name, image in IMAGES.items():
        judge = recipe_judge("qhe101-kyoto-stabilizer-state-graph-v1", image=image)
        task = judge.revise(load_suite(suite, CACHE)[101])
        header = "" if suite == "normal" else "def get_graph_state():\n"
        answers = {"reference": task.canonical_solution}
        answers.update({k: header + indent(v, "    ") for k, v in BODIES.items()})
        for label, answer in answers.items():
            outcome = judge.evaluate(task, answer).outcome
            rows[f"{suite}|{name}|{label}"] = outcome
            print(suite, name, label, outcome, flush=True)
Path(sys.argv[2]).write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
