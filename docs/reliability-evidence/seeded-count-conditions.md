# Protected seeded count experiments

These six recipes bind the exact normal and hard task records. The native
track runs the original sampler code and checks.

| Task | Preparation verified before sampling | Runtime and shots |
| --- | --- | --- |
| 1 | Phi-plus Bell state | Ideal Aer, level 1, 1000 |
| 15 | Phi-plus Bell state | Aer with the packaged FakeBelemV2 snapshot, level 1, 1000 |
| 31 | Phi-plus Bell state | Ideal Aer, level 0, 1024 |
| 33 | Complete operators of the depth-two circuits for seeds 0 and 1 | Ideal Aer, level 0, 1024 per circuit |
| 40 | Requested three-qubit complex state, including relative phases | Ideal Aer, level 0, 1024 per circuit |
| 96 | Phi-plus Bell state | FakeKyoto through Runtime local mode, level 1, 1024 |

The judge verifies finite unitary gates or the allowed pure initialization,
reconstructs the validated operations, and adds same-index measurements.
It compiles locally with seed 42 and takes the declared shot count with
simulator seed 42. The manifest binds the Qiskit, Aer, and Runtime versions
and the exact FakeBelem and FakeKyoto configuration and property files
used by the two noisy tasks. The noisy conditions deliberately record the
specific local backend mode because the two simulator paths can produce
different results for the same circuit and seed. [Device noise models](https://qiskit.github.io/qiskit-aer/tutorials/2_device_noise_simulation) · [IBM Quantum local mode](https://quantum.cloud.ibm.com/docs/en/ibm-quantum-compute/local-testing-mode)

The submitted function receives the actual Sampler result on a separate
call and returns its histogram. The first call checks conversion on a
judge-generated basis-state result with the same shape. Task 33 checks
two PUBs in order. Task 40 checks five requested vectors, including equal
probability distributions with different relative phases. The grader
forms its own histogram from ordered bitstrings before exposing the
result and accepts positive Python integers with exactly those counts.
[Qiskit 2.4 seeded circuit generator](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_random)

The trusted verdict retains ordered shots by batch and a digest of each
exchanged graph message. Replay verifies shot counts, bit widths, batch
order, calibration results and transcript identities. No arbitrary
frequency threshold can reject an otherwise valid finite sample.
[Original Bell count audit](bell-shot-diagnostics.md)

## Required return for Task 1

Each Task 1 call requires either a preparation circuit or a counts
dictionary. The earlier graph bridge classified some candidate exceptions
as unsupported when their class or metadata could not be represented.
The Protected Hard Qwen pilot stopped on that outcome after two answers
and recorded no pilot score.

New Task 1 plans in both suites explicitly require a returned value. An
ordinary exception raised by the candidate before it returns is recorded
as a candidate error. A value the bridge cannot represent remains
unsupported. The policy is bound in the judgment manifest. The tests
verified identical public prompts and prepared requests across both
conditions.

Nine paired diagnostics exercised the two rules on authored controls
and the saved Qwen answer. The authored passing and failing controls
kept their outcomes, and the saved exception became a candidate error.
A separate replay of the archived pilot verified both saved answers on
Linux and Windows. It recorded one pass and one candidate error, with
four unreturned slots and an empty pilot score. Seven focused Linux tests
passed. The replay made zero model requests.
[Verification receipt](artifacts/protected-task1-required-return-2026-12-07.json)

## Verification

The local runs used Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0 and
qiskit-ibm-runtime 0.45.0. The focused regression recorded 146 passes and
six Docker-dependent skips. The production worker and trusted judge
ran 48 authored controls over both suites in separate local processes.
They accepted 24 valid preparations and decoders and rejected 24 wrong
preparations or fixed histograms. All 140 exchanges matched their planned
outcomes and recorded transcript digests. The largest full transcript was
99,653 bytes. The runs made zero model API requests.

The original checks accepted their references and a fabricated aggregate
on each of the same twelve task records in the local comparison. The
unseeded original check on Task 96 was observed once per control and suite.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `d1576c1e30577a9f6e0a4dd9a903eb53e988179f7cc86755734feaf731cfd7bf` |
| Protected verdicts | `fdb462e275e421be2902a379194b6fac098cffcdfdf866bd6bfcf690ef7a0811` |
| Original verdicts | `fc5b35078f8123b8af59f761fcd34321075959d9408778b9363e7d92522ac799` |

The frozen development roster now includes 95 of 143 offline tasks per
suite. The ledger added 12 slots and all 178 existing provider requests
matched their prior request paths and bodies. Docker isolation and
independent review remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)
