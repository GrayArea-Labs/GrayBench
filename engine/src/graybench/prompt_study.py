"""Freeze and evaluate development prompt studies."""

from collections import Counter
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import Field

from graybench.adapter_provenance import adapter_code_manifest
from graybench.budget_ladder import classify_finish
from graybench.comparison import frozen_public_tasks
from graybench.condition_evidence import (
    bound_host_digest,
    replay_model_observations,
    replay_returned_answer,
)
from graybench.contracts import Contract
from graybench.extraction import extract
from graybench.identity import canonical, identity
from graybench.judgment_evidence import POLICY
from graybench.ledger import StateError
from graybench.provenance import source_manifest
from graybench.providers import BUILTINS, adapter

# Both image IDs have the recorded package fingerprint in engine/runtime.
PINNED_IMAGE = "sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd"
REBUILT_IMAGE = "sha256:42ac1ae9115df9d72697f5d14b58215217f1ee49e2ed35b57bd4eebad03e4ba2"
CONTROL = "Follow the task in the user message."
RUNTIME = " The code will run with Python 3.12.14 and Qiskit 2.4.2."
CODE_ONLY = " Return only Python code in the form the task requests. Omit Markdown and prose."
SYSTEM_TEXTS = {
    "control": CONTROL,
    "runtime": CONTROL + RUNTIME,
    "format": CONTROL + CODE_ONLY,
    "both": CONTROL + RUNTIME + CODE_ONLY,
}
CONDITIONS = tuple(SYSTEM_TEXTS)
DEFAULT_METHOD = "runtime-format-factorial-v1"
FORMAT_ONLY_METHOD = "format-only-v1"
PromptStudyMethod = Literal["runtime-format-factorial-v1", "format-only-v1"]
PROMPT_STUDY_METHODS = (DEFAULT_METHOD, FORMAT_ONLY_METHOD)
FORMAT_ONLY_TEXTS = {
    "control": None,
    "format": "Return one Python answer in the form the task requests, without Markdown or prose.",
}
DIGEST = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
FORMAT_CLASSES = ("accepted", "rejected", "unreturned", "unverified_response")


class PromptStudyPlan(Contract):
    method: PromptStudyMethod = DEFAULT_METHOD
    base_setup_digest: DIGEST
    analysis_source: DIGEST
    candidate_image: str
    families: dict[str, str]
    conditions: dict[str, dict[str, str | None]]
    target_setup_digest: DIGEST | None = None
    target_families: tuple[str, ...] = ()


class PromptStudyRun(Contract):
    ledger: str = Field(min_length=1)
    run_id: str = Field(min_length=1)


def _expected_request(route, baseline, prompt, system):
    """Build the only allowed change to a verified task-only wire request."""
    record = baseline.model_dump(mode="json")
    if system is None:
        return record
    body = record["body"]
    if route in {"openai-chat", "openai-compatible-chat", "ollama"}:
        if body.get("messages") != [{"role": "user", "content": prompt}]:
            raise StateError("Base request differs from its exact user message")
        body["messages"].insert(0, {"role": "system", "content": system})
    elif route == "openai-responses":
        if body.get("input") != prompt or "instructions" in body:
            raise StateError("Base request differs from its exact input")
        body["instructions"] = system
    elif route == "anthropic-messages":
        if body.get("messages") != [{"role": "user", "content": prompt}] or "system" in body:
            raise StateError("Base request differs from its exact user message")
        body["system"] = system
    elif route == "gemini":
        if body.get("contents") != [{"role": "user", "parts": [{"text": prompt}]}] or (
            "systemInstruction" in body
        ):
            raise StateError("Base request differs from its exact contents")
        body["systemInstruction"] = {"parts": [{"text": system}]}
    else:
        raise StateError("Prompt study requires a verified built-in instruction field")
    return record


def make_prompt_study(base, tasks, *, target=None, method: PromptStudyMethod = DEFAULT_METHOD):
    if method not in PROMPT_STUDY_METHODS:
        raise StateError("Unknown prompt study method")
    protocol = base.protocol
    source = source_manifest()["digest"]
    if protocol.system_prompt is not None:
        raise StateError("Prompt study needs a base setup without a system instruction")
    if (
        protocol.schema_version != "3.3"
        or protocol.retry.max_attempts != 1
        or protocol.generation_code_digest != source
        or protocol.analysis_digest != source
        or protocol.judgment_evidence_policy != POLICY
    ):
        raise StateError("Prompt study needs current source, protocol 3.3 and bound judgment")
    route = protocol.model.adapter
    if route not in BUILTINS or not BUILTINS[route].supports_system_prompt:
        raise StateError("Prompt study requires a verified built-in instruction field")
    provider = adapter(route)
    if adapter_code_manifest(provider) != protocol.adapter_code_manifest:
        raise StateError("Prompt study base adapter differs from its frozen identity")
    image = base.image if hasattr(base, "image") else base.cohort.image
    if method == DEFAULT_METHOD and image not in {PINNED_IMAGE, REBUILT_IMAGE}:
        raise StateError("Runtime disclosure requires a previously fingerprinted evaluator image")

    public = frozen_public_tasks(protocol, tasks)
    baseline = {key: provider.prepare(protocol.model, task, None) for key, task in public.items()}
    if any(req.digest != protocol.request_digests[key] for key, req in baseline.items()):
        raise StateError("Prompt study base request does not match its frozen public task")

    families = {key: task.family_id for key, task in public.items()}
    target_digest, target_families = None, ()
    if target is not None:
        candidate, target_tasks = target
        target_families = tuple(
            sorted(
                {
                    task.family_id
                    for task in frozen_public_tasks(candidate.protocol, target_tasks).values()
                }
            )
        )
        overlap = sorted(set(families.values()) & set(target_families))
        if overlap:
            raise StateError("Development and target task families overlap: " + ", ".join(overlap))
        target_digest = candidate.digest

    conditions, setups = {}, {}
    texts = FORMAT_ONLY_TEXTS if method == FORMAT_ONLY_METHOD else SYSTEM_TEXTS
    for name, system in texts.items():
        requests = {}
        for key, task in public.items():
            request = provider.prepare(protocol.model, task, system)
            expected = _expected_request(route, baseline[key], task.prompt, system)
            if canonical(request.model_dump(mode="json")) != canonical(expected):
                raise StateError("Prompt study request changes outside the declared instruction")
            requests[key] = request.digest
        setup = base.model_copy(
            update={
                "protocol": protocol.model_copy(
                    update={
                        "name": protocol.name + "/prompt-study/" + name,
                        "system_prompt": system,
                        "request_digests": requests,
                    }
                )
            }
        )
        setup = type(base).model_validate_json(canonical(setup.model_dump(mode="json")))
        setups[name] = setup
        conditions[name] = {
            "setup_digest": setup.digest,
            "protocol_digest": setup.protocol.digest,
            "request_manifest_digest": identity(requests),
            "system_instruction": system,
        }
    return PromptStudyPlan(
        method=method,
        base_setup_digest=base.digest,
        analysis_source=source,
        candidate_image=image,
        families=families,
        conditions=conditions,
        target_setup_digest=target_digest,
        target_families=target_families,
    ), setups


def _read_condition(setup, public, ledger, run, *, format_only=False):
    protocol = setup.protocol
    provider = adapter(protocol.model.adapter)
    ledger.db.execute("BEGIN")
    try:
        context = ledger.context(run)
        if ledger.protocol(run).digest != protocol.digest or canonical(
            context.get("setup")
        ) != canonical(setup.model_dump(mode="json")):
            raise StateError("Prompt study run does not match its frozen condition")
        summary = ledger.summary(run)
        hide_verdicts = summary.get("sentinels") is not None and summary["per_task"] is None
        host = bound_host_digest(context, protocol)
        observations = replay_model_observations(ledger, run, protocol, provider)
        rows = ledger.db.execute(
            "SELECT s.task_key,s.replicate,a.id AS attempt,a.request,a.started_at,"
            "d.kind AS delivery,d.http_status,d.evidence,d.finished_at,"
            "g.content AS generation,j.outcome,j.evidence AS judgment,"
            "pre.observation_id AS pre_observation,post.observation_id AS post_observation,"
            "pc.checked_at AS post_checked_at,pc.gap_seconds AS post_gap_seconds,"
            "b.recorded_at AS aborted_at,b.pre_age_seconds AS aborted_pre_age_seconds "
            "FROM samples s LEFT JOIN attempts a ON a.sample_id=s.id "
            "LEFT JOIN deliveries d ON d.attempt_id=a.id "
            "LEFT JOIN attempt_dispatch_aborts b ON b.attempt_id=a.id "
            "LEFT JOIN attempt_observations pre ON pre.attempt_id=a.id AND pre.phase='pre' "
            "LEFT JOIN attempt_observations post ON post.attempt_id=a.id AND post.phase='post' "
            "LEFT JOIN post_observation_checks pc ON pc.attempt_id=a.id "
            "LEFT JOIN generations g ON g.sample_id=s.id "
            "LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? "
            "WHERE s.run_id=? ORDER BY s.task_key,s.replicate",
            (protocol.judge_digest, run),
        ).fetchall()
        expected = {(key, i) for key in protocol.task_keys for i in range(protocol.repeats)}
        if (
            len(rows) != len(expected)
            or {(row["task_key"], row["replicate"]) for row in rows} != expected
        ):
            raise StateError("Prompt study needs exactly one record for every frozen sample")
        slots, fingerprints = [], set()
        for row in rows:
            if row["attempt"] and row["request"] != protocol.request_digests[row["task_key"]]:
                raise StateError("Prompt study attempt differs from its frozen request")
            status, method, finish = "unreturned", None, None
            finish_class = "unreturned"
            if row["generation"] is not None:
                generation, raw = replay_returned_answer(ledger, row, protocol, provider)
                fingerprint = generation.metadata.get("system_fingerprint")
                if type(fingerprint) is str and fingerprint:
                    fingerprints.add(fingerprint)
                finish = generation.finish_reason
                if raw is None:
                    status = "unverified_response"
                    finish_class = "unknown_finish"
                else:
                    if format_only:
                        finish_class = classify_finish(provider.name, generation, raw)[
                            "finish_class"
                        ]
                    try:
                        parsed = extract(
                            generation.text, public[row["task_key"]], protocol.extraction
                        )
                    except (SyntaxError, ValueError, RecursionError):
                        status, method = "rejected", "extraction_error"
                    else:
                        status, method = ("rejected" if parsed.error else "accepted"), parsed.method
                    if status == "rejected" and row["outcome"] in {"pass", "fail"}:
                        raise StateError("Prompt study verdict contradicts its frozen extraction")
            slot = {
                **dict(row),
                "outcome": None if hide_verdicts else row["outcome"],
                "answer_format": status,
                "extraction_method": method,
                "provider_finish_reason": finish,
            }
            if format_only:
                for field in ("generation", "evidence", "judgment"):
                    del slot[field]
                slot["provider_finish_class"] = finish_class
            slots.append(slot)
        artifact = identity(
            {
                "context": identity(context),
                "slots": [dict(row) for row in rows],
                "observations": observations,
                "abandonment": summary.get("run_abandonment"),
            }
        )
    finally:
        ledger.db.execute("ROLLBACK")

    discovery = summary["model_discovery"]
    names = summary["model_identity"]["observed_names"]
    counts = Counter(slot["answer_format"] for slot in slots)
    blockers = list(summary["score_blockers"])
    blockers.extend(
        name
        for condition, name in (
            (not summary["complete"], "score_incomplete"),
            (host is None, "host_context_unbound"),
            (counts["unverified_response"], "unverified_response"),
            (
                summary["request_evidence_binding"]["bound"] != len(expected),
                "request_evidence_unbound",
            ),
            (summary["judgment_evidence_binding"]["bound"] != len(expected), "judgment_unbound"),
            (discovery["status"] != "stable_observed", "model_discovery_unresolved"),
            (
                summary["attempt_model_observations"]["status"] != "complete",
                "attempt_observations_unresolved",
            ),
            (
                summary["model_identity"]["status"] != "matched_declared_names" or len(names) != 1,
                "returned_model_unresolved",
            ),
        )
        if condition
    )
    return {
        "run_id": run,
        "protocol_digest": protocol.digest,
        "run_evidence_digest": artifact,
        "host_contract_digest": host,
        "model_discovery_digest": discovery.get("digest"),
        "returned_models": names,
        "reported_system_fingerprints": sorted(fingerprints),
        "planned_samples": len(expected),
        "outcomes": summary["outcome_counts"],
        "answer_formats": {key: counts[key] for key in FORMAT_CLASSES},
        "slots": slots,
        "blockers": blockers,
    }


def factorial_contrasts(rates):
    control, runtime, form, both = (rates[key] for key in CONDITIONS)
    return {
        "runtime_minus_no_runtime": ((runtime - control) + (both - form)) / 2,
        "format_minus_no_format": ((form - control) + (both - runtime)) / 2,
        "interaction": both - runtime - form + control,
    }


def _rate_record(rate):
    return {"numerator": rate.numerator, "denominator": rate.denominator}


def _format_contrast(rates):
    return {"format_minus_no_format": rates["format"] - rates["control"]}


def _suite_metrics(stages, method):
    by_suite = {slot["task_key"].split("/", 1)[0] for slot in stages["control"]["slots"]}
    result = {}
    format_only = method == FORMAT_ONLY_METHOD
    contrasts = _format_contrast if format_only else factorial_contrasts
    for suite in sorted(by_suite):
        pass_rates, format_rates, limit_rates = {}, {}, {}
        for name, stage in stages.items():
            slots = [slot for slot in stage["slots"] if slot["task_key"].startswith(suite + "/")]
            pass_rates[name] = Fraction(
                sum(slot["outcome"] == "pass" for slot in slots), len(slots)
            )
            format_rates[name] = Fraction(
                sum(slot["answer_format"] == "rejected" for slot in slots), len(slots)
            )
            if format_only:
                limit_rates[name] = Fraction(
                    sum(slot["provider_finish_class"] == "reported_limit" for slot in slots),
                    len(slots),
                )
        metrics = {"first_answer_success": pass_rates, "format_rejection": format_rates}
        if format_only:
            metrics["reported_output_limit"] = limit_rates
        result[suite] = {
            metric: {
                "rates": {key: _rate_record(value) for key, value in rates.items()},
                "contrasts": {
                    name: _rate_record(value) for name, value in contrasts(rates).items()
                },
            }
            for metric, rates in metrics.items()
        }
    return result


def report_prompt_study(plan, base, tasks, runs, *, target=None):
    frozen, setups = make_prompt_study(base, tasks, target=target, method=plan.method)
    if canonical(plan.model_dump(mode="json")) != canonical(frozen.model_dump(mode="json")):
        raise StateError("Prompt study differs from the frozen base and conditions")
    if set(runs) != set(setups) or len({run for _, run in runs.values()}) != len(setups):
        required = "all four conditions" if plan.method == DEFAULT_METHOD else "both conditions"
        raise StateError(f"Prompt study needs a distinct run for {required}")
    public = frozen_public_tasks(base.protocol, tasks)
    options = {"format_only": True} if plan.method == FORMAT_ONLY_METHOD else {}
    stages = {
        name: _read_condition(setup, public, *runs[name], **options)
        for name, setup in setups.items()
    }
    blockers = [
        label
        for field, label in (
            ("model_discovery_digest", "model_discovery_changed"),
            ("returned_models", "returned_model_changed"),
            ("host_contract_digest", "host_contract_changed"),
        )
        if len({canonical(stage[field]) for stage in stages.values()}) > 1
    ]
    fingerprints = {tuple(stage["reported_system_fingerprints"]) for stage in stages.values()}
    if len(fingerprints) > 1 or any(len(group) > 1 for group in fingerprints):
        blockers.append("provider_system_fingerprint_changed")
    complete = not blockers and all(not stage["blockers"] for stage in stages.values())
    return {
        "method": plan.method,
        "plan_digest": plan.digest,
        "status": "development_only" if complete else "inconclusive",
        "conditions": stages,
        "contrast_blockers": blockers,
        "contrasts": _suite_metrics(stages, plan.method) if complete else None,
        "preregistration": "timing_not_attested",
        "dispatch_order": "observed_timestamps_only",
        "inference": "descriptive_condition_differences",
        "publication_eligible": False,
    }
