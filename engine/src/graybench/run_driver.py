"""Drive one experiment through the documented low-level commands.

Every step calls ``graybench.cli.main`` in process with the same arguments an
operator would type, and reads the JSON that command prints. The driver keeps
its own progress in a state file beside the ledger. On a rerun it checks the
ledger before each step, so a step interrupted after its command finished is
not repeated.
"""

import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from graybench.contracts import BATCH_ADAPTERS, OPENAI_BATCH_PATHS, ModelSpec
from graybench.experiment import CREATE_COMMANDS, SENTINEL_METHODS, Experiment
from graybench.identity import canonical

STATE_FILE = "graybench-run.json"
STATE_SCHEMA = "graybench-run-driver-v1"
COMMAND_LOG = "graybench-run-commands.jsonl"
LOCK_FILE = "graybench-run.lock"
SETUP = "setup.json"
SENTINEL_PLAN = "sentinels.json"
LEDGER = "run.sqlite"
BUNDLE = "bundle"
SUMMARY = "summary.json"
REPORT = "report.json"
RECOVERY = "See 'Campaigns and provenance' and 'Run a provider batch' in engine/README.md."
BATCH_PROVIDERS = {provider: endpoint for provider, endpoint in BATCH_ADAPTERS.values()}

LIVE_STEPS = (
    "plan",
    "sentinel_plan",
    "create",
    "controls_before",
    "dispatch",
    "controls_after",
    "summary",
    "bundle",
)
BATCH_STEPS = (
    "plan",
    "sentinel_plan",
    "create",
    "controls_before",
    "submit",
    "poll",
    "observe_after",
    "collect",
    "grade",
    "controls_after",
    "report",
    "bundle",
)


class DriverError(RuntimeError):
    """The driver cannot continue; the message says why and what to do."""


class _Stop(Exception):
    """Internal signal that ends this invocation with a reported state."""

    def __init__(self, result: dict):
        super().__init__(result.get("reason") or result["state"])
        self.result = result


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def check_supported(experiment: Experiment, dispatch: str) -> ModelSpec:
    """Reject track, adapter and control combinations the dispatch mode cannot run."""
    try:
        model = ModelSpec.model_validate_json(experiment.model.read_bytes())
    except OSError as exc:
        raise DriverError(f"Cannot read model spec {experiment.model}: {exc}") from exc
    except ValueError as exc:
        raise DriverError(f"Model spec {experiment.model} is invalid: {exc}") from exc
    if dispatch == "live":
        return model
    problems = []
    endpoint = BATCH_PROVIDERS.get(model.adapter)
    if endpoint is None:
        supported = ", ".join(sorted(BATCH_PROVIDERS))
        problems.append(
            f"adapter {model.adapter!r} has no batch route (batch supports {supported})"
        )
    elif model.base_url != endpoint:
        problems.append(f"batch {model.adapter} requires base_url {endpoint!r}")
    if not model.credential_env:
        problems.append("batch requires credential_env in the model spec")
    if model.discovery_policy != "required":
        problems.append("batch requires discovery_policy 'required'")
    if experiment.spec.sentinel is None:
        problems.append("batch requires [sentinel] controls")
    elif experiment.sentinel_method != "checkpointed":
        problems.append("batch requires sentinel method 'checkpointed'")
    if problems:
        raise DriverError(
            f"Experiment {experiment.name!r} cannot use batch dispatch: " + "; ".join(problems)
        )
    return model


@contextmanager
def _exclusive(path: Path):
    """Hold an OS file lock so two drivers cannot work on one run directory."""
    handle = path.open("a+b")
    try:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise DriverError(
                f"Another graybench run is using {path.parent}; wait for it to finish"
            ) from exc
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        handle.close()


def read_state(run_dir: Path) -> dict | None:
    path = run_dir / STATE_FILE
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise DriverError(f"Cannot read driver state {path}: {exc}") from exc
    if state.get("schema") != STATE_SCHEMA:
        raise DriverError(f"{path} is not a {STATE_SCHEMA} state file")
    return state


class Driver:
    def __init__(
        self,
        experiment: Experiment,
        *,
        dispatch: str | None = None,
        confirm_spend: bool = False,
        wait: bool = False,
        poll_interval: float = 60.0,
        max_steps: int | None = None,
        log=None,
    ):
        self.x = experiment
        self.dispatch = dispatch or experiment.spec.dispatch
        self.confirm_spend = confirm_spend
        self.wait = wait
        self.poll_interval = poll_interval
        self.max_steps = max_steps
        self.log = log or sys.stderr
        self.run_dir = experiment.run_dir
        self.setup = self.run_dir / SETUP
        self.sentinel_plan = self.run_dir / SENTINEL_PLAN if experiment.controls else None
        self.ledger = self.run_dir / LEDGER
        self.bundle = self.run_dir / BUNDLE
        self.state: dict = {}
        self.readonly = False

    # Command execution -------------------------------------------------------

    def say(self, message: str) -> None:
        print(f"graybench run: {message}", file=self.log, flush=True)

    def invoke(self, *argv) -> dict:
        """Run one low-level command in process and return its JSON output."""
        from graybench import cli

        argv = [str(part) for part in argv]
        self.say("graybench " + " ".join(argv))
        out, err = io.StringIO(), io.StringIO()
        entry = {"time": _now(), "argv": argv}
        try:
            with redirect_stdout(out), redirect_stderr(err):
                cli.main(argv)
        except SystemExit as exc:
            message = err.getvalue().strip().splitlines()
            detail = message[-1] if message else f"exit status {exc.code}"
            self._record(entry | {"error": detail})
            raise DriverError(f"`graybench {' '.join(argv[:2])}` failed: {detail}") from exc
        except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
            self._record(entry | {"error": f"{type(exc).__name__}: {exc}"})
            raise DriverError(
                f"`graybench {' '.join(argv[:2])}` failed: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
            if err.getvalue():
                self.log.write(err.getvalue())
        try:
            result = json.loads(out.getvalue())
        except ValueError as exc:
            raise DriverError(f"`graybench {argv[0]}` printed no JSON result") from exc
        self._record(entry | {"state": result.get("state") if isinstance(result, dict) else None})
        return result

    def _record(self, entry: dict) -> None:
        if self.readonly:
            return
        with (self.run_dir / COMMAND_LOG).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, sort_keys=True) + "\n")

    # State ------------------------------------------------------------------

    def save(self, **changes) -> None:
        self.state.update(changes, updated_at=_now())
        path = self.run_dir / STATE_FILE
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(self.state, indent=2, sort_keys=True) + "\n", "utf-8")
        os.replace(temporary, path)

    def complete(self, step: str) -> None:
        done = self.state.setdefault("completed_steps", [])
        if step not in done:
            done.append(step)
        self.save(last_completed_step=step, status="in_progress")

    def stop(self, state: str, reason: str | None = None, *, next_action: str, **detail):
        raise _Stop({"state": state, "reason": reason, "next": next_action, **detail})

    def _initial_state(self) -> dict:
        return {
            "schema": STATE_SCHEMA,
            "experiment": str(self.x.path),
            "name": self.x.name,
            "label": self.x.spec.label,
            "track": self.x.track,
            "dispatch": self.dispatch,
            "setup": SETUP,
            "sentinel_plan": SENTINEL_PLAN if self.sentinel_plan else None,
            "ledger": LEDGER,
            "run_id": None,
            "completed_steps": [],
            "last_completed_step": None,
            "status": "new",
            "created_at": _now(),
        }

    # Entry point --------------------------------------------------------------

    def run(self) -> dict:
        check_supported(self.x, self.dispatch)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        with _exclusive(self.run_dir / LOCK_FILE):
            self.state = read_state(self.run_dir) or self._initial_state()
            created = self.state.get("run_id") is not None
            if created and self.state["dispatch"] != self.dispatch:
                raise DriverError(
                    f"Run {self.state['run_id']} was created for {self.state['dispatch']} "
                    f"dispatch; use a new run_dir for {self.dispatch} dispatch"
                )
            controls = SENTINEL_PLAN if self.sentinel_plan else None
            if created and self.state.get("sentinel_plan") != controls:
                raise DriverError(
                    f"Experiment changed: run {self.state['run_id']} was created "
                    + ("with" if self.state.get("sentinel_plan") else "without")
                    + " [sentinel] controls. Restore the experiment or use a new run_dir."
                )
            self.state.update(dispatch=self.dispatch, sentinel_plan=controls)
            try:
                result = self._run()
            except _Stop as stop:
                result = stop.result
            except DriverError as exc:
                self.save(status="error", error=str(exc), next="Fix the error, then rerun")
                raise
            self.state.pop("error", None)
            self.save(
                status=result["state"],
                last_result={k: v for k, v in result.items() if k not in {"state", "next"}},
                next=result["next"],
            )
            return self.describe(result)

    def describe(self, result: dict) -> dict:
        return {
            **result,
            "experiment": self.x.name,
            "dispatch": self.dispatch,
            "run_dir": str(self.run_dir),
            "run_id": self.state.get("run_id"),
            "last_completed_step": self.state.get("last_completed_step"),
            "state_file": str(self.run_dir / STATE_FILE),
        }

    def _run(self) -> dict:
        self.x.images()
        self._plan()
        self._sentinel_plan()
        self._create()
        if self.dispatch == "live":
            return self._live()
        return self._batch()

    # Planning -----------------------------------------------------------------

    def _frozen(self, step: str, target: Path, command) -> None:
        """Write target once; on later runs require that a fresh plan is byte-identical."""
        if not target.exists():
            self.invoke(*command(target))
            self.complete(step)
            return
        scratch = Path(tempfile.mkdtemp(prefix=".replan-", dir=self.run_dir))
        try:
            fresh = scratch / target.name
            self.invoke(*command(fresh))
            if fresh.read_bytes() != target.read_bytes():
                raise DriverError(
                    f"Experiment changed: a fresh {step.replace('_', ' ')} differs from "
                    f"{target}. Restore the experiment, model spec, images and controls "
                    "that produced it, or use a new run_dir."
                )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        self.complete(step)

    def _plan(self) -> None:
        self._frozen("plan", self.setup, self.x.plan_command)

    def _sentinel_plan(self) -> None:
        if self.sentinel_plan is None:
            return

        def command(output):
            return [
                "sentinel-plan",
                self.setup,
                self.x.cache,
                self.x.controls,
                output,
                *SENTINEL_METHODS[self.x.sentinel_method],
            ]

        self._frozen("sentinel_plan", self.sentinel_plan, command)

    def _setup_document(self) -> dict:
        return json.loads(self.setup.read_text(encoding="utf-8"))

    def _create(self) -> None:
        if "create" in self.state.get("completed_steps", []) and self.state.get("run_id"):
            return
        sentinel = ["--sentinel-plan", self.sentinel_plan] if self.sentinel_plan else []
        if self.dispatch == "batch":
            run_id = self.state.get("run_id") or uuid4().hex
            # Save the predetermined ID first; batch create with it is idempotent.
            self.save(run_id=run_id)
            limits = []
            for field, value in self.x.spec.batch.model_dump().items():
                if value is not None:
                    limits += ["--" + field.replace("_", "-"), value]
            created = self.invoke(
                "batch",
                "create",
                self.setup,
                self.x.cache,
                self.ledger,
                *sentinel,
                "--run-id",
                run_id,
                *limits,
            )
            self.save(batch_route=created["batch_route"], shard_sizes=created["shard_sizes"])
        else:
            run_id = self.state.get("run_id")
            if run_id is None and self.ledger.exists():
                run_id = self._adopt_run()
            if run_id is None:
                created = self.invoke(
                    CREATE_COMMANDS[self.x.track], self.setup, self.x.cache, self.ledger, *sentinel
                )
                run_id = created["run_id"]
            self.save(run_id=run_id)
        self.complete("create")

    def _adopt_run(self) -> str | None:
        """Recover the run ID when a create finished but the state was not saved."""
        from graybench.ledger import Ledger

        with closing(Ledger(self.ledger, readonly=True)) as ledger:
            runs = [row[0] for row in ledger.db.execute("SELECT id FROM runs")]
            setup = canonical(self._setup_document())
            matching = [run for run in runs if canonical(ledger.context(run)["setup"]) == setup]
        if not runs:
            return None
        if len(runs) != 1 or len(matching) != 1:
            raise DriverError(
                f"{self.ledger} exists but the state file has no run ID, and the ledger does "
                "not hold exactly one run of this setup. Move the ledger aside or rerun in a "
                "new run_dir."
            )
        self.say(f"adopting run {matching[0]} found in {self.ledger}")
        return matching[0]

    # Live dispatch ------------------------------------------------------------

    def _docker(self) -> list[str]:
        return ["--docker", self.x.spec.docker] if self.x.spec.docker != "docker" else []

    def _summary(self) -> dict:
        return self.invoke("summary", self.ledger, self.state["run_id"])

    def _sentinel(self, phase: str, summary: dict) -> None:
        sentinels = summary.get("sentinels")
        if sentinels is None or sentinels[phase] == "passed":
            return
        if sentinels[phase] == "failed":
            self.stop(
                "stopped",
                f"controls_{phase}_failed",
                next_action="The reference controls failed; the run stays unscored. " + RECOVERY,
            )
        run_id = self.state["run_id"]
        result = self.invoke(
            "sentinel-check",
            self.ledger,
            run_id,
            self.x.cache,
            self.x.controls,
            "--phase",
            phase,
            *self._docker(),
        )
        if result.get("state") != "passed":
            self.stop(
                "stopped",
                result.get("reason") or f"controls_{phase}_{result.get('state')}",
                next_action=f"Inspect the {phase} controls, then rerun. " + RECOVERY,
                controls=result,
            )

    def _live_dispatch_plan(self, summary: dict) -> dict:
        setup = self._setup_document()["protocol"]
        model = setup["model"]
        return {
            "mode": "live",
            "adapter": model["adapter"],
            "model": model["model"],
            "base_url": model["base_url"],
            "tasks": summary["scheduled_tasks"],
            "repeats": setup["repeats"],
            "planned_samples": summary["planned_samples"],
            "samples_to_dispatch": summary["planned_samples"] - summary["returned_samples"],
        }

    def _live(self) -> dict:
        run_id = self.state["run_id"]
        summary = self._summary()
        self._sentinel("before", summary)
        self.complete("controls_before")
        summary = self._summary()
        dispatched = summary["complete"] or (
            summary["judged_samples"] == summary["planned_samples"]
            and "sentinel_after_pending" in summary["score_blockers"]
        )
        if not dispatched:
            plan = self._live_dispatch_plan(summary)
            if plan["samples_to_dispatch"] > 0:
                if not self.confirm_spend:
                    self._gate(plan)
                observed = self.invoke("campaign-observe", self.ledger, run_id)
                if observed.get("status") == "unresolved":
                    self.stop(
                        "stopped",
                        "model_discovery_unresolved",
                        next_action="Model metadata is unresolved; dispatch is blocked. "
                        + RECOVERY,
                        observation=observed,
                    )
            steps = ["--max-steps", self.max_steps] if self.max_steps else []
            result = self.invoke(
                "campaign-run", self.ledger, run_id, self.x.cache, *steps, *self._docker()
            )
            reason = result.get("reason")
            if result["state"] == "deferred":
                self.stop(
                    "deferred",
                    "retry_window",
                    next_action=f"Rerun after {result.get('not_before')} to continue dispatch",
                    not_before=result.get("not_before"),
                )
            if result["state"] != "complete" and reason != "sentinel_after_pending":
                resumable = reason in {"step_limit", "predispatch_metadata_unavailable"}
                self.stop(
                    "stopped",
                    reason,
                    next_action=(
                        "Rerun to continue dispatch"
                        if resumable
                        else f"campaign-run stopped with {reason!r}. " + RECOVERY
                    ),
                    steps_called=result.get("steps_called"),
                    last_step=result.get("last_step"),
                )
        self.complete("dispatch")
        self._sentinel("after", self._summary())
        self.complete("controls_after")
        summary = self._summary()
        (self.run_dir / SUMMARY).write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
        self.complete("summary")
        bundle = self._bundle()
        return {
            "state": "complete",
            "reason": None,
            "next": "Nothing to do. The bundle and its manifest digest are recorded.",
            "score": _live_score(summary),
            **bundle,
        }

    def _gate(self, plan: dict) -> None:
        self.say(
            "spend gate: would dispatch {} sample(s) to {} model {!r}. "
            "Rerun with --confirm-spend.".format(
                plan["samples_to_dispatch"], plan["adapter"], plan["model"]
            )
        )
        self.stop(
            "confirmation_required",
            "confirm_spend_required",
            next_action="Rerun with --confirm-spend to start provider dispatch",
            dispatch_plan=plan,
        )

    def _bundle(self) -> dict:
        digest = self.state.get("manifest_sha256")
        if digest is None:
            if self.bundle.exists():
                raise DriverError(
                    f"{self.bundle} exists but the state file has no manifest digest. "
                    "Move it aside and rerun to export a fresh bundle."
                )
            exported = self.invoke("ledger-bundle", self.ledger, self.bundle)
            digest = exported["manifest_sha256"]
            self.save(bundle=BUNDLE, manifest_sha256=digest)
        if "bundle" not in self.state.get("completed_steps", []):
            if self.dispatch == "batch":
                replayed = self.invoke(
                    "batch",
                    "replay",
                    self.bundle,
                    self.state["run_id"],
                    "--manifest-sha256",
                    digest,
                )
                saved = json.loads((self.run_dir / REPORT).read_text(encoding="utf-8"))
                if replayed != saved:
                    raise DriverError("The bundle replay differs from the saved batch report")
            else:
                self.invoke(
                    "ledger-bundle-verify", self.bundle, "--expected-manifest-digest", digest
                )
            self.complete("bundle")
        return {"bundle": str(self.bundle), "manifest_sha256": digest}

    # Batch dispatch -----------------------------------------------------------

    def _batch_status(self) -> list[dict]:
        return self.invoke("batch", "status", self.ledger, self.state["run_id"])["shards"]

    def _batch_report(self) -> dict:
        return self.invoke("batch", "report", self.ledger, self.state["run_id"])

    def _batch_controls(self, phase: str, report: dict) -> None:
        current = report.get("controls", {}).get(phase)
        if current == "passed":
            return
        if current == "failed":
            self.stop(
                "stopped",
                f"controls_{phase}_failed",
                next_action="The batch controls failed; the run stays unscored. " + RECOVERY,
            )
        result = self.invoke(
            "batch",
            "control",
            self.ledger,
            self.state["run_id"],
            self.x.cache,
            self.x.controls,
            "--phase",
            phase,
            *self._docker(),
        )
        if result.get("state") != "passed":
            self.stop(
                "stopped",
                result.get("reason") or f"controls_{phase}_{result.get('state')}",
                next_action=f"Inspect the {phase} batch controls, then rerun. " + RECOVERY,
                controls=result,
            )

    def _batch_dispatch_plan(self, shards: list[dict], waiting: list[dict]) -> dict:
        model = self._setup_document()["protocol"]["model"]
        return {
            "mode": "batch",
            "adapter": model["adapter"],
            "model": model["model"],
            "base_url": model["base_url"],
            "batch_route": self.state.get("batch_route"),
            "shards": [{"index": s["index"], "items": s["items"]} for s in waiting],
            "planned_samples": sum(s["items"] for s in shards),
            "samples_to_dispatch": sum(s["items"] for s in waiting),
        }

    def _blocked_shard(self, shard: dict) -> None:
        index, state = shard["index"], shard["state"]
        advice = {
            "submission_unconfirmed": (
                "The submission response was lost. Find the job ID with the provider, then run "
                f"`graybench batch recover LEDGER RUN_ID {index} JOB_ID` and rerun."
            ),
            "upload_unconfirmed": (
                "The input upload response was lost. Resolve it with the low-level commands."
            ),
        }.get(state, f"Shard {index} is in state {state!r}.")
        self.stop("stopped", state, next_action=advice + " " + RECOVERY, shard=index)

    def _submit(self, shards: list[dict]) -> None:
        run_id = self.state["run_id"]
        for shard in shards:
            if shard["state"] not in {"ready", "accepted"}:
                self._blocked_shard(shard)
            if shard["state"] == "ready" and shard.get("input", {}).get("state") in {
                "upload_unconfirmed",
                "input_conflict",
            }:
                self._blocked_shard({**shard, "state": shard["input"]["state"]})
        waiting = [shard for shard in shards if shard["state"] == "ready"]
        if waiting and not self.confirm_spend:
            self._gate(self._batch_dispatch_plan(shards, waiting))
        openai = self.state.get("batch_route") in OPENAI_BATCH_PATHS
        for shard in waiting:
            index = shard["index"]
            if openai:
                current = shard["input"]
                for _ in range(2):
                    if current["state"] == "input_verified":
                        break
                    current = self.invoke("batch", "prepare-input", self.ledger, run_id, index)
                if current["state"] != "input_verified":
                    self._blocked_shard({**shard, "state": current["state"]})
            if shard["model_metadata"]["before"] != "observed":
                observed = self.invoke(
                    "batch", "observe", self.ledger, run_id, index, "--phase", "before"
                )
                if observed.get("before") != "observed":
                    self.stop(
                        "stopped",
                        "model_metadata_before_unavailable",
                        next_action="The provider did not report model metadata; rerun to retry",
                        shard=index,
                    )
            submitted = self.invoke("batch", "submit", self.ledger, run_id, index)
            if submitted["state"] != "accepted":
                self._blocked_shard({**shard, "state": submitted["state"]})
        self.complete("submit")

    def _poll(self) -> list[dict]:
        run_id = self.state["run_id"]
        while True:
            for shard in self._batch_status():
                if shard.get("terminal_conflict"):
                    self.stop(
                        "stopped",
                        "terminal_conflict",
                        next_action="The provider reported conflicting terminal states. "
                        + RECOVERY,
                        shard=shard["index"],
                    )
                if shard["state"] == "accepted" and not shard.get("terminal"):
                    self.invoke("batch", "poll", self.ledger, run_id, shard["index"])
            shards = self._batch_status()
            if all(shard.get("terminal") for shard in shards):
                self.complete("poll")
                return shards
            if not self.wait:
                self.stop(
                    "waiting",
                    "batch_jobs_running",
                    next_action="Rerun to poll again, or pass --wait to poll until done",
                    shards=[
                        {
                            "index": shard["index"],
                            "job_id": shard.get("job_id"),
                            "provider_state": shard.get("provider_state"),
                            "terminal": bool(shard.get("terminal")),
                        }
                        for shard in shards
                    ],
                )
            self.say(f"waiting {self.poll_interval:g} s before the next poll")
            time.sleep(self.poll_interval)

    def _batch(self) -> dict:
        run_id = self.state["run_id"]
        self._batch_controls("before", self._batch_report())
        self.complete("controls_before")
        self._submit(self._batch_status())
        shards = self._poll()
        for shard in shards:
            if shard["model_metadata"]["after"] != "observed":
                observed = self.invoke(
                    "batch", "observe", self.ledger, run_id, shard["index"], "--phase", "after"
                )
                if observed.get("after") != "observed":
                    self.stop(
                        "stopped",
                        "model_metadata_after_unavailable",
                        next_action="The provider did not report model metadata; rerun to retry",
                        shard=shard["index"],
                    )
        self.complete("observe_after")
        report = self._batch_report()
        graded = "batch_judgments_incomplete_or_unresolved" not in report["score_blockers"]
        if not graded:
            collected = self.invoke("batch", "collect", self.ledger, run_id)
            if collected.get("state") != "imported":
                self.stop(
                    "stopped",
                    collected.get("reason"),
                    next_action="The provider results are incomplete. " + RECOVERY,
                    collect=collected,
                )
            self.complete("collect")
            grade = self.invoke(
                "batch", "grade", self.ledger, run_id, self.x.cache, *self._docker()
            )
            last = grade.get("last_step", {})
            if grade.get("state") != "finished" or last.get("state") != "judgments_complete":
                self.stop(
                    "stopped",
                    grade.get("reason"),
                    next_action=f"Grading stopped with {grade.get('reason')!r}. " + RECOVERY,
                    grade=grade,
                )
            report = self._batch_report()
        self.complete("collect")
        self.complete("grade")
        self._batch_controls("after", report)
        self.complete("controls_after")
        report = self._batch_report()
        (self.run_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", "utf-8")
        self.complete("report")
        bundle = self._bundle()
        return {
            "state": "complete",
            "reason": None,
            "next": "Nothing to do. The bundle and its manifest digest are recorded.",
            "score": {
                key: report.get(key)
                for key in ("score_status", "pass_at_1", "planned", "score_blockers")
            },
            **bundle,
        }


def _live_score(summary: dict) -> dict:
    return {
        key: summary.get(key)
        for key in ("score_status", "pass_at_1", "passes", "planned_samples", "score_blockers")
    }


def run_experiment(experiment: Experiment, **options) -> dict:
    return Driver(experiment, **options).run()


def experiment_status(experiment: Experiment) -> dict:
    """Report saved progress, the run's current results and what a rerun will do."""
    driver = Driver(experiment)
    driver.readonly = True
    state = read_state(experiment.run_dir)
    result = {
        "experiment": experiment.name,
        "run_dir": str(experiment.run_dir),
        "dispatch": (state or {}).get("dispatch") or driver.dispatch,
    }
    if state is None:
        return {
            **result,
            "state": None,
            "next": "graybench run will plan the experiment and create the run",
        }
    result["state"] = state
    steps = BATCH_STEPS if state["dispatch"] == "batch" else LIVE_STEPS
    if state.get("sentinel_plan") is None:
        steps = tuple(step for step in steps if step != "sentinel_plan")
    done = state.get("completed_steps", [])
    result["remaining_steps"] = [step for step in steps if step not in done]
    run_id = state.get("run_id")
    ledger = experiment.run_dir / state.get("ledger", LEDGER)
    driver.state = state
    if run_id and ledger.exists():
        driver.log = io.StringIO()
        try:
            if state["dispatch"] == "batch":
                result["shards"] = driver.invoke("batch", "status", ledger, run_id)["shards"]
                result["report"] = driver.invoke("batch", "report", ledger, run_id)
            else:
                result["summary"] = driver.invoke("summary", ledger, run_id)
        except DriverError as exc:
            result["read_error"] = str(exc)
    result["next"] = state.get("next") or "graybench run will continue from the next step"
    return result
