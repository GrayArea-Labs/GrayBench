# Reports, comparisons and bundles

`verify-ledger` validates retained evidence. `summary` reports completeness and
score blockers before accuracy. `comparison-plan` and `compare` accept matched
historical, native, or protected-semantic setup files and retain paired task
families during resampling. They reject mixed tracks, suites, populations,
exclusions, judge conditions and incomplete source/request ancestry. Results
remain development-only and do not certify equivalent provider settings. See
[report integrity](../reliability-evidence/summary-integrity.md),
[row bindings](../reliability-evidence/event-row-bindings.md), and
[comparisons](../reliability-evidence/paired-comparisons.md) and the
[dual-track comparison audit](../reliability-evidence/dual-track-comparison.md).

Use `graybench response-audit LEDGER RUN_ID` to inspect response and judgment
stages on a retained direct or batch run. It verifies one ledger snapshot and
keeps all scheduled samples, including those without results. The report counts
provider finish signals separately from the recorded judge stage and verdict.
It uses the trusted worker phase where it was retained. Direct captures are
reparsed when the ledger records a bound HTTP response. Batch diagnostics
use the reconciled generation and its provider-row digests. Older generations
without a bound response capture identify their evidence as stored-only.
The report emits evidence digests and omits the answer and reasoning text.
Version 2 includes the provider-reported reasoning-token count for Gemini
and OpenAI. A positive count can identify a reasoning-only response even
when the provider returns no reasoning text. Missing or malformed counts
appear as `null`, and reported zero stays zero. The report summarizes
answer channels by finish class.
[Gemini usage fields](https://aistudio.google.com/api-reference/generate-content#Resource:GenerateContentResponse) ·
[OpenAI Responses usage](https://developers.openai.com/api/docs/guides/reasoning) ·
[OpenAI Chat usage](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

Use `graybench report LEDGER RUN_ID results.csv` to export one row per frozen
sample in the column order of the published
[results.csv](https://huggingface.co/datasets/GrayArea-Labs/GrayBench-results).
Pass `--format markdown` for a table of outcome counts by track, difficulty and
cohort, and `--cache` to fill the `function` column from the pinned tasks. The
`original` column equals `outcome` because a run has no review overlay, and
`cost_usd` stays blank because the engine does not price tokens.

Linux and Windows reproduced the same reports for four partial hosted
Native runs and two completed Protected fixture runs. All 241 stored
hosted replies recorded ordinary stops. The report identified two
extraction rejections and 101 candidate-loading errors among them.
[Portable replay evidence](../reliability-evidence/artifacts/response-audit-2026-12-01/portable-replay.json)

A clean installation of the current wheel also reproduced the response
audit for all 572 saved Astra and Fable responses across both Native
suites. The report reconciled all verdicts with the prior replay plans
and identified three Fable Hard extraction rejections among responses
with nonempty final text.
[Installed-wheel response audit](../reliability-evidence/artifacts/installed-wheel-frontier-response-audit-df39cd5-2026-12-08.json)

Use `baseline-audit BASELINE.json SETUP.json CACHE AUDIT.json` to check
published conditions against a frozen plan. It records matching fields,
differences and unknowns without requiring Docker or an API key. For a baseline
with a pinned public dataset, pass its bytes with `--reference-jsonl FILE` to
check the shared task IDs, planned prompts, entry points and pinned upstream
tests. See the [published baseline audit](../reliability-evidence/published-baseline-audit.md).

Use `ledger-bundle LEDGER NEW_DIRECTORY` to export every run and saved
judgment in one ledger, including unfinished runs. The directory holds a
standalone database, readable JSON Lines reports, and a manifest. Use
`ledger-bundle-verify DIRECTORY --expected-manifest-digest SHA256` to replay
the reports with the recorded engine source. Save the digest separately if
you want a later verification to check against that baseline. Sharing the
directory shares the original requests, responses and evidence.
See the [bundle format and verification evidence](../reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md).

New summaries include `generation_checkout` when the run recorded its
engine environment. New bundle manifests also include `analysis_checkout`
for the engine used to derive the exported reports. Both observations
record the engine source digest, available Git commit, and SHA-256 hashes
of the available engine `pyproject.toml` and `uv.lock`. The match flags
compare the Python file roster and Git blob IDs computed from the raw
source and dependency files against the commit tree. A null flag means
no tracked engine commit was observed. Use a commit with a matching
source flag to locate the recorded engine revision.

Bundle replay checks its recorded source digest against the current
engine and carries the original checkout observation. The verifier can
run without Git. A trusted signature or independently known manifest
digest authenticates the archived bytes. Installed package versions
remain recorded separately from the dependency file hashes.
[Git tree inspection](https://git-scm.com/docs/git-ls-tree)

A release signer can replay a bundle and sign an exact copy of the
exported `manifest.json` with OpenSSH on a separate signing host. Store
the copy and signature outside the four-file bundle directory.

```sh
ssh-keygen -Y sign -f SIGNING_KEY -n graybench-ledger-bundle-v1@github.com MANIFEST_COPY
uv run --locked graybench ledger-bundle-verify BUNDLE --signature MANIFEST_COPY.sig --allowed-signers TRUSTED_SIGNERS --signer RELEASE_SIGNER
```

Obtain `TRUSTED_SIGNERS` independently of the bundle. Its OpenSSH records
associate each permitted principal with a public key or signing authority.
The verifier checks the signature over the exact manifest bytes and
replays the ledger and reports before returning `signature_verification`.
The output includes the expected principal, namespace and SHA-256
digests of the signature and allowed signers policy. An independently
known `--expected-manifest-digest` can also pin a particular snapshot.
The signature authenticates that snapshot under the supplied policy.
Task admission and score publication use their own evidence.
[OpenSSH signing and allowed signers](https://man.openbsd.org/ssh-keygen.1)

Full replay requires the engine source digest recorded in the manifest.
For an older export, verify a stable copy of its manifest with OpenSSH.
Compute the SHA-256 of that same copy and pass it to the original
checkout's replay command as the external anchor.

`metrics-plan`, `metrics` and `metrics-verify` freeze and replay repeated-sample
reports, keeping pass@1 distinct from pass@k opportunity metrics. They require
enough planned samples for every k and withhold all scores for incomplete
cohorts. Global averages use equal task weights; descriptive family breakdowns
retain actual record counts. See
[repeated-sample metrics](../reliability-evidence/repeated-sample-metrics.md)
for assumptions, exact arithmetic, separate-track behavior and input commands.
The opt-in `binary-comparison-plan`, `binary-study-plan`, `binary-study` and
`binary-study-verify` commands add exact conditional McNemar tests and planned
Holm correction. They require one sample and one task per independently declared
family, retain every planned contrast, withhold corrected results if any contrast
is incomplete, and replay reports from read-only ledgers. Repeats and related
normal/hard records require cluster-aware analysis. See
[exact binary comparisons](../reliability-evidence/exact-binary-comparisons.md)
for assumptions, computational bounds and input formats. These reports do not
establish independence, preregistration timing or publication eligibility.
Ledger verification requires each stored artifact's exact canonical JSON bytes;
a duplicate-key or differently encoded blob cannot pass by hashing to the
same parsed value.
Hashes and SQLite append rules are not external authenticity guarantees.
