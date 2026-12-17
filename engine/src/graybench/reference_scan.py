"""Append-only reference calibration evidence, separate from model scoring."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from graybench.contracts import ExtractionPolicy, NativeExceptionPolicy, NativeNamespacePolicy
from graybench.datasets import EXTERNAL_IDS, load_suite
from graybench.fs_paths import readable_path
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.ledger import StateError, now
from graybench.native_assembly import native_payload
from graybench.native_cohort import Suite, freeze_native_cohort, task_key
from graybench.native_judge import NativeJudge
from graybench.provenance import source_manifest

REFERENCE_EVENT_BYTES = 32 * 1024 * 1024
REFERENCE_PURPOSE = "reference interface calibration; not model scoring"


@contextmanager
def reference_evidence_lock(path, *, busy_message):
    lock_path = path.with_name(path.name + ".replay-lock")
    with closing(sqlite3.connect(lock_path, timeout=0, isolation_level=None)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise StateError(busy_message) from exc
        yield


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate reference JSON key")
        result[key] = value
    return result


def run_reference_scan(
    tasks, judge, output: Path, *, selection=None, resume_from=None, check_resume_event=None
):
    tasks = tuple(tasks)
    return run_evidence_cases(
        [(f"{t.public.suite}/{t.public.task_id}", t.digest, t) for t in tasks],
        lambda task: judge.evaluate(task, task.canonical_solution),
        output,
        purpose=REFERENCE_PURPOSE,
        selection=selection,
        resume_from=resume_from,
        check_resume_event=check_resume_event,
    )


def _native_reference_prefix_check(tasks, judge, cohort, selection):
    source = source_manifest()
    completed = 0

    def check(event):
        nonlocal completed
        if event["kind"] == "header":
            if (
                event["purpose"] != REFERENCE_PURPOSE
                or event["source"] != source
                or event["selection"] != selection
                or event["tasks"] != cohort.task_digests
            ):
                raise ValueError("Prior evidence differs from the frozen Native reference scan")
        elif event["kind"] == "started":
            if completed >= len(tasks) or event["task_key"] != task_key(tasks[completed]):
                raise ValueError("Prior Native reference tasks differ from the frozen order")
        elif event["kind"] == "result":
            task = tasks[completed]
            _, manifest = judge.configuration(task)
            if event["judge_digest"] != identity(manifest):
                raise ValueError("Prior Native reference result differs from the frozen judge")
            evidence = event["evidence"]
            completion = task.canonical_solution
            validate_judgment_result(
                event["outcome"],
                evidence,
                event["judge_digest"],
                completion=completion,
                require_completion=True,
            )
            payload = native_payload(
                task, completion, cohort.extraction, namespace_policy=cohort.namespace_policy
            )
            for field in ("code_sha256", "completion_digest_encoding", "extraction_method"):
                if evidence.get(field) != payload.get(field):
                    raise ValueError("Prior Native reference result differs from the frozen code")
            completed += 1

    return check


def run_native_reference_scan(
    cache: Path,
    output: Path,
    *,
    suite: Suite,
    image: str,
    extraction: ExtractionPolicy,
    exception_policy: NativeExceptionPolicy = "conservative_unattributed_v1",
    namespace_policy: NativeNamespacePolicy = "shared_globals_v1",
    task_keys: tuple[str, ...] = (),
    include_external: bool = False,
    docker: str = "docker",
    resume_from: Path | None = None,
):
    """Calibrate canonical answers in a frozen native cohort, never a model score."""
    pinned = load_suite(suite, cache)
    indexed = {task_key(task): task for task in pinned}
    if len(set(task_keys)) != len(task_keys) or set(task_keys) - indexed.keys():
        raise ValueError("Native reference selection has duplicate or unknown task keys")
    if task_keys:
        chosen = set(task_keys)
        tasks = tuple(task for task in pinned if task_key(task) in chosen)
        population = "custom_development"
    elif include_external:
        tasks = pinned
        population = "custom_development"
    else:
        tasks = tuple(
            task
            for task in pinned
            if int(task.public.task_id.rsplit("/", 1)[1]) not in EXTERNAL_IDS
        )
        population = "offline_143"
    if not include_external and any(
        int(task.public.task_id.rsplit("/", 1)[1]) in EXTERNAL_IDS for task in tasks
    ):
        raise ValueError("External-service reference tasks require --include-external")
    selected = {task_key(task) for task in tasks}
    excluded = {
        key: (
            "external_service"
            if int(key.rsplit("/", 1)[1]) in EXTERNAL_IDS
            else "out_of_scope_development"
        )
        for key in indexed
        if key not in selected
    }
    cohort = freeze_native_cohort(
        tasks,
        cache=cache,
        suite=suite,
        population=population,
        image=image,
        extraction=extraction,
        exception_policy=exception_policy,
        namespace_policy=namespace_policy,
        label="native reference calibration",
        excluded=excluded,
    )
    judge = NativeJudge(cohort, tasks, cache=cache, docker=docker)
    selection = {
        "track": cohort.track,
        "cohort": cohort.model_dump(mode="json"),
        "cohort_digest": cohort.digest,
        "include_external": include_external,
    }
    output = readable_path(output.parent.resolve() / output.name)
    busy_message = "Native reference evidence is already in use"
    with ExitStack() as locks:
        check = None
        if resume_from is not None:
            resume_from = readable_path(resume_from.resolve(strict=True))
            if output == resume_from:
                raise ValueError("Recovered Native reference scan requires a new evidence path")
            locks.enter_context(reference_evidence_lock(resume_from, busy_message=busy_message))
            check = _native_reference_prefix_check(tasks, judge, cohort, selection)
        locks.enter_context(reference_evidence_lock(output, busy_message=busy_message))
        result = run_reference_scan(
            tasks,
            judge,
            output,
            selection=selection,
            resume_from=resume_from,
            check_resume_event=check,
        )
    return {
        **result,
        "cohort_digest": cohort.digest,
        "exception_policy": cohort.exception_policy,
        "namespace_policy": cohort.namespace_policy,
    }


def run_evidence_cases(
    items,
    evaluate,
    output: Path,
    *,
    purpose,
    selection=None,
    expected_source_digest=None,
    max_event_bytes=REFERENCE_EVENT_BYTES,
    resume_from: Path | None = None,
    check_resume_event=None,
):
    items = tuple(items)
    keys = [item[0] for item in items]
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("Evidence scan requires unique, nonempty case keys")
    source = source_manifest()
    if expected_source_digest is not None and source["digest"] != expected_source_digest:
        raise ValueError("Evidence source differs from the frozen plan")
    prior = None
    if resume_from is not None:
        if check_resume_event is None:
            raise ValueError("Replay recovery requires a frozen evidence verifier")
        prior = inspect_reference_scan(
            resume_from,
            check_event=check_resume_event,
            max_event_bytes=max_event_bytes,
            allow_resume=True,
        )
        if prior["complete"]:
            raise ValueError("Previous replay is already complete")
    previous, sequence = "0" * 64, 0
    # New and recovered runs both reserve a fresh output. Keep every verified byte of a
    # recovered history, including an interrupted claim.
    with ExitStack() as files:
        if prior is not None:
            snapshot = files.enter_context(tempfile.TemporaryFile())
            copied = hashlib.sha256()
            with readable_path(resume_from).open("rb") as prefix:
                if os.fstat(prefix.fileno()).st_nlink != 1:
                    raise ValueError("Replay recovery requires a single filesystem link")
                while block := prefix.read(1024 * 1024):
                    copied.update(block)
                    sequence += block.count(b"\n")
                    snapshot.write(block)
            if copied.hexdigest() != prior["file_sha256"]:
                raise ValueError("Previous replay changed during recovery")
            snapshot.seek(0)
        stream = files.enter_context(output.open("xb"))

        def append(event):
            nonlocal previous, sequence
            sequence += 1
            payload = {"sequence": sequence, "previous": previous, "event": event}
            digest = identity(payload)
            encoded = canonical({**payload, "digest": digest}) + b"\n"
            if len(encoded) > max_event_bytes:
                raise ValueError("Evidence event exceeds its frozen byte limit")
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            previous = digest

        if prior is None:
            append(
                {
                    "kind": "header",
                    "purpose": purpose,
                    "created_at": now(),
                    "source": source,
                    "selection": selection or {},
                    "tasks": {key: digest for key, digest, _ in items},
                }
            )
        else:
            shutil.copyfileobj(snapshot, stream, length=1024 * 1024)
            previous = prior["chain_head"]
            append(
                {
                    "kind": "resumed",
                    "prior_sha256": prior["file_sha256"],
                    "interrupted_task": prior["pending_task"],
                    "at": now(),
                }
            )
            items = items[len(prior["results"]) :]
        for key, _, case in items:
            if source_manifest() != source:
                raise ValueError("Reference source changed during scan")
            append({"kind": "started", "task_key": key, "at": now()})
            result = evaluate(case)
            if source_manifest() != source:
                raise ValueError("Reference source changed during invocation")
            append(
                {
                    "kind": "result",
                    "task_key": key,
                    "outcome": result.outcome,
                    "judge_digest": result.judge_digest,
                    "evidence": result.evidence,
                    "at": now(),
                }
            )
        append({"kind": "complete", "at": now()})
    return inspect_reference_scan(
        output, max_event_bytes=max_event_bytes, allow_resume=prior is not None
    )


def inspect_reference_scan(
    path: Path, *, check_event=None, max_event_bytes=REFERENCE_EVENT_BYTES, allow_resume=False
):
    path = readable_path(path)
    previous, count, header, pending, results, complete = "0" * 64, 0, None, None, {}, False
    file_digest = hashlib.sha256()
    with path.open("rb") as stream:
        while line := stream.readline(max_event_bytes + 1):
            if len(line) > max_event_bytes:
                raise ValueError("Reference event exceeds inspection byte limit")
            if not line.endswith(b"\n"):
                raise ValueError("Truncated reference event; evidence requires adjudication")
            record = json.loads(line, object_pairs_hook=_unique_json_object)
            digest = record.pop("digest")
            count += 1
            if (
                record["sequence"] != count
                or record["previous"] != previous
                or identity(record) != digest
            ):
                raise ValueError("Reference evidence chain mismatch")
            previous = digest
            event = record["event"]
            if complete:
                raise ValueError("Unexpected events after completion")
            if event["kind"] == "header" and count == 1:
                header = event
            elif header and allow_resume and event["kind"] == "resumed":
                if (
                    set(event) != {"kind", "prior_sha256", "interrupted_task", "at"}
                    or event["interrupted_task"] != pending
                    or event["prior_sha256"] != file_digest.hexdigest()
                ):
                    raise ValueError("Reference recovery marker differs from its verified prefix")
                pending = None
            elif header and event["kind"] == "started" and pending is None:
                pending = event["task_key"]
                if pending not in header["tasks"] or pending in results:
                    raise ValueError("Unexpected or repeated reference task")
            elif header and event["kind"] == "result" and pending == event["task_key"]:
                if event["outcome"] not in {
                    "pass",
                    "fail",
                    "unsupported",
                    "candidate_error",
                    "infrastructure_error",
                    "timeout",
                }:
                    raise ValueError("Unknown reference outcome")
                results[pending] = event["outcome"]
                pending = None
            elif (
                header
                and event["kind"] == "complete"
                and pending is None
                and set(results) == set(header["tasks"])
            ):
                complete = True
            else:
                raise ValueError("Invalid reference event sequence")
            if check_event is not None:
                check_event(event)
            file_digest.update(line)
    if header is None:
        raise ValueError("Missing reference header")
    return {
        "complete": complete,
        "pending_task": pending,
        "planned": len(header["tasks"]),
        "results": results,
        "chain_head": previous,
        "purpose": header["purpose"],
        "file_sha256": file_digest.hexdigest(),
    }
