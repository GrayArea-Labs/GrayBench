# Protected circuit drawing and QASM conversion

The protected recipes bind to the exact pinned normal and hard records.
Native reproduction uses the original task prompts and tests.

| Task | Recipe | Checked behavior |
| --- | --- | --- |
| 3 | `qhe3-ghz-raster-graph-v1` | Three-qubit GHZ coherence, all three terminal measurements, the drawing flag, and the actual RGBA buffer |
| 81 | `qhe81-qasm2-bell-conversion-graph-v1` | Bounded OpenQASM 2 text that prepares phi-plus, and faithful conversion of that text and varied supplied programs |

The GHZ condition checks the default call and both explicit drawing
values. The true branch returns a circuit and a plain NumPy raster.
The judge reconstructs the circuit from intrinsic operations and uses the
same published Qiskit and Matplotlib settings to render it independently.
The numeric comparison includes every RGBA pixel. Graph transport
carries the raster and circuit values. A live Matplotlib Figure stays in
its own process. [Prior Task 3 audit](task3-26-review.md) · [Qiskit circuit drawing](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.QuantumCircuit) · [Matplotlib Agg buffer](https://matplotlib.org/3.10.0/api/backend_agg_api.html)

The QASM condition accepts a documented small two-qubit subset with the
strict Qiskit built-in `qelib1.inc`, built-in gates, barriers, and
ordinary numerical expressions. The judge preflights input size,
declarations, and the include policy, then parses the exact submitted
text in memory with an empty external include search path. It checks
the generated Bell state and compares each conversion with its trusted
parse. Cases include different register layouts, broadcast operations,
and non-Bell circuits. Comparisons keep ordered operations, register
names and bit order, operands, parameters, and complete gate matrices.
The judge freezes reference values before exposing the conversion
inputs, including private copies of the expected matrices.
[Qiskit 2.4 OpenQASM 2 parser](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qasm2)

The revised contracts assess the produced data and circuit behavior.
The QASM check can accept any implementation that preserves the declared
conversion semantics. Pixel equality is specific to the declared
renderer and configuration. Isolated deployment and independent
admission remain separate release gates.

## Offline verification

Separate local production candidate and judge workers accepted eight
correct controls and rejected 18 wrong controls. These included a blank
raster, a drawing of a different circuit, a partial measurement, and
a converter that returned a gate with the right name and wrong matrix.
The pinned native tests in both suites accepted a blank Figure and a
partially measured GHZ circuit. Both pinned QASM tests accepted a Bell
circuit written directly in Python with no QASM source.

The focused regression passed 84 tests with 26 Docker-dependent skips.
Worker controls used Python 3.12.14, Qiskit 2.4.2, and Matplotlib 3.10.1.
The largest cumulative outputs were 1,758,932 bytes for the candidate
and 6,111 bytes for the judge. Docker sandbox execution remains unverified.

The v4 roster bound 83 of 143 offline tasks per suite, with 60 pending, zero
invalid conditions, and eight external tasks per full suite. The 166-slot
development plan passed ledger verification before generation. All 162
earlier provider request paths and bodies matched their prior values.
These checks made zero model requests.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `26c7a697d27255c65c3073acdd0b8b4b4a85f950bdf2cf4800c00f8d200073a2`
- Worker control plan SHA-256 `eef160ac14a48fd216824ac323657fcfe2f6585995c2254677c8b06314620adf`
- Worker control report SHA-256 `0a622d8af2e7f0f7dacba947f609381effce664c940c46a3ddd5e21f38fd6de5`
- Normal roster SHA-256 `060d90e3b5b7da3c09f3e85526677f784c7cb635ba2d782421cf77743e3701ff`
- Hard roster SHA-256 `8bf16a07cbac95b533b7a1db0e24f3808c3275646c179b45e9d041694c1f1c20`

## Reviewing archived return failures

The GHZ drawing contract requires the raster to be a NumPy array. Matplotlib
3.10.1 exposes the renderer buffer as a `memoryview`. The trusted judge can
record an unsupported wire value when a candidate returns that view directly
from the `drawing=True` call. The return type alone settles this rubric item.
[Matplotlib buffer documentation](https://matplotlib.org/3.10.1/api/backend_agg_api.html#matplotlib.backends.backend_agg.FigureCanvasAgg.buffer_rgba)

The streamed export can produce a development score with an explicit contract
review after all responses, judgments, and reference controls are verified.
It checks the frozen GHZ contract and the trusted transcript for this exact
return-type failure. The Bernstein–Vazirani sampling contract requires a
two-item list on a valid independent call with a `PrimitiveResult`. The
review also checks the trusted exception-encoding record for that exact
call, which records that the candidate raised before returning the list.

The per-task record retains the archived `unsupported` outcome, its evidence
digest, and the reviewed verdict.

For Hard task 125, the gate contract specifies the Qiskit type and its
mathematical action. The graph codec rejected a returned gate with an
additional attribute outside that contract. The saved response passed all
18 cases when replayed with the existing isolated value codec. The exact
positive and negative reference completions reproduced their expected
verdicts in that replay. The review checks the frozen test, evaluator image,
response, and extracted code against the original run before using the
replay verdict. No additional generation was requested. The evidence
archive includes the original verdict and the separate replay record.
