# Consistent entry-point extraction for new chat plans

Use `--extraction unique_entrypoint_fence_v5` to reproduce this Native or
Protected chat-response condition. A plan records its extraction policy
before generation.

Version 5 checks for competing module-level bindings of the requested
entry point after extracting and assembling the candidate. It rejects
two definitions or a definition followed by a reassignment in raw Python
and in a single fence. The existing multiple-fence rule still chooses
the unique block that defines the requested function and rejects ambiguity.
The same competing bindings are rejected with or without an unrelated
example fence.

The policy uses a static check. Multiple syntactic bindings are rejected
even if a particular control path would execute only one of them. Names
local to functions and classes stay outside the check unless the code
binds them at module scope. GrayBench preserves the candidate’s imports
and helper code. Normal retains its public function-body assembly and the
v4 newline rule. Hard continues to require the candidate’s standalone
program. The literal Native prompt-suffix policy has its own contract.

## Verification

The regression tests cover raw code, one fence and an extra example fence
in both suites. They also cover a Normal suffix that adds a second
definition, a class helper with the same method name, and the existing
syntax-failure path.

Replaying 1,859 saved Gemini 3.6 Flash, Haiku 4.5 and GPT-OSS 20B responses
produced identical executable source and public prefixes for 1,759
responses. Both versions rejected the same 100 responses. These are
extraction checks on the retained responses. The replay made zero model
requests.

The four frozen CLI plans and Task 12 judge controls are recorded in
the [qualification receipt](artifacts/extraction-protocol-v5-2026-12-01/summary.json).
That receipt covers the choice of extraction policy, one passing reference
per plan, and rejected competing bindings in both raw and fenced answers.
Independent review applies separately to any new benchmark release.

## Literal backticks in Python

`unique_entrypoint_fence_v6` preserves triple backticks that are part of
valid Python strings or comments. It checks the whole reply as raw Python
and recognizes compilable content inside the existing Python fence syntax.
A Normal function body uses the published prefix and the existing newline
rule. Unmatched markers outside the code and competing bindings still fail
extraction. The format of the request stays the same across both versions.

On the same 1,859 retained replies, v6 preserved the assembled Python and
public prefix for 1,759 replies and reproduced the 100 extraction errors.
The replay compared results without submitting new model requests.

The [v6 qualification](artifacts/extraction-protocol-v6-2026-12-01/qualification.json)
freezes four offline plans and records Task 12 sandbox results. The raw and
fenced controls with literal backticks pass in both suites and tracks.
Competing raw definitions and unmatched markers outside the fence are
rejected in all four plans.

## Competing definitions outside one fence

Select `--extraction unique_entrypoint_fence_v7` to check for competing
definitions or assignments outside a single fence. Earlier versions
applied that check when a reply contained multiple fences. For example,
a reply can contain a bare definition of the requested function and
another definition inside a Python fence. Adding an unrelated fenced
example now leaves the rejection unchanged. Both suites retain their
existing prompt and program assembly rules. Recorded plans continue to
replay with their declared extraction policy.

An offline replay of 1,859 retained replies used the accepted code,
public prefix, or rejection recorded under the previous rule. Version 7
preserved all 1,759 executable payloads and all 100 rejections. The
regression tests exercise the competing definitions outside one fence.
[Replay receipt](artifacts/extraction-protocol-v7-2026-12-01.json)

Four CLI-generated plans also froze v7 for Task 12 across both suites and
tracks. The evaluator passed the raw and fenced reference programs with
literal backticks in a Python comment. Both ambiguous replies failed
extraction in each plan. All 16 results matched the specified outcomes.
[Sandbox control receipt](artifacts/extraction-v7-sandbox-controls-2026-12-01.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_extraction_finishes.py \
  REPLICATION_ARCHIVE ../docs/reliability-evidence/artifacts/extraction-protocol-v7-2026-12-01.json \
  --policy unique_entrypoint_fence_v7 --check
```

## Wildcard imports before the definition

Versions 5 through 8 count `from module import *` anywhere in the answer
as a binding of the entry point. An answer that starts with
`from math import *` and then defines the requested function is rejected
with "Expected one unambiguous entry point" and scored as
`candidate_error`. The later definition replaces any name the wildcard
import bound, so the rejection is wrong (GitHub issue 46).

Select `--extraction unique_entrypoint_fence_v9` to fix this. Version 9
keeps every version 8 rule, including the trailing empty fence marker.
It stops counting a wildcard import that sits in a module-level
statement before the last module-level `def` or `async def` of the entry
point. It still rejects a wildcard import after that definition, a
wildcard import with no module-level definition, a second definition, a
trailing assignment such as `answer = answer`, and a wildcard import in a
competing fence. Versions 5 through 8 keep their recorded verdicts, so
earlier plans replay unchanged. The regression tests in
`engine/tests/test_extraction.py` cover the issue's counterexample under
all five versions and check that version 9 matches version 8 on answers
without wildcard imports.
