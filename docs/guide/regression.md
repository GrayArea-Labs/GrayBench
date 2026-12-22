# Reference and regression checks

```sh
uv run graybench reference-scan CACHE NEW_OUTPUT --image sha256:IMAGE_ID --offline --bridge-protocol 4
uv run graybench reference-inspect NEW_OUTPUT
uv run --locked --extra qiskit --extra dataset --group qualification python -m pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

Replace the uppercase placeholders. Add `--docker PATH` when Docker is not on PATH.

The qualification group supplies the pinned host-side Qiskit test
dependencies, including the OpenQASM 3 importer.

For an exact-source regression, prepare the complete checkout before
running pytest. The command verifies every archived file against the
selected Git commit, including the fixtures under `docs/`.
Choose a fresh directory for `QUALIFICATION`.

```sh
python ../docs/reliability-evidence/make_qualification_checkout.py .. COMMIT QUALIFICATION
cd QUALIFICATION/repo/engine
uv run --locked --extra qiskit --extra dataset --group qualification python -m pytest
```

Keep the generated `source.json` with the regression output. It records
the archive digest, commit, tree identities, and verified file counts.

The reference CLI selects full snapshots for protocol 4; delta reference probes
currently use the Python API described in the delta document. Output files are
reserved exclusively and are never overwritten. A pending invocation needs
adjudication, not an automatic rerun. Reference calibration is not LLM accuracy.

The [loopback campaign checks](../reliability-evidence/loopback-campaign-verification.md)
exercise the built-in adapters through real HTTP, persisted setup reconstruction,
authored value judgment and ledger/report verification in normal and hard.
They use fixed local fixtures and synthetic credentials, and do not qualify
live providers or container isolation.

For protected regression tests, set `GRAYBENCH_TEST_IMAGE` to the inspected immutable
Python 3.12 evaluation image and `GRAYBENCH_TEST_PARSER_IMAGE` to the inspected QPY
parser image for QPY file-judge tests (and `GRAYBENCH_TEST_CACHE` for dataset-backed
tests), plus `GRAYBENCH_DOCKER` if `docker` is not on PATH. Without the image settings,
Docker tests skip. To download/verify the dataset cache, build or reuse the image
pair, verify both fingerprints, and run pytest with `-rs` in one command, see the
[local full-regression runner script](../../engine/runtime/README.md#local-full-regression-runner-script)
(`scripts/run_full_regression.py`). On source-manifest digest
`ea0f22f9f5b30d12fe8f6cb8fa5b23dc1fa174c230489604e8580c302390655d`,
the complete pinned-image regression before adding four graph-integrity controls
had 1,130 passed, one experimental skip and two expected failures. An earlier
focused task-2 protected suite had 18 passed and six expected failures; its
offline suite had 912 passed and 225 protected skips. These historical expected
failures preserve [known encoder integrity defects](../reliability-evidence/protected-worker-encoder-integrity.md),
not a release-ready score. They do not qualify the current source. Current
offline evidence is recorded in source-bound development bundles such as the
[evolution value calibration](../reliability-evidence/artifacts/evolution-value-calibration-2026-10-07/README.md).
Green controls do not establish every benchmark requirement.

The most recent complete graph reference scan is historical: at `77f29ff`, it records **122 pass,
19 unsupported, one fail and one infrastructure error in normal**, and **123
pass, 19 unsupported and one infrastructure error in hard**. The extra hard
pass is task 63's unstable canonical answer, not a compatibility gain. See the
[complete comparison](../reliability-evidence/reference-scan-77f29ff.md)
for source, task identities, exclusions, raw outcomes and unresolved cases.
