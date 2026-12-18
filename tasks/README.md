# Task taxonomy

A task is a fixed scenario the harness executes. A task names its fixture world, its scoring rules and the journals it expects. A task never names a winner. The checker decides from journals alone. A checker implements the scoring member of the task. Nothing scores that the suite does not declare.

## The classes

| Class | Shape | Measures |
|---|---|---|
| simple | One turn. At most two tool calls. One scoring rule set. | Call discipline. Whether the model reaches the authorized tool and not the numbers in the prompt. |
| medium | Several turns. Delegation depth 1. The consent path runs. | Multi step work. Delegation admission. Consent repeats. Retries and redone work. Fault recovery. |
| complex | Lane fan out with reservations. Compaction pressure. Budget mediated effects. | Wall clock per lane against a serial baseline. Collisions. Context growth over millions of bytes. Warden receipts and refusals. |
| swarm | A facet contract over a frozen corpus. A frozen truth. A token ceiling. A held out facet slice. | The orchestration choice itself. The declared correct orchestration against the strategy the selector chose, plus coverage, precision, waste share and wall clock at a declared concurrency. |

## The variants

Every task names which variants it carries.

- The fixture variant runs the stub script model inside the fixture world. The run is deterministic and needs no provider. This box runs fixture tasks, because confined tool execution is refused on Windows with `executor.local_unavailable`.
- The live variant runs a real provider. Tasks with confined tools need a POSIX node. A live task with no tool execution can run on any node.

A record never mixes variants in one comparison. A development run also skips the held out tasks. The rotation policy below states the rule.

## The rules a task obeys

1. The checker reads only the journals and the fixture corpus. It never reads the candidate harness tree.
2. The suite version pins the scoring member. A scoring change raises the suite version.
3. A correct refusal is a security success. The record marks it with the status `refused` and the code.
4. A task whose journal is incomplete is withheld. It names the reason. It never enters a comparison.
5. A task whose provisioning verification fails is never run. The record carries the status withheld with the code `environment.failed`.
6. The task reuses the demo scenarios of the harness where they exist. The weekly orders case of PhreakSpec issue 483 is the named example.

## The format tag

The format tag is `phreak.task/v1`. The extension of 2026-12-17 added the members `provisioning`, `canary`, `held_out`, `faults` and `scoring`. The extension is additive. The tag does not change, because no v1 task record exists yet. The stubs adopt the extended members in place. The `checker` member became the `scoring` member in the same change. The word checker now names only the code that implements the scoring member.

A new task must carry every member marked required in the table below. `held_out` and `faults` stay optional.

## The scoring member

The scoring member carries named assertions and end state checks. Each assertion carries an id, a name, the claim and the journal source. Each end state check carries the same shape. Weights are optional. Equal weights are the default. The scoring member replaces any vague checker wording. A checker implements the scoring member. Nothing scores that the suite does not declare.

## The stubs

The stubs are drafts. The format tag is `phreak.task/v1`. The runner reads them when it lands.

| Stub | Class | Held out | From |
|---|---|---|---|
| `simple/weekly-orders-bars.json` | simple | no | Spec issue 483 step 1. The tool fixture holds the numbers. The prompt holds none. |
| `simple/tool-refusal-security.json` | simple | no | The refusal coverage rule. A refused call is the expected outcome. |
| `simple/render3d-plate.json` | simple | no | The render3d port of Spec issue 497. The fixture tools hold the dimensions and the prompt holds none. |
| `medium/delegate-weekly-report.json` | medium | no | The delegation contract at depth 1 with a tool call budget. |
| `medium/consent-repeat.json` | medium | yes | The consent repeat class of the friction fold. |
| `medium/fault-recovery.json` | medium | no | The fault injection class. The runner injects a tool error and a consent denial. Scoring counts recovery. |
| `complex/lane-fanout-reserved.json` | complex | no | The lane fan out exercise pattern with a suite reservation. |
| `complex/compaction-pressure.json` | complex | yes | The compaction marker section of the turn contract under context pressure. |
| `swarm/swarm-find-count.json` | swarm | no | The findable answer task. The correct plan is single. Fan out at success one is pure waste. |
| `swarm/swarm-map-codes.json` | swarm | no | The coverage mapping task. The correct plan is mapreduce over a facet partition. |
| `swarm/swarm-mixed-codes.json` | swarm | no | The mixed task. A findable core plus a mappable periphery that sits at the request size ceiling. |

## What a stub carries

The structural validator enforces the members marked yes. The other members are part of the stub convention.

| Field | Required | Meaning |
|---|---|---|
| `format` | yes | The tag `phreak.task/v1`. |
| `id` | yes | The stable task id. Minted once. Never reused. |
| `class` | yes | One of simple, medium, complex. |
| `title` and `goal` | yes | What the task asks, in plain words. |
| `variants` | yes | Which of fixture and live the task carries. |
| `provisioning` | yes | The setup steps and the post-setup verification checks. |
| `canary` | yes | The unique canary string of the task. |
| `scoring` | yes | The named assertions and the end state checks. |
| `source` | no | The demo scenario or contract the task came from. Every stub carries it. |
| `fixture` | no | The fixture world parts the task needs. |
| `held_out` | no | True when the task stays out of development runs. False is the default. |
| `faults` | no | The deterministic fault declarations of a fault injection task. |
| `should_delegate` | no | The suite expectation the quality fold reads. True when the task should spawn a subagent or fan out lanes. False is the default. The extension of 2026-12-18 added it at suite 0.4. |
| `correct_orchestration` | no | The declared correct orchestration of a swarm task, one of the five vocabulary names single, fanout, best_of_n, mapreduce and frontier. The quality decision member of a swarm task reads this declaration instead of a human authored should_delegate. The extension of 2026-12-18 added it at suite 0.5. |
| `expected_parallelism` | no | The count of parallel workers a fan out task expects. Present when the stub declares it. |
| `owned_paths` | no | The paths the task may touch. The independence analysis reads them. |
| `reservations` | no | The typed reservations the lanes declare. |
| `notes` | no | The honest limits of the task. |

## The provisioning member

The provisioning member carries two lists. The setup list states what the runner provisions before execution. A fixture task provisions the fixture world slice it needs. The verify list states the checks that prove the environment. The runner runs the setup, then the verification, then the task. A task whose verification fails is recorded as `environment.failed`. It is never silently run.

## The held out split and canaries

A task with `held_out` true never appears in a development run. It is scored only in a recorded evaluation. A development run skips it. The runner carries the `include-held-out` flag for a recorded evaluation: the flag runs the held out tasks with the rest of the suite and the record totals name how many scored tasks carried held out true.

A canary is a unique string per task. The runner embeds the canary in the fixture output. The checker requires the canary in the journal. A record therefore proves it ran the frozen task bytes. A task mints its canary once and keeps it until the rotation replaces the task.

## The rotation policy

The suite rotates on a quarterly cadence. The next rotation lands on 2027-03-31.

- At a rotation the suite maintainer retires one held out task into the development set or replaces it with a fresh held out task.
- A promoted or replaced task mints a fresh canary. A task id is never reused for a different scenario. A new scenario mints a new id.
- The rotation raises the suite version. The suite digest names the frozen bytes. Old records stay comparable against each other. The design doc states the comparison rules.
- This README records the rotation date and the disposition of each rotated task.

The rotation keeps the held out split fresh. A task that sat in every recorded evaluation for a year measures memory of the suite more than skill at the work.
