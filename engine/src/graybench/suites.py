"""Registry of pinned task suites.

Each suite declares its dataset pin, loader, task keys, named populations and the
tracks that can run it. Contracts, planners and the command line read suite names
from here, so a new benchmark adds one registry entry instead of editing literals
across the engine.

The registry holds host-side metadata only. Judge-side modules keep their own
checks, because judge identities hash those files.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from types import MappingProxyType
from typing import Annotated

from pydantic import AfterValidator

from graybench import qhe_population

TRACKS = frozenset({"campaign", "native", "protected"})
# Development cohorts may schedule any subset of a registered suite.
CUSTOM_POPULATION = "custom_development"


@dataclass(frozen=True)
class Population:
    """A named, frozen task subset of one suite."""

    name: str
    task_keys: Callable[[], tuple[str, ...]]
    # identity() of the key-to-digest map of the retained pinned rows, when frozen.
    source_digest: str | None = None


@dataclass(frozen=True)
class SuiteSpec:
    name: str
    benchmark: str
    title: str
    # Returns the active pin. A callable lets the owning module stay the single source.
    pin_source: Callable[[], Mapping[str, str]]
    # "module:function" taking (suite, cache, download=...) and returning JudgeTasks.
    loader: str
    task_keys: Callable[[], tuple[str, ...]]
    populations: Mapping[str, Population]
    tracks: frozenset[str]
    prompt_format: str
    extras: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name or "/" in self.name or self.name == "both":
            raise ValueError(f"Invalid suite name {self.name!r}")
        self.pin  # noqa: B018 - validate the pin at registration
        if not self.tracks or not self.tracks <= TRACKS:
            raise ValueError(f"Suite {self.name!r} declares unknown tracks")
        if ":" not in self.loader:
            raise ValueError(f"Suite {self.name!r} loader must be 'module:function'")
        if CUSTOM_POPULATION in self.populations:
            raise ValueError(f"{CUSTOM_POPULATION} is implicit for every suite")
        object.__setattr__(self, "populations", MappingProxyType(dict(self.populations)))
        object.__setattr__(self, "extras", MappingProxyType(dict(self.extras)))

    @property
    def pin(self) -> dict[str, str]:
        pin = dict(self.pin_source())
        if set(pin) != {"repo", "revision", "sha256"} or not all(pin.values()):
            raise ValueError(f"Suite {self.name!r} needs a complete dataset pin")
        return pin

    def load(self, cache: Path, *, download: bool = False) -> tuple:
        module, function = self.loader.split(":", 1)
        return getattr(import_module(module), function)(self.name, cache, download=download)

    def population(self, name: str) -> Population:
        try:
            return self.populations[name]
        except KeyError:
            known = ", ".join(sorted(self.populations)) or "none"
            raise ValueError(
                f"Suite {self.name!r} has no population {name!r} (declared: {known})"
            ) from None

    def key_set(self) -> frozenset[str]:
        return frozenset(self.task_keys())


_REGISTRY: dict[str, SuiteSpec] = {}


def register_suite(spec: SuiteSpec) -> SuiteSpec:
    if spec.name in _REGISTRY:
        raise ValueError(f"Suite {spec.name!r} is already registered")
    _REGISTRY[spec.name] = spec
    return spec


def get_suite(name: str) -> SuiteSpec:
    try:
        return _REGISTRY[name]
    except (KeyError, TypeError):
        raise ValueError(
            f"Unknown suite {name!r}; expected one of {', '.join(_REGISTRY)}"
        ) from None


def suite_names(*, track: str | None = None, benchmark: str | None = None) -> tuple[str, ...]:
    if track is not None and track not in TRACKS:
        raise ValueError(f"Unknown track {track!r}")
    return tuple(
        name
        for name, spec in _REGISTRY.items()
        if (track is None or track in spec.tracks)
        and (benchmark is None or spec.benchmark == benchmark)
    )


def population_names() -> tuple[str, ...]:
    names = {CUSTOM_POPULATION}
    for spec in _REGISTRY.values():
        names.update(spec.populations)
    return tuple(sorted(names))


def require_registered_suite(value: str) -> str:
    get_suite(value)
    return value


def require_registered_population(value: str) -> str:
    if value not in population_names():
        raise ValueError(f"Unknown population {value!r}")
    return value


def require_suite_population(suite: str, population: str) -> None:
    if population != CUSTOM_POPULATION:
        get_suite(suite).population(population)


SuiteName = Annotated[str, AfterValidator(require_registered_suite)]
PopulationName = Annotated[str, AfterValidator(require_registered_population)]


def _qhe(name: str, title: str, prompt_format: str) -> SuiteSpec:
    return SuiteSpec(
        name=name,
        benchmark="qhe",
        title=title,
        pin_source=lambda: qhe_population.PINS[name],
        loader="graybench.datasets:load_qhe_suite",
        task_keys=lambda: qhe_population.full_task_keys(name),
        populations={
            "offline_143": Population(
                "offline_143",
                lambda: qhe_population.offline_task_keys(name),
                qhe_population.OFFLINE_SOURCE_DIGESTS[name],
            ),
            "extended_151": Population(
                "extended_151",
                lambda: qhe_population.full_task_keys(name),
                qhe_population.FULL_SOURCE_DIGESTS[name],
            ),
        },
        tracks=TRACKS,
        prompt_format=prompt_format,
        extras={"external_ids": qhe_population.EXTERNAL_IDS},
    )


register_suite(_qhe("normal", "Qiskit HumanEval", "function_completion"))
register_suite(_qhe("hard", "Qiskit HumanEval Hard", "standalone_function"))
