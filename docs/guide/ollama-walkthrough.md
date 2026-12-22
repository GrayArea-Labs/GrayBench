# One-task Ollama run

`graybench run` performs these steps from an experiment file. See
[Run an experiment](run-an-experiment.md). The commands below are the low-level
steps it performs, kept for recovery and inspection.

This walkthrough sends one answer request for Native Normal Task 0, then verifies
its ledger in a separate directory. Set `GRAYBENCH_SUITE=hard` before the first
block to exercise Hard. Use Bash from `engine/` after the locked install
and dataset inventory in [Install and check the engine](install.md). The [evaluator build guide](../../engine/runtime/README.md) supplies
the image ID. The [model spec](../../engine/examples/ollama-qwen3-8b.json) expects
`qwen3:8b` on Ollama at `http://localhost:11434`. If Ollama uses a different
endpoint, pass a local copy of the model spec with that URL to `native-plan`.

```sh
image_id=sha256:REPLACE_WITH_INSPECTED_IMAGE_ID
cache=../data/datasets
run_dir=$(mktemp -d)
suite=${GRAYBENCH_SUITE:-normal}
task_key="$suite/qiskitHumanEval/0"

gb() {
  uv run --locked --extra dataset --extra qiskit python -m graybench.cli "$@"
}

gb native-plan examples/ollama-qwen3-8b.json "$cache" "$run_dir/setup.json" \
  --name ollama-smoke --label "One Native $suite task" --suite "$suite" \
  --population custom_development --task "$task_key" --repeats 1 \
  --image "$image_id" --extraction unique_entrypoint_fence_v7 \
  --exception-policy test_exception_is_failure_v1

cat > "$run_dir/controls.json" <<JSON
[
  {
    "case_id": "requested-width",
    "task_key": "$task_key",
    "expected": "pass",
    "completion": "from qiskit import QuantumCircuit\ndef create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n"
  },
  {
    "case_id": "zero-width",
    "task_key": "$task_key",
    "expected": "fail",
    "completion": "from qiskit import QuantumCircuit\ndef create_quantum_circuit(n_qubits):\n    return QuantumCircuit(0)\n"
  }
]
JSON

gb sentinel-plan "$run_dir/setup.json" "$cache" "$run_dir/controls.json" \
  "$run_dir/sentinels.json" --checkpointed
gb native-create "$run_dir/setup.json" "$cache" "$run_dir/run.sqlite" \
  --sentinel-plan "$run_dir/sentinels.json" > "$run_dir/run.json"
run_id=$(uv run --locked --extra dataset --extra qiskit python -c \
  'import json, sys; print(json.load(sys.stdin)["run_id"])' < "$run_dir/run.json")
printf 'Run %s is in %s\n' "$run_id" "$run_dir"
gb sentinel-check "$run_dir/run.sqlite" "$run_id" "$cache" "$run_dir/controls.json" --phase before
```

Continue when the first check prints `"state": "passed"`. The model receives
the pinned task prompt. Both control answers stay on the evaluation host.

```sh
gb campaign-run "$run_dir/run.sqlite" "$run_id" "$cache"
```

When the runner reports `sentinel_after_pending`, finish the reference check.
The bundle contains the full response, judgment and reference receipts.
Save the digest separately so a later replay can check against the original export.

```sh
gb sentinel-check "$run_dir/run.sqlite" "$run_id" "$cache" "$run_dir/controls.json" --phase after
gb summary "$run_dir/run.sqlite" "$run_id"
gb ledger-bundle "$run_dir/run.sqlite" "$run_dir/bundle" > "$run_dir/export.json"
bundle_digest=$(uv run --locked --extra dataset --extra qiskit python -c \
  'import json, sys; print(json.load(sys.stdin)["manifest_sha256"])' < "$run_dir/export.json")
gb ledger-bundle-verify "$run_dir/bundle" --expected-manifest-digest "$bundle_digest"
```

The summary reports the outcome and coverage for this one development task.
For a larger experiment, use the [full-suite and paired-run setup](../../README.md).
[Walkthrough evidence](../reliability-evidence/ollama-generation-conformance-2026-09-27.md#version-7-chat-walkthrough)
