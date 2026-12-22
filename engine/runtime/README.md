# Evaluator runtime reproduction

The original evaluator image is pinned as
`sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd`.
The archived V2 `Dockerfile` (now `archive/v2/Dockerfile`) pins its Python base image and hashes its Python distributions,
but `apt-get update` uses live Debian mirrors. A local no-cache rebuild on
2026-09-28 produced a different image and upgraded three `libheif` packages
from `1.19.8-1+deb13u1` to `1.23.4-1~deb13u1`. That drift is enough to make
that Dockerfile an unsuitable recipe for reproducing the original runtime.

`Dockerfile.pinned` uses the same digest-pinned Python base and hash-locked
Python requirements (`evaluator-requirements.lock`, a byte-identical copy of the
V2 export, so V2 edits cannot change this image) with Debian snapshot archives at `20260913T080000Z` and
explicit `graphviz` and `libgomp1` pins. Build both Linux/amd64 targets from the
repository root with BuildKit. The QPY parser target extends the evaluator stage and installs
the hash-pinned Qiskit 2.5.2 wheel. Use the same builder and leave its cache
enabled for the parser build so the image pair shares the evaluator's actual
layers. [Docker build targets](https://docs.docker.com/build/building/multi-stage/)

```sh
docker build --load --no-cache --platform linux/amd64 --target evaluator -f engine/runtime/Dockerfile.pinned -t graybench-evaluator:reproduced .
docker build --load --platform linux/amd64 --target qpy-parser -f engine/runtime/Dockerfile.pinned -t graybench-qpy-parser:reproduced .
docker image inspect graybench-evaluator:reproduced --format '{{.Id}}'
docker image inspect graybench-qpy-parser:reproduced --format '{{.Id}}'
python engine/runtime/verify_runtime.py EVALUATOR_IMAGE_ID --parser-image PARSER_IMAGE_ID
```

Replace the image placeholders with the full `sha256:` IDs from inspection.
Check each ID with `docker image inspect --platform linux/amd64 IMAGE_ID`.
The returned ID must match. With the containerd image store, BuildKit's
default provenance can wrap the platform image in an OCI index. If the
platform and index IDs differ, keep the original tags and rerun the build
commands with `--provenance=false`, fresh tags and the same builder cache.
Use the single-manifest IDs for verification and new run plans. Keep
the build logs and the provenance-bearing images with the build evidence.
[BuildKit provenance attestations](https://docs.docker.com/build/metadata/attestations/)
[Docker platform inspection](https://docs.docker.com/reference/cli/docker/image/inspect/)
With no explicit target, the Dockerfile outputs the evaluator. The
[historical parser Dockerfile](../parser/Dockerfile) is available for
replaying the original local image pair.

The verifier requires an immutable local `sha256:` image reference. It checks
the selected Linux/amd64 image with no network access, a read-only filesystem,
and a temporary `/tmp` mount. It fingerprints the sorted `pip freeze` and
`dpkg-query -W` inventories with LF line endings and a final newline, compares
counts and hashes to `package-fingerprint.json`, and runs a two-qubit Bell-state
Qiskit smoke test. When the evaluator fingerprint matches, it exports a circuit
to OpenQASM 3, imports it using the installed importer, and checks operator
equivalence. The report records the successful round trip under
`functional_checks.qasm3_roundtrip`. Given a parser image, it also checks that its layer list
extends the exact evaluator layers and that the package inventories differ
only in the Qiskit version, from 2.4.2 to 2.5.2. An observed mismatch exits 1.
An incomplete Docker or probe result exits 2. A match exits 0 and reports
`matching_package_fingerprint`.

For Docker qualification, set `GRAYBENCH_TEST_IMAGE` and
`GRAYBENCH_TEST_PARSER_IMAGE` to the two inspected IDs. Run from `engine/`.

```sh
uv run --locked --extra dataset --extra qiskit pytest -q tests/test_runtime_reproduction.py tests/test_runtime_parser_reproduction.py tests/test_file_judge.py
```

For the full engine regression, set `GRAYBENCH_TEST_CACHE` to the directory
containing both cached pinned suites. The `qualification` group locks the
test host's OpenQASM parser, drawing, Aer and local fake-backend dependencies.

```sh
uv run --locked --extra dataset --extra qiskit --group qualification pytest -rs -q
```

### Local full-regression runner script

A plain `pytest` run skips over half of `engine/tests` when the pinned dataset
cache and immutable Docker images are not configured. Protected QPY file-judge
tests (`tests/test_file_judge.py`) also require `GRAYBENCH_TEST_PARSER_IMAGE`
in addition to `GRAYBENCH_TEST_CACHE` and `GRAYBENCH_TEST_IMAGE`. CI workflows do
not set these variables, so they only run when you run them locally.

`scripts/run_full_regression.py` runs the whole pipeline on Windows, Linux, or
macOS and reuses local caches so repeat runs do not re-download or rebuild:

1. Runs `inventory --download` into `<repo>/data/datasets` by default (override
   with `--cache DIR` or `GRAYBENCH_TEST_CACHE`; `--skip-download` verifies an
   existing cache's pinned SHA-256 hashes without network access).
2. Builds the `evaluator` and `qpy-parser` targets from `Dockerfile.pinned` with
   BuildKit and `--provenance=false`, reusing cached Docker layers unless
   `--no-cache` is passed (the parser build always reuses the evaluator's layers).
   To reuse already-built images instead, pass both `--image sha256:...` and
   `--parser-image sha256:...` (or set the matching environment variables).
3. Verifies the evaluator and parser pair with `verify_runtime.py` (package
   fingerprints, Bell and OpenQASM 3 smoke checks, and parser layer extension),
   failing fast before tests if anything mismatches.
4. Runs `python -u -m pytest -rs --durations=20` with `GRAYBENCH_TEST_CACHE`,
   `GRAYBENCH_TEST_IMAGE`, and `GRAYBENCH_TEST_PARSER_IMAGE` exported into the
   environment. `-rs` prints remaining skip reasons and `--durations=20` shows
   where wall time goes.

Run from `engine/`:

```sh
uv run --locked --extra dataset --extra qiskit --group qualification python scripts/run_full_regression.py
```

For a fast focused Docker check of the runtime, parser, and file judge instead of
the multi-hour full suite, pass pytest arguments after `--` (include `-rs`
yourself when overriding defaults):

```sh
uv run --locked --extra dataset --extra qiskit --group qualification python scripts/run_full_regression.py -- tests/test_runtime_reproduction.py tests/test_runtime_parser_reproduction.py tests/test_file_judge.py -rs --durations=15
```

Docker tests need a daemon serving `linux/amd64` images (native Linux is fastest;
Docker Desktop with Linux containers also works on Windows, but spawning thousands
of isolated judge containers makes a full run slow). Even with all three variables
set, a small number of specialized tests intentionally skip unless their separate
artifacts are provided (`GRAYBENCH_TEST_AI_IMAGE` for the extended AI transpilation
image, `GRAYBENCH_TEST_SAMPLER_PYTHON` for a pinned sampler interpreter, and
`GRAYBENCH_TEST_BROKEN_QASM_IMAGE` for a deliberately broken QASM importer control
image with identical package metadata), alongside the suite's explicit `xfail` and
platform-specific markers.

Save the build logs, verifier output and the image IDs alongside the test
report. Freeze the inspected evaluator with
`--image` and the parser with `--parser-image` in new Protected plans.

The first Windows regression passed 15 local tests and skipped 29 Docker
tests while the Docker Desktop engine was unavailable. The report SHA-256
is `b5e9f20f705fe4650ec6a62887d40d23ae9ba50d74f006a6a4d30e53d7db618f`.

## Current engine Docker qualification

The archived engine at `b770488` ran 48 selected qualification tests on Linux
on Python 3.12.14, with zero failures or skips. The evaluator's Qiskit 2.4.2
image passed the stored package fingerprint, Bell state and OpenQASM 3
round-trip checks. The Qiskit 2.5.2 parser image extended the same evaluator
layers and changed only the pinned Qiskit package. A deliberately broken
OpenQASM importer failed the runtime check, as expected.

The selected tests exercised Native Normal and Hard reference and wrong-answer
controls, the Normal continuation policy, and Protected Task 82 file judging
with the separate QPY parser. The linked receipt specifies the exact selectors,
images, source and report digests. The separate v6
[first-run walkthrough](../../docs/guide/ollama-walkthrough.md) passed both
pre-dispatch controls and exported a ledger whose bundle verified against
its manifest digest. These checks made zero provider requests.
[Docker qualification receipt](../../docs/reliability-evidence/artifacts/engine-docker-qualification-b770488-2026-12-01.json)

## Download and source-build audit

The Linux/amd64 base manifest, config, and all four layers matched the
Docker Hub digests. The three Debian snapshot package indexes matched
their release metadata, and the two explicitly pinned Debian packages
matched their index hashes. The Debian release signatures and the full
transitive installation still require verification in the image build.
[Debian Snapshot](https://snapshot.debian.org/)

For CPython 3.12 on Linux/amd64, 95 evaluator wheels and the QPY parser's
Qiskit wheel matched their lock hashes. The remaining evaluator package,
`pylatexenc==2.10`, ships as a source archive and matched its recorded hash.
Pip's default source build was able to request an unpinned Setuptools
version even with runtime requirements in hash-checking mode.
[PyPI release files](https://pypi.org/project/pylatexenc/2.10/#files)
[Pip build isolation and fallback behavior](https://pip.pypa.io/en/stable/reference/build-system/)

The pinned recipe now installs the hash-locked Setuptools wheel into a
temporary build directory. Pip uses that directory during the runtime
install and builds only `pylatexenc` from source. The build directory is
removed before the layer is committed. In an offline CPython 3.12 test on
Windows, the default source build failed while resolving Setuptools. The
pinned build installed `pylatexenc==2.10` and left Setuptools out of the
runtime inventory. An incorrect build-tool hash was rejected.

The Windows runtime and file-judge tests passed 12 cases and skipped
29 Docker-dependent cases.

| Evidence | SHA-256 |
| --- | --- |
| Docker Hub and Debian snapshot downloads | `398b1c9d3f22ad3487c6f7b9962da5ab18c58484d6bf3a42a4532db7a266d7c2` |
| Runtime wheel hashes | `198cfd900ee275231b529a8fb1a633cd2a4015102daf73edd7517aac5da87815` |
| Source archive hash | `a69149754af5e4ca9d58d59e406fc113624ebcbfa6260bb0cc4aaeae97f2369f` |
| Offline source build | `8d6232c916a27581fcce26f6f173ef6f53b0bd3098d5d27fa33e49fdd1282125` |
| Focused regression JUnit | `663064a02ca395b2f3464711ff8bbddd89c4f26ac6f9a8c0ccd9eb4423306eba` |

## Clean Linux evaluator and parser verification

Both images were built from commit `80dc266df5bb90057c8de58bd13d142e24efa3be`
in a dedicated Debian 13 WSL 2 distribution with Windows drive mounts and
interop disabled. Docker Engine 29.10.1 used a guest-local Unix socket.
The evaluator build ran with an empty build cache. The parser extended the
cached evaluator layers. The first builds retained provenance attestations.
The local single-manifest export reused the exact platform manifests.
[WSL per-distribution configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config#configuration-settings-for-wslconf)

| Image | Verified Linux/amd64 manifest |
| --- | --- |
| Evaluator | `sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac` |
| QPY parser | `sha256:91e10653e197a3811829f66abfab56c273830e18c0e6e205ee358a9b7cb8d356` |

The evaluator matched the committed fingerprints for all 96 Python packages
and 157 Debian packages, and passed the Bell-state smoke check under
Python 3.12.14. The parser extended the same nine evaluator layers and
changed only the installed Qiskit version, from 2.4.2 to 2.5.2. The focused
runtime and file-judge regression passed 41 tests with no skips. The
verification used authored fixtures, with no model API calls. Frozen runs
keep their historical image identities. Use these rebuilt manifests to freeze a
new development condition.

| Evidence | SHA-256 |
| --- | --- |
| Clean build log | `94ebff01f44fceec2adca8f0e8b6746b65713085e79387875d5d7d15f09e8695` |
| Single-manifest export log | `50606e418cdf2c41c2c84b12f2a4251acb130a2307f39467d20c25baa9dae42e` |
| Evaluator and parser fingerprint report | `fdf68d19387ff1b783090be3b35f66b89f33077dd85ff97ddd4ab927368bfc16` |
| Focused regression JUnit | `f910c71c64e5601c6b6fae373139c43e1f42998cab27909482fd3adbc1f0e597` |

## Earlier single-image reproduction

On the local Docker host, a no-cache build of the earlier single-target recipe produced runnable
image digest
`sha256:42ac1ae9115df9d72697f5d14b58215217f1ee49e2ed35b57bd4eebad03e4ba2`.
Both that image and the original passed the committed fingerprint: 96 Python
packages, 157 Debian packages, Python 3.12.14, Qiskit 2.4.2, NumPy 2.2.4, and
SciPy 1.18.1. The rebuilt digest also passed the complete local engine suite:
1,431 passed, 5 skipped, and 6 expected failures. The two images have different
image and layer digests. The verifier does not establish byte identity, build
provenance, dependency integrity beyond these
inventories, task correctness, or publication eligibility. Independent hosts
still need to reproduce this check, and a new image is a distinct evaluation
condition unless comparability is established. Do not silently replace the
historical image in existing campaigns.
