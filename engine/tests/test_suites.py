import pytest
from pydantic import ValidationError

from graybench import datasets, suites
from graybench.contracts import PublicTask
from graybench.qhe_population import (
    EXTERNAL_IDS,
    FULL_SOURCE_DIGESTS,
    OFFLINE_SOURCE_DIGESTS,
    PINS,
    QHE_SUITES,
    full_task_keys,
    offline_task_keys,
)
from graybench.suites import (
    CUSTOM_POPULATION,
    Population,
    SuiteSpec,
    get_suite,
    population_names,
    register_suite,
    require_suite_population,
    suite_names,
)

LOADED = []


def fixture_loader(suite, cache, *, download=False):
    LOADED.append((suite, cache, download))
    return ("task",)


def fixture_spec(name="fixture", **changes):
    values = {
        "name": name,
        "benchmark": "fixture-bench",
        "title": "Fixture",
        "pin_source": lambda: {"repo": "fixture/repo", "revision": "r" * 40, "sha256": "0" * 64},
        "loader": "test_suites:fixture_loader",
        "task_keys": lambda: (f"{name}/a", f"{name}/b"),
        "populations": {"all_2": Population("all_2", lambda: (f"{name}/a", f"{name}/b"))},
        "tracks": frozenset({"native"}),
        "prompt_format": "standalone_function",
    }
    return SuiteSpec(**(values | changes))


@pytest.fixture
def registered(monkeypatch):
    spec = fixture_spec()
    monkeypatch.setitem(suites._REGISTRY, spec.name, spec)
    return spec


def test_qhe_suites_are_registered_with_their_pins_and_populations():
    assert suite_names() == QHE_SUITES == ("normal", "hard")
    assert suite_names(benchmark="qhe") == QHE_SUITES
    for track in ("campaign", "native", "protected"):
        assert suite_names(track=track) == QHE_SUITES
    for name in QHE_SUITES:
        spec = get_suite(name)
        assert spec.pin == PINS[name]
        assert spec.task_keys() == full_task_keys(name)
        assert spec.population("offline_143").task_keys() == offline_task_keys(name)
        assert spec.population("offline_143").source_digest == OFFLINE_SOURCE_DIGESTS[name]
        assert spec.population("extended_151").source_digest == FULL_SOURCE_DIGESTS[name]
        assert spec.extras["external_ids"] == EXTERNAL_IDS
    assert get_suite("normal").prompt_format == "function_completion"
    assert get_suite("hard").prompt_format == "standalone_function"
    assert population_names() == (CUSTOM_POPULATION, "extended_151", "offline_143")


def test_pin_reads_the_owning_module(monkeypatch):
    replacement = {"repo": "other/repo", "revision": "b" * 40, "sha256": "c" * 64}
    monkeypatch.setitem(PINS, "normal", replacement)
    assert get_suite("normal").pin == replacement
    assert datasets.dataset_pin("normal") == replacement


def test_unknown_names_are_rejected():
    with pytest.raises(ValueError, match="Unknown suite 'katas'"):
        get_suite("katas")
    with pytest.raises(ValueError, match="Unknown track"):
        suite_names(track="other")
    with pytest.raises(ValueError, match="has no population 'katas_350'"):
        require_suite_population("normal", "katas_350")
    require_suite_population("normal", CUSTOM_POPULATION)
    with pytest.raises(ValidationError, match="Unknown suite"):
        PublicTask(
            suite="katas",
            task_id="x",
            family_id="x",
            prompt="x",
            entry_point="x",
            prompt_format="standalone_function",
        )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "both"}, "Invalid suite name"),
        ({"name": "a/b"}, "Invalid suite name"),
        ({"pin_source": lambda: {"repo": "x"}}, "complete dataset pin"),
        ({"tracks": frozenset({"other"})}, "unknown tracks"),
        ({"tracks": frozenset()}, "unknown tracks"),
        ({"loader": "no_colon"}, "module:function"),
        (
            {"populations": {CUSTOM_POPULATION: Population(CUSTOM_POPULATION, tuple)}},
            "implicit",
        ),
    ],
)
def test_invalid_specs_are_rejected(changes, message):
    with pytest.raises(ValueError, match=message):
        fixture_spec(**changes)


def test_duplicate_registration_is_rejected():
    with pytest.raises(ValueError, match="already registered"):
        register_suite(fixture_spec(name="normal"))


def test_a_registered_suite_is_accepted_everywhere_that_reads_the_registry(registered, tmp_path):
    assert suite_names(track="native") == (*QHE_SUITES, "fixture")
    assert suite_names(track="protected") == QHE_SUITES
    assert suite_names(benchmark="qhe") == QHE_SUITES
    assert "all_2" in population_names()
    task = PublicTask(
        suite="fixture",
        task_id="a",
        family_id="fixture/a",
        prompt="Write a.",
        entry_point="a",
        prompt_format="standalone_function",
    )
    assert task.suite == "fixture"
    LOADED.clear()
    assert datasets.load_suite("fixture", tmp_path, download=True) == ("task",)
    assert LOADED == [("fixture", tmp_path, True)]
    assert datasets.dataset_pin("fixture")["repo"] == "fixture/repo"
