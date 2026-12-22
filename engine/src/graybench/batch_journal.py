"""Commit batch creation intent once and retain the verified job ID for recovery."""

from hashlib import sha256

from graybench.batch_evidence import (
    AnthropicRecoveryRead,
    BatchAcceptance,
    BatchCreateRequest,
    BatchCreationClaim,
    BatchPollObservation,
    BatchRead,
    BatchRegistration,
    bind_creation,
    bound_batch_id,
    inspect_batch_creation_capture,
    inspect_batch_poll,
    inspect_batch_recovery,
    poll_path,
    result_file_paths,
    terminal_poll_groups,
    verify_batch_read,
)
from graybench.batch_input import OpenAIInputProgress
from graybench.batch_plan import batch_payload
from graybench.batch_results import (
    BatchImportedResults,
    BatchResults,
    choose_result_files,
    completed_batch_import,
    reconcile_batch,
)
from graybench.contracts import (
    ANTHROPIC_BATCH_ROUTE,
    MAX_BATCH_RECEIPT_BYTES,
    OPENAI_BATCH_PATHS,
    OPENAI_RESPONSES_BATCH_ROUTE,
)
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError, now
from graybench.providers import adapter
from graybench.transport import Transport, _escaped_json_contains_credential, parse_provider_json


class BatchJournal:
    def __init__(self, ledger: Ledger):
        self.ledger = ledger

    def register(
        self, protocol, roster, requests, *, control_context=None, peer_run_id=None
    ) -> None:
        registration = BatchRegistration(
            protocol=protocol,
            roster=roster,
            requests=requests,
            control_context=control_context,
            peer_run_id=peer_run_id,
        )
        registration.verify_roster()
        run_id = roster.run_id
        with self.ledger.transaction():
            if self.ledger.db.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
                raise StateError("Batch roster cannot reuse a synchronous run ID")
            prior = self.ledger.db.execute(
                "SELECT content FROM batch_registrations WHERE run_id=?", (run_id,)
            ).fetchone()
            if prior is not None:
                if prior["content"] != registration.digest:
                    previous = self._registration(run_id)
                    excluded = {"control_context": {"environment"}}
                    if canonical(previous.model_dump(mode="json", exclude=excluded)) != canonical(
                        registration.model_dump(mode="json", exclude=excluded)
                    ):
                        raise StateError("Batch run ID is already bound to a different roster")
                return
            content = self.ledger._blob(registration.model_dump(mode="json"))
            self.ledger.db.execute(
                "INSERT INTO batch_registrations VALUES (?,?,?)", (run_id, content, now())
            )
            self.ledger._event("batch_registered", run_id=run_id, content=content)

    def _registration(self, run_id: str) -> BatchRegistration:
        row = self.ledger.db.execute(
            "SELECT r.content, b.content AS registry FROM batch_registrations r "
            "JOIN blobs b ON r.content=b.digest WHERE r.run_id=?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise StateError("Batch roster is not registered")
        registration = BatchRegistration.model_validate_json(row["registry"])
        if registration.digest != row["content"] or registration.roster.run_id != run_id:
            raise StateError("Batch registration digest or run identity differs")
        return registration

    def _step(self, run_id, index, stage):
        return self.ledger.db.execute(
            "SELECT * FROM batch_job_steps WHERE run_id=? AND shard_index=? AND stage=?",
            (run_id, index, stage),
        ).fetchone()

    def _append(self, run_id, index, stage, artifact, job_id=None):
        content = self.ledger._blob(artifact.model_dump(mode="json"))
        self.ledger.db.execute(
            "INSERT INTO batch_job_steps VALUES (?,?,?,?,?,?)",
            (run_id, index, stage, content, job_id, now()),
        )
        self.ledger._event(
            f"batch_creation_{stage}", run_id=run_id, shard_index=index, content=content
        )

    def claim_creation(
        self,
        run_id: str,
        index: int,
        *,
        input_file_id: str | None = None,
        verified_file_bytes: bytes | None = None,
    ) -> BatchCreateRequest:
        """Return a create request only after exclusive intent commits."""
        if verified_file_bytes is not None and type(verified_file_bytes) is not bytes:
            raise StateError("Verified uploaded file evidence must be exact bytes")
        readback = (
            sha256(verified_file_bytes).hexdigest() if verified_file_bytes is not None else None
        )
        from graybench.batch_metadata import batch_metadata_lock, require_batch_metadata_before

        registration = self._registration(run_id)
        with batch_metadata_lock(self.ledger, registration, index), self.ledger.transaction():
            registration.shard(index)
            if self._step(run_id, index, "claimed") is not None:
                raise StateError("Batch creation is already claimed")
            self._require_dispatch(registration)
            require_batch_metadata_before(self, registration, index)
            try:
                if registration.protocol.generation.route in OPENAI_BATCH_PATHS:
                    progress = self._openai_input(registration, index)
                    if progress.steps or (
                        registration.protocol.generation.route == OPENAI_RESPONSES_BATCH_ROUTE
                    ):
                        progress.require_verified(input_file_id, readback)
                create, claim = bind_creation(
                    registration, index, input_file_id=input_file_id, file_read_sha256=readback
                )
            except ValueError as exc:
                raise StateError(str(exc)) from exc
            self._append(run_id, index, "claimed", claim)
        return create

    def record_acceptance(
        self,
        run_id: str,
        index: int,
        *,
        method: str,
        path: str,
        http_status: int,
        body: bytes,
    ) -> None:
        """Bind the operation from a direct creation or read-only job response."""
        if type(body) is not bytes or len(body) > MAX_BATCH_RECEIPT_BYTES:
            raise StateError("Invalid batch acceptance body")
        try:
            acceptance = BatchAcceptance(
                method=method, path=path, http_status=http_status, body=body.decode("utf-8")
            )
        except ValueError as exc:
            raise StateError("Invalid batch acceptance receipt") from exc
        with self.ledger.transaction():
            registration = self._registration(run_id)
            registration.shard(index)
            if (
                registration.control_context is not None
                or registration.protocol.generation.route
                in {ANTHROPIC_BATCH_ROUTE, OPENAI_RESPONSES_BATCH_ROUTE}
            ):
                raise StateError("Guarded batch acceptance requires a captured provider request")
            claimed = self._step(run_id, index, "claimed")
            if claimed is None:
                raise StateError("Batch acceptance requires a prior creation claim")
            claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
            try:
                job_id = bound_batch_id(registration, index, claim, acceptance)
            except ValueError as exc:
                raise StateError(str(exc)) from exc
            if (
                self._creation_capture_row(run_id, index)
                or self.ledger.db.execute(
                    "SELECT 1 FROM batch_recovery_reads WHERE run_id=? AND shard_index=? LIMIT 1",
                    (run_id, index),
                ).fetchone()
            ):
                raise StateError("Batch acceptance requires its authenticated HTTP capture")
            prior = self._step(run_id, index, "accepted")
            if prior is not None:
                if prior["content"] != acceptance.digest:
                    raise StateError("Batch acceptance receipt is already recorded")
                return
            if self.ledger.db.execute(
                "SELECT 1 FROM batch_job_steps WHERE provider_job_id=?", (job_id,)
            ).fetchone():
                raise StateError("Provider batch ID is already registered")
            self._append(run_id, index, "accepted", acceptance, job_id)

    def _transport_request(self, registration, index, transport, *, response_limit=None):
        model = registration.protocol.evaluation.model
        if transport.spec != model:
            raise StateError("Batch transport differs from the frozen model")
        if response_limit is None:
            response_limit = registration.protocol.generation.max_response_bytes
        if transport.max_response_bytes != response_limit:
            raise StateError("Batch transport differs from the frozen batch response limit")

        shard = registration.shard(index)
        request = registration.requests[shard.items[0].task_key]
        if (
            request.public_headers is None
            or request.credential_header_names is None
            or request.adapter_code_digest is None
        ):
            raise StateError("Batch transport requires frozen request headers and adapter code")
        return request

    def _exchange(
        self,
        request,
        transport,
        method,
        path,
        body=None,
        *,
        json_lines=False,
        upload=None,
        read_adapter_digest=None,
    ):
        http_status, evidence = transport._exchange(
            method,
            path,
            body,
            adapter(transport.spec.adapter),
            request.public_headers,
            request.credential_header_names,
            request.adapter_code_digest if read_adapter_digest is None else read_adapter_digest,
            upload=upload,
        )
        raw = evidence["response_body"]
        if raw is not None and (
            sha256(raw.encode("utf-8")).hexdigest() != evidence.get("decoded_body_sha256")
            or (
                transport.secret
                and any(
                    _escaped_json_contains_credential(line, transport.secret)
                    for line in (raw.split("\n") if json_lines else (raw,))
                )
            )
        ):
            evidence.update(
                response_body=None,
                error_type="CredentialEcho",
                error="Batch response contained a credential",
            )
        return BatchRead(http_status=http_status, evidence=evidence)

    def _read(self, registration, index, path, transport, *, json_lines=False) -> BatchRead:
        request = self._transport_request(registration, index, transport)
        return self._exchange(request, transport, "GET", path, json_lines=json_lines)

    def _creation_capture_row(self, run_id, index):
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_creation_captures'"
        ).fetchone()
        if table is None:
            return None
        return self.ledger.db.execute(
            "SELECT * FROM batch_creation_captures WHERE run_id=? AND shard_index=?",
            (run_id, index),
        ).fetchone()

    def creation_capture(self, run_id: str, index: int) -> BatchRead | None:
        """Return the stored HTTP response from the original creation attempt."""
        row = self._creation_capture_row(run_id, index)
        return BatchRead.model_validate(self.ledger.blob(row["content"])) if row else None

    def _observed_job_ids(self, run_id, index, accepted):
        ids = {accepted} if accepted is not None else set()
        posted = self._creation_capture_row(run_id, index)
        if posted is not None and posted["provider_job_id"] is not None:
            ids.add(posted["provider_job_id"])
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_recovery_reads'"
        ).fetchone()
        if table is not None:
            rows = self.ledger.db.execute(
                "SELECT DISTINCT observed_job_id FROM batch_recovery_reads "
                "WHERE run_id=? AND shard_index=? AND observed_job_id IS NOT NULL",
                (run_id, index),
            )
            ids.update(row["observed_job_id"] for row in rows)
        return ids

    def _admit_observed_job(self, run_id, index, observed):
        if observed is None or self.status(run_id, index)["state"] != "submission_unconfirmed":
            return
        acceptance, job_id = observed
        prior = self.ledger.db.execute(
            "SELECT 1 FROM batch_job_steps WHERE provider_job_id=?", (job_id,)
        ).fetchone()
        if prior is None:
            self._append(run_id, index, "accepted", acceptance, job_id)

    def _openai_input(self, registration, index):
        progress = OpenAIInputProgress(registration, index)
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_input_steps'"
        ).fetchone()
        if table is not None:
            records = self.ledger.db.execute(
                "SELECT ordinal,stage,content FROM batch_input_steps "
                "WHERE run_id=? AND shard_index=? ORDER BY ordinal",
                (registration.roster.run_id, index),
            ).fetchall()
            for row in records:
                progress.record(row["ordinal"], row["stage"], self.ledger.blob(row["content"]))
        return progress

    def _record_input(self, run_id, index, progress, stage, value):
        ordinal = progress.steps + 1
        progress.record(ordinal, stage, value)
        content = self.ledger._blob(value)
        self.ledger.db.execute(
            "INSERT INTO batch_input_steps VALUES (?,?,?,?,?,?)",
            (run_id, index, ordinal, stage, content, now()),
        )
        self.ledger._event(
            "batch_input_step", run_id=run_id, shard_index=index, ordinal=ordinal, content=content
        )

    def input_status(self, run_id: str, index: int) -> dict:
        registration = self._registration(run_id)
        if registration.protocol.generation.route not in OPENAI_BATCH_PATHS:
            raise StateError("Only OpenAI Batch uses an uploaded input file")
        return self._openai_input(registration, index).status()

    def prepare_input(self, run_id: str, index: int, transport: Transport) -> dict:
        """Upload once, then record one authenticated file readback per call as needed."""
        registration = self._registration(run_id)
        if registration.protocol.generation.route not in OPENAI_BATCH_PATHS:
            raise StateError("Only OpenAI Batch uses an uploaded input file")
        request = self._transport_request(registration, index, transport)
        with self.ledger.transaction():
            progress = self._openai_input(registration, index)
            pending_upload = not progress.steps
            if pending_upload:
                self._require_dispatch(registration)
                if self._step(run_id, index, "claimed") is not None:
                    raise StateError("OpenAI input must be prepared before batch creation")
                self._record_input(run_id, index, progress, "claimed", progress.claim())
        if pending_upload:
            capture = self._exchange(request, transport, "POST", "/files", upload=progress.upload)
            with self.ledger.transaction():
                current = self._openai_input(registration, index)
                self._record_input(
                    run_id, index, current, "uploaded", capture.model_dump(mode="json")
                )
                progress = current
        if progress.status()["state"] != "uploaded":
            return progress.status()
        capture = self._exchange(request, transport, "GET", progress.path, json_lines=True)
        with self.ledger.transaction():
            current = self._openai_input(registration, index)
            self._record_input(run_id, index, current, "read", capture.model_dump(mode="json"))
            return current.status()

    def _require_dispatch(self, registration):
        from graybench.batch_controls import require_batch_dispatch
        from graybench.batch_pair import require_batch_pair_ready

        require_batch_pair_ready(self, registration)
        require_batch_dispatch(self, registration)

    def submit(self, run_id: str, index: int, transport: Transport) -> dict:
        """Dispatch one authenticated batch POST and retain the receipt even on failure."""
        registration = self._registration(run_id)
        request = self._transport_request(registration, index, transport)
        options = {}
        if registration.protocol.generation.route in OPENAI_BATCH_PATHS:
            progress = self._openai_input(registration, index)
            try:
                progress.require_verified(progress.file_id, progress.shard.input_sha256)
            except ValueError as exc:
                raise StateError(str(exc)) from exc
            options = {
                "input_file_id": progress.file_id,
                "verified_file_bytes": batch_payload(
                    registration.protocol,
                    registration.roster,
                    registration.requests,
                    shard_index=index,
                ),
            }
        create = self.claim_creation(run_id, index, **options)
        capture = self._exchange(
            request,
            transport,
            "POST",
            create.path,
            parse_provider_json(create.body.decode("utf-8")),
        )
        with self.ledger.transaction():
            claimed = self._step(run_id, index, "claimed")
            claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
            observed = inspect_batch_creation_capture(registration, index, claim, capture)
            job_id = observed[1] if observed else None
            content = self.ledger._blob(capture.model_dump(mode="json"))
            self.ledger.db.execute(
                "INSERT INTO batch_creation_captures VALUES (?,?,?,?,?)",
                (run_id, index, content, job_id, now()),
            )
            self.ledger._event(
                "batch_creation_captured", run_id=run_id, shard_index=index, content=content
            )
            self._admit_observed_job(run_id, index, observed)
            if observed and registration.protocol.generation.route == ANTHROPIC_BATCH_ROUTE:
                self._attach_anthropic_recovery_results(registration, index, observed[1])
        return self.status(run_id, index)

    def recover(self, run_id: str, index: int, job_id: str, transport: Transport) -> dict:
        """Read and bind a known job after an uncertain create, issuing no POST."""
        registration = self._registration(run_id)
        request = self._transport_request(registration, index, transport)
        try:
            path = poll_path(registration, job_id)
        except ValueError as exc:
            raise StateError(str(exc)) from exc
        current = self.status(run_id, index)
        if current["state"] == "accepted" and current["job_id"] == job_id:
            return current
        if current["state"] != "submission_unconfirmed":
            raise StateError("Batch recovery requires an unconfirmed creation claim")
        if not transport.secret or not request.credential_header_names:
            raise StateError("Batch recovery requires the frozen credential")
        claimed = self._step(run_id, index, "claimed")
        claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
        if registration.protocol.generation.route in OPENAI_BATCH_PATHS:
            try:
                self._openai_input(registration, index).require_verified(
                    claim.input_file_id, claim.file_read_sha256
                )
            except ValueError as exc:
                raise StateError(str(exc)) from exc
        job_read = self._exchange(request, transport, "GET", path)
        capture = job_read
        if registration.protocol.generation.route == ANTHROPIC_BATCH_ROUTE:
            result_path = inspect_batch_poll(
                registration, index, claim, job_id, job_read
            ).result_path
            result_read = (
                self._read(registration, index, result_path, transport, json_lines=True)
                if result_path is not None
                else None
            )
            capture = AnthropicRecoveryRead(job=job_read, results=result_read)
        observed = inspect_batch_recovery(registration, index, claim, job_id, capture)
        with self.ledger.transaction():
            ordinal = self.ledger.db.execute(
                "SELECT COALESCE(max(ordinal),0)+1 FROM batch_recovery_reads "
                "WHERE run_id=? AND shard_index=?",
                (run_id, index),
            ).fetchone()[0]
            content = self.ledger._blob(capture.model_dump(mode="json"))
            self.ledger.db.execute(
                "INSERT INTO batch_recovery_reads VALUES (?,?,?,?,?,?,?)",
                (run_id, index, ordinal, job_id, observed[1] if observed else None, content, now()),
            )
            self.ledger._event(
                "batch_recovery_read",
                run_id=run_id,
                shard_index=index,
                ordinal=ordinal,
                content=content,
            )
            self._admit_observed_job(run_id, index, observed)
            if isinstance(capture, AnthropicRecoveryRead):
                self._attach_anthropic_recovery_results(registration, index, job_id)
        return self.status(run_id, index)

    def _attach_anthropic_recovery_results(self, registration, index, job_id):
        """Once a job is bound, all its recovered terminal and file reads count."""
        run_id = registration.roster.run_id
        status = self.status(run_id, index)
        if status["state"] != "accepted" or status["job_id"] != job_id:
            return
        reads = self.ledger.db.execute(
            "SELECT content FROM batch_recovery_reads "
            "WHERE run_id=? AND shard_index=? AND searched_job_id=? ORDER BY ordinal",
            (run_id, index, job_id),
        ).fetchall()
        claimed = self._step(run_id, index, "claimed")
        claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
        for row in reads:
            capture = AnthropicRecoveryRead.model_validate(self.ledger.blob(row["content"]))
            observation = inspect_batch_poll(registration, index, claim, job_id, capture.job)
            if not observation.terminal:
                continue
            job_receipt = capture.job.digest
            if not self.ledger.db.execute(
                "SELECT 1 FROM batch_polls WHERE run_id=? AND shard_index=? AND content=? LIMIT 1",
                (run_id, index, job_receipt),
            ).fetchone():
                self._record_poll(registration, index, job_id, capture.job)
            if capture.results is None:
                continue
            terminal = self.status(run_id, index).get("terminal_receipt", job_receipt)
            if not self.ledger.db.execute(
                "SELECT 1 FROM batch_result_reads WHERE run_id=? AND shard_index=? "
                "AND role='output' AND terminal_receipt=? AND content=? LIMIT 1",
                (run_id, index, terminal, capture.results.digest),
            ).fetchone():
                self._record_result_read(run_id, index, "output", terminal, capture.results)

    def poll(self, run_id: str, index: int, transport: Transport) -> dict:
        """Perform one bounded GET on the accepted job and retain its capture."""
        registration = self._registration(run_id)
        current = self.status(run_id, index)
        if current["state"] != "accepted":
            raise StateError("Batch polling requires an accepted job ID")
        if current.get("terminal"):
            return current
        capture = self._read(registration, index, current["poll_path"], transport)
        with self.ledger.transaction():
            self._record_poll(registration, index, current["job_id"], capture)
        return self.status(run_id, index)

    def _record_poll(self, registration, index, job_id, capture):
        run_id = registration.roster.run_id
        claimed = self._step(run_id, index, "claimed")
        if claimed is None:
            raise StateError("Batch poll lacks its frozen creation claim")
        claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
        observation = inspect_batch_poll(registration, index, claim, job_id, capture)
        ordinal = self.ledger.db.execute(
            "SELECT COALESCE(max(ordinal),0)+1 FROM batch_polls WHERE run_id=? AND shard_index=?",
            (run_id, index),
        ).fetchone()[0]
        content = self.ledger._blob(capture.model_dump(mode="json"))
        projection = self.ledger._blob(observation.model_dump(mode="json"))
        self.ledger.db.execute(
            "INSERT INTO batch_polls VALUES (?,?,?,?,?,?)",
            (run_id, index, ordinal, content, projection, now()),
        )
        self.ledger._event(
            "batch_polled", run_id=run_id, shard_index=index, ordinal=ordinal, content=content
        )
        return content

    def terminal_poll(self, run_id: str, index: int) -> BatchRead:
        """Retrieve the first compatible terminal capture for result verification."""
        status = self.status(run_id, index)
        receipt = status.get("terminal_receipt")
        if not receipt:
            raise StateError("Batch does not have a consistent terminal receipt")
        return BatchRead.model_validate(self.ledger.blob(receipt))

    def _terminal_context(self, run_id, index, registration):
        status = self.status(run_id, index)
        terminal = self.terminal_poll(run_id, index)
        claimed = self._step(run_id, index, "claimed")
        if claimed is None:
            raise StateError("Batch terminal response lacks a creation claim")
        claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
        observed = inspect_batch_poll(registration, index, claim, status["job_id"], terminal)
        if observed.kind != "observed" or not observed.terminal:
            raise StateError("Invalid batch terminal response")
        return terminal, observed

    def _result_files(self, run_id, index, registration, terminal, observation):
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_result_reads'"
        ).fetchone()
        if table is None:
            return {}, ()
        paths = result_file_paths(observation)
        rows = self.ledger.db.execute(
            "SELECT role, content FROM batch_result_reads WHERE run_id=? AND shard_index=? "
            "AND terminal_receipt=? ORDER BY ordinal",
            (run_id, index, terminal.digest),
        )

        def captures():
            for row in rows:
                role = row["role"]
                capture = BatchRead.model_validate(self.ledger.blob(row["content"]))
                verify_batch_read(registration, index, paths[role], capture)
                yield role, capture

        return choose_result_files(paths, captures())

    def fetch_result_files(self, run_id: str, index: int, transport: Transport) -> BatchResults:
        """Read each missing terminal file once, retaining all HTTP outcomes."""
        registration = self._registration(run_id)
        terminal, observation = self._terminal_context(run_id, index, registration)
        available, conflicts = self._result_files(
            run_id, index, registration, terminal, observation
        )
        for role, path in result_file_paths(observation).items():
            if role in available or role in conflicts:
                continue
            capture = self._read(registration, index, path, transport, json_lines=True)
            verify_batch_read(registration, index, path, capture)
            with self.ledger.transaction():
                self._record_result_read(run_id, index, role, terminal.digest, capture)
        return self.results(run_id, index)

    def _record_result_read(self, run_id, index, role, terminal, capture):
        ordinal = self.ledger.db.execute(
            "SELECT COALESCE(max(ordinal),0)+1 FROM batch_result_reads "
            "WHERE run_id=? AND shard_index=? AND role=?",
            (run_id, index, role),
        ).fetchone()[0]
        content = self.ledger._blob(capture.model_dump(mode="json"))
        self.ledger.db.execute(
            "INSERT INTO batch_result_reads VALUES (?,?,?,?,?,?,?)",
            (run_id, index, role, ordinal, terminal, content, now()),
        )
        self.ledger._event(
            "batch_result_read",
            run_id=run_id,
            shard_index=index,
            role=role,
            ordinal=ordinal,
            content=content,
        )

    def results(self, run_id: str, index: int) -> BatchResults:
        """Reconcile captured responses without network access or judging code."""
        if self.ledger.db.in_transaction:
            return self._results(run_id, index)
        self.ledger.db.execute("BEGIN")
        try:
            result = self._results(run_id, index)
            self.ledger.db.execute("COMMIT")
            return result
        except BaseException:
            self.ledger.db.execute("ROLLBACK")
            raise

    def _results(self, run_id, index):
        registration = self._registration(run_id)
        terminal, observation = self._terminal_context(run_id, index, registration)
        files, conflicts = self._result_files(run_id, index, registration, terminal, observation)
        return reconcile_batch(registration, index, terminal, observation, files, conflicts)

    def import_results(self, run_id: str) -> BatchImportedResults:
        """Seal all scheduled generations together at one committed ledger view."""
        with self.ledger.transaction():
            self.ledger.verify()
            registration = self._registration(run_id)
            try:
                imported = completed_batch_import(
                    registration,
                    (self._results(run_id, shard.index) for shard in registration.roster.shards),
                )
            except ValueError as exc:
                raise StateError("Batch import requires the complete frozen result roster") from exc
            prior = self.ledger.db.execute(
                "SELECT content FROM batch_result_imports WHERE run_id=?", (run_id,)
            ).fetchone()
            if prior is not None:
                if prior["content"] != imported.digest:
                    raise StateError("Batch import differs from the existing frozen generation set")
                return imported
            # Imported answers may keep lone surrogates, like direct generations.
            content = self.ledger._blob(imported.model_dump(mode="json"), lossless=True)
            self.ledger.db.execute(
                "INSERT INTO batch_result_imports VALUES (?,?,?)", (run_id, content, now())
            )
            self.ledger._event("batch_results_imported", run_id=run_id, content=content)
            return imported

    def _poll_status(self, run_id: str, index: int) -> dict:
        # Read-only historical ledgers may predate this table.
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_polls'"
        ).fetchone()
        if table is None:
            return {}
        rows = self.ledger.db.execute(
            "SELECT content,observation FROM batch_polls "
            "WHERE run_id=? AND shard_index=? ORDER BY ordinal",
            (run_id, index),
        ).fetchall()
        if not rows:
            return {}
        latest = None
        terminals = []
        for row in rows:
            observation = self.ledger.blob(row["observation"])
            if observation["kind"] == "observed":
                latest = observation
            if observation["terminal"]:
                terminals.append((row["content"], BatchPollObservation.model_validate(observation)))
        terminal = terminal_poll_groups(terminals)
        state = {
            "provider_state": latest["provider_state"] if latest is not None else None,
            "terminal": bool(terminal),
            "poll_count": len(rows),
            "last_poll": self.ledger.blob(rows[-1]["observation"]),
        }
        if len(terminal) > 1:
            state.update(provider_state=None, terminal_conflict=True)
        elif terminal:
            receipt, observed = next(iter(terminal.values()))[0]
            state.update(provider_state=observed.provider_state, terminal_receipt=receipt)
        return state

    def status(self, run_id: str, index: int) -> dict:
        registration = self._registration(run_id)
        registration.shard(index)
        rows = self.ledger.db.execute(
            "SELECT stage, provider_job_id FROM batch_job_steps WHERE run_id=? AND shard_index=?",
            (run_id, index),
        )
        steps = dict(rows)
        if "claimed" in steps and registration.protocol.generation.route in OPENAI_BATCH_PATHS:
            if self._openai_input(registration, index).conflict:
                return {"state": "input_conflict"}
        if len(self._observed_job_ids(run_id, index, steps.get("accepted"))) > 1:
            return {"state": "submission_conflict"}
        if "accepted" in steps:
            job_id = steps["accepted"]
            return {
                "state": "accepted",
                "job_id": job_id,
                "poll_path": poll_path(registration, job_id),
                **self._poll_status(run_id, index),
            }
        return {"state": "submission_unconfirmed" if "claimed" in steps else "ready"}
