"""Verify the exact byte and sample bindings of registered batch inputs."""

import hashlib
import json
from importlib import import_module

import pytest

from graybench.contracts import ModelSpec, Protocol, PublicTask, RetryPolicy
from graybench.providers import adapter

ROUTES = (
    ("openai-chat", "https://api.openai.com/v1", "openai-chat-jsonl-v1"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini-inline-v1"),
)
RESPONSES_ROUTE = ("openai-responses", "https://api.openai.com/v1", "openai-responses-jsonl-v1")
RUN_ID = "a" * 32


def frozen_inputs(provider, base_url, *, tasks=143, repeats=3, **model_fields):
    if provider == "openai-responses":
        model_fields.setdefault("credential_env", "GRAYBENCH_TEST_OPENAI_BATCH_KEY")
        model_fields.setdefault("credential_scope_id", "openai/fixture-project")
    model = ModelSpec(adapter=provider, base_url=base_url, model="test-model", **model_fields)
    requests = {}
    for number in range(tasks):
        task = PublicTask(
            suite="hard",
            task_id=f"qiskitHumanEval/{number}",
            family_id=f"qhe/{number}",
            prompt=f"Implement task {number} in Python. Include no extra prose. π",
            entry_point="answer",
            prompt_format="standalone_function",
        )
        key = f"{task.suite}/{task.task_id}"
        requests[key] = adapter(provider).prepare(model, task, None)
    protocol = Protocol(
        name="batch-fixture",
        track="strengthened",
        dataset_digest="1" * 64,
        task_keys=tuple(requests),
        request_digests={key: request.digest for key, request in requests.items()},
        repeats=repeats,
        retry=RetryPolicy(max_attempts=1, statuses=(), delays_seconds=()),
        model=model,
        generation_code_digest="2" * 64,
        runtime_digest="3" * 64,
        judge_digest="4" * 64,
        analysis_digest="5" * 64,
    )
    return protocol, requests


def batch_contract(protocol, route, *, max_items=250, max_input_bytes=5_000_000, **limits):
    module = import_module("graybench.contracts")
    return module.BatchProtocol(
        evaluation=protocol,
        generation=module.BatchGenerationCondition(
            route=route,
            max_items_per_job=max_items,
            max_input_bytes=max_input_bytes,
            **limits,
        ),
    )


@pytest.mark.parametrize("provider,base_url,route", (*ROUTES, RESPONSES_ROUTE))
def test_roster_binds_every_task_and_replicate_to_an_exact_provider_body(provider, base_url, route):
    from graybench.batch_plan import BatchRoster, batch_payload, build_batch_roster

    evaluation, requests = frozen_inputs(provider, base_url)
    batch = batch_contract(evaluation, route)
    roster = build_batch_roster(batch, requests, run_id=RUN_ID)
    assert [len(shard.items) for shard in roster.shards] == [250, 179]
    assert roster == build_batch_roster(
        batch, dict(reversed(tuple(requests.items()))), run_id=RUN_ID
    )
    assert BatchRoster.model_validate_json(roster.model_dump_json()) == roster
    assert roster.protocol_digest == batch.digest
    assert batch.digest != evaluation.digest
    items = tuple(item for shard in roster.shards for item in shard.items)
    assert len({item.key for item in items}) == 429
    assert [(item.task_key, item.replicate) for item in items] == [
        (key, replicate) for key in evaluation.task_keys for replicate in range(3)
    ]
    for shard in roster.shards:
        body = batch_payload(batch, roster, requests, shard_index=shard.index)
        assert len(body) == shard.input_bytes
        assert hashlib.sha256(body).hexdigest() == shard.input_sha256
        if provider == "gemini":
            envelope = json.loads(body)["batch"]
            assert envelope["display_name"] == shard.name
            rows = envelope["input_config"]["requests"]["requests"]
            assert rows == [
                {"metadata": {"key": item.key}, "request": requests[item.task_key].body}
                for item in shard.items
            ]
        else:
            rows = [json.loads(line) for line in body.splitlines()]
            endpoint = "/v1/responses" if provider == "openai-responses" else "/v1/chat/completions"
            assert rows == [
                {
                    "custom_id": item.key,
                    "method": "POST",
                    "url": endpoint,
                    "body": requests[item.task_key].body,
                }
                for item in shard.items
            ]
    different_run = build_batch_roster(batch, requests, run_id="b" * 32)
    assert different_run.shards[0].items[0].key != items[0].key


@pytest.mark.parametrize("provider,base_url,route", (*ROUTES, RESPONSES_ROUTE))
def test_sharding_enforces_encoded_utf8_bytes_and_refuses_unverified_payloads(
    provider, base_url, route
):
    from graybench.batch_plan import batch_payload, build_batch_roster

    evaluation, requests = frozen_inputs(provider, base_url, tasks=3)
    batch = batch_contract(evaluation, route, max_input_bytes=620)
    roster = build_batch_roster(batch, requests, run_id=RUN_ID)
    assert len(roster.shards) > 1
    assert all(shard.input_bytes <= 620 for shard in roster.shards)
    assert "π".encode() in batch_payload(batch, roster, requests, shard_index=0)
    changed = dict(requests)
    key = evaluation.task_keys[0]
    changed[key] = requests[key].model_copy(update={"body": {"different": "task"}})
    with pytest.raises(ValueError, match="frozen"):
        batch_payload(batch, roster, changed, shard_index=0)
    altered = roster.shards[0].model_copy(update={"input_sha256": "0" * 64})
    tampered = roster.model_copy(update={"shards": (altered, *roster.shards[1:])})
    with pytest.raises(ValueError, match="roster"):
        batch_payload(batch, tampered, requests, shard_index=0)
    limits_changed = batch_contract(evaluation, route, max_input_bytes=615)
    assert limits_changed.digest != batch.digest
    with pytest.raises(ValueError, match="protocol"):
        batch_payload(limits_changed, roster, requests, shard_index=0)


@pytest.mark.parametrize("changed", ({"store": True}, {"tools": [{"type": "web_search"}]}))
def test_responses_batch_rejects_extra_or_changed_request_controls(changed):
    from graybench.batch_plan import build_batch_roster

    provider, origin, route = RESPONSES_ROUTE
    evaluation, requests = frozen_inputs(provider, origin, tasks=1, repeats=1)
    ((key, request),) = requests.items()
    changed_request = request.model_copy(update={"body": {**request.body, **changed}})
    evaluation = evaluation.model_copy(update={"request_digests": {key: changed_request.digest}})
    protocol = batch_contract(evaluation, route)
    with pytest.raises(ValueError, match="frozen Responses input"):
        build_batch_roster(protocol, {key: changed_request}, run_id=RUN_ID)


def test_batch_contract_cannot_enter_the_synchronous_protocol_reader():
    from pydantic import ValidationError

    evaluation, _ = frozen_inputs(*ROUTES[0][:2], tasks=1)
    old_serialized = evaluation.model_dump_json()
    batch = batch_contract(evaluation, ROUTES[0][2])
    assert Protocol.model_validate_json(old_serialized).digest == evaluation.digest
    assert batch.evaluation.model_dump_json() == old_serialized
    with pytest.raises(ValidationError):
        Protocol.model_validate_json(batch.model_dump_json())
    with pytest.raises(ValidationError, match="adapter"):
        batch_contract(evaluation, ROUTES[1][2])


def test_roster_revalidates_the_provider_origin_after_a_protocol_copy():
    from graybench.batch_plan import build_batch_roster

    evaluation, requests = frozen_inputs(*ROUTES[0][:2], tasks=1)
    batch = batch_contract(evaluation, ROUTES[0][2])
    other_origin = evaluation.model.model_copy(update={"base_url": "https://example.com/v1"})
    copied = batch.model_copy(
        update={"evaluation": evaluation.model_copy(update={"model": other_origin})}
    )
    with pytest.raises(ValueError, match="documented provider endpoint"):
        build_batch_roster(copied, requests, run_id=RUN_ID)


def comparison_inputs(task):
    from graybench.datasets import JudgeTask
    from graybench.identity import identity
    from graybench.provenance import source_manifest

    tasks = tuple(
        JudgeTask(
            public=task.model_copy(update={"task_id": f"qiskitHumanEval/{n}"}),
            canonical_solution="return x + 1",
            upstream_test="def check(candidate):\n    assert candidate(1) == 2",
            upstream_difficulty="fixture",
        )
        for n in range(3)
    )
    keyed = {f"hard/{item.public.task_id}": item for item in tasks}
    sides = []
    for provider, origin, route in ROUTES:
        base, _ = frozen_inputs(provider, origin, tasks=3)
        requests = {
            key: adapter(provider).prepare(base.model, item.public, None)
            for key, item in keyed.items()
        }
        evaluation = base.model_copy(
            update={
                "analysis_digest": source_manifest()["digest"],
                "dataset_digest": identity({key: item.digest for key, item in keyed.items()}),
                "request_digests": {key: request.digest for key, request in requests.items()},
            }
        )
        sides.append(batch_contract(evaluation, route, max_items=4))
    return tasks, sides


def test_paired_batch_plan_freezes_equal_groups_and_public_requests(task):
    from graybench.batch_comparison import BatchComparisonPlan, make_batch_comparison
    from graybench.comparison import ComparisonPlan

    tasks, (left, right) = comparison_inputs(task)
    plan = make_batch_comparison(
        left,
        right,
        tasks,
        left_run_id=RUN_ID,
        right_run_id="b" * 32,
        seed=1,
        configuration_comparison="Provider defaults, batch mode",
    )
    assert BatchComparisonPlan.model_validate_json(plan.model_dump_json()).digest == plan.digest
    assert plan.left_roster.protocol_digest == left.digest
    assert plan.right_roster.protocol_digest == right.digest
    assert [len(s.items) for s in plan.left_roster.shards] == [4, 4, 1]
    assert plan.evaluation.request_audit.left.public_input == "verified"
    assert plan.evaluation.request_audit.right.public_input == "verified"
    assert plan.digest != plan.evaluation.digest
    with pytest.raises(ValueError):
        ComparisonPlan.model_validate_json(plan.model_dump_json())

    changed = plan.model_dump(mode="json")
    first, second, _ = changed["right_roster"]["shards"]
    first["items"].append(second["items"].pop(0))
    with pytest.raises(ValueError, match="same batch grouping"):
        BatchComparisonPlan.model_validate_json(json.dumps(changed))


def test_paired_batch_plan_refuses_mixed_modes_or_unequal_limits(task):
    from graybench.batch_comparison import make_batch_comparison
    from graybench.ledger import StateError

    tasks, (left, right) = comparison_inputs(task)
    options = dict(
        left_run_id=RUN_ID,
        right_run_id="b" * 32,
        seed=1,
        configuration_comparison="Provider defaults, batch mode",
    )
    with pytest.raises(StateError, match="both models"):
        make_batch_comparison(left, right.evaluation, tasks, **options)
    different = batch_contract(right.evaluation, ROUTES[1][2], max_items=3)
    with pytest.raises(ValueError, match="same batch input limits"):
        make_batch_comparison(left, different, tasks, **options)
