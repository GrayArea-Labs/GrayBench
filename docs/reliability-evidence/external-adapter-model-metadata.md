# Model identity for external adapters

An installed native adapter registered under `graybench.adapters` can use
`metadata_identity` in its model specification. This freezes the read operation
and identifies the observed provider model and revision. It supports the
attempt-bound 3.2 and 3.3 protocols. Native and protected plans use 3.3.
For a legacy `campaign-plan` command, choose `--protocol-version 3.3` explicitly.

The adapter entry point must register its class. Plan creation binds its
existing adapter source manifest. The adapter's `discovery_requests` method
must return the single operation declared in the model spec. The planners and
transport verify its method, literal path, body, public headers and credential
header names. A path that HTTPX would rewrite is rejected. A request can use
GET or POST. The captured credential scope is a public label, and its
credential value is loaded through `credential_env`.

For an example adapter that returns metadata from `GET /models/bench`:

```json
{
  "adapter": "example-native-adapter",
  "model": "bench-model",
  "base_url": "https://example.test/v1",
  "credential_env": "EXAMPLE_API_KEY",
  "credential_scope_id": "example/project/graybench",
  "metadata_identity": {
    "path": "/models/bench",
    "public_headers": {"x-model-profile": "evaluation"},
    "credential_header_names": ["authorization"],
    "model_path": ["model", "id"],
    "revision_path": ["model", "revision"],
    "expected_revision": "checkpoint-17",
    "stable_paths": [["configuration", "chat_template"]]
  }
}
```

The field paths are sequences of object keys. The reported ID must match
`model` exactly. The provider must report its revision as nonblank text or
a nonnegative integer. Specify `expected_revision` to require a particular
revision from the start. Every optional `stable_paths` entry must resolve to
a non-null value. Include fields that can change the meaning of an experiment,
such as a provider-disclosed template or configuration identifier.
Volatile fields outside that selection remain in the captured metadata and
can change between observations.

## Install an adapter and plan a run

For a provider with a different JSON API, put the adapter in a separate
Python project. This example uses `GET /models/bench` for metadata and
`POST /infer` for generation. Adapt the endpoint and response fields to the
provider's API. The package runs in the host process with access to the
provider credential, so install code from a source you trust.

In the adapter project, save this as `pyproject.toml`.

```toml
[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

[project]
name = "graybench-example-adapter"
version = "0.1.0"
requires-python = ">=3.12,<3.13"

[project.entry-points."graybench.adapters"]
example-native-adapter = "graybench_example_adapter:ExampleAdapter"

[tool.hatch.build.targets.wheel]
packages = ["graybench_example_adapter"]
```

Save the adapter class in `graybench_example_adapter/__init__.py`.

```python
from graybench.contracts import Generation
from graybench.providers import Adapter, CapabilityError


class ExampleAdapter(Adapter):
    name = "example-native-adapter"

    def public_headers(self, spec):
        return {"x-model-profile": "evaluation"}

    def discovery_requests(self, spec):
        return (("GET", "/models/bench", None),)

    def prepare(self, spec, task, system):
        if system is not None:
            raise CapabilityError("This endpoint accepts a single user prompt")
        self.settings(spec)
        return self.request(spec, "/infer", {"model": spec.model, "prompt": task.prompt})

    def parse(self, response):
        return Generation(
            text=response["answer"],
            returned_model=response["model"],
            response_id=response.get("id"),
            finish_reason=response.get("finish_reason"),
            usage=response.get("usage", {}),
        )
```

The entry point name, adapter class `name` attribute, and model specification's
`adapter` value all use `example-native-adapter`. Save the model
specification above as `MODEL.json` and set the actual API URL.
The example inherits Bearer authentication. For another authentication
scheme, define the credential header names and `auth_headers` in the
adapter and use the same names in `metadata_identity`.

From `engine/`, set `ADAPTER_DIR` to the package directory, `CACHE` to the
pinned dataset cache, and `IMAGE` to the evaluator image ID with its
`sha256:` prefix. Use the same package version and contents throughout
planning, observation and generation. These commands freeze a one-task
development plan without calling the provider.

```sh
gb() {
  uv run --locked --extra dataset --extra qiskit --with "$ADAPTER_DIR" graybench "$@"
}

gb native-plan MODEL.json "$CACHE" SETUP.json \
  --name external-adapter-smoke --label "External adapter smoke test" \
  --suite hard --population custom_development \
  --task hard/qiskitHumanEval/0 --image "$IMAGE"
```

Continue with `sentinel-plan` in the [one-task walkthrough](../../engine/README.md#one-task-ollama-run)
and use the adapter-aware `gb` above for each command. Once you have the
run ID, run `gb campaign-observe "$run_dir/run.sqlite" "$run_id"` to
record the provider metadata before `campaign-run`.
The setup records the installed entry point, distribution version, and
package file hashes in `protocol.adapter_code_manifest`. The run checks
the adapter against that frozen manifest. A later package change needs
a new setup.
[Python entry points](https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/#using-package-metadata) ·
[uv run with additional dependencies](https://docs.astral.sh/uv/concepts/projects/run/#requesting-additional-dependencies)

## Metadata checks

An unavailable observation prevents dispatch. If metadata changes after an
answer, the answer remains recorded and the run stops. Reopening that run
preserves the stop state. Built-in discovery and previously frozen model
specifications retain their existing contracts.

## Replay and verification

`verify-ledger` reconstructs each declared metadata identity from the saved
HTTP observation without loading the adapter. It checks the recorded client
request, decoded response digest and JSON contents. For an uncompressed
response it checks that the encoded and decoded claims agree. For a compressed
response the record preserves the observed wire hash and size, and replay
checks the retained decoded bytes. Unavailable responses keep their transport
evidence. Credential echoes omit the body and leave the observation unresolved.
Exact capability-probe replay is a separate check that
can require the adapter for bundle summary reconstruction.

The resulting identity records provider-reported fields and local capture
evidence. Independent weight identity, effective settings and admission for
published comparison still require separate evidence.

The loopback experiment used a fixture installed through the real entry-point
mechanism and fixed responses on a local HTTP server. The stable case recorded
two answers in six requests across pinned normal and hard tasks. The drift
case recorded one answer in three requests and stopped because the observed
template changed. Two subsequent steps made no additional requests. Both
chains independently passed `verify-ledger` in a subprocess where the fixture
distribution was absent. The experiment checked the encoded and decoded
hashes against the fixture server, including gzip responses. It made zero
model API calls and produced no scores.

Three previously recorded OpenAI and Gemini ledgers also passed read-only
verification. Their database file hashes stayed unchanged.

The script and records are retained in the calling workspace at
`outputs/plugin-model-metadata-loopback-20261128.py` and
`outputs/plugin-model-metadata-loopback-20261128-confirmed/`.
The local `report.json` SHA-256 is
`c676c777d4de1702dd4a7a486e20bc700a784fd4705bb80b470298997daa128f`.

## Installed adapter through sandbox grading

The documented adapter and GrayBench were built and installed as separate
wheels. With the installed CLI, the Linux run completed Native Normal task 0
and Protected Hard task 113 against a loopback endpoint. Each run checked its
reference controls before and after dispatch. The endpoint returned one
correct and one deliberately incorrect authored answer and received the exact
task prompt both times. The ledger retained both HTTP answers, their metadata
observations, and their sandbox verdicts.

The installed Windows CLI reproduced both sealed bundles without loading
the adapter or contacting the fixture. Across the two runs it verified four
authored answer judgments and eight before-and-after controls. The runs made
zero external model calls.
[Installed adapter receipt](artifacts/installed-external-adapter-1328ce-2026-12-02.json)

On the required-return revision, a fresh Linux installation repeated
both loopback campaigns with the v7 extractor. The same installed adapter
provided two authored answers per track. The Native and Protected judges
each passed the correct answer and rejected the incorrect one.
All eight reference controls matched. A fresh Windows installation
verified both sealed ledgers with the fixture adapter absent. The
exercise made zero external model calls.
[Current installed adapter receipt](artifacts/installed-external-adapter-dfa041f-2026-12-07.json)
