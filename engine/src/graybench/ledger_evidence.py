"""Exact relational records bound by ledger events; no database writes."""

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from graybench.batch_evidence import BATCH_EVENTS, BATCH_TABLES, BatchReplay
from graybench.contracts import (
    POSTDISPATCH_METADATA_POLICY,
    PreparedRequest,
    Protocol,
    load_generation,
)
from graybench.identity import canonical, identity
from graybench.judgment_evidence import campaign_judgment_binding
from graybench.model_discovery import is_metadata_gateway_failure
from graybench.model_metadata import verify_metadata_record
from graybench.native_cohort import verified_native_cohort
from graybench.request_evidence import request_evidence_binding

TABLES = (
    "runs",
    "run_contexts",
    "model_observations",
    "attempts",
    "attempt_dispatch_aborts",
    "attempt_observations",
    "deliveries",
    "post_observation_claims",
    "post_observation_checks",
    "generations",
    "judgments",
    "judgment_claims",
)


def event_records(db, event):
    kind = event["kind"]

    def one(table, **where):
        rows = db.execute(
            f"SELECT * FROM {table} WHERE " + " AND ".join(f"{key}=?" for key in where),
            tuple(where.values()),
        ).fetchall()
        if len(rows) != 1:
            raise ValueError("Event does not identify exactly one " + table + " record")
        return {table: [dict(rows[0])]}

    if kind == "batch_registered":
        return one("batch_registrations", run_id=event["run_id"], content=event["content"])
    if kind == "batch_pair_committed":
        return one("batch_pair_commitments", run_id=event["run_id"], content=event["content"])
    if kind == "batch_pair_ready":
        return one("batch_pair_readiness", run_id=event["run_id"], content=event["content"])
    if kind in {"batch_creation_claimed", "batch_creation_accepted"}:
        return one(
            "batch_job_steps",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            stage=kind.removeprefix("batch_creation_"),
            content=event["content"],
        )
    if kind == "batch_input_step":
        return one(
            "batch_input_steps",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            ordinal=event["ordinal"],
            content=event["content"],
        )
    if kind == "batch_creation_captured":
        return one(
            "batch_creation_captures",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            content=event["content"],
        )
    if kind == "batch_recovery_read":
        return one(
            "batch_recovery_reads",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            ordinal=event["ordinal"],
            content=event["content"],
        )
    if kind == "batch_model_observed":
        return one(
            "batch_model_observations",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            phase=event["phase"],
            ordinal=event["ordinal"],
            content=event["content"],
        )
    if kind == "batch_polled":
        return one(
            "batch_polls",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            ordinal=event["ordinal"],
            content=event["content"],
        )
    if kind == "batch_result_read":
        return one(
            "batch_result_reads",
            run_id=event["run_id"],
            shard_index=event["shard_index"],
            role=event["role"],
            ordinal=event["ordinal"],
            content=event["content"],
        )
    if kind == "batch_results_imported":
        return one("batch_result_imports", run_id=event["run_id"], content=event["content"])
    if kind in {"batch_control_claimed", "batch_control_receipt"}:
        if type(event["case_index"]) is not int:
            raise ValueError("Batch control event requires an integer case index")
        return one(
            "batch_control_claims" if kind == "batch_control_claimed" else "batch_control_receipts",
            run_id=event["run_id"],
            phase=event["phase"],
            case_index=event["case_index"],
            content=event["content"],
        )
    if kind in {"batch_judgment_claimed", "batch_judgment_recorded"}:
        return one(
            "batch_judgment_steps",
            run_id=event["run_id"],
            item_key=event["item_key"],
            stage=kind.removeprefix("batch_judgment_"),
            content=event["content"],
        )
    if kind == "run_created":
        return one("runs", id=event["run_id"], manifest=event["manifest"])
    if kind == "run_context_recorded":
        return one("run_contexts", run_id=event["run_id"], content=event["context"])
    if kind == "run_abandoned":
        return one("run_abandonments", run_id=event["run_id"], content=event["content"])
    if kind == "sentinel_phase":
        return one(
            "run_sentinel_events",
            run_id=event["run_id"],
            phase=event["phase"],
            mark=event["mark"],
            content=event["content"],
        )
    if kind in {"sentinel_case_claimed", "sentinel_receipt"}:
        claimed = kind == "sentinel_case_claimed"
        table = "run_sentinel_case_claims" if claimed else "run_sentinel_receipts"
        return one(
            table,
            run_id=event["run_id"],
            phase=event["phase"],
            case_index=event["case_index"],
            content=event["content"],
        )
    if kind == "model_observed":
        result = one(
            "model_observations",
            id=event["observation_id"],
            run_id=event["run_id"],
            content=event["observation"],
        )
        if "attempt_id" in event:
            result.update(
                one(
                    "attempt_observations",
                    attempt_id=event["attempt_id"],
                    phase="post",
                    observation_id=event["observation_id"],
                )
            )
        return result
    if kind == "attempt_started":
        result = one(
            "attempts",
            id=event["attempt_id"],
            sample_id=event["sample_id"],
            request=event["request"],
        )
        if "pre_observation_id" in event:
            result.update(
                one(
                    "attempt_observations",
                    attempt_id=event["attempt_id"],
                    phase="pre",
                    observation_id=event["pre_observation_id"],
                )
            )
        return result
    if kind == "attempt_dispatch_aborted":
        return one("attempt_dispatch_aborts", attempt_id=event["attempt_id"])
    if kind == "post_metadata_gateway_failure":
        return one(
            "post_metadata_gateway_failures",
            attempt_id=event["attempt_id"],
            content=event["content"],
        )
    if kind == "post_observation_checked":
        return one("post_observation_checks", attempt_id=event["attempt_id"])
    if kind == "attempt_finished":
        result = one(
            "deliveries",
            attempt_id=event["attempt_id"],
            kind=event["delivery"],
            evidence=event["evidence"],
        )
        claim = db.execute(
            "SELECT * FROM post_observation_claims WHERE attempt_id=?",
            (event["attempt_id"],),
        ).fetchone()
        if claim is not None:
            result["post_observation_claims"] = [dict(claim)]
        generations = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM generations WHERE attempt_id=?", (event["attempt_id"],)
            )
        ]
        if len(generations) != int(event["delivery"] == "returned"):
            raise ValueError("Delivery and saved generation disagree")
        result["generations"] = generations
        return result
    if kind == "judgment_recorded":
        return one(
            "judgments",
            sample_id=event["sample_id"],
            judge_digest=event["judge_digest"],
            outcome=event["outcome"],
            evidence=event["evidence"],
        )
    if kind == "judgment_started":
        return one(
            "judgment_claims", sample_id=event["sample_id"], judge_digest=event["judge_digest"]
        )
    raise ValueError("Unknown ledger event kind")


def verify_records(db, events):
    tables = TABLES
    for table in (
        "run_abandonments",
        "run_sentinel_events",
        "run_sentinel_receipts",
        "run_sentinel_case_claims",
        "post_metadata_gateway_failures",
        *BATCH_TABLES,
    ):
        if (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            and db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
        ):
            tables = (*tables, table)
    observed = {table: Counter() for table in tables}
    abandoned = set()
    task_conditions_frozen = set()
    ibm_snapshot_frozen = set()
    sentinel_plans, sentinel_progress = {}, {}
    checkpoint_receipts = defaultdict(list)
    pending_control_claims = set()
    started_runs, judged_by_run = set(), Counter()
    runs, attempts, returned, claimed, aborted, post_observed, post_checked = (
        set(),
        set(),
        set(),
        set(),
        set(),
        set(),
        set(),
    )
    finished, latest, latest_observation = {}, {}, {}
    post_gateway_failures = set()
    ordinals = Counter()
    samples = {row["id"]: dict(row) for row in db.execute("SELECT * FROM samples")}
    protocols, manifest_digests = {}, {}
    for row in db.execute(
        "SELECT r.id,r.manifest,b.content FROM runs r JOIN blobs b ON r.manifest=b.digest"
    ):
        protocols[row["id"]] = Protocol.model_validate_json(row["content"])
        manifest_digests[row["id"]] = row["manifest"]
    all_claims = {
        (row["sample_id"], row["judge_digest"])
        for row in db.execute("SELECT * FROM judgment_claims")
    }
    batch_replay = BatchReplay(db)
    for offset, event in enumerate(events):
        if "records" not in event:
            raise ValueError("Legacy event lacks exact row bindings; use its original engine")
        records = event_records(db, event)
        if canonical(records) != canonical(event["records"]):
            raise ValueError("Event row binding mismatch")
        for table, rows in records.items():
            observed[table].update(identity(row) for row in rows)
        kind = event["kind"]
        if kind in BATCH_EVENTS:
            if event["run_id"] in protocols:
                raise ValueError("Batch event reuses a synchronous run ID")
            batch_replay.record(event, records)
            continue
        if kind in {
            "run_created",
            "run_context_recorded",
            "model_observed",
            "run_abandoned",
            "sentinel_phase",
            "sentinel_case_claimed",
            "sentinel_receipt",
        }:
            event_run = event["run_id"]
        elif kind in {"attempt_started", "judgment_started", "judgment_recorded"}:
            event_run = samples[event["sample_id"]]["run_id"]
        else:
            event_run = db.execute(
                "SELECT s.run_id FROM attempts a JOIN samples s ON s.id=a.sample_id WHERE a.id=?",
                (event["attempt_id"],),
            ).fetchone()[0]
        if event_run in abandoned:
            raise ValueError("Event appends execution evidence after run abandonment")
        if kind == "run_created":
            if (
                protocols[event_run].task_conditions_digest is not None
                and event_run not in task_conditions_frozen
            ):
                raise ValueError("Mixed run lacks the frozen task condition map")
            if (
                protocols[event_run].ibm_snapshot_digest is not None
                and event_run not in ibm_snapshot_frozen
            ):
                raise ValueError("Extended run lacks the frozen IBM snapshot")
            runs.add(event["run_id"])
        elif kind == "run_context_recorded":
            context = json.loads(
                db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (event["context"],)
                ).fetchone()[0]
            )
            setup = context.get("setup") if type(context) is dict else None
            if protocols[event_run].verified_task_conditions(setup) is not None:
                if event_run in runs:
                    raise ValueError("Task conditions must be frozen at run creation")
                task_conditions_frozen.add(event_run)
            if protocols[event_run].ibm_snapshot_digest is not None:
                if event_run in runs:
                    raise ValueError("IBM snapshot must be frozen at run creation")
                ibm_snapshot_frozen.add(event_run)
            if (
                verified_native_cohort(protocols[event_run], setup, manifest_digests[event_run])
                is not None
                and event_run in runs
            ):
                raise ValueError("Native cohort must be frozen at run creation")
            if "sentinel_plan" in context:
                from graybench.campaign_sentinel import plan_from_context, sentinel_host

                if event_run in runs:
                    raise ValueError("Sentinel plan must be frozen at run creation")
                sentinel_plans[event_run] = (
                    plan_from_context(protocols[event_run], context),
                    sentinel_host(protocols[event_run], context),
                )
                sentinel_progress[event_run] = {"before": "pending", "after": "pending"}
        elif kind in {"sentinel_phase", "sentinel_case_claimed", "sentinel_receipt"}:
            from graybench.campaign_sentinel import (
                CHECKPOINTED_METHODS,
                SENTINEL_CLAIMED,
                batch_passed,
                checkpoint_report,
                outcomes_passed,
                phase_binding,
                verified_batch,
                verified_case_claim,
                verified_checkpoint_receipt,
            )

            if event_run not in runs or event_run not in sentinel_plans:
                raise ValueError("Sentinel phase lacks a frozen campaign plan")
            plan, host_digest = sentinel_plans[event_run]
            status = sentinel_progress[event_run]
            phase = event["phase"]
            binding = phase_binding(plan, event_run, phase, host_digest)
            value = json.loads(
                db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (event["content"],)
                ).fetchone()[0]
            )
            if kind in {"sentinel_case_claimed", "sentinel_receipt"}:
                scope = (event_run, phase)
                prefix = checkpoint_receipts[scope]
                index = event["case_index"]
                if (
                    plan.method not in CHECKPOINTED_METHODS
                    or status[phase] != "started"
                    or type(index) is not int
                    or index != len(prefix)
                ):
                    raise ValueError("Sentinel case is outside its ordered, claimed phase")
                if kind == "sentinel_case_claimed":
                    if scope in pending_control_claims:
                        raise ValueError("An unresolved sentinel case already claims this phase")
                    verified_case_claim(plan, binding, index, value)
                    pending_control_claims.add(scope)
                else:
                    if plan.method == SENTINEL_CLAIMED:
                        if scope not in pending_control_claims:
                            raise ValueError("Sentinel receipt lacks its prior case claim")
                        pending_control_claims.remove(scope)
                    step = verified_checkpoint_receipt(plan, binding, index, value)
                    prefix.append((event["content"], step.receipt.outcome))
            elif event["mark"] == "start":
                protocol = protocols[event_run]
                if (
                    status[phase] != "pending"
                    or (phase == "before" and event_run in started_runs)
                    or (
                        phase == "after"
                        and (
                            status["before"] != "passed"
                            or judged_by_run[event_run]
                            != len(protocol.task_keys) * protocol.repeats
                        )
                    )
                    or value != binding
                ):
                    raise ValueError("Sentinel phase claim violates its frozen execution order")
                status[phase] = "started"
            else:
                if status[phase] != "started":
                    raise ValueError("Sentinel receipts lack a prior durable phase claim")
                if plan.method in CHECKPOINTED_METHODS:
                    report = checkpoint_report(plan, binding, checkpoint_receipts[event_run, phase])
                    if value != report.model_dump(mode="json"):
                        raise ValueError("Sentinel result differs from the ordered receipts")
                    passed = outcomes_passed(plan, report.outcomes)
                else:
                    batch = verified_batch(plan, event_run, phase, value, host_digest)
                    passed = batch_passed(plan, batch)
                status[phase] = "passed" if passed else "failed"
        elif kind == "run_abandoned":
            from graybench.run_abandonment import AbandonmentRecord

            row = records["run_abandonments"][0]
            record = json.loads(
                db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (row["content"],)
                ).fetchone()[0]
            )
            typed = AbandonmentRecord.model_validate_json(json.dumps(record))
            plan = typed.plan
            manifest = db.execute("SELECT manifest FROM runs WHERE id=?", (event_run,)).fetchone()
            previous = db.execute("SELECT digest FROM events WHERE seq=?", (offset,)).fetchone()
            # Closed-run sample rows cannot subsequently change. These direct counts
            # can be checked without pretending to replay an unavailable old engine.
            cohort = db.execute(
                "SELECT g.content,j.outcome FROM samples s "
                "LEFT JOIN generations g ON g.sample_id=s.id "
                "LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? "
                "WHERE s.run_id=?",
                (protocols[event_run].judge_digest, event_run),
            ).fetchall()
            guard = sentinel_progress.get(event_run)
            quarantined = guard is not None and guard != {"before": "passed", "after": "passed"}
            snapshot_passes = (
                None if quarantined else sum(row["outcome"] == "pass" for row in cohort)
            )
            if (
                event_run not in runs
                or plan.run_id != event_run
                or plan.protocol_digest != manifest[0]
                or plan.digest != record["plan_digest"]
                or record["state"] != "abandoned"
                or record["publication_eligible"] is not False
                or record["recorded_at"] != row["recorded_at"]
                or plan.snapshot["complete"] is not False
                or plan.snapshot["pass_at_1"] is not None
                or plan.snapshot["run_id"] != event_run
                or plan.snapshot["protocol_digest"] != plan.protocol_digest
                or plan.snapshot["analysis_identity"]["observed"] != plan.analysis_source
                or plan.snapshot["planned_samples"]
                != len(protocols[event_run].task_keys) * protocols[event_run].repeats
                or plan.snapshot["observed_samples"] != len(cohort)
                or plan.snapshot["returned_samples"]
                != sum(row["content"] is not None for row in cohort)
                or plan.snapshot["judged_samples"]
                != sum(row["outcome"] is not None for row in cohort)
                or plan.snapshot["passes"] != snapshot_passes
                or plan.snapshot["ledger_integrity"]["events"] != offset
                or plan.snapshot["ledger_integrity"]["chain_head"]
                != (previous[0] if previous else "0" * 64)
            ):
                raise ValueError("Abandonment does not bind its incomplete prior snapshot")
            abandoned.add(event_run)
        elif kind == "model_observed":
            if event["run_id"] not in runs:
                raise ValueError("Model observation precedes run creation")
            protocol = protocols[event["run_id"]]
            if protocol.model.metadata_identity is not None:
                content = db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (event["observation"],)
                ).fetchone()
                if content is None:
                    raise ValueError("Missing external metadata observation")
                verify_metadata_record(protocol, json.loads(content[0]))
            if "attempt_id" in event:
                attempt_id = event["attempt_id"]
                if attempt_id not in finished:
                    raise ValueError("Post observation precedes delivery")
                attempt = db.execute(
                    "SELECT s.run_id FROM attempts a JOIN samples s ON s.id=a.sample_id "
                    "WHERE a.id=?",
                    (attempt_id,),
                ).fetchone()
                if attempt is None or attempt["run_id"] != event["run_id"]:
                    raise ValueError("Post observation belongs to another run")
                if protocols[event["run_id"]].schema_version not in {"3.2", "3.3"}:
                    raise ValueError("Post binding requires protocol 3.2+")
                post_observed.add(attempt_id)
            latest_observation[event["run_id"]] = event["observation_id"]
        elif kind == "post_metadata_gateway_failure":
            attempt_id = event["attempt_id"]
            protocol = protocols[event_run]
            timing = protocol.model_observation_timing
            delivery = finished.get(attempt_id)
            if (
                protocol.postdispatch_metadata_policy != POSTDISPATCH_METADATA_POLICY
                or timing is None
                or delivery is None
                or delivery["kind"] != "returned"
                or attempt_id in post_observed
                or attempt_id in post_gateway_failures
            ):
                raise ValueError("Post metadata failure is outside its authorized retry")
            record = records["post_metadata_gateway_failures"][0]
            failed_at = datetime.fromisoformat(record["recorded_at"])
            gap = (failed_at - datetime.fromisoformat(delivery["finished_at"])).total_seconds()
            content = db.execute(
                "SELECT content FROM blobs WHERE digest=?", (record["content"],)
            ).fetchone()
            if not 0 <= gap < timing.max_post_delay_seconds or content is None:
                raise ValueError("Post metadata failure lacks evidence in its frozen window")
            observation = json.loads(content[0])
            if observation.get("model_spec_digest") != protocol.model.digest or not (
                is_metadata_gateway_failure(protocol, observation)
            ):
                raise ValueError("Post metadata failure is not a captured read-only gateway error")
            post_gateway_failures.add(attempt_id)
        elif kind == "post_observation_checked":
            attempt_id = event["attempt_id"]
            attempt = db.execute(
                "SELECT s.run_id FROM attempts a JOIN samples s ON s.id=a.sample_id WHERE a.id=?",
                (attempt_id,),
            ).fetchone()
            if (
                attempt_id not in post_observed
                or attempt_id in post_checked
                or attempt is None
                or protocols[attempt["run_id"]].schema_version != "3.3"
            ):
                raise ValueError("Post check does not follow a protocol 3.3 observation")
            check = records["post_observation_checks"][0]
            committed_gap = (
                datetime.fromisoformat(check["checked_at"])
                - datetime.fromisoformat(finished[attempt_id]["finished_at"])
            ).total_seconds()
            if abs(committed_gap - check["gap_seconds"]) > 1e-6:
                raise ValueError("Post check gap disagrees with bound timestamps")
            post_checked.add(attempt_id)
        elif kind == "attempt_started":
            if event_run in sentinel_progress and sentinel_progress[event_run] != {
                "before": "passed",
                "after": "pending",
            }:
                raise ValueError("Dispatch is outside the passed sentinel phase")
            started_runs.add(event_run)
            row = records["attempts"][0]
            sample = samples[row["sample_id"]]
            protocol = protocols[sample["run_id"]]
            if sample["run_id"] not in runs:
                raise ValueError("Attempt precedes run creation")
            if protocol.schema_version in {"3.2", "3.3"}:
                if event.get("pre_observation_id") != latest_observation.get(sample["run_id"]):
                    raise ValueError("Attempt pre-observation is not the latest observed identity")
                if "attempt_observations" not in records:
                    raise ValueError("Protocol 3.2+ attempt lacks a pre-observation binding")
            elif "pre_observation_id" in event:
                raise ValueError("Protocol 3.1 attempt cannot bind a 3.2 pre-observation")
            if (
                sample["task_key"] not in protocol.task_keys
                or sample["replicate"] >= protocol.repeats
                or sample["id"]
                != identity([sample["run_id"], sample["task_key"], sample["replicate"]])
                or row["request"] != protocol.request_digests[sample["task_key"]]
            ):
                raise ValueError("Attempt does not match frozen schedule/request")
            ordinals[row["sample_id"]] += 1
            if (
                row["ordinal"] != ordinals[row["sample_id"]]
                or row["ordinal"] > protocol.retry.max_attempts
            ):
                raise ValueError("Attempt ordinals disagree with event order")
            prior_id = latest.get(row["sample_id"])
            if prior_id is not None:
                prior = finished.get(prior_id)
                if (
                    prior is None
                    or prior["kind"] != "rejected"
                    or prior["http_status"] not in protocol.retry.statuses
                ):
                    raise ValueError("Retry follows unresolved or ineligible delivery")
                ready = datetime.fromisoformat(prior["finished_at"]) + timedelta(
                    seconds=protocol.retry.delays_seconds[row["ordinal"] - 2]
                )
                if datetime.fromisoformat(row["started_at"]) < ready:
                    raise ValueError("Retry precedes frozen backoff deadline")
            attempts.add(row["id"])
            latest[row["sample_id"]] = row["id"]
        elif kind == "attempt_dispatch_aborted":
            attempt_id = event["attempt_id"]
            attempt = db.execute(
                "SELECT s.run_id FROM attempts a JOIN samples s ON s.id=a.sample_id WHERE a.id=?",
                (attempt_id,),
            ).fetchone()
            if (
                attempt_id not in attempts
                or attempt_id in finished
                or attempt_id in aborted
                or attempt is None
                or protocols[attempt["run_id"]].schema_version != "3.3"
            ):
                raise ValueError("Dispatch timing abort does not follow a protocol 3.3 attempt")
            aborted.add(attempt_id)
        elif kind == "attempt_finished":
            if event["attempt_id"] not in attempts or event["attempt_id"] in aborted:
                raise ValueError("Delivery precedes dispatch intent")
            attempt = db.execute(
                "SELECT s.run_id,a.request FROM attempts a JOIN samples s ON s.id=a.sample_id "
                "WHERE a.id=?",
                (event["attempt_id"],),
            ).fetchone()
            request_json = db.execute(
                "SELECT content FROM blobs WHERE digest=?", (attempt["request"],)
            ).fetchone()[0]
            evidence_json = db.execute(
                "SELECT content FROM blobs WHERE digest=?", (records["deliveries"][0]["evidence"],)
            ).fetchone()[0]
            request_evidence_binding(
                PreparedRequest.model_validate_json(request_json),
                protocols[attempt["run_id"]].model,
                json.loads(evidence_json),
            )
            expects_claim = protocols[attempt["run_id"]].schema_version in {"3.2", "3.3"}
            if ("post_observation_claims" in records) != expects_claim:
                raise ValueError("Post-observation claim disagrees with protocol version")
            finished[event["attempt_id"]] = records["deliveries"][0]
            returned.update(row["sample_id"] for row in records["generations"])
        elif kind in ("judgment_started", "judgment_recorded"):
            if event_run in sentinel_progress and sentinel_progress[event_run] != {
                "before": "passed",
                "after": "pending",
            }:
                raise ValueError("Judgment is outside the passed sentinel phase")
            key = (event["sample_id"], event["judge_digest"])
            if event["sample_id"] not in returned:
                raise ValueError("Judgment precedes a returned generation")
            sample = samples[event["sample_id"]]
            protocol = protocols[sample["run_id"]]
            if protocol.track in {"qhe-pinned-native-v1", "graybench-protected-semantic-v1"}:
                if event["judge_digest"] != protocol.judge_digest:
                    raise ValueError("Track judgment differs from frozen judge identity")
                if kind == "judgment_recorded" and key not in claimed:
                    raise ValueError("Track judgment lacks a prior durable claim")
            if kind == "judgment_started":
                claimed.add(key)
            elif key in all_claims and key not in claimed:
                raise ValueError("Judgment precedes its durable claim")
            if kind == "judgment_recorded":
                if event["judge_digest"] == protocol.judge_digest:
                    judged_by_run[event_run] += 1
                judgment = records["judgments"][0]
                generation = db.execute(
                    "SELECT content FROM generations WHERE sample_id=?", (event["sample_id"],)
                ).fetchone()
                evidence = db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (judgment["evidence"],)
                ).fetchone()
                generation_blob = db.execute(
                    "SELECT content FROM blobs WHERE digest=?", (generation["content"],)
                ).fetchone()
                campaign_judgment_binding(
                    protocol,
                    sample["task_key"],
                    generation["content"],
                    judgment["outcome"],
                    json.loads(evidence["content"]),
                    completion=load_generation(json.loads(generation_blob["content"])).text,
                )
    batch_replay.verify_recovery_projections()
    for (run, phase), receipts in checkpoint_receipts.items():
        if (
            len(receipts) == len(sentinel_plans[run][0].cases)
            and sentinel_progress[run][phase] == "started"
        ):
            raise ValueError("Sentinel phase has a complete receipt roster without a result")
    for table in tables:
        expected = Counter(identity(dict(row)) for row in db.execute(f"SELECT * FROM {table}"))
        if observed[table] != expected:
            raise ValueError("Missing or duplicate event binding for " + table)
    return {"status": "verified", "tables": list(tables), "version": 1}
