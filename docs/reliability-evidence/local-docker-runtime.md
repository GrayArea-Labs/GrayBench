# Local Docker runtime policy

GrayBench resolves a local Unix socket or Windows named pipe before
launching a worker. It uses the resolved endpoint for launch and
cleanup. The candidate's Docker SDK control connection uses that same
endpoint. An upstream checker and its candidate, a complete fresh-case
evaluation, and the Task 82 candidate, parser and oracle each share
one binding. A campaign preflight checks all required image IDs through
one binding, including a separate parser image when configured.

Each worker command uses `--pull=never`. A missing cached image stops
the launch as an infrastructure problem. The Docker CLI receives an
empty client configuration in a temporary directory outside the worker
mounts. This keeps the user's Docker proxy settings out of container
environments. Detection of the selected context still uses the normal
client settings. The host-only SDK can read its usual configuration
when opening a control connection. It controls existing workers and
workspaces and does not construct container environments.
[Docker pull policy](https://docs.docker.com/reference/cli/docker/container/run/#pull-an-image-before-running---pull) ·
[Docker proxy configuration](https://docs.docker.com/engine/cli/proxy/)

Judge manifests record the launch policy and hash its implementation.
Fresh-case v1 shares the evaluation deadline with runtime preparation.
Fresh-case v2 has separate infrastructure bounds for runtime preparation
and worker startup. A preparation failure before a worker starts
records an infrastructure outcome with an empty receipt prefix.

## Dispatch and evaluation preflight

`campaign-run`, `campaign-step`, `native-step`, and `protected-step`
verify the frozen local image IDs before creating a provider transport.
If image inspection fails, the driver probes the same endpoint for the
Engine version. A failed server probe reports
`docker_engine_unavailable`. A reachable engine with an unverified
image reports `frozen_judge_image_unavailable` with the affected IDs.
An unavailable local binding reports `local_docker_context_required`.
[Docker version](https://docs.docker.com/reference/cli/docker/version/) ·
[Image inspection](https://docs.docker.com/reference/cli/docker/image/inspect/)

Each operation holds one Docker binding from preflight through judge
execution. This also applies to `sentinel-check` and `saved-answer-run`.
An invocation keeps its selected local endpoint if the Docker context
changes while it runs. One-step commands retain the judgment-first
scheduler, so an unresolved delivery for one sample can coexist with
judgment of a returned answer for another sample.

The live Windows preflight rehearsal used refreshed plans for both
Native and Protected, Normal and Hard. For each suite and track,
single-step dispatch and the campaign driver stopped with
`docker_engine_unavailable` before attempting provider work. All
four dispatch ledgers retained their original chain heads. The guarded
plans also stopped before the first reference receipt. Every frozen
request path and body matched the previous plans.

The focused regression passed 145 tests with seven Docker-dependent
skips. Two additional cases used saved attempts to verify that a
manual step still judges a returned answer when another delivery is
unresolved or has exhausted its retries.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `3ca53ea8725a03796d3afddc464db0134412d2c7bfb242869a55518092a9430b` |
| Native Normal and Hard rehearsal | `aec0397941e5d4925d4d761d859ea0395d977863061ba9993840e92c7842ba78` |
| Protected Normal and Hard rehearsal | `08a09bb7094ce7b68c204773514c8d5498d012571e67631a975446d9971d47a5` |
| Focused regression JUnit | `0d200ed8cde774eef2d07ac272a098fb4c0690a5bafa74caafc5334479345c5e` |

## Resume after a local image preflight stop

`frozen_judge_image_unavailable` means GrayBench could not confirm the
frozen image. The same result can occur when image inspection times out
while the engine still responds to the version probe. On the original
local Docker endpoint, check that inspection returns the exact frozen ID.

```sh
docker image inspect --format '{{.Id}}' "$IMAGE_ID"
uv run --locked --extra dataset --extra qiskit graybench campaign-run \
  "$LEDGER" "$RUN_ID" "$CACHE"
```

Resume with the original ledger and run ID after the previous driver has
exited and the image ID verifies. The scheduler handles a saved response
awaiting judgment before dispatching another sample. Use `--max-steps 1`
to inspect that step when there is a saved response pending. An uncertain
delivery still follows the [delivery recovery policy](../../engine/README.md#campaigns-and-provenance).

In two live preflight stops, Gemini Native Normal retained 127 answers
and OpenAI Native Hard retained 174. Each had one answer awaiting judgment.
Once the images verified, the production judgment runner evaluated those
two saved answers locally before provider dispatch resumed. Each recovered
sample still had one attempt and its original request and generation
binding. Both ledgers then recorded additional work under their original
run IDs. The recovery audit has SHA-256
`2b13adf44eb1926e54b1baf35ba938195986872d334f484b2e00d8e7ec73cacc`.

## Timing and shared hosts

Fresh-case v2 begins timing when the host observes the ready marker and
ends when the Docker client exits. That interval includes payload delivery,
candidate execution and the observed exit. The aggregate budget is the
larger of the per-case timeout and one second per scheduled case. Docker's
CPU quota caps consumption. Available CPU time and I/O still depend on
other work on the evaluation host. [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/)

On the pinned Protected Hard Task 139 judge, the same authored passing
answer completed all 240 calls in 36.0 seconds of measured execution in
one reference phase. In the matched phase, it completed 186 calls before
using the 240-second aggregate budget. Both receipts bind the same answer
bytes and judge manifest. The second phase failed its reference check and
the paired comparison recorded zero model requests. Both ledger bundles
verified on Windows under the same engine source.

| Reference phase | Bundle manifest SHA-256 |
| --- | --- |
| Passed | `58e51e020c8ab58bcd2be68a7f98ec1f1a86a9030622313f98fcf664afd8681b` |
| Timed out | `f2c537bb2336dfe357731b640f4409fa40573c813c39ad816e2e435e21ba80c7` |

For a timing-sensitive comparison, schedule the paired runs on a quiet
evaluator. Use one active GrayBench campaign or reference-check invocation
at a time and run Docker-heavy regression tests separately. On WSL, record
both Windows host load and Linux guest pressure with timestamps if
investigating a timeout. Record timing and load evidence with the trial.
Keep a failed reference phase in its original ledger. Use a separate
diagnostic replay to investigate and a new comparison plan for a new trial.
[WSL VM configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config) ·
[Linux pressure stall information](https://docs.kernel.org/accounting/psi.html)

### Native startup and execution deadlines

The Native worker emits an execution-start marker after decoding the
payload and before running candidate code. The host gives the launch and
payload delivery their own 15-second limit. The grading deadline starts
when the host observes the marker. Startup delays and output-limit
violations before the marker produce infrastructure errors that hold the
run's score. The scorer requires execution-start evidence to count a
Native timeout as a candidate outcome under the new timing policy.

The Linux and Windows test runs collected the same 168 cases. Linux
passed all 168 with the pinned image. Windows passed 146 and skipped 22
without Docker integration. The suite covered a delayed worker launch,
output before the marker, a nonterminating candidate, and replay of an
older timeout record. [Timing regression receipt](artifacts/native-execution-timing-regression-2026-12-08.json)

### Native recheck before answer release

The Native host waits for worker readiness before writing the saved
answer. It can attempt startup once more if the first attempt released
no answer bytes and Docker confirmed removal of its container. The
judgment retains the first capture alongside the final capture. Its
verifier checks the answer and payload digests, confirms that the two
container names differ, and rejects a recheck claim after answer release.

In a pinned Linux Docker fault test, a delayed first launch reached its
startup limit before receiving the answer. GrayBench removed the first
container and the second passed. In the paired control, the first
worker reached readiness, received the same answer, and stalled before
execution. GrayBench removed that container and held the judgment after
one attempt. Linux and Windows collected the same 173 regression cases.
Linux passed all 173. Windows passed 151 and skipped 22 cases. The
tests made zero generation requests.
[Recheck verification](artifacts/native-startup-recheck-verification-2026-12-08.json)

### Resource use in the current Protected controls

The audit replayed the five current control logs in the 20-card Protected
review packet. The 74 passing controls made 2,116 fresh-container calls.
Their recorded control intervals total 944.6 seconds. The worker's
ready-to-exit windows account for 479.2 seconds, leaving 465.4 seconds
outside those windows. The remaining interval groups container launch,
teardown and evaluator work.

The largest observed aggregate budget use was 66.4 of 120 seconds for
the Normal Pauli evolution reference. The largest captured output was
322,560 of 1,048,576 bytes for the Normal analytic GHZ control. No passing
control recorded a startup recheck. This report describes the passing
authored controls on the captured host. The Schmidt and BB84 qualifications
have separate plans. Linux and Windows reproduced the same receipt with
zero new candidate executions. [Resource receipt](artifacts/current-value-control-resources-2026-12-01.json)

```sh
cd engine
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_value_control_resources.py \
  REVIEW_PACKET CACHE ../docs/reliability-evidence/artifacts/current-value-control-resources-2026-12-01.json --check
```

## Verification

The installed Windows Docker CLI selected the same validated named
pipe after the surrounding context and proxy variables changed inside
a fixture process. The probe read context metadata and command help.
The normal and hard mixed fixtures exercised graph and value workers
in local processes. They checked the command options and temporary
configuration at launch and cleanup without contacting a daemon.
Separate local processes exercised four authored native controls and
two fixed-oracle controls. All six verdicts matched expectations, and
all cleanup commands used the same configuration as their launch.
The focused regression passed 166 tests with 57 skips.

Four archived runs still planned successfully under the revised
source. The archive runtime check stopped before creating judgment
evidence because the daemon was unavailable. The checks made zero
model requests. Container isolation and actual image execution still
require a working daemon.
