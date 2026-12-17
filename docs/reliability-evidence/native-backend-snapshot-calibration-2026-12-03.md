# Offline backend snapshot calibration for Qiskit HumanEval Tasks 97 and 98

December 3, 2026. The upstream tests for Tasks 97 and 98 select a backend through
`QiskitRuntimeService`. Both candidate functions take the resulting backend
object as an argument. This diagnostic supplied versioned backend data to test
the same function contracts offline. [External-service exclusion audit](native-external-service-diagnostic-2026-12-03.md)

Each snapshot was tested through two SDK objects. One was the Qiskit Runtime
fake backend shipped with the snapshot. The other was an `IBMBackend` using
the same configuration and a fixture client that serves only the saved
properties for that backend. The host read the expected edges and
minimum readout error directly from the pinned JSON assets.
[Qiskit Runtime 0.45 fake backends](https://quantum.cloud.ibm.com/docs/en/api/qiskit-ibm-runtime/0.45/fake-provider) ·
[IBMBackend API](https://quantum.cloud.ibm.com/docs/en/api/qiskit-ibm-runtime/0.45/ibm-backend)

| Snapshot | Qubits | Directed edges | Minimum readout error (rounded) |
| --- | ---: | ---: | ---: |
| Kyoto | 127 | 144 | 0.0043 |
| Manila | 5 | 8 | 0.0144 |

| Task | Checked return value | Accepted controls | Rejected controls |
| --- | --- | ---: | ---: |
| 97 | Ordered coupling edges as a `CouplingMap` for the fake backend and as a list for `IBMBackend` | 16 | 16 |
| 98 | The minimum readout error as a number | 16 | 16 |

All 64 cases matched expectations across Normal and Hard. Each task used the
canonical solution, one alternate correct implementation, and two deliberate
failures. The Task 97 failures omitted an edge or returned the wrong
container type. The Task 98 failures returned the maximum error or the
qubit index. Each case ran in a fresh, network-disabled container with
Qiskit 2.4.2 and Qiskit Runtime 0.45.0. The audit made zero model requests
and submitted zero quantum jobs.

These results support a separately qualified snapshot condition for the two
function contracts. Live backend selection and the full upstream test remain
outside this diagnostic. The 143-task offline cohorts and their scores
retain their original rosters and evaluators.

## Reproduce

Run from `engine` on a Docker host with the exact evaluator image in the
[receipt](artifacts/native-backend-snapshot-calibration-2026-12-03.json).
Set `CACHE` to the pinned Qiskit HumanEval dataset cache and `OUTPUT` to a new
directory inside an existing parent directory.

```sh
uv run --locked --extra dataset --group qualification --no-editable \
  python -IB ../docs/reliability-evidence/audit-backend-snapshots.py "$CACHE" "$OUTPUT"
```

The driver writes the case plan, individual observations, and digest receipt.
Linux ran the containers from a locked installation at
`79f63b791df8a7dbf8cbb2a812d634c788cc98b8` with the audit driver added.
Windows rechecked all 64 observations against the exact plan and driver
digests. [Audit driver](audit-backend-snapshots.py)
