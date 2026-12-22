# Contributing to GrayBench

## Repository layout

| Path | Contents |
| :--- | :--- |
| `engine/` | The active Python 3.12 engine: the `graybench` package, its tests, Docker runtime recipes and example specs. |
| `docs/guide/` | The [engine guide](docs/guide/README.md): how to install, run, report and test. |
| `docs/benchmarks/` | One folder per benchmark. [QHE](docs/benchmarks/qhe/README.md) holds its suites, populations and task conditions. |
| `docs/` | Methodology, the reliability plan, published comparisons and the [reliability evidence](docs/reliability-evidence/README.md). |
| `archive/v2/` | The archived V2 implementation, kept to reproduce the historical pilot. Change it only to keep that reproduction working. |

## Set up

Install [uv](https://docs.astral.sh/uv/), then run from `engine/`:

```sh
uv sync --locked --extra qiskit --extra dataset --group qualification
```

## Checks before merging

GitHub Actions is disabled until the organization billing problem is fixed, so run these checks locally.

```sh
cd engine
uv run --no-sync python -m ruff check src tests
uv run --no-sync python -m ruff format --check src tests
uv run --no-sync python -m pytest -rs -n auto
```

`-n auto` runs tests in parallel with pytest-xdist. Without the pinned dataset and images, about 2,350 tests run and 2,430 skip, in about 4 minutes on 16 logical CPUs against 13 minutes sequentially.

A plain `pytest` skips every test that needs the pinned dataset or the evaluator images. Before merging a change to judging, extraction, the sandbox or the wire protocol, run the full regression. It downloads the two pinned datasets, builds and verifies both images and runs pytest with them:

```sh
uv run --no-sync python scripts/run_full_regression.py
```

Pass `--workers auto` to run in parallel. Pass a test path after `--` to limit the run. pytest-timeout stops any test after 30 minutes and prints every thread's stack, so a Docker call that never returns fails that test without stalling the run. Docker timing tests can time out when other containers load the machine. Rerun a timeout on its own before treating it as a defect.

When `archive/v2/` changes, also run the V2 checks from that folder:

```sh
cd archive/v2
uv sync --locked --extra dev
uv run --no-sync pytest
uv run --no-sync black --check graybench tests
```

## Frozen identifiers

Plans freeze recipe, oracle, extractor, protocol, policy and image identifiers so old runs and published results reproduce. Follow these rules:

- Never change the verdict that an existing identifier gives. Put new behavior under a new identifier, such as `unique_entrypoint_fence_v9` or a recipe ending in `-v2`, and make new plans select it.
- Keep old identifiers selectable for replay.
- A fix that only changes an infrastructure crash path, with no effect on any verdict, may change in place. Say so in the pull request.
- Add each bug's counterexample as a control or regression test.

## Add a benchmark suite

`engine/src/graybench/suites.py` is the registry of task suites. Each `SuiteSpec` names its dataset pin, a `module:function` loader, its task keys, its frozen populations and the tracks that can run it. Contracts validate suite and population names against the registry, and the plan commands take their `--suite` choices from it.

To add a suite:

1. Put the pin, task keys and population digests in a population module, as `qhe_population.py` does for Qiskit HumanEval.
2. Write a loader that downloads the pinned file into the dataset cache, checks its SHA-256 and returns `JudgeTask` records.
3. Call `register_suite` with a `SuiteSpec` and list only the tracks the suite supports.
4. Add tests that load the pinned rows and freeze a plan for each supported track.
5. Document the suite in `docs/benchmarks/NAME/README.md`, as `docs/benchmarks/qhe/` does.

Commands that accept `--suite both`, and the mixed campaign conditions, apply to Qiskit HumanEval only. Judge-side modules such as `native_worker.py` keep their own suite checks, because judge identities hash those files. A suite that needs a different judge behavior adds a new policy identifier.

## Add a command

`engine/src/graybench/cli/` holds the `graybench` command line, with one module per command group: `campaign`, `native`, `protected`, `batch`, `reference`, `saved_answers`, `ledger`, `analysis`, `admission`, `holdout` and `environment`. Each module has a `register(commands)` function that adds its subparsers and a `HANDLERS` table that maps each command name to a function `(args, parser)` returning the JSON result. `cli/__init__.py` builds the parser, calls the handler and prints the result. Shared helpers live in `cli/_common.py`.

To add a command, register it in the module for its group and add it to that module's `HANDLERS`. A test that replaces a name the handler uses, such as `load_suite` or `Transport`, patches it in that module, for example `graybench.cli.campaign.load_suite`.

## Evidence

Read the conventions in the [reliability evidence index](docs/reliability-evidence/README.md). Committed evidence stays at its path, and new artifacts must not contain local home paths.

## Commits and pull requests

- Write commit subjects as imperative sentences in plain English, for example "Score incorrect return types in Protected Task 114".
- Reference the issue a pull request fixes with `Closes #N`.
- In docs and messages, use short active sentences, give numbers, and avoid dashes as punctuation.
- Never commit API keys. Copy `.env.example` to `.env`, which Git ignores.
