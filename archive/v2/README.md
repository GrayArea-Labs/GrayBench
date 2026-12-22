# GrayBench 2

**Replacement in progress:** the fresh Python 3.12 engine is in [engine/](../../engine/README.md).
The V2 implementation below is retained for historical pilot reproduction. Its judge has a
reproduced verdict-forgery vulnerability and its upstream oracles have known false acceptances;
V2 scores are not certified. See the [reliability plan and evidence](../../docs/RELIABILITY_PLAN.md).
The [complete normal/hard pair audit](../../docs/reliability-evidence/artifacts/qhe-pair-audit-2026-10-07/README.md)
records a contradictory task-41 prompt and undisclosed judge requirements; task admission remains unfinished.
The [full contract review queue](../../docs/reliability-evidence/qhe-full-contract-review-queue-2026-10-07.md)
tracks public obligations, unresolved choices and proposed controls for all 151 families.
The [Task 11 state-action condition](../../docs/reliability-evidence/task11-statevector-action-development.md)
rejects a fixed-example shortcut under a separate source-bound development contract.

The separate [Task 12 complete-operator condition](../../docs/reliability-evidence/task12-explicit-operator.md)
resolves an ambiguous Bell-preparation prompt with an explicit full-matrix contract.
It uses logical numeric values without hidden array-ownership requirements and
publicly specifies phase alignment. Host controls pass; isolated qualification
and independent admission remain pending, so it is release-ineligible.

The separate [Task 41 subsystem condition](../../docs/reliability-evidence/task41-explicit-subsystems.md)
resolves conflicting Pauli labels and a previously undisclosed qubit placement.
It checks the complete operator and dimensions under a public value contract;
its host evidence passes, while isolated qualification and independent admission
remain pending.

The separate [Task 66 symmetric-state condition](../../docs/reliability-evidence/task66-symmetric-w.md)
checks the complete W-state density and terminal measurement map under a public
contract. All 84 authored controls now transfer and agree with direct judgments,
including both correct initialization constructions. The [initialization transport
evidence](../../docs/reliability-evidence/initialize-transport.md) preserves the earlier
unsupported observations; isolated qualification and independent admission remain pending.

The [Bell-shot diagnostic](../../docs/reliability-evidence/bell-shot-diagnostics.md)
quantifies shot-count sensitivity and checks missing output obligations in Tasks
1, 14, 15 and 31. It preserves original tasks and distinguishes conditional
arithmetic and trusted-data findings from actual sampler execution.
The [host reference experiment](../../docs/reliability-evidence/artifacts/bell-native-reference-2026-11-28/README.md)
checks the runtime behavior of those same pinned references.

Reproducible evaluation of Qiskit code generation on the official **Qiskit HumanEval normal and hard** suites. These are not Humanity's Last Exam or the generic Python HumanEval benchmark.

See [evaluation methodology](../../docs/METHODOLOGY.md) and [published comparison references](../../docs/COMPARISONS.md). Scores describe success on a particular dataset and environment; no benchmark can promise 100% correctness or eliminate unknown training contamination.

## Setup (Python 3.12)

V2 is **archive-only source**: it is intentionally **not installable as a package and does not install a `graybench` console script**. Both the Python package name `graybench` and the `graybench` command belong to the active V3 engine in [`engine/`](../../engine/); installing V2 alongside the engine previously overwrote them. Instead, run V2 from source in `archive/v2/`, which holds its `graybench/` package, tests and lock files.

```sh
git clone https://github.com/GrayArea-Labs/GrayBench.git
cd GrayBench/archive/v2
uv sync --locked --extra dev
```

`uv sync` installs only V2's locked dependencies into `.venv`, not the `graybench` package itself.

The project pins Python 3.12 and the Qiskit runtime stack. `uv.lock` locks transitive dependencies. `requirements.lock` is the hash-checked export used by the V2 evaluator container. The V3 evaluator keeps a byte-identical copy at `engine/runtime/evaluator-requirements.lock`, so later V2 edits cannot change the V3 image. Run `uv lock` and regenerate that export deliberately when updating dependencies; revalidate references afterward.

**Running V2 from source:** from `archive/v2/`, invoke the CLI with `uv run python -m graybench.cli ...` (Python puts the current directory on `sys.path`, and `graybench/cli.py` calls its Typer app under `__main__`). For Python imports (`from graybench...`) in scripts run from another directory, add `archive/v2` to `PYTHONPATH` (for example `PYTHONPATH=/path/to/GrayBench/archive/v2`, or `$env:PYTHONPATH = "C:\path\to\GrayBench\archive\v2"` in PowerShell). `pytest` already adds `archive/v2` through `pythonpath` in `pyproject.toml`.

Create a local `.env` in `archive/v2/` from the repository's `.env.example`. Keep it out of source control. `uv run python -m graybench.cli models check` checks presence, not remote authentication. Model lists are examples; exact API snapshot IDs are accepted.

## Validate before spending

```sh
# Read-only dataset inspection and planning
uv run python -m graybench.cli dataset -s normal
uv run python -m graybench.cli run -p openai -m gpt-4o-mini-2024-07-18 -s normal --dry-run

# Local reference audit only (never executes model output)
uv run python -m graybench.cli validate canonical -s normal --backend local -o data/local-normal.json

# Build a disposable Linux evaluator with Graphviz and the locked dependencies
docker build -t graybench-evaluator:2.0 .
uv run python -m graybench.cli validate canonical -s normal --backend docker -o data/preflight-normal.json
uv run python -m graybench.cli validate canonical -s hard --backend docker -o data/preflight-hard.json
```

Reference validation writes a complete report even when some references fail and exits nonzero in that case. Inspect the report. Its eligible task IDs are frozen before generation; unavailable tasks remain listed with reasons. Live runs accept only Docker preflights, and use their immutable image IDs. Changing dependencies, dataset identity or task selection changes comparability.

The offline profile excludes external IBM-service tasks. It does not substitute fake successes. A partial validated set is explicitly an **offline subset**, not an official full-suite score.

## Run a benchmark

```sh
uv run python -m graybench.cli run -p openai -m gpt-4o-mini-2024-07-18 -s normal --preflight data/preflight-normal.json --max-tokens 16384 --budget 5 -o results/openai-normal
uv run python -m graybench.cli run -p google -m gemini-3.6-flash -s hard --preflight data/preflight-hard.json --max-tokens 16384 --budget 10 -o results/google-hard
```

`--budget` is a per-run estimated USD ceiling, checked conservatively before requests. It is not a provider billing limit. Verify rates and account billing before large runs. Unknown pricing blocks automatic live runs. For a smoke test, add `--limit 3`; never compare that score with a full run.

`--prompt-profile environment` is a separate exploratory track that uniformly discloses the installed SDK versions and requests code only. The default `official` profile adds no system message. Never mix their scores.

One returned answer per task; no repair, test feedback, tools or extra attempt for an empty response. Only explicit rate-limit errors may be retried. The default cap is 16,384 output tokens. Reasoning models can consume their limit without delivering an answer; retain finish reasons and compare caps as separate experiments. Actual provider settings are saved with responses. Temperature zero is not a guarantee of deterministic output.

The evaluator has no network, credentials, user-profile mount or host repository mount, runs as an unprivileged user, and has CPU/memory/process limits. Only disposable task files are mounted, read-only. This reduces execution risk; it does not prove that hostile code cannot exploit a runtime flaw or inspect in-process tests.

## Results

```sh
uv run python -m graybench.cli results list
uv run python -m graybench.cli results show RUN_ID --verbose
uv run python -m graybench.cli results leaderboard -s hard
uv run python -m graybench.cli results export --run RUN_ID --output results/export
uv run python -m graybench.cli results rescore RUN_ID --preflight data/preflight-normal.json --output results/rescored.json
uv run pytest
```

Results default to `data/results.db`. JSONL exports include prompts, full responses, usage and outcomes. Comparison groups separate datasets, selected tasks, runtime images, settings and agent-system tracks. Historical unvalidated runs remain accessible through results list/export but are not silently mixed into the new comparison groups. A rescore writes a separate report and preserves the original run and answers; it makes no provider requests. Unknown cost stays unknown. Scores include Wilson intervals and numerator/denominator; incomplete and duplicate attempts cannot be marked complete.

A sweep YAML may contain `provider`, `models`, `suite`, `preflight`, `budget` and `max_tokens` per entry. Budgets apply per model run; a sweep is not a single shared spending allowance. GrayGate is a separate agent-system integration and has no assumed zero cost or fabricated token counts.

## Development

```sh
uv run pytest
uv run ruff check graybench tests --select E9,F63,F7,F82
uv run black --check graybench tests
```

Normal-suite prefixes and hard-suite argument contracts are part of the official task. Never strip required interfaces in pursuit of a harder test, patch generated imports, modify tests to fit model outputs, or select favorable repeated runs.

MIT licensed application; the upstream dataset is Apache-2.0. See upstream dataset terms and attribution in [methodology](../../docs/METHODOLOGY.md).
