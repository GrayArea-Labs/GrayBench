# Ollama generation conformance, 2026-09-27

This is a **two-task development integration check**, not an admitted model
score. It exercised GrayBench's native Ollama adapter, metadata discovery,
frozen requests, append-only attempts, model observations, and protected
judgment using a model already installed on the local machine. No hosted API
or IBM Quantum service was used.

The frozen setup selected `qwen3:8b`, reported by local Ollama 0.34.4 with
model digest
`500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`
and Q4_K_M quantization. It selected normal and hard `qiskitHumanEval/0`, one
answer each, `qhe0-size-domain-v1`, protocol 3.3 pre/post model observations,
the default `raw_or_single_python_fence_v1` extraction, no system prompt, and
no requested sampling settings. The evaluator image was
`sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd`
(Python 3.12.14, Qiskit 2.4.2); the generation source-manifest digest was
`f956780dc8bb5bccea2386c4149ec1150586b7c8b17658c00982f4ccadb4642c`.
The setup digest was
`773ecab8e7da0752bbb4b43fdec398a3d792d3e8a7b760be8b7a786a90dcee91`.

Run `a27b773d7a834ece874efe290adbbf67` returned both scheduled answers.
The normal answer passed the development task-0 judgment. The hard answer
received `candidate_error`: it contained three fenced blocks, which the frozen
v1 extractor rejects as ambiguous. No answer was regenerated, repaired or
silently rejudged. A later **read-only, extraction-only** probe found that both
v2 and v3 select the same sole entry-point Python block from that hard text.
That observation is not a v2/v3 judge result and does not establish whether
the selected function would pass. It also cannot justify selecting a different
extractor for this particular model after seeing its answer.

`graybench verify-ledger` reported 17 valid chained events and verified row
bindings. The cohort was complete, returned model names matched, discovery was
stable, and attempt-bound observations were complete. Its summary remains
`score_status: development_only` and `publication_eligible: false`, with task
and protocol admission and independent reproducibility blockers. The known
candidate-side serialization boundary also prevents treating this task-0
diagnostic as proof of native-object fidelity.

Exact local artifacts are retained outside the public PR in
`outputs/ollama-conformance-2026-09-27/`:

| File | SHA-256 |
| --- | --- |
| `model.json` | `b8208730a007ce79497a4eb115dcd18e9ffcf1c939d06c3777a6dfc5211aef8e` |
| `setup.json` | `5f96616a52460581b572cfebd917367f0f9a36a038cbae45920a6ff8c964c72c` |
| `run.sqlite` | `3377e6aee9c97ff82ce74a874e4fa668584ff2b64e1273b1ab0ec6206d5f4699` |

The ledger contains raw model output and host metadata. Its hash is a useful
integrity reference only while separately preserved; it is not an external
authentication of the machine or model weights.

## Current-engine Native conformance, 2026-11-29

Two fresh Native runs selected task 0 in each suite, using the v4
extraction rule, `test_exception_is_failure_v1`, and one answer.
GrayBench ran in the qualification WSL instance. A temporary stdio bridge
connected its loopback API endpoint to the existing Windows Ollama service.
Both pre- and post-dispatch observations reported Ollama 0.40.18 and the
same Qwen3 8B digest recorded above.

Each pair of authored controls matched its expected verdict before and after
dispatch. Each model answer also passed the pinned Native test. The evaluator image was
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`.
Linux and Windows both verified the private ledger bundles against their
manifest digests. These are one-task development checks for local transport,
sandbox execution, and evidence replay.

| Suite | Ledger bundle manifest SHA-256 |
| --- | --- |
| Normal | `d7c7e116bba38987e99ffd0783f8074898cd4e3b32c8d645ce2e26678b3c23ef` |
| Hard | `45d97a7bc3258c0f02c8d577cb483f2d41508bde69f789c1f7f8e4f17af9c429` |

## Version 6 walkthrough

The documented Native Hard Task 0 walkthrough ran at `90081c2` on the
qualifying Linux host. Its local Ollama 0.40.19 server used the cached
Qwen3 8B model. The run checked the model manifest and all five referenced
artifacts before starting the server.

The ledger records one generation attempt and a successful HTTP response.
The recorded request contains the exact pinned task text as its sole user
message. The example model left sampling settings at the local server's
defaults. Pre- and post-attempt model discovery reported a stable identity.
Ollama reached an ordinary stop, the v6 extractor selected one fenced
program, and the program passed the pinned Native test. Both reference
checks accepted the correct control and rejected the zero-width control.

Windows and Linux verified the same bundle and event-chain head. This was
one development task. The experiment made zero hosted provider requests.
The raw ledger remains in the local archive.
[Walkthrough receipt](artifacts/ollama-walkthrough-v6-90081c2-2026-12-01.json)
## Installed workflow across both tracks and suites

The current GrayBench wheel ran one Qwen3 8B answer for Task 0 in each
Native and Protected suite on local Ollama 0.40.19. The run checked the
model manifest and its five named artifacts. The local server logged four
chat requests. Each run recorded one attempt, one response, one judgment
and four before-and-after control receipts. Linux and Windows verified
all four ledger bundles against their recorded manifest digests.

| Track | Normal | Hard |
| --- | --- | --- |
| Native | Candidate error at literal suffix extraction | Pass |
| Protected | Pass | Pass |

Native Normal received a fenced answer and rejected it under the frozen
literal-suffix contract. In a separate offline diagnostic, the
unique-entry-point parser selected code from that exact response and the
same pinned Native test passed. The original outcome remains in its
ledger. This measures one answer under two declared extraction rules.

The local requests used the same declared settings and each suite used
identical task text across tracks. These are workflow checks on a single
task family. They made zero hosted requests.
[Installed Ollama and extraction receipt](artifacts/ollama-installed-workflow-1328ce-2026-12-02.json)

## Version 7 chat walkthrough

The documented Native walkthrough sent one Task 0 request per suite to
local Qwen3 8B on Ollama 0.40.19. Both answers passed the pinned Native
tests with `unique_entrypoint_fence_v7`. The expected pass and fail
controls matched before and after dispatch in each suite. Linux and
Windows verified both ledger bundles against the exported manifest digests.

The root README commands each planned 143 offline tasks. All 286
planned requests and both delivered requests carried the exact pinned
prompt as their sole user message. The plan check ran with the locked
installed engine. There were two local model requests and zero hosted
model requests. These were workflow checks on one task per suite.
[Walkthrough receipt](artifacts/ollama-native-chat-quickstart-2026-12-03.json)

### Offline roster reference check

The full Native Normal v7 quickstart plan matched all 286 expected
verdicts across 143 tasks. It used the same frozen reference answers as
the earlier Normal literal-suffix run. All 286 assembled reference
programs and test payloads were byte-identical under the two policies,
and all 143 prepared model requests matched. Linux ran the controls in
the pinned evaluator, and Linux and Windows both verified the sealed
ledger. The control run made zero model requests.

The archived Hard v7 ledger records 143 accepted positive controls
and 143 rejected negative controls. Its 143 prepared requests match
the Hard quickstart. The task and execution manifests match apart from
the cohort digest, which incorporates the descriptive label.

[Full-roster v7 evidence](artifacts/native-normal-chat-v7-preflight-2026-12-03.json) ·
[Archived Normal suffix and Hard v7 preflights](artifacts/native-current-preflight-1328ce-2026-12-02.json)
