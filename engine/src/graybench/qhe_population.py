"""Pinned QHE populations, independent of the dataset loader."""

from collections.abc import Mapping
from typing import Literal, get_args

QheSuite = Literal["normal", "hard"]
# Qiskit HumanEval suites in pinned order; graybench.suites registers each one.
QHE_SUITES: tuple[str, ...] = get_args(QheSuite)
PINS = {
    "normal": {
        "repo": "Qiskit/qiskit_humaneval",
        "revision": "a0066805f7a15cb48e9d0cface2210056185be6d",
        "sha256": "1fb8d49195a08c023cc93b489b5d2ae0c2118047a5306f6fd374e3b4e95a94e6",
    },
    "hard": {
        "repo": "Qiskit/qiskit_humaneval_hard",
        "revision": "315e167a479d5c546565d7f9f8c63a644c84cb50",
        "sha256": "3809e1faa0d9bd3b2a366f2c25b36084705602d91318f30acffbd7e0b76df8c9",
    },
}
# Exclusions are declared before any judgment. They are shared by both suites.
EXTERNAL_IDS = frozenset({43, 97, 98, 122, 129, 133, 134, 146})
# Canonical key-to-source-digest maps of the exact 143 pinned rows.
OFFLINE_SOURCE_DIGESTS = {
    "normal": "6826d56512c5577d45c8968e253a05b93c24df498ea665c5f64d54c06b924e74",
    "hard": "0db87b1bb93cb6c9f2d6fd41fe9e7315ff1261f668ebaefd15c5ecde1da8f6d5",
}
FULL_SOURCE_DIGESTS = {
    "normal": "6264c4ee059afd8c412c4ea0729639aed67b14c57c60035e863fdf63be92829e",
    "hard": "4aaceb7681255cb6b52bf9c253567baeba9283fd87a5006f438fa84d15116ff7",
}


def full_task_keys(suite: QheSuite) -> tuple[str, ...]:
    return tuple(f"{suite}/qiskitHumanEval/{number}" for number in range(151))


def external_task_keys(suite: QheSuite) -> frozenset[str]:
    return frozenset(f"{suite}/qiskitHumanEval/{number}" for number in EXTERNAL_IDS)


def offline_task_keys(suite: QheSuite) -> tuple[str, ...]:
    return tuple(f"{suite}/qiskitHumanEval/{n}" for n in range(151) if n not in EXTERNAL_IDS)


def select_offline_conditions(conditions, suite: QheSuite):
    """Scope a complete two-suite map while leaving other maps for strict validation."""
    shared = set(offline_task_keys("normal")) | set(offline_task_keys("hard"))
    if conditions.keys() == shared:
        return {key: conditions[key] for key in offline_task_keys(suite)}
    return conditions


def offline_exclusions(suite: QheSuite) -> dict[str, str]:
    return {f"{suite}/qiskitHumanEval/{n}": "external_service" for n in sorted(EXTERNAL_IDS)}


def describe_offline_population(suite: QheSuite) -> dict:
    return {
        "suite": suite,
        "population": "offline_143",
        "dataset_pin": dict(PINS[suite]),
        "offline_task_count": len(offline_task_keys(suite)),
        "offline_source_digest": OFFLINE_SOURCE_DIGESTS[suite],
        "excluded": offline_exclusions(suite),
    }


def extended_score(suite: QheSuite, repeats: int, passes: Mapping[str, int] | None) -> dict:
    groups = {
        "offline_143": offline_task_keys(suite),
        "revised_8": external_task_keys(suite),
    }
    report = {"suite": suite}
    for name, keys in groups.items():
        sample_count = len(keys) * repeats
        passed = sum(passes.get(key, 0) for key in keys) if passes is not None else None
        report[name] = {
            "tasks": len(keys),
            "planned_samples": sample_count,
            "passes": passed,
            "pass_at_1": passed / sample_count if passed is not None else None,
        }
    return report
