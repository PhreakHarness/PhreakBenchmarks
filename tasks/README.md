# Task taxonomy

A task is a fixed scenario the harness executes. A task names its fixture world, its deterministic checker and the journals it expects. A task never names a winner. The checker decides from journals alone.

## The classes

| Class | Shape | Measures |
|---|---|---|
| simple | One turn. At most two tool calls. One checker rule set. | Call discipline. Whether the model reaches the authorized tool and not the numbers in the prompt. |
| medium | Several turns. Delegation depth 1. The consent path runs. | Multi step work. Delegation admission. Consent repeats. Retries and redone work. |
| complex | Lane fan out with reservations. Compaction pressure. Budget mediated effects. | Wall clock per lane against a serial baseline. Collisions. Context growth over millions of bytes. Warden receipts and refusals. |

## The variants

Every task names which variants it carries.

- The fixture variant runs the stub script model inside the fixture world. The run is deterministic and needs no provider. This box runs fixture tasks, because confined tool execution is refused on Windows with `executor.local_unavailable`.
- The live variant runs a real provider. Tasks with confined tools need a POSIX node. A live task with no tool execution can run on any node.

A record never mixes variants in one comparison.

## The rules a task obeys

1. The checker reads only the journals and the fixture corpus. It never reads the candidate harness tree.
2. The suite version pins the checker. A checker change raises the suite version.
3. A correct refusal is a security success. The record marks it with the status `refused` and the code.
4. A task whose journal is incomplete is withheld. It names the reason. It never enters a comparison.
5. The task reuses the demo scenarios of the harness where they exist. The weekly orders case of PhreakSpec issue 483 is the named example.

## The stubs

The stubs are drafts. The format tag is `phreak.task/v1`. The runner reads them when it lands.

| Stub | Class | From |
|---|---|---|
| `simple/weekly-orders-bars.json` | simple | Spec issue 483 step 1. The tool fixture holds the numbers. The prompt holds none. |
| `simple/tool-refusal-security.json` | simple | The refusal coverage rule. A refused call is the expected outcome. |
| `medium/delegate-weekly-report.json` | medium | The delegation contract at depth 1 with a tool call budget. |
| `medium/consent-repeat.json` | medium | The consent repeat class of the friction fold. |
| `complex/lane-fanout-reserved.json` | complex | The lane fan out exercise pattern with a suite reservation. |
| `complex/compaction-pressure.json` | complex | The compaction marker section of the turn contract under context pressure. |

## What a stub carries

| Field | Meaning |
|---|---|
| `format` | The tag `phreak.task/v1`. |
| `id` | The stable task id. Minted once. Never reused. |
| `class` | One of simple, medium, complex. |
| `title` and `goal` | What the task asks, in plain words. |
| `source` | The demo scenario or contract the task came from. |
| `fixture` | The fixture world parts the task needs. |
| `variants` | Which of fixture and live the task carries. |
| `checker` | The deterministic rules and the expected values. |
| `owned_paths` | The paths the task may touch. The independence analysis reads them. |
| `reservations` | The typed reservations the lanes declare. |
| `notes` | The honest limits of the task. |
