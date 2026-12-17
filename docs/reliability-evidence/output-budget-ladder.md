# Output budget ladder

Measure how frequently one exact model reports hitting a generation limit across
predeclared caps. Each stage uses the same task roster, provider, model, prompt
and generation controls. The planner reconstructs each prepared HTTP request and
checks that the only wire change is the documented cap field. It supports these
native request fields:

| API | Cap field | Reported limit |
| --- | --- | --- |
| [OpenAI Chat Completions][chat] | `max_tokens` or `max_completion_tokens`, fixed across stages | `length` |
| [OpenAI Responses][responses] | `max_output_tokens` | Incomplete due to `max_output_tokens` |
| [Gemini][gemini] | `generationConfig.maxOutputTokens` | `MAX_TOKENS` |
| [Anthropic Messages][claude] | `max_tokens` | `max_tokens` |
| [Ollama][ollama] | `options.num_predict` | [`length`][ollama-finish] |

Provider-reported limits can involve the context window and hidden reasoning.
Raw usage is retained as reported. These fields do not establish equal compute
or equal visible output across models.

Prepare one protocol 3.3 single-dispatch setup per cap, in increasing cap
order. Supply `--target-setup` to check that the diagnostic and a declared
target use disjoint task families, including across normal and hard. A diagnostic
drawn from the same families as a full-suite target cannot satisfy that check.
Supply the same target setup at every step, or omit the option throughout.

```sh
graybench budget-ladder-plan CACHE PLAN.json --setup CAP64.json --setup CAP128.json --setup CAP256.json --max-limit-finishes 0 --target-setup TARGET.json
graybench budget-ladder PLAN.json RUNS.json CACHE REPORT.json --target-setup TARGET.json
graybench budget-ladder-verify PLAN.json RUNS.json CACHE REPORT.json --target-setup TARGET.json
```

Create and generate the runs separately with the matching campaign commands.
`RUNS.json` is a cap-ordered array of objects with `ledger` and `run_id` fields.
The report and verifier open the ledgers read-only and make no provider calls.
The plan fixes the threshold, requests and setups. The timing of plan creation
relative to generation is unattested.

The report keeps every scheduled slot. It distinguishes ordinary stops,
reported limits, other finishes, unknown finishes and unreturned answers. An
explicit limit counts even with no answer text. Refusal, tools or safety signals
are also recorded and can block interpretation. The verifier checks captured
responses, run-bound model observations and host evidence. The generation
evidence for one run can be replayed after unrelated runs or judgments are
appended. An incomplete or inconsistent stage withholds the cross-stage result.
With complete evidence, the result identifies the smallest tested cap meeting
the chosen count. The report contains no judgments or benchmark scores and does
not select a production cap.

## Development verification

A local HTTP server returned fixed Ollama-shaped responses to the production
runner for one pinned normal and one pinned hard task. Both reported a limit at
64. Both stopped ordinarily at 128 and 256, so the smallest tested cap meeting
the zero-limit rule was 128. In a second replay, both 256-cap slots were
unreturned after HTTP 503 and the report withheld the result. The verifier
reproduced both reports and rejected a changed report.

The fixture made zero real model calls. The local receipt is
`outputs/output-budget-ladder-20261128-confirmed/verification.json` in the
calling workspace. The complete report SHA-256 is
`75316e5b5373339db615206447cc7e8d2c9a5cba9b613cc4d185a8024ed0c401`; the
incomplete report SHA-256 is
`323d0c741882fbcc08d115def82ca6c3ff71a47b89f0025e07f4939f543bf3f2`.

The Claude Messages regression exercises the production planner, dispatcher,
ledger, and report using synthetic HTTP responses. It checks that only
`max_tokens` changes between the two requests and that both stages make
one answer request. A cap-limited reply containing reasoning and empty
final text counts as a reported limit. Only a nonempty ordinary stop at
the higher cap yields a tested-cap result. An empty ordinary stop, a
refusal, or a context-window stop leaves the diagnostic inconclusive.
The report keeps the provider finish reason and token accounting while
the reasoning text stays out of the report. All 83 focused Anthropic,
budget-ladder, and Anthropic Batch tests passed on both Windows and Linux.
The regression makes zero hosted requests. [Claude stop reasons][claude-stops]

## Local GPT-OSS 20B pilot

The December 1 pilot froze four development tasks before dispatch. In each
suite, it selected the first archived ordinary stop with final text and the
first archived output-limit response with an empty final answer. It sent the
original pinned task prompts on their own. Both stages requested a context
window of 24,576 tokens, temperature 0, top-k 1 and medium reasoning. The
planner verified that the HTTP requests varied only in `num_predict`.
The two stages used the same server-observed Ollama model digest.

| Requested cap | Ordinary stops | Output-limit finishes | Extracted answers |
| --- | ---: | ---: | ---: |
| 8,192 | 4/4 | 0/4 | 4/4 |
| 16,384 | 4/4 | 0/4 | 4/4 |

All four pairs had identical final answer bytes. The two tasks that hit
8,192 tokens in the earlier run stopped at 792 and 1,334 tokens in both
pilot stages. The archived requests used the paper's prompt wrapper and a
12,288-token context. This pilot leaves the effect of each historical
setting unresolved. It measures generation and extraction on four
development tasks and makes zero hosted API requests.

The [verification receipt](artifacts/local-gpt-oss-budget-pilot-2026-12-01.json)
records the selection rule, prior request digests, exact plan, model
observations, both sealed ledger anchors and the offline extraction
audit. The retained inputs and the launch script are under
`outputs/local-gpt-oss-cap-pilot-20261201/` in the benchmark workspace.

## Prompt wrapper and context replay

The follow-up took the two previously truncated tasks, Normal 29 and
Hard 20, and froze four conditions for each. Each condition used the
same pinned public problem text, model digest, 8,192-token cap, medium
reasoning, temperature 0 and top-k 1. The study varied the paper's full
wrapper and the requested context window. Both wrapped requests at a
12,288-token context matched their historical request bodies and
reproduced the empty final answers.

| Condition | Normal 29 | Hard 20 |
| --- | --- | --- |
| Paper wrapper, 12,288 context | Limit at 8,192, empty answer | Limit at 8,192, empty answer |
| Paper wrapper, 24,576 context | Limit at 8,192, empty answer | Stop at 467 tokens |
| Task alone, 12,288 context | Stop at 764 tokens | Stop at 1,807 tokens |
| Task alone, 24,576 context | Stop at 792 tokens | Stop at 1,334 tokens |

Removing the wrapper restored final code at both context sizes on
both tasks. Increasing context restored final code on the wrapped
Hard task. These observations cover one generation per condition
and the intervention varies the wrapper as a whole.

The Native judge evaluated every retained reply with the same pinned
tests and Qiskit 2.4.2 runtime. All five nonempty replies passed
extraction. Two Normal replies called a missing
`StagedPassManager.transpile` method when the test invoked the function.
Three Hard replies failed while loading imports, twice for
`FakePerth` and once for `GHZ`. The three empty replies stopped
at extraction.

The [verification receipt](artifacts/local-gpt-oss-prompt-context-2026-12-01.json)
binds the plan, captured responses, and Native verdict logs. Linux
and Windows reproduced the scoring reports from those logs. The
complete raw captures and replay instructions are retained under
`outputs/local-gpt-oss-prompt-context-20261201/`. The study made eight
local generation requests and used zero hosted API credits.

[chat]: https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
[responses]: https://developers.openai.com/api/docs/guides/reasoning?api-mode=responses&site_locale=en
[gemini]: https://aistudio.google.com/api-reference/generate-content
[claude]: https://platform.claude.com/docs/en/api/messages/create
[claude-stops]: https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons
[ollama]: https://github.com/ollama/ollama/blob/main/docs/openapi.yaml
[ollama-finish]: https://github.com/ollama/ollama/blob/main/llm/server.go
