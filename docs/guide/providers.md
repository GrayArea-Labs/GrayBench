# Providers and transport

Adapters cover Ollama chat and raw completion, OpenAI Chat Completions, OpenAI Responses, Gemini,
Claude Messages and compatible Chat Completions endpoints. The compatible
route requires an explicit base URL, exact model ID and endpoint-specific
evidence for requested settings. It can
[declare a model revision observation](../reliability-evidence/openai-compatible-development.md#observe-a-declared-model-revision).
Runs on compatible endpoints without model metadata require a frozen
development exception and remain publication-ineligible.
Additional native adapters use the `graybench.adapters` entry-point group.
An external adapter can freeze its per-model metadata request and provider-reported
revision using `metadata_identity`. See the
[external adapter metadata contract](../reliability-evidence/external-adapter-model-metadata.md).

Use `"adapter": "ollama-completion"` for a local text continuation. It
sends the exact public task text as `prompt` to `/api/generate` with
`raw: true` and `stream: false`. The model specification supplies any
explicit decoding controls. This route accepts no separate system prompt.
GrayBench saves the response text as returned, with a separate record for
reasoning, finish reason, and usage. It observes the server and model
through the same Ollama metadata endpoints used for chat.
[Ollama generate API](https://docs.ollama.com/api/generate)

Ollama chat and completion can also freeze local runner settings such as
`num_gpu` and `num_thread` in the request. Ollama 0.40.21 supports CPU-only
execution with `num_gpu: 0`.
[Ollama 0.40.21 scheduler](https://github.com/ollama/ollama/blob/v0.40.21/server/sched.go)

For a Native Normal literal continuation, select this adapter with
`--extraction exact_prompt_suffix_v1`. The extraction rule appends the
returned text to the public prefix. The report freezes the adapter and
extraction as distinct protocol settings. Ollama chat uses `"adapter": "ollama"`.
[Raw completion qualification](../reliability-evidence/artifacts/ollama-raw-completion-qualification-2026-12-08.json)

A live check used the cached `qwen3:8b` model through Ollama 0.40.21.
The CPU-only request used four threads and a 32-token cap. Linux
graded the saved suffix in the pinned Native sandbox. The answer
reached the cap and failed the task assertion. Windows verified the
sealed ledger. This is one development task's request-to-verdict evidence.
[Live completion receipt](../reliability-evidence/artifacts/ollama-live-raw-completion-2026-12-08.json)

OpenAI Responses uses assistant messages marked `final_answer` when present
and falls back to unphased assistant messages. A response containing only
`commentary` has an empty answer. The original response remains in the
transport evidence. [OpenAI message phases](https://developers.openai.com/api/reference/resources/responses/methods/create)

For direct Claude API campaigns, set `adapter` to `anthropic-messages`,
`base_url` to `https://api.anthropic.com/v1`, `model` to the model ID returned
by Anthropic's Models API, and `credential_env` to your workspace key's
environment variable. Declare a positive `max_tokens` with supporting evidence
in `settings`, and use a public scope such as `anthropic/workspace/graybench`.
GrayBench freezes the `2026-10-21` API version in the request evidence and uses
the provider's text content blocks as the answer. The API version uses
provider-default sampling. The model snapshot, stop
reason, usage and full response are retained for replay. Use `batch create`
with the same model specification to run an Anthropic Message Batch.

Exact endpoint and model settings need evidence. An accepted request setting
is not proof the provider
honored it. No default helpful prompt, answer repair or hidden retry is added.
For a new API-backed campaign, the model specification must also declare a
public `credential_scope_id` such as `openai/project/graybench-evaluation`.
This is an operator label, not a credential or an independently authenticated
account ID. Use a provider/namespace/label form; a loaded key cannot occur
inside the label. Keep the key only in
`credential_env`. The transport records the
scope and a digest and length of the exact JSON bytes passed to HTTPX, while
recording only the names of authentication headers. New campaign plans freeze
one dispatch per sample; ambiguous 5xx responses stop the run without an
automatic replay. The default `RetryPolicy` still lists 500 to 504 so that
frozen protocols keep their digests. Transport records every 5xx response as
ambiguous, so under that default only a 429 rejection can be retried.
Historical manifests remain readable with their earlier
retry policy and without a scope label. New native and protected runs also
reject hand-edited retry policies at ledger creation. Older development tracks
retain their frozen retry conditions and cannot be reported as either new track.
When that environment variable is loaded, validation rejects its value in
public campaign setups, protocols, run contexts, prepared requests and paths,
model observations, deliveries and judgments before any ledger write or model
dispatch. Keep credentials out of public task inputs and adapter settings;
this check applies to the credential named by the model spec.
For response evidence, the transport separately hashes bounded encoded HTTP
entity bytes and decoded JSON bytes. It requests identity encoding and also
accepts bounded gzip and deflate responses. Already-decoded injected responses
cannot claim an encoded hash. See the
[response capture audit](../reliability-evidence/response-entity-capture.md).
Successful provider responses and discovery metadata with duplicate JSON keys
remain recorded but are operationally ambiguous; they cannot become answers or
observed model identities. Capability-probe replay applies the same rule.
The transport also uses the supplied adapter instance for authentication and
discovery; see the [adapter consistency audit](../reliability-evidence/adapter-instance-consistency.md).
New prepared requests freeze the non-secret headers GrayBench sends and the
names of supported credential fields. The transport checks HTTPX's built
request before network dispatch and records its non-secret headers; see the
[request-header audit](../reliability-evidence/public-request-headers.md).
New requests and campaign protocols also bind a local adapter-code manifest;
see the [adapter provenance audit](../reliability-evidence/adapter-code-provenance.md).

## Measure streamed responses

Set `stream` to `true` as a documented model setting for the OpenAI Responses,
Anthropic Messages, or Ollama chat adapter. Use a synchronous campaign. The
provider Batch routes require non-streaming requests.

The ledger retains the HTTP entity, delivery outcome, provider token counts,
finish reason, and client monotonic timestamps for the received chunks. Replay
reconstructs the final provider response before the usual answer extraction and
grading. Interrupted streams remain incomplete deliveries. Request
authorization headers stay out of the ledger. The frozen `response_limit`
caps the encoded stream as it caps a plain response: 16 MiB by default and
64 MiB at most. Event framing adds bytes to every text delta, so freeze a
larger limit for long streamed answers.

First and last text timings measure arrival of visible text at the HTTP
client. They include network delivery and buffering. Provider token counts
can include hidden reasoning. Ollama also reports prompt and decode durations
in nanoseconds for server-side throughput.
