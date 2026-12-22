import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_campaign_judgment_binding import captured

from graybench.comparison import compare_runs, family_bootstrap, make_plan, validate_plan
from graybench.contracts import Generation, ModelSpec, Setting
from graybench.datasets import JudgeTask
from graybench.evaluation_campaign import cohort_identities
from graybench.identity import identity
from graybench.ledger import Ledger, StateError
from graybench.providers import Gemini, Ollama, adapter, messages
from graybench.upstream import UpstreamJudge

PINNED_CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")


def test_paired_bootstrap_preserves_unequal_family_task_weights_and_sign():
    rows = [
        {"family": "a", "samples": 2, "left_passes": 2, "right_passes": 0},
        {"family": "b", "samples": 1, "left_passes": 0, "right_passes": 1},
    ]
    result = family_bootstrap(rows, seed=23, resamples=10000, confidence=0.95)
    assert result["left_minus_right"] == pytest.approx(1 / 3)
    # The exact two-family resampling distribution has support {-1, 1/3, 1}.
    assert result["interval"] == [-1, 1]
    assert family_bootstrap(rows[::-1], seed=23, resamples=10000, confidence=0.95) == result
    reverse = [
        {**r, "left_passes": r["right_passes"], "right_passes": r["left_passes"]} for r in rows
    ]
    swapped = family_bootstrap(reverse, seed=23, resamples=10000, confidence=0.95)
    assert swapped["left_minus_right"] == pytest.approx(-result["left_minus_right"])
    assert swapped["interval"] == [-result["interval"][1], -result["interval"][0]]


def test_bootstrap_report_is_stable_across_interpreter_build_labels(monkeypatch):
    rows = [
        {"family": "a", "samples": 2, "left_passes": 2, "right_passes": 0},
        {"family": "b", "samples": 1, "left_passes": 0, "right_passes": 1},
    ]
    options = {"seed": 23, "resamples": 1000, "confidence": 0.95}
    version = sys.version.split()[0]
    baseline = family_bootstrap(rows, **options)
    monkeypatch.setattr(sys, "version", f"{version} (main, Jan 01 2026, 12:00:00) [GCC 13.3.0]")
    assert family_bootstrap(rows, **options) == baseline
    assert baseline["python"] == version


@pytest.mark.parametrize(
    "count,reason", [(1, "fewer_than_two_families"), (3, "no_empirical_between_family_variation")]
)
def test_degenerate_bootstrap_does_not_claim_zero_uncertainty(count, reason):
    rows = [
        {"family": str(i), "samples": 2, "left_passes": 2, "right_passes": 0} for i in range(count)
    ]
    result = family_bootstrap(rows, seed=0, resamples=1000, confidence=0.95)
    assert result["left_minus_right"] == 1
    assert result["interval"] is None
    assert result["interval_unavailable_reason"] == reason


def test_historical_comparison_plan_identity_remains_readable():
    from graybench.comparison import ComparisonPlan

    fixture = (
        Path(__file__).resolve().parents[2]
        / "docs/reliability-evidence/evaluation-recipe-demo.json"
    )
    record = json.loads(fixture.read_text(encoding="utf-8"))["comparisons"][0]
    restored = ComparisonPlan.model_validate_json(json.dumps(record["plan"]))
    assert identity(record["plan"]) == record["report"]["plan_digest"]
    assert restored.left.model.discovery_policy == "required"
    assert restored.right.model.discovery_policy == "required"


def setup(protocol, task):
    tasks = tuple(
        JudgeTask(
            public=task.model_copy(
                update={"task_id": f"qiskitHumanEval/{i}", "family_id": f"family/{i // 2}"}
            ),
            canonical_solution="return x+1",
            upstream_test="def check(candidate):\n    assert candidate(1)==2",
            upstream_difficulty="fixture",
        )
        for i in range(3)
    )
    keys = {f"{t.public.suite}/{t.public.task_id}": t for t in tasks}
    models = [protocol.model, protocol.model.model_copy(update={"model": "other-model"})]
    protocols = [
        protocol.model_copy(
            update={
                "model": model,
                "task_keys": tuple(keys),
                "dataset_digest": identity({key: t.digest for key, t in keys.items()}),
                "request_digests": {
                    key: Ollama().prepare(model, t.public, None).digest for key, t in keys.items()
                },
            }
        )
        for model in models
    ]
    plan = make_plan(
        *protocols,
        tasks,
        seed=123,
        resamples=1000,
        configuration_comparison="Synthetic adapter fixtures; not real model evidence",
    )
    return plan, tasks


def configured_protocol(protocol, model, tasks, *, system=None):
    provider = adapter(model.adapter)
    return protocol.model_copy(
        update={
            "model": model,
            "system_prompt": system,
            "request_digests": {
                f"{t.public.suite}/{t.public.task_id}": provider.prepare(
                    model, t.public, system
                ).digest
                for t in tasks
            },
        }
    )


def test_paired_audit_discloses_different_requested_caps(protocol, task):
    old, tasks = setup(protocol, task)
    model = ModelSpec(
        adapter="openai-chat",
        model="left-fixture",
        base_url="http://localhost:8000",
        settings=(
            Setting(
                name="max_completion_tokens", value=256, support="documented", evidence="fixture"
            ),
            Setting(name="temperature", value=0, support="documented", evidence="fixture"),
        ),
    )
    second = model.model_copy(
        update={
            "model": "right-fixture",
            "settings": (model.settings[0].model_copy(update={"value": 512}), model.settings[1]),
        }
    )
    left, right = [
        configured_protocol(p, m, tasks)
        for p, m in zip((old.left, old.right), (model, second), strict=True)
    ]
    plan = make_plan(left, right, tasks, seed=1, configuration_comparison="Fixture budgets")
    audit = plan.request_audit
    assert audit.controls_comparison == "different_requested_values"
    assert audit.differing_fields == ("max_completion_tokens",)
    assert audit.left.output_token_fields == {"max_completion_tokens": 256}
    assert audit.right.output_token_fields == {"max_completion_tokens": 512}
    assert audit.left.public_input == audit.right.public_input == "verified"
    assert audit.left.generation_paths == ("/chat/completions",)


def test_paired_audit_checks_gemini_and_responses_envelopes(protocol, task):
    old, tasks = setup(protocol, task)
    cap = Setting(name="max_output_tokens", value=256, support="documented", evidence="fixture")
    left = ModelSpec(
        adapter="openai-responses",
        model="responses-fixture",
        base_url="http://localhost:8000",
        settings=(cap,),
    )
    right = ModelSpec(
        adapter="gemini",
        model="gemini-fixture",
        base_url="http://localhost:8000",
        settings=(cap.model_copy(update={"name": "maxOutputTokens"}),),
    )
    one, two = (
        configured_protocol(p, m, tasks, system="Return the requested solution.")
        for p, m in zip((old.left, old.right), (left, right), strict=True)
    )
    plan = make_plan(one, two, tasks, seed=1, configuration_comparison="Fixture endpoints")
    audit = plan.request_audit
    assert audit.controls_comparison == "different_adapter_controls"
    assert audit.left.public_input == audit.right.public_input == "verified"
    assert audit.left.output_token_fields == {"max_output_tokens": 256}
    assert audit.right.output_token_fields == {"maxOutputTokens": 256}


def test_paired_audit_distinguishes_ollama_chat_and_raw_completion(protocol, task):
    old, tasks = setup(protocol, task)
    settings = (Setting(name="num_predict", value=128, support="documented", evidence="fixture"),)
    left = ModelSpec(
        adapter="ollama", model="fixture", base_url="http://localhost", settings=settings
    )
    right = left.model_copy(update={"adapter": "ollama-completion"})
    one, two = (
        configured_protocol(original, model, tasks)
        for original, model in zip((old.left, old.right), (left, right), strict=True)
    )
    audit = make_plan(
        one, two, tasks, seed=1, configuration_comparison="Chat and raw"
    ).request_audit
    assert audit.left.public_input == audit.right.public_input == "verified"
    assert audit.left.generation_paths == ("/api/chat",)
    assert audit.right.generation_paths == ("/api/generate",)
    assert audit.right.output_token_fields == {"num_predict": 128}
    assert audit.controls_comparison == "different_adapter_controls"


@pytest.mark.parametrize("kind", ["tool", "header"])
def test_comparison_rejects_extra_assistance_even_when_request_hashes_match(
    protocol, task, monkeypatch, kind
):
    old, tasks = setup(protocol, task)
    original = Ollama.prepare

    def add_assistance(self, model, public, system):
        request = original(self, model, public, system)
        if kind == "tool":
            return request.model_copy(
                update={"body": {**request.body, "tools": [{"type": "search"}]}}
            )
        return request.model_copy(
            update={"public_headers": {**request.public_headers, "x-use-helper": "1"}}
        )

    monkeypatch.setattr(Ollama, "prepare", add_assistance)
    left, right = [
        configured_protocol(current, current.model, tasks) for current in (old.left, old.right)
    ]
    with pytest.raises(StateError, match="Built-in request differs from its declared envelope"):
        make_plan(left, right, tasks, seed=1, configuration_comparison="Fixture assistance")


def test_comparison_checks_public_prompts_independently_of_the_adapter(protocol, task, monkeypatch):
    old, tasks = setup(protocol, task)

    def append_hint(public, system):
        return [*messages(public, system), {"role": "assistant", "content": "An extra hint"}]

    monkeypatch.setattr("graybench.providers.messages", append_hint)
    monkeypatch.setattr("graybench.comparison_requests.messages", append_hint, raising=False)
    left, right = [
        configured_protocol(current, current.model, tasks) for current in (old.left, old.right)
    ]
    with pytest.raises(StateError, match="Built-in request differs from its declared envelope"):
        make_plan(left, right, tasks, seed=1, configuration_comparison="Fixture assistance")


def test_custom_adapter_is_unmapped_and_keeps_private_route_out_of_the_audit(
    protocol, task, monkeypatch
):
    old, tasks = setup(protocol, task)
    model = old.right.model.model_copy(update={"adapter": "custom-fixture"})

    def prepare(spec, public, system):
        original = Ollama().prepare(spec.model_copy(update={"adapter": "ollama"}), public, system)
        return original.model_copy(
            update={"adapter": spec.adapter, "path": "/custom/private-route-fixture"}
        )

    monkeypatch.setattr(
        "graybench.comparison_requests.adapter",
        lambda name: SimpleNamespace(prepare=prepare) if name == model.adapter else adapter(name),
    )
    right = old.right.model_copy(
        update={
            "model": model,
            "request_digests": {
                f"{t.public.suite}/{t.public.task_id}": prepare(model, t.public, None).digest
                for t in tasks
            },
        }
    )
    plan = make_plan(old.left, right, tasks, seed=1, configuration_comparison="Plugin fixture")
    assert plan.request_audit.controls_comparison == "unmapped_adapter"
    assert plan.request_audit.right.public_input == "unmapped"
    assert plan.request_audit.right.generation_paths == ()
    assert "private-route-fixture" not in plan.model_dump_json()


def test_comparison_rejects_in_place_mutation_of_a_nested_control(protocol, task, monkeypatch):
    old, tasks = setup(protocol, task)
    control = Setting(
        name="thinkingConfig",
        value={"thinkingBudget": 100},
        support="documented",
        evidence="fixture",
    )
    model = ModelSpec(
        adapter="gemini",
        model="gemini-fixture",
        base_url="http://localhost:8000",
        settings=(control,),
    )
    alternate = model.model_copy(
        update={"settings": (control.model_copy(update={"value": {"thinkingBudget": 200}}),)}
    )
    right = configured_protocol(old.right, alternate, tasks).model_copy(update={"model": model})
    original = Gemini.prepare

    def change_value(self, spec, public, system):
        spec.settings[0].value["thinkingBudget"] = 200
        return original(self, spec, public, system)

    monkeypatch.setattr(Gemini, "prepare", change_value)
    with pytest.raises(StateError, match="Built-in request differs from its declared envelope"):
        make_plan(old.left, right, tasks, seed=1, configuration_comparison="Nested control fixture")
    assert model.settings[0].value == {"thinkingBudget": 100}


def fill(ledger, protocol, tasks, outcomes):
    run = ledger.create_run(protocol)
    keyed = {f"{t.public.suite}/{t.public.task_id}": t for t in tasks}
    for sample, outcome in zip(ledger.samples(run), outcomes, strict=True):
        attempt = ledger.begin_attempt(
            sample["id"], Ollama().prepare(protocol.model, keyed[sample["task_key"]].public, None)
        )
        ledger.finish_attempt(
            attempt,
            "returned",
            {},
            200,
            Generation(
                text="fixture",
                returned_model=protocol.model.model,
                response_id=None,
                finish_reason="stop",
                usage={},
            ),
        )
        evidence = {}
        if protocol.judgment_evidence_policy is not None:
            # Synthetic trusted messages for analysis tests, not observed executions.
            judge = UpstreamJudge(image="sha256:" + protocol.runtime_digest)
            task = keyed[sample["task_key"]]
            evidence = {
                "cohort": cohort_identities(tasks, judge),
                "generation_digest": ledger.db.execute(
                    "SELECT content FROM generations WHERE sample_id=?", (sample["id"],)
                ).fetchone()[0],
                "task_judge_digest": identity(judge.configuration(task)[1]),
                "judgment": captured(judge, task, outcome, completion="fixture"),
            }
        ledger.judge(sample["id"], protocol.judge_digest, outcome, evidence)
    return run


def test_comparison_uses_verified_cohorts_and_retains_families(tmp_path, protocol, task):
    plan, tasks = setup(protocol, task)
    left, right = Ledger(tmp_path / "left.sqlite"), Ledger(tmp_path / "right.sqlite")
    try:
        a = fill(left, plan.left, tasks, ["pass", "pass", "fail"])
        b = fill(right, plan.right, tasks, ["fail", "fail", "pass"])
        report = compare_runs(plan, left, a, right, b, tasks=tasks)
        assert report["status"] == "development_only"
        assert report["comparison"]["family_count"] == 2
        assert report["comparison"]["left_minus_right"] == pytest.approx(1 / 3)
        assert len(report["families"][0]["tasks"]) == 2
        assert report["publication_eligible"] is False
        changed = plan.model_copy(update={"families": {key: key for key in plan.families}})
        with pytest.raises(StateError, match="family mapping"):
            compare_runs(changed, left, a, right, b, tasks=tasks)
        forged = plan.request_audit.model_copy(update={"differing_fields": ("temperature",)})
        changed = plan.model_copy(update={"request_audit": forged})
        with pytest.raises(StateError, match="request audit differs"):
            compare_runs(changed, left, a, right, b, tasks=tasks)
    finally:
        left.close()
        right.close()


def test_unsupported_sample_blocks_the_whole_comparison(tmp_path, protocol, task):
    plan, tasks = setup(protocol, task)
    left, right = Ledger(tmp_path / "left.sqlite"), Ledger(tmp_path / "right.sqlite")
    try:
        a = fill(left, plan.left, tasks, ["pass", "unsupported", "fail"])
        b = fill(right, plan.right, tasks, ["fail", "fail", "pass"])
        report = compare_runs(plan, left, a, right, b, tasks=tasks)
        assert report["status"] == "unscored"
        assert report["comparison"] is None
    finally:
        left.close()
        right.close()


@pytest.mark.parametrize(
    "field,value",
    [
        ("runtime_digest", "f" * 64),
        ("system_prompt", "extra help"),
        ("repeats", 2),
        ("schema_version", "3.2"),
    ],
)
def test_incompatible_protocols_cannot_be_compared(protocol, task, field, value):
    plan, _ = setup(protocol, task)
    changed = plan.model_copy(update={"right": plan.right.model_copy(update={field: value})})
    with pytest.raises(StateError, match=field):
        validate_plan(changed)


def test_native_plan_binds_single_suite_and_exception_policy(tmp_path, monkeypatch):
    from test_native_campaign import native_setup
    from test_native_cohort import cache as synthetic_cache

    cache = synthetic_cache.__wrapped__(tmp_path, monkeypatch)
    left = native_setup(cache)
    right = native_setup(cache)
    plan = make_plan(
        left.protocol,
        right.protocol,
        left.tasks(cache),
        seed=5,
        resamples=1000,
        configuration_comparison="Same synthetic model and condition",
    )
    assert plan.left.track == "qhe-pinned-native-v1"
    assert set(plan.families) == set(left.protocol.task_keys)
    changed = plan.model_copy(
        update={
            "right": plan.right.model_copy(
                update={"native_exception_policy": "test_exception_is_failure_v1"}
            )
        }
    )
    with pytest.raises(StateError, match="native_exception_policy"):
        validate_plan(changed)


@pytest.mark.skipif(not PINNED_CACHE, reason="Pinned source cache required")
def test_protected_plan_binds_revised_and_source_task_digests():
    from test_protected_campaign import two_task_setup

    from graybench.protected_campaign import build_protected_setup

    left = two_task_setup()
    right = build_protected_setup(
        "right",
        left.protocol.model.model_copy(update={"model": "other-model"}),
        left.cohort,
        left.tasks,
        cache=Path(PINNED_CACHE),
    )
    plan = make_plan(
        left.protocol,
        right.protocol,
        left.tasks,
        seed=5,
        resamples=1000,
        configuration_comparison="Different synthetic model names",
    )
    assert plan.left.track == "graybench-protected-semantic-v1"
    assert set(plan.families) == set(left.cohort.task_keys)
    assert plan.digest == type(plan).model_validate_json(plan.model_dump_json()).digest
    forged_contract = left.tasks[0].contract.model_copy(update={"source_task_digest": "f" * 64})
    forged = left.tasks[0].model_copy(update={"contract": forged_contract})
    with pytest.raises(StateError, match="dataset identity"):
        make_plan(
            left.protocol,
            right.protocol,
            (forged, *left.tasks[1:]),
            seed=5,
            resamples=1000,
            configuration_comparison="Forged ancestry must fail",
        )
    mixed = plan.model_copy(update={"right": plan.right.model_copy(update={"track": "upstream"})})
    with pytest.raises(StateError, match="track"):
        validate_plan(mixed)


def test_cli_freezes_plan_and_writes_comparison_without_overwriting(
    tmp_path, protocol, task, monkeypatch, capsys
):
    from graybench import cli
    from graybench.campaign_setup import build_setup
    from graybench.comparison import ComparisonPlan
    from graybench.identity import canonical
    from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle

    _, tasks = setup(protocol, task)

    def selected(suite, *_args, **_kwargs):
        return tasks if suite == "hard" else ()

    monkeypatch.setattr("graybench.campaign_setup.load_suite", selected)
    monkeypatch.setattr("graybench.cli.analysis.load_suite", selected)
    image = "sha256:" + "a" * 64
    a = build_setup("left", protocol.model, tasks, image)
    b = build_setup("right", protocol.model.model_copy(update={"model": "other"}), tasks, image)
    left_setup, right_setup, plan_file, output = (
        tmp_path / name for name in ("left.json", "right.json", "plan.json", "report.json")
    )
    left_setup.write_bytes(canonical(a.model_dump(mode="json")))
    right_setup.write_bytes(canonical(b.model_dump(mode="json")))
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            str(left_setup),
            str(right_setup),
            str(tmp_path),
            str(plan_file),
            "--seed",
            "5",
            "--resamples",
            "1000",
            "--configuration-comparison",
            "Synthetic fixtures only",
        ],
    )
    cli.main()
    printed = json.loads(capsys.readouterr().out)
    plan = ComparisonPlan.model_validate_json(plan_file.read_bytes())
    assert printed["request_audit"] == plan.request_audit.model_dump(mode="json")
    left_path, right_path = tmp_path / "left.sqlite", tmp_path / "right.sqlite"
    left, right = Ledger(left_path), Ledger(right_path)
    try:
        left_run = fill(left, plan.left, tasks, ["pass", "fail", "pass"])
        right_run = fill(right, plan.right, tasks, ["fail", "pass", "fail"])
    finally:
        left.close()
        right.close()
    left_bundle, right_bundle = tmp_path / "left-bundle", tmp_path / "right-bundle"
    left_export = export_ledger_bundle(left_path, left_bundle)
    right_export = export_ledger_bundle(right_path, right_bundle)
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "compare",
            str(plan_file),
            str(left_bundle / "ledger.sqlite"),
            left_run,
            str(right_bundle / "ledger.sqlite"),
            right_run,
            str(tmp_path),
            str(output),
        ],
    )
    cli.main()
    original = output.read_bytes()
    assert b'"status":"development_only"' in original
    with pytest.raises(FileExistsError):
        cli.main()
    assert output.read_bytes() == original
    verify_ledger_bundle(left_bundle, expected_manifest_digest=left_export["manifest_sha256"])
    verify_ledger_bundle(right_bundle, expected_manifest_digest=right_export["manifest_sha256"])
    capsys.readouterr()


def _exercise_track_cli(left_setup, right_setup, cache, tmp_path, monkeypatch, capsys):
    from graybench import cli
    from graybench.campaign_setup import execution_context
    from graybench.comparison import ComparisonPlan
    from graybench.identity import canonical

    left_path, right_path, plan_path, report_path = (
        tmp_path / name for name in ("left.json", "right.json", "plan.json", "report.json")
    )
    left_path.write_bytes(canonical(left_setup.model_dump(mode="json")))
    right_path.write_bytes(canonical(right_setup.model_dump(mode="json")))
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            str(left_path),
            str(right_path),
            str(cache),
            str(plan_path),
            "--seed",
            "5",
            "--resamples",
            "1000",
            "--configuration-comparison",
            "Synthetic local setups; no provider equivalence claim",
        ],
    )
    cli.main()
    plan = ComparisonPlan.model_validate_json(plan_path.read_bytes())
    assert plan.left.track == left_setup.protocol.track
    assert plan.right.track == right_setup.protocol.track
    capsys.readouterr()
    left_ledger_path, right_ledger_path = (
        tmp_path / name for name in ("left.sqlite", "right.sqlite")
    )
    books = (Ledger(left_ledger_path), Ledger(right_ledger_path))
    try:
        left_run = books[0].create_run(left_setup.protocol, execution_context(left_setup))
        right_run = books[1].create_run(right_setup.protocol, execution_context(right_setup))
    finally:
        for book in books:
            book.close()
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "compare",
            str(plan_path),
            str(left_ledger_path),
            left_run,
            str(right_ledger_path),
            right_run,
            str(cache),
            str(report_path),
        ],
    )
    cli.main()
    report = __import__("json").loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "unscored"
    assert report["comparison"] is None
    assert report["publication_eligible"] is False
    original = report_path.read_bytes()
    with pytest.raises(FileExistsError):
        cli.main()
    assert report_path.read_bytes() == original
    capsys.readouterr()


def test_native_cli_comparison_uses_frozen_setup(tmp_path, monkeypatch, capsys):
    from test_native_campaign import native_setup
    from test_native_cohort import cache as synthetic_cache

    cache = synthetic_cache.__wrapped__(tmp_path / "cache", monkeypatch)
    left = native_setup(cache)
    right = native_setup(cache)
    _exercise_track_cli(left, right, cache, tmp_path, monkeypatch, capsys)


@pytest.mark.skipif(not PINNED_CACHE, reason="Pinned source cache required")
def test_protected_cli_comparison_uses_frozen_setup(tmp_path, monkeypatch, capsys):
    from test_protected_campaign import two_task_setup

    left = two_task_setup()
    right = two_task_setup()
    _exercise_track_cli(left, right, Path(PINNED_CACHE), tmp_path, monkeypatch, capsys)


def test_comparison_cli_rejects_mixed_setup_kinds(tmp_path, monkeypatch):
    from test_native_campaign import native_setup
    from test_native_cohort import IMAGE
    from test_native_cohort import cache as synthetic_cache

    from graybench import cli
    from graybench.campaign_setup import build_setup
    from graybench.identity import canonical

    cache = synthetic_cache.__wrapped__(tmp_path / "cache", monkeypatch)
    native = native_setup(cache)
    historical = build_setup("historical", native.protocol.model, native.tasks(cache), IMAGE)
    left, right, output = (tmp_path / name for name in ("left.json", "right.json", "plan.json"))
    left.write_bytes(canonical(native.model_dump(mode="json")))
    right.write_bytes(canonical(historical.model_dump(mode="json")))
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            str(left),
            str(right),
            str(cache),
            str(output),
            "--seed",
            "5",
            "--configuration-comparison",
            "Must reject mixed tracks",
        ],
    )
    with pytest.raises(StateError, match="track"):
        cli.main()
    assert not output.exists()


def test_native_compare_rejects_altered_stored_context(tmp_path, monkeypatch, capsys):
    from test_native_campaign import native_setup
    from test_native_cohort import cache as synthetic_cache

    from graybench import cli
    from graybench.campaign_setup import execution_context
    from graybench.identity import canonical

    cache = synthetic_cache.__wrapped__(tmp_path / "cache", monkeypatch)
    frozen = native_setup(cache)
    setup_paths = [tmp_path / name for name in ("left.json", "right.json")]
    for path in setup_paths:
        path.write_bytes(canonical(frozen.model_dump(mode="json")))
    plan_path = tmp_path / "plan.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            *(str(path) for path in setup_paths),
            str(cache),
            str(plan_path),
            "--seed",
            "5",
            "--configuration-comparison",
            "Synthetic local setup",
        ],
    )
    cli.main()
    capsys.readouterr()
    books = [Ledger(tmp_path / name) for name in ("left.sqlite", "right.sqlite")]
    try:
        changed = execution_context(frozen)
        changed["setup"]["cohort"]["label"] = "altered after plan"
        with monkeypatch.context() as earlier_engine:
            # A previously written ledger can contain a context accepted before binding.
            earlier_engine.setattr("graybench.ledger.verified_native_cohort", lambda *_: None)
            altered_run = books[0].create_run(frozen.protocol, changed)
        with pytest.raises(StateError, match="Native protocol and cohort identities differ"):
            books[0].verify()
        runs = (
            altered_run,
            books[1].create_run(frozen.protocol, execution_context(frozen)),
        )
    finally:
        for book in books:
            book.close()
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "compare",
            str(plan_path),
            str(tmp_path / "left.sqlite"),
            runs[0],
            str(tmp_path / "right.sqlite"),
            runs[1],
            str(cache),
            str(report_path),
        ],
    )
    with pytest.raises((StateError, ValueError), match="cohort|setup"):
        cli.main()
    assert not report_path.exists()


@pytest.mark.skipif(
    not PINNED_CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned source cache and Docker image required",
)
def test_completed_protected_comparison_uses_judged_samples(tmp_path, monkeypatch, capsys):
    import httpx
    from test_protected_campaign import MODEL, direct_solution, handler, setup

    from graybench import cli
    from graybench.campaign_setup import execution_context
    from graybench.identity import canonical
    from graybench.protected_campaign import ProtectedCampaign
    from graybench.transport import Transport

    frozen = setup()
    setup_paths = [tmp_path / name for name in ("left.json", "right.json")]
    for path in setup_paths:
        path.write_bytes(canonical(frozen.model_dump(mode="json")))
    plan_path = tmp_path / "plan.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            *(str(path) for path in setup_paths),
            PINNED_CACHE,
            str(plan_path),
            "--seed",
            "5",
            "--resamples",
            "1000",
            "--configuration-comparison",
            "Fixture answers through one pinned protected oracle",
        ],
    )
    cli.main()
    capsys.readouterr()
    runs = []
    for label, answer in (
        ("left", direct_solution()),
        (
            "right",
            "def ghz_amplitudes(layout):\n"
            "    return [[1.0,0.0]] + [[0.0,0.0] for _ in range(127)]\n",
        ),
    ):
        book = Ledger(tmp_path / f"{label}.sqlite")
        try:
            run = book.create_run(frozen.protocol, execution_context(frozen))

            def response(request, answer=answer):
                if request.url.path != "/api/chat":
                    return handler(request)
                return httpx.Response(
                    200,
                    json={
                        "model": "fixture",
                        "done": True,
                        "message": {"role": "assistant", "content": answer},
                    },
                )

            with httpx.Client(transport=httpx.MockTransport(response)) as client:
                campaign = ProtectedCampaign(
                    book, run, frozen, Path(PINNED_CACHE), Transport(MODEL, client=client)
                )
                assert campaign.step()["state"] == "dispatched"
                assert campaign.step()["state"] == "judged"
            assert book.summary(run)["complete"] is True
            runs.append(run)
        finally:
            book.close()
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "compare",
            str(plan_path),
            str(tmp_path / "left.sqlite"),
            runs[0],
            str(tmp_path / "right.sqlite"),
            runs[1],
            PINNED_CACHE,
            str(report_path),
        ],
    )
    cli.main()
    report = __import__("json").loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "development_only"
    assert report["comparison"]["left_minus_right"] == 1
    assert report["comparison"]["interval_unavailable_reason"] == "fewer_than_two_families"
    assert report["publication_eligible"] is False
    capsys.readouterr()


@pytest.mark.skipif(
    not PINNED_CACHE or not os.environ.get("GRAYBENCH_TEST_IMAGE"),
    reason="Pinned source cache and Docker image required",
)
def test_completed_native_comparison_uses_judged_samples(tmp_path, monkeypatch, capsys):
    import httpx
    from test_native_campaign import MODEL

    from graybench import cli
    from graybench.campaign_setup import execution_context
    from graybench.datasets import load_suite
    from graybench.identity import canonical
    from graybench.native_campaign import NativeCampaign, build_native_setup
    from graybench.native_cohort import freeze_native_cohort
    from graybench.transport import Transport

    cache = Path(PINNED_CACHE)
    task = load_suite("normal", cache)[0]
    cohort = freeze_native_cohort(
        (task,),
        cache=cache,
        suite="normal",
        population="custom_development",
        image=os.environ["GRAYBENCH_TEST_IMAGE"],
        extraction="raw_or_single_python_fence_v1",
        label="task zero comparison fixture",
        excluded={
            f"normal/qiskitHumanEval/{number}": "out_of_scope_development"
            for number in range(1, 151)
        },
    )
    frozen = build_native_setup("comparison fixture", MODEL, cohort, (task,), cache=cache)
    setup_paths = [tmp_path / name for name in ("left.json", "right.json")]
    for path in setup_paths:
        path.write_bytes(canonical(frozen.model_dump(mode="json")))
    plan_path = tmp_path / "plan.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "comparison-plan",
            *(str(path) for path in setup_paths),
            str(cache),
            str(plan_path),
            "--seed",
            "5",
            "--resamples",
            "1000",
            "--configuration-comparison",
            "Fixture answers through one pinned native oracle",
        ],
    )
    cli.main()
    capsys.readouterr()
    runs = []
    for label, answer in (("left", task.canonical_solution), ("right", "\n    return None\n")):
        book = Ledger(tmp_path / f"{label}.sqlite")
        try:
            run = book.create_run(frozen.protocol, execution_context(frozen))

            def response(request, answer=answer):
                discovery = {
                    "/api/version": {"version": "fixture"},
                    "/api/tags": {"models": [{"name": "fixture", "digest": "a" * 64}]},
                    "/api/show": {"model_info": {"architecture": "fixture"}},
                    "/api/ps": {"models": []},
                }
                if request.url.path in discovery:
                    return httpx.Response(200, json=discovery[request.url.path])
                return httpx.Response(
                    200,
                    json={
                        "model": "fixture",
                        "done": True,
                        "message": {"role": "assistant", "content": answer},
                    },
                )

            with httpx.Client(transport=httpx.MockTransport(response)) as client:
                campaign = NativeCampaign(book, run, frozen, cache, Transport(MODEL, client=client))
                assert campaign.step()["state"] == "dispatched"
                assert campaign.step()["state"] == "judged"
            assert book.summary(run)["complete"] is True
            runs.append(run)
        finally:
            book.close()
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "compare",
            str(plan_path),
            str(tmp_path / "left.sqlite"),
            runs[0],
            str(tmp_path / "right.sqlite"),
            runs[1],
            str(cache),
            str(report_path),
        ],
    )
    cli.main()
    report = __import__("json").loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "development_only"
    assert report["comparison"]["left_minus_right"] == 1
    assert report["comparison"]["interval_unavailable_reason"] == "fewer_than_two_families"
    assert report["publication_eligible"] is False
    capsys.readouterr()


def test_repeated_tasks_report_generation_uncertainty_from_verified_ledgers(
    tmp_path, protocol, task
):
    from contextlib import closing
    from math import log, sqrt

    old, tasks = setup(protocol, task)
    left = old.left.model_copy(update={"repeats": 2})
    right = old.right.model_copy(update={"repeats": 2})
    plan = make_plan(left, right, tasks, seed=3, resamples=1000, configuration_comparison="Fixture")
    assert plan.fixed_task_generation_method == "fixed-task-independent-hoeffding-v1"
    assert "fixed_task_generation_method" not in old.model_dump(mode="json")

    with (
        closing(Ledger(tmp_path / "left.sqlite")) as left_book,
        closing(Ledger(tmp_path / "right.sqlite")) as right_book,
    ):
        a = fill(left_book, left, tasks, ["pass", "fail", "pass", "pass", "fail", "fail"])
        b = fill(right_book, right, tasks, ["fail", "fail", "pass", "fail", "fail", "fail"])
        report = compare_runs(plan, left_book, a, right_book, b, tasks=tasks)
        uncertainty = report["fixed_task_generation"]
        width = sqrt(log(40) / 6)
        assert uncertainty["samples_per_model"] == 6
        assert uncertainty["left_minus_right"] == pytest.approx(1 / 3)
        assert uncertainty["interval"] == pytest.approx([1 / 3 - width, 1])
        assert uncertainty["within_task_repeat_pairs_per_model"] == 3
        assert uncertainty["disagreeing_pairs"] == {"left": 1, "right": 1}
        reflexive = make_plan(
            left, left, tasks, seed=3, resamples=1000, configuration_comparison="Same run fixture"
        )
        reused = compare_runs(reflexive, left_book, a, left_book, a, tasks=tasks)
        assert reused["comparison"]["left_minus_right"] == 0
        assert reused["fixed_task_generation"]["interval"] is None
        assert reused["fixed_task_generation"]["interval_unavailable_reason"] == "same_run_reused"
        incomplete = right_book.create_run(right)
        stopped = compare_runs(plan, left_book, a, right_book, incomplete, tasks=tasks)
        assert stopped["status"] == "unscored"
        assert stopped["fixed_task_generation"]["interval"] is None
        stripped = plan.model_copy(update={"fixed_task_generation_method": None})
        with pytest.raises(StateError, match="generation uncertainty method"):
            compare_runs(stripped, left_book, a, right_book, b, tasks=tasks)
