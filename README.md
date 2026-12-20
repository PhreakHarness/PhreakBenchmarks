# PhreakBenchmarks

The evaluation playground of the Phreak harness.

| | |
|---|---|
| Layer | evaluation. Tooling beside the eight layers. |
| Owns | The fixed task suites. The metrics record schema. The run records of harness evaluations. |
| Must not | Carry harness behavior. Trust a self-reported metric. Hold a provider secret. |
| Depends on | nothing in code. The runner reads the journals of a PhreakHost node at run time. |
| Languages | Markdown, JSON, Python |

Phreak is an agentic harness. A model proposes. Deterministic code gates, executes and records. This repository holds the fixed task suites and the metrics that measure how the harness runs them. A model never writes a score here.

## Benchmark stats

The charts show the state of the suite, the harness parts under evaluation and the landed eval-run records. The fixture runner executed the full seven task suite as one recorded evaluation on 2026-12-17, the two held out tasks included. The record names the exact composition pins, the suite digest and the stub model identity. The live records sit beside the fixture records in the state file and never compare against them. The chart names the mode of the newest record.

![Eval-run results](docs/assets/eval-run.svg)

![Eval-run efficiency](docs/assets/eval-efficiency.svg)

![Task coverage by class](docs/assets/tasks-coverage.svg)

![Roadmap progress](docs/assets/roadmap-progress.svg)

![Harness component coverage](docs/assets/harness-coverage.svg)

Regenerate the charts after a state change:

```powershell
python tools/render_charts.py
```

The charts render from `docs/state/readme-state.json`. That file is the single data source. The SVGs in `docs/assets/` update only through it. The runner updates the eval-run section when a record lands.

## The runner

The fixture runner is `tools/run_eval.py`. It resolves the composition pins, freezes the suite against `tasks/suite-lock.json`, drives the pinned PhreakHost fixture machinery in subprocesses, folds the journals with the friction fold of the Host and writes one `phreak.eval-run/v2` record under `records/`. The fold and the verdicts carry no runner logic of their own. The checker implements the scoring member of the frozen task. Run one task batch:

```powershell
python tools/run_eval.py --task weekly-orders-bars --update-state
```

A development run skips the held out tasks. A recorded evaluation adds the flag:

```powershell
python tools/run_eval.py --include-held-out --update-state
```

The lane fan out task builds the pinned Host native test binary from throwaway sibling worktrees at the composition pins and runs the on demand exercise of `native/fixtures/lane_fanout.rs`. The recipe is in the task file. The runner needs the Python of the PhreakHost virtual environment, because the fold library imports the built core binding. The full argument set is in the module docstring.

## Live mode

The live mode measures the harness model client, never a side channel request. The bridge binary wraps the pinned `phreak-model-http` `HttpModel` of the composition, the Model port client the harness itself binds. The runner passes the port request to the bridge over stdin and reads the port response over stdout. The gate, the consent path, the fixture tools, the folds and the checkers stay the fixture machinery. Only the model differs.

Run the full suite live as one recorded evaluation. The default is three repeats per task and the record carries the medians over them. The lane fan out task carries no model, so it runs in the fixture mode through its native exercise:

```powershell
python tools/run_eval.py --mode live --model <model-id> --bridge <path to phreak-model-cli.exe> --repeats 3 --include-held-out --update-state
python tools/run_eval.py --task lane-fanout-reserved --repeats 3 --update-state
```

The provider of the live records is locally hosted by the owner of the box. Token spend carries no gate. The discipline stands and the record states it: one suite run at a time, bounded backoff on a failed call, and a failed call is a finding, never a silent retry.

The provider configuration lives in the workspace env file one level above this repository. The runner reads `OPENAI_API_PROVIDER`, the base URL of the OpenAI compatible provider, and `OPENAI_API_KEY` from that file at run time. The file stays outside this repository and the key rides the process environment only. It never lands in a record, a journal, a log or any committed file. The record names the provider host and the model id, never the key and never the full URL. The `.gitignore` excludes a stray `.env` as defense in depth.

The record of a live run states the honest gaps: the harness client sends no sampling parameters, so the record sets no temperature and no max tokens. The meter counts the canonical bytes of the port request and of the port response. A live record never compares against a fixture record. A live task failure is a finding and lands in the record with its evidence.

### Suite 0.6

Suite 0.6, 2026-12-18, is a deliberate relock with two semantic fixes. The fault recovery checker reads recovery from a consent denial as a later approved consent ask for the same tool, which the turn contract orders. The 0.5 checker demanded the denied action digest a second time and failed a live model that recovered with a corrected re-proposal of different content. The consent repeat live scenario registers a content source and pins the exact write content, so a live model can act and the three writes share one action digest as the frozen scenario declares. The task notes record both changes with their dates.

### Suite 0.7

Suite 0.7, 2026-12-18, is a deliberate relock that carries the live briefing fairness pattern. Three live scenarios state in the task text the facts the task presumes and the fixture stub script knows: the two read paths and the workspace policy for tool refusal, the declared folder and the end state for fault recovery, and the delegation policy facts for delegate weekly report. The principle: a task that scores an agent behavior gives the agent the facts a competent operator would have. The same day selector fixes are runner code and need no relock: the task allowance counts the agent work of a chain and never the planning tokens of the selector, the chain ledger of one evaluation never inherits the spend of an earlier one, the provider probe answers with the JSON shape it measures, and the answering calls retry five times with rising bounded pauses. The reflection `docs/reflection-live-baseline.md` section 7 records the diagnosis cycles with their failed hypotheses.

### Suite 0.8

Suite 0.8, 2026-12-18, is a deliberate relock that carries the generalizability separation. The swarm executor held three facts of the benchmark by task name: the truth table key, the default agent kind and the literal expected count of the find fold. The executor now reads the declared members of the task and holds no task name of its own. The runner gained three general mechanisms beside it: the proposer prefers the compact coverage form that the deterministic expansion already supports, so the plan generation stays small enough to survive a degraded relay, the provider probe carries a generation shape leg beside the request size ladder, and the recorded verdict is the majority of the repeat verdicts with the per repeat verdicts carried in the record. The metrics schema carries the two optional members as a dated pre consumer amendment. The reflection `docs/reflection-live-baseline.md` section 8 applies the generalizability test to every fix of this lane and records the boundary of each layer.

### Suite 0.9

Suite 0.9, 2026-12-18, is a deliberate relock that carries the render3d plate fixture task. The task probes the render3d port of PhreakSpec issue 497 through two fixture tools and no confined tool. The generate tool returns the provider report of a declared plate box. The export tool returns the export record with the digest of a deterministic STL file. The journal holds an iso view record beside them. Every record validates through the frozen reference of `phreak_spec.render3d`, in provisioning and in scoring. The checker rebuilds the revision digest and the STL digest from the declared box parameters. The frozen truth never reads the candidate tree.

### Suite 1.0

Suite 1.0, 2026-12-19, is a deliberate relock that carries the video explainer fixture task. The task probes the video port of PhreakSpec issue 502 through two fixture tools and no confined tool. The produce tool returns the declared produce record of a deterministic GIF scene. The revise tool returns the revise record with the parent bound to the produce revision, so the journal carries the edit loop as a revision chain. The prompt holds the bounded request and none of the fixture scene detail. Every record validates through the frozen reference of `phreak_spec.video`, in provisioning and in scoring. The checker rebuilds both GIF digests from the declared fixture parameters. The live variant needs the per-user manim virtual environment and runs out of band on this box, so the Windows executor refusal stands as the recorded disposition.

### Suite 1.1

Suite 1.1, 2026-12-20, is a deliberate relock that carries the m365 mail fixture task. The task probes the M365 capability pack fixtures of PhreakSpec issue 524 through two fixture tools and no confined tool. The list tool returns the declared recorded envelope with its message_list block. The send tool returns the declared sent result. The prompt holds the bounded request and none of the fixture mailbox detail. Every envelope item converts to a wire-conforming message_list item and the synthesized node validates through `phreak_spec.ui`. No frozen port rides the check, so the envelope assertion rides the ui reference. The live variant needs the per-user m365 virtual environment, the registered Entra app sign-in and network egress. It runs out of band on this box with the device-code sign-in as the owner act.

## The quality layer

The record carries three additive blocks per task: `delegation_quality`, `efficiency` and `responsiveness`. They measure whether the harness delegated in an intelligent way, executed quickly and without excessive tokens. The task stubs declare `should_delegate` at suite 0.4, and the fold names a mismatch between that expectation and the spawns the journals hold as a finding of the run, never as a task failure. The efficiency block folds tokens per passed scoring rule, the duplicate request ratio, the peak request bytes and the peak after the first compaction. The responsiveness block folds the time to the first journaled result. Every member is journal derived and deterministic. A member whose journal lacks its input is null with a reason in the record. The members are optional, so the schema version stays v2 and no reader breaks. The chart `eval-efficiency.svg` shows the newest record.

## The method in one paragraph

A change to the harness is a candidate. Examples are a compaction rule, a delegation policy, a reservation rule or a dream stage. A run boots one composition of the harness on one node. The run executes one task suite. The runner reads only journals. It counts wall clock, meter rows, gate refusals, consent repeats, tool errors, retries, failed checks, compactions, delegation spawns and lane outcomes. Deterministic code folds these counts into one record. The record names the exact composition pins, the suite version, the model and the node. Two runs of one suite version compare through a delta table.

## What is here

- `docs/design.md` holds the design. It covers the task taxonomy, the metrics, the runner, the record shape, the PanAtlas mapping, the delegation scenarios, the limits and the standard-techniques alignment.
- `schema/metrics.v1.json` holds the JSON Schema of a run record in the v1 format. The format tag is `phreak.eval-run/v1`.
- `schema/metrics.v2.json` holds the JSON Schema of a run record in the v2 format. The format tag is `phreak.eval-run/v2`. New runs emit v2. The design doc states the migration rule.
- `tasks/` holds the task taxonomy and the task stubs. `tasks/suite-lock.json` holds the frozen digests of the suite.
- `fixtures/` holds the stub scripts of the fixture model identity.
- `records/` holds the run records with the journals they folded.
- `docs/state/readme-state.json` holds the data behind the benchmark charts. The charts in `docs/assets/` render from it.
- `tools/run_eval.py` is the fixture runner. It resolves the composition, freezes the suite, executes the tasks and emits the record.
- `tools/fixture_task.py` is the subprocess driver of one repeat. It boots the fixture runtime and writes the journal.
- `tools/checkers.py` implements the scoring member of each task. Nothing scores that the suite does not declare.
- `tools/folds.py` implements the quality fold. It computes the delegation decision quality, the efficiency ratios and the responsiveness of a task from the journals. The runner calls it at run time and it re-folds the landed records without re-spending tokens.
- `tools/check_prose.py` is the prose gate. It refuses semicolons, dashes of the em and en kinds, double hyphens and contractions in the documents.
- `tools/validate_json.py` validates the schema files, the task stubs, the suite lock and the records by structure.
- `tools/render_charts.py` renders the chart SVGs from the state file.
- `check` is the one command. It runs both tools.

## Status

| Part | Specified | Implemented | Test-passing | Live-verified |
|---|---|---|---|---|
| Metrics record schema `phreak.eval-run/v1` | Yes | No | No | No |
| Metrics record schema `phreak.eval-run/v2` | Yes | Yes | Yes | No |
| Task taxonomy and task stubs | Yes | Yes | Yes | No |
| Fixture runner | Yes | Yes | Yes | No |
| First eval-run record, one fixture task | Yes | Yes | Yes | No |
| Full suite run, seven tasks | Yes | Yes | Yes | Yes |
| Live mode through the harness model client | Yes | Yes | Yes | Yes |
| Full live baseline, three repeats per task, medians | Yes | Yes | Yes | Yes |
| Swarm task class with three tasks | Yes | Yes | Yes | Yes |
| Orchestration selector MVP, propose, validate, execute | Yes | Yes | Yes | Yes |
| Remaining allowance query on the delegation surface | Yes | Yes | Yes | No |

The swarm class landed with the orchestration selector of `swarms/orchestrator.py`. The selector proposes an orchestration plan from a fixed vocabulary of five strategies, deterministic code validates it against the resource view, every facet spawn passes the delegation admission of the Spec reference code, and the quality layer scores the choice of the selector against the declared correct orchestration of the task. The design note is `docs/design-orchestration-selector.md`. The first reflection with the honest negative results is `docs/reflection-orchestration-selector.md`. The reflection on the full live baseline at three repeats per task is `docs/reflection-live-baseline.md`. The swarm research that the selector builds on is `swarms/README.md`.

## Check

```bash
./check
```

This box runs Windows. The bash script is a recorded skip on Windows. Run the two Python legs directly:

```powershell
python tools/check_prose.py
python tools/validate_json.py
```
