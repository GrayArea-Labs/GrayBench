# Install and check the engine

Run from `engine/`:

```sh
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit python -m graybench.cli doctor
uv run --locked --extra dataset --extra qiskit python -m graybench.cli inventory ../data/datasets --download
uv run --locked --extra dataset --extra qiskit python -m graybench.cli --help
```

`doctor --check --cache ../data/datasets --model-spec MODEL.json` also checks
that Docker answers, that both pinned datasets match their SHA-256 pins, that
every image in the image lock is present, and that the model's `credential_env`
is set. It reports only whether the key is set, never its value, and exits 1
when a check fails.

`inventory` imports the pinned 151 normal and 151 hard records and emits review
cards. Loading records or passing their reference tests does not admit them for
publication. The offline cohort excludes eight explicit service-dependent
families per suite, leaving 143 tasks each. See the
[complete graph reference scan](../reliability-evidence/reference-scan-38db7fa.md).
`admission-inventory CACHE OUTPUT` writes a separate, content-addressed
protected-track review artifact with all 302 records pending. It keeps pinned
task ancestry, known findings, external-service status, and slots for revised
public contracts, positive and wrong-answer controls, and two independent
reviews. An empty structural checklist is not external verification;
`publication_eligible` remains false.


## Installed-engine verification

A fresh locked install on Python 3.12.14 downloaded and verified all 302 pinned
records and created four 143-task development ledgers. Each ledger verified
with 286 frozen controls and zero attempts, responses, judgments, or control
receipts. Docker preflight stopped before control execution. The local
verification report SHA-256 is
`61c6e8c99aa4aaa9028c9893e00a2d31038d7c71b041df79df3c70223dfa5e80`.

A separate non-editable install of the newer engine at `98b88b9` used
the locked dependencies on Python 3.12.14 with Qiskit 2.4.2. The installed
Linux command reproduced 114 archived verdicts and ran eight fresh
sandbox controls, one accepted and one rejected in each track and suite.
It made zero model requests. Windows imported the same installed package
successfully. Application Control stopped the generated unsigned
`graybench.exe` launcher with error 4551 on that machine.
[Installed-engine verification](../reliability-evidence/artifacts/clean-installed-engine-98b88b9-2026-12-01.json)

The engine at `6b7e3c3` was built as a wheel from the Git archive and installed
with locked dependencies in fresh Linux and Windows environments. On both,
`python -I -m graybench.cli` verified eight new sandbox verdicts, one accepted
and one rejected in each track and suite. Linux ran the sandbox controls.
Both installations also verified the sealed evidence for 572 Native controls.
The current wheel rejected the four historical external-answer bundles because
their engine or adapter identities differed. Those bundles retain the
verification bound to their original release. The checks made zero model
requests.
[Current installed-engine verification](../reliability-evidence/artifacts/clean-installed-engine-1328ce-2026-12-02.json)
