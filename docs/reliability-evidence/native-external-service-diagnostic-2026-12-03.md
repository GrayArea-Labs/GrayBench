# Native external-service exclusion audit

December 3, 2026. The pinned evaluator replayed the canonical answers for all eight excluded task IDs in both Normal and Hard with networking disabled and no credentials mounted. Fourteen invocations stopped at IBM Quantum account lookup. Both Task 122 invocations stopped at a missing transpiler import. A second diagnostic image added qiskit-ibm-transpiler 0.11.0 and backoff 2.2.1 and reached a missing service credential on both Task 122 records. The audit used zero model requests and zero quantum jobs. [Verified engine checkout](https://github.com/greene80501/GrayBench/tree/56b18496600d79b58c91bd686b789e7e80e7b62b)

| Task ID | External behavior in the reference or test | Observed blocker in both suites |
| ---: | --- | --- |
| 43 | Pass manager uses a service-selected backend | IBM Runtime account required |
| 97 | Checker reads coupling data from a service-selected backend | IBM Runtime account required |
| 98 | Checker reads live backend readout error properties | IBM Runtime account required |
| 122 | Cloud AI transpilation targets ibm_brisbane | Missing transpiler module. Adding it reached the service credential check. |
| 129 | Reference and checker read backend RZ error properties | IBM Runtime account required |
| 133 | Reference queries account job history | IBM Runtime account required |
| 134 | Reference and checker enumerate accessible backends | IBM Runtime account required |
| 146 | Reference and checker select a backend for layout | IBM Runtime account required |

IBM retired **ibm_brisbane** on November 3, 2025. The two Task 122 references and tests call the cloud transpiler with that named target. A new account could clear the authentication check while the historical target still requires a compatibility study. Backend selection, calibration data, and job history are inputs to other excluded tasks and can vary by account and time. A reproducible supported condition would need versioned snapshots or explicit service conditions. [IBM retired QPU inventory](https://quantum.cloud.ibm.com/docs/en/ibm-quantum-platform/retired-qpus) · [IBM Runtime account and backend API](https://quantum.cloud.ibm.com/docs/en/api/qiskit-ibm-runtime/qiskit-runtime-service) · [IBM TranspilerService API](https://quantum.cloud.ibm.com/docs/en/api/qiskit-ibm-transpiler/transpiler-service-transpiler-service)

These are canonical-reference diagnostics. The standard development denominator is 143 offline tasks per suite. Linux and Windows both verified the recorded result chains. The machine-readable receipt records the exact task IDs, environment, and verified log digests.

[Machine-readable receipt](artifacts/native-external-service-diagnostic-2026-12-03.json)

A follow-up tested the function contracts for Tasks 97 and 98 on two pinned
backend snapshots using both SDK backend types. [Offline snapshot calibration](native-backend-snapshot-calibration-2026-12-03.md)
