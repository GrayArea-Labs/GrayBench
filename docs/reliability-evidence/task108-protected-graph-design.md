# Task 108: all Choi return values

The original normal/hard task requests a first Choi matrix, its channel adjoint, and composition with a second matrix. Its single identity input checks only the second value. The separately selected development condition `qhe108-choi-values-graph-v1` retains the entry point, normal completion versus hard standalone format, and three Qiskit Choi outputs. Original task bytes and diagnostic results remain unchanged.

The public contract accepts same-sized finite complex NumPy matrices of shape `(4**n, 4**n)` for positive `n`, representing square maps on `n` qubits. Complete positivity and trace preservation are not assumed: the original accepts general matrix data. It explicitly defines composition as the second channel after the first, and adjoint as the channel adjoint, rather than a Hermitian transpose of the Choi matrix. Inputs may be modified, provided the results describe their original values. Return-value aliasing and mathematically equivalent constructions are accepted. Dimensions and all three finite data matrices are checked at absolute tolerance `1e-8` and relative tolerance `1e-10`. No internal construction method or object provenance is attested.

The trusted checker computes expectations from the Choi definition using indexed blocks and complex conjugation, without calling candidate-side `Choi.adjoint` or `Choi.compose`. It freezes expectations before dispatch. The fixed corpus exercises one-, two-, and three-qubit inputs: complex noncommuting unitary channels, nonunital amplitude damping, non-Hermitian linear maps, zero maps, and the original identity-matrix witness. These are authored finite witnesses, not proof of every input in the public domain.

Campaign planning must revise the prompt and checker before preparing provider requests, bind exact pinned source ancestry and the entire judge manifest, require graph protocol 4 with delta transport and individual calls, and reject changed source bytes or unsupported families. The condition is never an implicit fallback for the native or upstream graph tracks.

Initial round trips hit the default cumulative array bound, then the cumulative matrix bound; both are 512 KiB. The condition therefore freezes 4 MiB for each retained-storage category and 16 MiB for expanded state, wire messages and accumulated output. Delta encoding reduces repeated transmission while retaining every exported node, including objects no longer in current roots. The original graph defaults remain unchanged; the shared validator permits explicit storage bounds up to 16 MiB. Both runtimes receive the exact same frozen record. This is local corpus calibration, not a universal allowance for arbitrary candidate histories or proof of container resource adequacy.

Planning also must record each recipe's actual output default. BB84 v2 previously used 16 MiB when first constructing its judge but serialized the generic 1 MiB setup default, making later judge reconstruction inconsistent. The builder now freezes the selected recipe default in both stages; historical setup records are preserved and are not silently rewritten.

Implementation and verification sequence:

1. Reproduce the unavailable campaign condition with a failing plan/reconstruction test.
2. Add exact-source revision and independent block oracle; wire the explicit recipe into planning.
3. Check independently authored correct constructions and targeted incorrect returns, adjoint conventions, composition order, dimensions, nonfinite values, and input mutation.
4. Round-trip the entire corpus through graph encoding and decoding; predeclare controls for later isolated execution in an append-only review log.
5. Review the code, run the locked offline regression suite, preserve historical artifacts, and record the exact verified source.

Docker is unavailable at design time. Local execution of trusted authored fixtures is allowed, but it cannot be described as isolated judging. Protected container controls, uniform resource calibration, independent task admission, and publication eligibility remain pending. Do not execute model-generated code directly on the host.

[Qiskit 2.4 documentation](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Choi) defines the input/output block convention and channel-adjoint and composition behavior. The [pinned Qiskit implementation](https://github.com/Qiskit/qiskit/blob/2.4.2/qiskit/quantum_info/operators/channel/choi.py) provides a separate SDK reference for local oracle calibration; agreement alone is not independent admission.

The [implementation](../../engine/src/graybench/task108_revision.py) and [authored control runner](task108_protected_graph.py) now provide this condition. Each suite predeclares four accepted implementations (direct SDK construction, a SuperOp matrix product, permitted input mutation, and a perturbation inside tolerance) and ten rejected implementations. The latter cover wrong first/composed values, the wrong adjoint, reverse composition, Choi matrix multiplication, nonfinite data, wrong dimensions/count, an unwanted phase, and an out-of-tolerance perturbation. Local tests execute only these trusted authored fixtures, never saved model answers on the host.

Round trips run the complete 19-pair corpus for direct, SuperOp, and input-mutation implementations through the declared delta arenas, retaining early node IDs through the final call and checking accumulated serialized traffic against the output bound. The initial tests also exposed and repaired missing propagation of explicit limits to the worker: the host constructor now receives the frozen limits, candidate staging writes their exact record, and the worker reads it. Separate red-to-green staging tests cover that path without starting Docker; invalid type, downgrade and state/transport disagreement are rejected before staging. These checks are not observed container execution.

## Required return value

In a Protected Hard development run, a saved answer raised `AttributeError`
while evaluating valid input. The version 1 bridge recorded the answer as
`unsupported` because its closed exception format could not represent that
exception. An isolated diagnostic reproduced the recorded result and identified
the exception without recording its message or arguments.

The version 2 recipe, `qhe108-choi-values-graph-v2`, freezes
`return-required-v1` in the payload and judge manifest. An ordinary exception
from the candidate call records `candidate_error`. Input decoding and output
encoding failures remain bridge failures. The worker sends a fixed diagnostic
for the exception without exporting the exception object. Both suites use
the same prompts, valid inputs and Choi checks as version 1.

An isolated replay of the original saved answer verified the public prompt
and test payload byte for byte and returned a trusted `candidate_error`
under version 2. The original run retains its `unsupported` verdict.
Authored controls in Normal and Hard exercise an ordinary exception, a
valid Choi return and an unencodable result. The saved-answer replay has
SHA-256 `371da8948bb524536228864fb47074baf1407c5cb175e82e3ecc88ffe89ac664`.

## Qubit subsystem dimensions

`qhe108-choi-values-graph-v3` specifies the subsystem dimensions of all
three returns. A two-qubit Choi value has input and output subsystem tuples
`(2, 2)`. A single four-level subsystem can have the same matrix entries
and total dimensions `(4, 4)`. Qiskit keeps those two representations
distinct. [Qiskit 2.4 Choi documentation](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Choi)

In both suites, version 2 accepted an authored return with the correct
matrix and one four-level subsystem. Version 3 checks the tuples returned
by `input_dims()` and `output_dims()` on each map. The public prompt now
states this requirement explicitly. The default Protected Normal and Hard
plans select version 3. Versions 1 and 2 retain their existing prompts and
checkers for replay.

In the pinned sandbox, version 3 accepted ten correct controls and rejected
28 incorrect controls across Normal and Hard. The exact grouping witness
accepted by version 2 failed in both suites. Separate controls reached the
subsystem assertion at each of the three return positions. Linux and
Windows reproduced the verified log and the unsigned review notes for 18
clauses. Only the two Task 108 prompts and requests changed across the two
full Protected plans. The 284 other prepared requests matched their previous
versions. All these checks used authored code and zero model requests.
[Qualification receipt](artifacts/current-protected-review-2026-12-01/choi-subsystems-qualified-controls.json)

The control runner takes the full Normal and Hard setups and the review
packet's coverage file. From `engine/`, use an empty `OUT` directory and
pass the printed plan hash to the other two commands.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/audit_choi_subsystem_controls.py plan CACHE NORMAL_SETUP.json HARD_SETUP.json PACKET/coverage.json OUT
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/audit_choi_subsystem_controls.py run CACHE NORMAL_SETUP.json HARD_SETUP.json PACKET/coverage.json OUT --plan-sha256 PLAN_SHA
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/audit_choi_subsystem_controls.py verify CACHE NORMAL_SETUP.json HARD_SETUP.json PACKET/coverage.json OUT --plan-sha256 PLAN_SHA
```

## Wrong return types

Versions 1 to 3 run `tuple(candidate(...))` before any assertion. A wrong
answer that returns `None`, one `Choi` or a number raises `TypeError` in the
trusted checker, and the graph judge scores that as `infrastructure_error`,
which blocks the run. `qhe108-choi-values-graph-v4` keeps the version 3
prompt and checker but turns any error from that conversion into the assertion
"Expected exactly three Choi values". It also asserts a numeric dtype before
the finite-value check. The default Protected Normal and Hard plans select
version 4. Versions 1 to 3 keep their checkers for replay. The public prompt
and request digests match version 3, so saved version 3 answers can be judged
again under version 4 without new model requests.

From `engine/`, a development plan can be frozen with:

```sh
uv run graybench campaign-plan model.json CACHE task108-setup.json --name task108-development --image sha256:IMAGE_DIGEST --evaluation-recipe qhe108-choi-values-graph-v1 --task normal/qiskitHumanEval/108 --task hard/qiskitHumanEval/108
```

Once Docker is healthy, the authored isolated-control command is:

```sh
uv run python ../docs/reliability-evidence/task108_protected_graph.py --cache CACHE --image sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd --output NEW_RESULTS.jsonl
```

The runner reserves a new append-only review log, predeclares judge manifests, and inspects its recorded chain. It makes no model call. A pending log must be adjudicated rather than replayed under the same output name. The finite witness corpus, resource defaults, and graph reconstruction still need isolated controls, broad alternative calibration, independent requirement admission and external reproduction before publication.

October 7 verification used locked Python 3.12.14/Qiskit 2.4.2 dependencies, the pinned cache, and no Docker test-image setting. After the worker propagation fix, the full engine suite completed with **1,446 passed, 284 skipped, zero failures** in 187.19 seconds, with 12 Windows temporary-directory cleanup warnings. Engine digest: `9e7ad5f40f143fd868b2a3d193181e674b9c1f63ebb933a6fdd3b984a7c23ccc`. Ruff lint and formatting passed. A code reviewer checked the math, ancestry, planning and resource path, reproduced the missing-worker-bounds defect, and verified its repair with 45 focused passes and four skips. This is implementation review, not independent admission or container verification. Original artifact bytes and model answers were not changed.

A clean short-path checkout of `4862633b7d0be7c0dd07176bdec233770f791120`, with separately installed locked dependencies on the same Windows host, reproduced **1,446 passed, 284 skipped, zero failures** in 184.45 seconds, with 12 cleanup warnings. Its engine digest matches the main checkout; Ruff lint and formatting passed for 219 files. This verifies checkout and dependency reproduction on one host, not a second machine or isolated container execution.

A local preparation probe inspected both revised public formats through all five built-in adapters: OpenAI Chat, OpenAI Responses, OpenAI-compatible Chat, Gemini and Ollama. All ten requests contained the complete revised public prompt and omitted the exact private checker and its definition. Request and task digests were retained locally. No network request or model response was made; this bounded inspection does not establish provider behavior or a general guarantee against disclosure.
