# Run an experiment

`graybench run` reads one experiment file and performs the low-level commands
documented in the other [guide pages](README.md), in their documented order. It calls each
command in process with the same arguments an operator would type. It keeps
its progress in `graybench-run.json` in the run directory and logs each
command in `graybench-run-commands.jsonl`. A rerun checks the ledger and
continues from the first unfinished step.

Record the evaluator and parser images once per machine. `images build` runs
the two `docker build` commands from the [runtime guide](../../engine/runtime/README.md)
and `verify_runtime.py`. It then writes both image IDs to `images.lock.json`
in the current directory. Set `GRAYBENCH_IMAGES_LOCK` or pass `--lock` to use
another file. The lock is local machine state, and Git ignores it. To record
an image you already built, use `images pin evaluator TAG_OR_ID`.

```sh
gb() {
  uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"
}

gb images build
gb images show
gb run examples/ollama-native-task0.toml
gb run examples/ollama-native-task0.toml --confirm-spend
gb status examples/ollama-native-task0.toml
```

The first `run` freezes the setup and controls, creates the ledger and runs
the before controls. It stops before the first provider request and prints
the adapter, model and number of samples it would dispatch. With
`--confirm-spend` it runs `campaign-observe` and `campaign-run`, then the
after controls. It saves `summary.json`, exports the ledger bundle, verifies
the bundle and records its manifest digest in the state file.

The [OpenAI example](../../engine/examples/openai-native-task0.toml) declares the same
kind of run for OpenAI Chat Completions. Its [model spec](../../engine/examples/openai-chat.json)
names the `OPENAI_API_KEY` environment variable. The same file runs as a
provider batch:

```sh
gb run examples/openai-native-task0.toml --dispatch batch --confirm-spend
gb run examples/openai-native-task0.toml --dispatch batch
gb run examples/openai-native-task0.toml --dispatch batch --wait --poll-interval 300
```

In batch mode the driver runs `batch create` and the before controls. For
each shard it verifies the uploaded input (OpenAI only), observes the model,
submits the job and polls it. Without `--wait` it returns `"state": "waiting"`
after submission, and a rerun polls again. Only submission needs
`--confirm-spend`. When every shard is terminal, the driver observes the model
again, collects, grades and runs the after controls. It then saves
`report.json`, exports the bundle and checks it with `batch replay`.

A run directory holds one run, so choose the dispatch mode before the first
`run` or change `run_dir`. On every rerun the driver plans the setup and
controls again into a temporary file. If either differs from the frozen copy
byte for byte, it stops with an "experiment changed" error.

The driver stops when a low-level command stops. Examples are a step limit
from `--max-steps`, a retry window, failed controls, a lost batch submission
and incomplete batch results. Its `next` field says what a rerun will do. To
recover, use the low-level commands in the other guide pages on the same ledger and run ID, then
rerun the experiment.

| Key | Meaning |
| :--- | :--- |
| `name`, `label` | Passed as `--name` and `--label`. `campaign-plan` takes no label. |
| `track` | `campaign`, `native` or `protected`. Selects `campaign-plan`, `native-plan` or `protected-plan`. |
| `model`, `cache`, `run_dir` | Model spec, dataset cache and run directory. Paths resolve relative to the experiment file. |
| `dispatch` | `live` (default) or `batch`. `--dispatch` overrides it. |
| `docker` | Docker command for controls and judging. The default is `docker`. |
| `[images]` | `evaluator`, an optional `parser` for the campaign track and an optional `lock` path. Each image is a lock name or a full `sha256:` ID. |
| `[sentinel]` | `controls` file and `method`: `checkpointed` (default), `every-task` or `smoke`. Without this table, a live run has no controls. |
| `[plan]` | Extra plan flags. `offline_suite = "normal"` becomes `--offline-suite normal`. A list repeats the flag, and `true` adds a bare flag. File flags resolve relative to the experiment file. |
| `[batch]` | Optional `max_items_per_job`, `max_input_bytes` and `max_response_bytes` for `batch create`. |

Unknown keys are errors. Live dispatch accepts every track and adapter, with
or without controls. Batch dispatch accepts all three tracks. It requires the
`openai-chat`, `openai-responses`, `gemini` or `anthropic-messages` adapter at
the provider's documented base URL, a `credential_env`, required model
discovery, and checkpointed controls. The driver checks these before it runs
any command.
