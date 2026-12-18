# Mistral-Small-3.2-24B-Qiskit on Extended 151, 2026-12-17

This run puts IBM Quantum's Mistral-Small-3.2-24B-Qiskit fine-tune on the same
Extended 151 track as the published grayarealabs.com scorecard. It follows the
[Extended 151 runbook](qhe-151.md) in all four conditions. It is development
evidence and is not certified.

## Results

Passes out of 151 tasks, after the manual review described below.

| Condition | Pass | Fail | Code error | Timeout | Pass rate | Offline subtotal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native Normal | 69 | 35 | 47 | 0 | 45.7% | 68 / 143 |
| Native Hard | 41 | 30 | 80 | 0 | 27.2% | 37 / 143 |
| Protected Normal | 51 | 32 | 68 | 0 | 33.8% | 50 / 143 |
| Protected Hard | 38 | 25 | 88 | 0 | 25.2% | 36 / 143 |

Every ledger verified (`verify-ledger`: integrity `verified`) and every
before and after control check passed. Ledger chain heads:

| Condition | Chain head |
| --- | --- |
| Native Normal | `3391b0be8c217b32e4d1ec4b82aef0144e2bdd9fafc054cd419a888fb672e875` |
| Native Hard | `b00442333c78fba781e353d93869be7c1e534dc2bedc4995fae455c15c3147ec` |
| Protected Normal | `ba9f748008614bae67ab48c51831185fac92bf72b623d26a76a8da6c622eaedb` |
| Protected Hard | `9c2e2c7dbd05c9e3da081d87a837177665d9afce4eef4d842f3595b39a74a071` |

## Setup

- Engine: `feature/streaming-telemetry` at `180904a`, which contains the
  Extended 151 snapshot work.
- Model: `hf.co/Qiskit/mistral-small-3.2-24b-qiskit-GGUF:latest`, the 4-bit
  `mistral-small-3.2-24b-qiskit.Q4_K.gguf`, served by Ollama on a rented
  RTX 4090 with the model's own system prompt and template.
- Decoding: `num_predict` 2048, `num_ctx` 8192, streaming. See `model.json`.
- Native: `--population extended_151 --exception-policy test_exception_is_failure_v1`.
- Protected: `qhe-protected-development-conditions.json` with extraction
  `unique_entrypoint_fence_v7`.

## Differences from the published qualification

- **IBM snapshot.** The eight service tasks used a fleet snapshot captured on
  2026-12-17 with two backends, `ibm_fez` and `ibm_kingston`. Its digest is
  `aac51c85e97cb522eff468cf2872a47a90cdbe6028225a3447ba4e4a5ac4a008`. The
  qualification snapshot had three devices.
- **Images.** The evaluator and parser images were built locally from
  `graybench-evaluator:2.0`. Evaluator
  `sha256:cfeba419b028877d48698b9cb8170fb07f676dd99612b00e960dafa5561170c6`,
  parser `sha256:dbfa716a55885c704be91e65e45b7b044c9b4d96d4374e756e448690e39a7c61`.
  They differ from the qualification digests.
- **Controls.** The sentinel roster checks one pass and one fail control for
  task 0, not the full 302-control roster.

## Manual review

The Protected grader returned `unsupported` for 12 answers. It does this when
the candidate raises an exception whose metadata the wire codec cannot carry,
or compares anonymous bits. Each answer was reviewed by running the extracted
answer, with its public prefix, against the pinned upstream test as plain
Python in the evaluator image without network (`review.py`). The site records
each as `original: unsupported`, stage `contract_review`.

| Condition | Task | Review |
| --- | --- | --- |
| Protected Hard | 147 | pass |
| Protected Normal | 9, 37 | fail, the test assertion failed |
| Protected Hard | 9, 84 | fail, the test assertion failed |
| Protected Normal | 24, 68, 72, 101, 119 | code error raised inside the answer |
| Protected Hard | 24, 72 | code error raised inside the answer |

Before review the engine summaries count 51, 37 passes for Protected Normal
and Hard, with 7 and 5 unsupported results.

## Artifacts

[`artifacts/mistral-extended-151-2026-12-17/`](artifacts/mistral-extended-151-2026-12-17/)
holds the setups, sentinel rosters, before and after checks, summaries,
ledger verification reports, the IBM snapshot, the review programs and logs,
and the per-task export used by the website. The SQLite ledgers, about 260 MB,
are retained outside the repository.
