# Run a provider batch

`graybench run EXPERIMENT --dispatch batch` performs this sequence. See
[Run an experiment](run-an-experiment.md). The commands below are the low-level
steps it performs, kept for recovery and inspection.

Use an OpenAI Chat Completions, OpenAI Responses, Gemini, or Claude Messages
campaign setup, its pinned dataset cache, and an authored pass and fail control
for every task. `gb` is the shell function from [Run an experiment](run-an-experiment.md).
It runs the CLI with the locked engine and Qiskit dependencies.

```sh
gb sentinel-plan SETUP.json CACHE CONTROLS.json CONTROL_PLAN.json --checkpointed
gb batch create SETUP.json CACHE RUN.sqlite --sentinel-plan CONTROL_PLAN.json
gb batch control RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before
gb batch status RUN.sqlite RUN_ID
```

Use the [batch control monitoring and recovery procedure](../reliability-evidence/campaign-sentinels.md#monitor-batch-controls)
to check a live preflight or identify an interrupted claim.

Use the `run_id` returned by `batch create`. For each listed shard, run
`batch prepare-input RUN.sqlite RUN_ID SHARD` for OpenAI to verify its uploaded
file. Run `batch observe RUN.sqlite RUN_ID SHARD --phase before` and confirm
the observation succeeded before `batch submit RUN.sqlite RUN_ID SHARD`. Read
accepted jobs with `batch poll RUN.sqlite RUN_ID SHARD`. If a submission response is lost, use
`batch recover RUN.sqlite RUN_ID SHARD JOB_ID` with an independently identified
job ID. The recovery command only reads the provider's job.

For OpenAI Responses, set the campaign adapter to `openai-responses` and the
base URL to `https://api.openai.com/v1`. GrayBench freezes `/v1/responses` in
the uploaded input and verifies that the provider job reports that endpoint.
The collected answers use the same phase handling as direct Responses calls.
[OpenAI Batch input and result formats](https://developers.openai.com/api/docs/guides/batch)

New Gemini inline registrations freeze a terminal-count policy. When Gemini
reports batch totals, GrayBench checks them against the registered shard
and the returned response and error rows. A contradiction holds collection
with the original receipts intact. When the provider omits the statistics,
the original checks on the keyed response roster still apply. Historical
registrations replay their frozen policy.
[Gemini Batch statistics](https://aistudio.google.com/api-reference/batch-api#Resource:GenerateContentBatch)
For a separately saved inline body, use the
[offline recovery export](../reliability-evidence/saved-answer-judging.md#recover-retained-gemini-inline-answers).

Claude Message Batches use a workspace-scoped Anthropic API key. GrayBench
submits the frozen Messages inputs directly and matches the downloaded JSONL
to the full planned `custom_id` roster. After an uncertain submission, recovery
needs the job to end with downloadable results that match every planned ID and
the provider's final counts. The recovery command saves those results for
collection. Each shard gets one submission claim.

Once each shard reaches a terminal state, run
`batch observe RUN.sqlite RUN_ID SHARD --phase after`. The credential must be
able to read the provider's model metadata. Then collect and grade the verified
answers.

```sh
gb batch collect RUN.sqlite RUN_ID
gb batch grade RUN.sqlite RUN_ID CACHE
gb batch control RUN.sqlite RUN_ID CACHE CONTROLS.json --phase after
gb batch report RUN.sqlite RUN_ID
gb ledger-bundle RUN.sqlite BUNDLE
gb batch replay BUNDLE RUN_ID --manifest-sha256 SAVED_MANIFEST_SHA256
```

When automating this sequence, check that `batch grade` returns
`state: "finished"` with `last_step.state: "judgments_complete"` before
running the closing controls. If grading already finished, run the closing
controls against the same ledger with the frozen control file. The closing
controls, report, export, and replay use the saved answers and make no
provider requests.

Keep the export's manifest digest outside the bundle. A run with missing
answers, unresolved judgments, failed controls, or missing or changed provider
metadata remains unscored. Metadata observations record what the provider
reported before creation and after the terminal response. A complete report is
a development result until the comparison and publication gates pass.

## Compare matched batches

Choose two distinct 32-character lowercase hexadecimal run IDs. At registration,
give each run the other's ID via `--peer-run-id`. This keeps both runs closed to
dispatch until the pair is committed, even if the first write is interrupted.
The plan checks the exact public tasks, sample groups, judge controls, host
contract, and metadata policy. Keep the resulting plan for offline replay.
If the commitment is interrupted, rerun it with the same plan.

```sh
gb batch create LEFT_SETUP CACHE LEFT.sqlite --sentinel-plan LEFT_CONTROLS \
  --run-id LEFT_RUN --peer-run-id RIGHT_RUN
gb batch create RIGHT_SETUP CACHE RIGHT.sqlite --sentinel-plan RIGHT_CONTROLS \
  --run-id RIGHT_RUN --peer-run-id LEFT_RUN
gb batch pair-plan LEFT.sqlite LEFT_RUN RIGHT.sqlite RIGHT_RUN CACHE PAIR.json \
  --seed 52 --configuration-comparison "matched prompts and declared provider settings"
gb batch pair-commit PAIR.json LEFT.sqlite RIGHT.sqlite CACHE
```

After collecting, grading, checking, and sealing both runs, use the separately
saved bundle digests to produce the comparison. The comparison reads the
verified copies of both bundles.

```sh
gb batch compare PAIR.json LEFT_BUNDLE RIGHT_BUNDLE CACHE PAIRED_REPORT.json \
  --left-manifest-sha256 LEFT_SHA256 --right-manifest-sha256 RIGHT_SHA256
```

The report withholds scores when either side is unresolved. Its family
bootstrap describes variation across the observed task families. Publication
also requires external timestamp evidence and independent review.

For a signed plan, keep the original timestamp query and response. Use the
engine source recorded in the bundles and the pinned dataset cache. Obtain
the authority's trust roots, certificate revocation lists, and the two
manifest digests independently of the sealed bundles.

```sh
uv run --locked python ../docs/reliability-evidence/verify_batch_comparison_timestamp.py \
  PAIR.json LEFT_BUNDLE RIGHT_BUNDLE CACHE --query PAIR.tsq --receipt PAIR.tsr \
  --trusted-ca TSA_TRUST_AND_CRLS.pem \
  --left-manifest-sha256 LEFT_SHA256 --right-manifest-sha256 RIGHT_SHA256
```

This checks the signature, plan imprint, query nonce, and revocation status
at the signed time. It rebuilds the plan from the pinned tasks and sealed
registrations, matches it to the ledger commitments, and reports the ordering
against the earliest recorded upload or job creation claim.
An authority that omits timestamp accuracy leaves the ordering bound
unspecified. The verifier does not certify a score for publication.
