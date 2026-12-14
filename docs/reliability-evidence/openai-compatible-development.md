# OpenAI-compatible Chat development route

The built-in `openai-compatible-chat` adapter supports a narrowly defined
wire interface for OpenAI-style Chat Completions with one requested choice and
one assistant text response. Set `base_url`
to the API prefix, such as `http://localhost:8000/v1`; the adapter appends
`/chat/completions`. This follows the [OpenAI Chat Completions interface](https://platform.openai.com/docs/api-reference/chat/create).
Projects such as [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html)
advertise that interface, but compatibility is endpoint- and model-specific.
The adapter does not claim that any particular server, model or setting has
been calibrated.
Chat responses must identify the message as `assistant`. Gemini text candidates
must identify their content producer as `model`. A terminal Gemini safety block
with no content is retained as an empty answer rather than replayed.

This route uses model metadata when the model specification declares an
exact observation. With no declaration, a campaign with the default
`discovery_policy: "required"` stops before sending a generation request.
To run a development probe without metadata, freeze
`discovery_policy: "unverified_development"` and a nonblank
`discovery_exception_reason` in the model specification. The ledger then
records an unverified identity, the exact public request and response, and a
`model_discovery_unverified` publication blocker. The returned model name must
still match the frozen name or a separately evidenced declared alias.

For a local server that implements this exact route, a starting model
specification is:

```json
{
  "adapter": "openai-compatible-chat",
  "model": "local-model-id",
  "base_url": "http://localhost:8000/v1",
  "discovery_policy": "unverified_development",
  "discovery_exception_reason": "No calibrated model metadata endpoint for this server",
  "settings": []
}
```

Replace the model ID and endpoint with the server's actual values. The normal
`campaign-plan` command freezes this specification and the exact public task
requests before any generation.

Only settings explicitly marked `verified` in the model specification are
accepted by this adapter. That declaration means endpoint-specific evidence
must be retained; it does not make the setting independently verified by
GrayBench. A listed API field alone is insufficient. With no settings, the
server's own defaults apply and remain unverified. For example, vLLM documents
that a served model's `generation_config.json` may influence its defaults.
The request fixes `n: 1` and defaults to a non-streaming response. Verified
`stream: true` enables server-sent events. A complete stream includes one
finished choice and the `[DONE]` frame. Verified
`stream_options: {"include_usage": true}` also requires a usage record.
The ledger retains the raw stream and client timing. It also retains server
timing when the endpoint reports a `timings` object.

A frozen capability profile's output limit applies to either supported
token-limit field. The adapter accepts `top_k` when conformance evidence
verifies the endpoint's implementation.

## Observe a declared model revision

If the server provides a metadata operation with an exact model ID and
revision, replace the discovery exception fields with `metadata_identity`.
The following specification is for a server that returns
`{"id":"local-model-id","revision":"weights-17","chat_template":"template-3"}`
from `GET /v1/model-metadata`.

```json
{
  "adapter": "openai-compatible-chat",
  "model": "local-model-id",
  "base_url": "http://localhost:8000/v1",
  "metadata_identity": {
    "path": "/model-metadata",
    "model_path": ["id"],
    "revision_path": ["revision"],
    "expected_revision": "weights-17",
    "stable_paths": [["chat_template"]]
  }
}
```

Native and Protected planning freeze this rule in protocol 3.3. For
`campaign-plan`, select `--protocol-version 3.3`. The rule can specify
a GET or POST operation. Optional public metadata headers apply only
to that operation. On a credentialed endpoint, declare
`credential_header_names: ["authorization"]` in the rule and the public
scope and credential environment variable on the model.

The ledger records the observations before and after generation and
replays their request, response and identity evidence offline. An
unavailable or mismatched starting identity prevents generation. Drift
after delivery retains the answer and stops the run. The observation
records the server's claims. Effective settings, model weights and
publication eligibility require their own evidence.

The socket fixtures verified two metadata reads around one generation
request. The metadata header stayed on the metadata reads and the
generation body contained the original task prompt. A changed template
stopped the run after delivery. The saved ledger still verified and
retained the response. The Native and Protected CLI plans both froze
the declared rule. Both token-limit field names were checked against the
frozen capability profile.

On the same engine source, 173 checks passed on Windows. The broader
Linux selection passed 343 checks, and the seven image-dependent checks
passed separately in the pinned evaluator. Read-only verification also
passed for four archived Native and Protected ledgers. The checks made
zero model API calls.

### Native and Protected sandbox replay

Four CLI campaigns ran one pinned task with two authored answers in
each combination of Native or Protected and Normal or Hard. A local
fixture returned the answers over HTTP. The pinned evaluator accepted
one answer and rejected the other in all four runs. The ledgers bind
eight judgments to the captured generations and sixteen metadata reads.
Reopening the completed campaigns made zero additional requests.

Windows and Linux verified the four sealed ledgers. The Native Normal
audit resumed from its completed ledger after correcting a receipt-script
check for SQLite binary values. The runs made zero provider requests.
[Sandbox verification receipt](artifacts/current-protected-review-2026-12-01/compatible-metadata-sandbox-verification.json)

Before a publication-eligible campaign, verify the exact
server version, model artifact, chat template, request fields, returned model
identity, output parsing, effective sampling and token budget, then freeze a
capability profile or a native adapter with appropriate metadata evidence.
The strict OpenAI discovery policy and Ollama adapter remain unchanged.

Without a metadata declaration, the required-discovery control sends zero
requests. The development-exception control sends one Chat Completions
request and records the publication blocker. The full original-image
Python 3.12 Docker regression
passed 1,062 tests, skipped one experimental case, and had zero failures or
errors in 677.85 seconds. Its JUnit record is preserved at
`work/outputs/GrayBench-v4-compatible-provider-tests.xml`, SHA-256
`34fb49741cbd68af36bf7ffb9d66510e478a2db7799f9e15a42eeba9c5433ea5`.
No live provider generation was used for this route in that regression.
An independent two-slot local Ollama development pilot is recorded in
[`compatible-provider-local-pilot.md`](compatible-provider-local-pilot.md).
It exercised the real route and exposed a multi-block answer rejected by the
frozen extractor; it is not a release score or compatibility certification.
The optional, separately frozen
[`unique_entrypoint_fence_v2`](extraction-protocol-v2-development.md) condition
is intended to measure sensitivity to that response format; it does not
change or rescore the preserved pilot.
