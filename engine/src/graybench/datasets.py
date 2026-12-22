"""Strict, content-pinned Qiskit HumanEval import with separate public and judge records."""

import ast
import hashlib
import re
from pathlib import Path
from types import MappingProxyType

from pydantic import Field

from graybench.contracts import Contract, PublicTask
from graybench.identity import identity
from graybench.qhe_population import EXTERNAL_IDS, PINS
from graybench.suites import get_suite

# Frozen registry used by historical schema-2 admission inventories. Do not
# append new findings here: those inventories must remain verifiable as saved.
_KNOWN_FINDINGS_V2_RAW = {
    0: ["Upstream accepts a constant three-qubit circuit that ignores the requested size"],
    1: ["Upstream accepts fabricated balanced counts, negative counts and fractional counts"],
    2: ["Upstream trusts the returned object's equiv method and accepts wrong state amplitudes"],
    3: ["Upstream accepts a blank figure and leaves measurement coverage ambiguous"],
    9: ["Upstream accepts an RX-only non-entangling ansatz"],
    14: ["Upstream accepts two shots instead of the explicitly requested 100"],
    20: ["Empty circuit with correct layout accepted by upstream oracle"],
    26: ["Upstream accepts a Bell pair on the wrong qubits and requires undisclosed measurement"],
    32: ["Oracle depends on an undisclosed signed observable coefficient"],
    35: ["Oracle depends on undisclosed variational parameter preparation"],
    37: ["Upstream accepts fabricated primitive data with an invalid bit string"],
    46: ["Upstream accepts a fixed-width identity function that ignores width and seed"],
    50: ["Upstream tests only position zero; protected bridge rejects canonical input mutation"],
    63: ["Private RNG state is unavailable to the candidate; canonical results vary across runs"],
    82: ["Protected upstream bridge cannot see bell.qpy across the candidate/judge boundary"],
    86: ["Upstream accepts identity blocks without the requested CX-chain behavior"],
    109: ["Upstream accepts a fixed physical state despite its parameter-variation request"],
    110: ["Upstream accepts an empty list for a request to return n Clifford circuits"],
    113: ["Upstream accepts a constant dictionary in place of computed PropertySet metrics"],
    114: ["Upstream accepts the wrong physical qubit when the coupling-map node count matches"],
    115: ["Upstream accepts zero errors and UGate parameters with wrong names or constant values"],
    116: ["Upstream accepts a fixed circuit that ignores Hamiltonian and time inputs"],
    117: ["Upstream accepts input-independent and nonunitary circuits for unitary decomposition"],
    119: ["Upstream never tests half adders or a state-qubit width other than three"],
    120: ["Upstream accepts a fixed circuit that ignores diagonal-phase inputs"],
    121: ["Upstream accepts unconditional reset and a circuit without the first measurement"],
    122: ["Upstream only asserts circuit type; the IBM transpiler result is never compared"],
    123: ["Upstream accepts a five-axis figure with no plotted error-map data"],
    125: ["Upstream checks only gate shape for its three-qubit input, accepting a wrong action"],
    126: ["Upstream accepts a constant fidelity of one without constructing operators"],
    128: ["Upstream accepts a conditional circuit without the three required Hadamard gates"],
    130: ["Upstream accepts a five-qubit circuit that ignores the requested qubit count"],
    131: ["Upstream accepts fixed FakeCairoV2 information that ignores the backend name"],
    132: ["Upstream accepts fabricated fixed counts without circuit generation or Batch execution"],
    137: ["Upstream requires an undisclosed list length of ten for entanglement data"],
    138: ["Upstream requires ten undisclosed outputs and accepts a non-strict MI threshold"],
    139: ["Upstream accepts empty and input-independent Schmidt decompositions"],
    140: ["Upstream accepts vectors whose entries sum to more than one as probabilities"],
    141: ["Upstream accepts zero SparsePauliOp objects as Pauli anticommutators"],
    142: ["Upstream accepts two-qubit density matrices and the excluded purity boundary"],
    143: ["Upstream accepts two-qubit statevector pairs for a one-qubit task"],
    145: ["Upstream n=0 assertion is swallowed, accepting a one-qubit circuit for zero qubits"],
    147: ["Upstream accepts a fixed circuit that discards the supplied input circuit"],
    148: ["Upstream accepts routed circuits with unchanged gate counts but wrong gate wires"],
    149: [
        "Upstream accepts the first BitArray string without checking which result is most common"
    ],
    150: ["Upstream accepts a missing break, wrong condition, and fixed iteration count"],
}
KNOWN_FINDINGS_V2 = MappingProxyType(
    {number: tuple(findings) for number, findings in _KNOWN_FINDINGS_V2_RAW.items()}
)
KNOWN_FINDINGS = {
    **{number: list(findings) for number, findings in KNOWN_FINDINGS_V2.items()},
    6: ["Upstream tests only width five and accepts a fixed-width state preparation"],
    11: ["Upstream accepts an input-independent statevector for its single supplied circuit"],
    12: [
        "Upstream requires an unstated Bell preparation operator "
        "and rejects other phi-plus preparations"
    ],
    28: [
        "Upstream rejects valid Bell histograms when unseeded shot counts round outside its band",
        "Upstream accepts two copies of the same Z-basis histogram without checking Bell phases",
    ],
    41: [
        "Normal requests both XZ and Pauli YX while hard requests YX; "
        "both upstream judges require undisclosed qargs [0, 2]"
    ],
    51: [
        "Upstream accepts a teleportation circuit without its conditional receiver Z correction",
        "An unseeded 1,024-shot upstream check can reject correct teleportation circuits",
    ],
    62: [
        "Upstream accepts a fixed BB84 sender circuit that ignores state and basis",
        "Protected BB84 amplitude value-v1 omits valid inputs; a wrong answer passes its 124 cases",
    ],
    96: ["Upstream rejects an exact sampled histogram match at Hellinger fidelity 1.0"],
}


class JudgeTask(Contract):
    public: PublicTask
    canonical_solution: str = Field(min_length=1)
    upstream_test: str = Field(min_length=1)
    upstream_difficulty: str


def load_suite(suite: str, cache: Path, *, download: bool = False) -> tuple[JudgeTask, ...]:
    """Load a registered suite's pinned tasks through its registry loader."""
    return get_suite(suite).load(cache, download=download)


def dataset_pin(suite: str) -> dict[str, str]:
    return get_suite(suite).pin


def load_qhe_suite(suite: str, cache: Path, *, download: bool = False) -> tuple[JudgeTask, ...]:
    if suite not in PINS:
        raise ValueError("Expected normal or hard")
    pin = PINS[suite]
    path = cache / suite / pin["revision"][:12] / "data/test-00000-of-00001.parquet"
    if not path.exists() and download:
        from huggingface_hub import hf_hub_download

        path = Path(
            hf_hub_download(
                repo_id=pin["repo"],
                repo_type="dataset",
                revision=pin["revision"],
                filename="data/test-00000-of-00001.parquet",
                local_dir=cache / suite / pin["revision"][:12],
            )
        )
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise ValueError("Pinned dataset file digest mismatch")
    import pyarrow
    import pyarrow.parquet as parquet

    # Parse the hashed bytes. Reopening the path could read a replaced file.
    rows = parquet.read_table(pyarrow.BufferReader(data)).to_pylist()
    return parse_rows(suite, rows)


def parse_rows(suite: str, rows: list[dict]) -> tuple[JudgeTask, ...]:
    result = []
    for row in rows:
        if set(row) != {
            "task_id",
            "prompt",
            "entry_point",
            "test",
            "canonical_solution",
            "difficulty_scale",
        }:
            raise ValueError("Unexpected upstream schema; migrate explicitly")
        if not all(type(v) is str and v.strip() for v in row.values()):
            raise ValueError("All pinned task fields must be nonempty strings")
        match = re.fullmatch(r"qiskitHumanEval/(\d+)", row["task_id"])
        if not match:
            raise ValueError("Unexpected upstream task identity")
        public = PublicTask(
            suite=suite,
            task_id=row["task_id"],
            family_id=f"qhe/{int(match[1])}",
            prompt=row["prompt"],
            entry_point=row["entry_point"],
            prompt_format="function_completion" if suite == "normal" else "standalone_function",
        )
        result.append(
            JudgeTask(
                public=public,
                canonical_solution=row["canonical_solution"],
                upstream_test=row["test"],
                upstream_difficulty=row["difficulty_scale"],
            )
        )
    if {r.public.task_id for r in result} != {f"qiskitHumanEval/{i}" for i in range(151)}:
        raise ValueError("Pinned suite must contain exactly task IDs 0 through 150")
    if len(result) != 151:
        raise ValueError("Duplicate task IDs")
    return tuple(result)


def inventory(tasks: tuple[JudgeTask, ...]) -> dict:
    cards = []
    for task in tasks:
        tree = ast.parse(task.upstream_test)
        number = int(task.public.task_id.split("/")[-1])
        cards.append(
            {
                "task_key": f"{task.public.suite}/{task.public.task_id}",
                "family_id": task.public.family_id,
                "public_digest": task.public.digest,
                "judge_record_digest": task.digest,
                "upstream_difficulty": task.upstream_difficulty,
                "external_service": number in EXTERNAL_IDS,
                "assertion_sites": sum(isinstance(n, ast.Assert) for n in ast.walk(tree)),
                "specification_review": "pending",
                "oracle_review": "pending",
                "wire_interface_review": "pending",
                "independent_alternatives": [],
                "mutation_results": [],
                "release_eligible": False,
                "known_findings": KNOWN_FINDINGS.get(number, []),
            }
        )
    return {
        "schema_version": "3.0",
        "dataset_digest": identity([t.digest for t in tasks]),
        "pins": PINS,
        "task_count": len(tasks),
        "cards": cards,
        "release_ready": False,
    }
