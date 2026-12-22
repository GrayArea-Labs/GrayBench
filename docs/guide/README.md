# Engine guide

These pages document the GrayBench engine in `engine/`. Run every command from
`engine/` after the locked install.

| Page | Covers |
| :--- | :--- |
| [Install and check the engine](install.md) | Locked install, `doctor --check`, dataset inventory and installed-engine verification records. |
| [Run an experiment](run-an-experiment.md) | `graybench run`, `status` and `images`, with the experiment file keys. |
| [One-task Ollama run](ollama-walkthrough.md) | The low-level commands for one Native task on a local model. |
| [Run a provider batch](provider-batch.md) | OpenAI, Gemini and Claude batch jobs, recovery and matched batch comparisons. |
| [Providers and transport](providers.md) | Adapters, credentials, request and response evidence, and streamed responses. |
| [Plan and run campaigns](campaigns.md) | `campaign-plan`, extraction policies, `campaign-run`, abandonment and capability probes. |
| [Native track](native-track.md) | `native-plan`, answer formats, exception and namespace policies, reference scans. |
| [Protected track](protected-track.md) | `protected-plan`, value contracts, output limits and the QPY parser image. |
| [Oracle review and task admission](oracle-review.md) | Authored controls, admission inventories, signed reviews and remaining admission work. |
| [Reports, comparisons and bundles](reports-and-bundles.md) | `summary`, `compare`, `response-audit`, `report`, ledger bundles, signing and metrics. |
| [Reference and regression checks](regression.md) | Reference scans, pytest, the full regression runner and historical scan results. |

The Qiskit HumanEval task conditions and execution conditions are in
[QHE conditions](../benchmarks/qhe/conditions.md). Evidence for each claim is in
[reliability evidence](../reliability-evidence/).
