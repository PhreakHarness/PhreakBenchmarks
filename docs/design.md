# The PhreakBenchmarks design

Status: design. No runner exists yet. This document states the method, the task taxonomy, the metrics, the runner shape, the record and the limits.

## 1. Purpose

The harness changes. Compaction rules, delegation policies, reservation rules, dream stages and gate behavior all move. Each change should answer one question with numbers. What did the change do to real work?

This repository is the playground for that answer. A fixed task suite runs on a candidate harness. Deterministic code folds the journals into one metrics record. A second run of the same suite on a different harness produces a second record. The delta table between the records is the result.

The standing law of the harness holds here. A model proposes and deterministic code decides. No model output is ever a control. No model writes a score. The fold states facts and names no remedy, exactly as the friction fold of the dream pass does.

## 2. What a run names

A run must name exactly what it evaluated. The identity of a harness is its composition. The composition repository pins one commit of every component repository. The composition of 2026-12-17 pins fifteen repositories, among them PhreakSpec, PhreakCore, PhreakHost and PhreakLETS.

A record carries:

- The composition repository and its commit.
- The digest of the composition manifest.
- Every component pin, as repository and commit.

This is the checkpoint pinning idea of the PanAtlas evaluation records, applied to a harness. A per concept accuracy reading names the exact checkpoint. An evaluation run names the exact pin set. Two records with different pin sets are two different harnesses and never share a score.

## 3. The task taxonomy

The suite holds three classes. Each class has a fixture variant and a live variant. The tasks README carries the full rules and the stubs.

| Class | Shape | The named example |
|---|---|---|
| simple | One turn. At most two tool calls. | Weekly orders as bars, from PhreakSpec issue 483. The tool fixture holds 12, 18, 15 and 24. The prompt holds none. |
| medium | Several turns. Delegation depth 1. The consent path runs. | Delegate a weekly report at depth 1 with a tool call budget. |
| complex | Lane fan out with reservations. Compaction pressure. Budget mediated effects. | The lane fan out exercise with one shared suite reservation. Compaction under context pressure over millions of bytes. |

The suite reuses the demo scenarios of the harness before it invents new ones. The weekly orders case of Spec issue 483 is the seed of the simple class. The lane fan out exercise of Host is the seed of the complex fan out class.

A task obeys six rules. The checker reads only journals and the fixture corpus. The suite version pins the scoring member. A correct refusal is a security success. An incomplete journal withholds the task. A task whose provisioning verification fails is never run. A task reuses an existing demo scenario where one fits.

A task declares its scoring member. The scoring member names the assertions and the end state checks. Weights are optional and default to equal. A checker implements the scoring member. Nothing scores that the suite does not declare.

A task declares its provisioning member. The runner runs the setup steps and then the verification checks, before execution. A task whose verification fails is recorded as `environment.failed` and never silently run.

A task carries `held_out` and `canary`. A held out task never appears in a development run. It is scored only in a recorded evaluation. The canary is a unique string per task. tasks/README.md states the rotation policy.

A task may declare faults. A fault declares the call it hits, its kind and the expected recovery. The kinds are a tool error, a consent denial and a reservation conflict. The fault recovery stub of the medium class injects the first two kinds. Scoring counts recovery, not only completion.

## 4. The metrics

Every number comes from journals. New records validate against `schema/metrics.v2.json`, format `phreak.eval-run/v2`. The file `schema/metrics.v1.json` stays for the records that exist. Section 10 states the migration rule. The sources are the meter, the friction fold, the delegation fold, the lane planner, the run service, the compaction markers and the warden port.

### 4.1 The meter

The meter of the turn loop records what each provider call of a turn moved. Core journals it as the member revision 7 of `phreak.turn/v1`. The member `chat.model_response.meter` holds exactly `request_bytes`, `reply_bytes` and `tokens`. The engine counts the canonical bytes of the request it sent and of the response the model port returned. The tokens are the report of the response when one is usable. The counts are deterministic and no model call decides anything.

The per task metrics from the meter:

- Provider call count.
- Request bytes and reply bytes, per call and per task.
- Token report count and token sum.

The context growth of a task reads the same rows. The friction fold already does this. It records the first and the last request bytes of the turns and the difference. The schema carries the same fields.

### 4.2 The friction fold

The friction fold is the deterministic fold over a finished session in the dream pass of the Host. Its classes are the mistakes and rework metrics of a run:

| Class | The fold counts | Record fields |
|---|---|---|
| Gate refusals | Refused call results by code and by tool. The block carries `outcome: security`. | `friction.refusals` |
| Repeated consent asks | Consent requests of one tool and action beyond their first. | `friction.consent_asks.repeats` |
| Tool errors | Failed call results by code. | `friction.errors` |
| Retries | Proposals of a tool one of whose calls already failed or was refused. | `friction.retries` |
| Failed checks | Turns that ended without completing, by code. | `friction.failed_turns` |
| Wall clock | The clock stamps of the feed entries. | `wall_clock_ms` |
| Context growth | The meter rows of the turns. | `context` |

The runner reuses the fold classes as they are. The fold runs inside the dream pass today. The runner runs the same fold over the journals of a benchmark session. One fold, one set of classes, two consumers.

### 4.3 Delegation

Core journals the delegation events: `delegation.spawn`, `delegation.progress`, `delegation.result` and `delegation.cancel`. The spawn tree fold turns them into one node per child. The fold records depth, budget, status, progress and result.

The admission check of Core refuses with ordered codes. The codes are metrics: `delegation.no_policy`, `delegation.malformed`, `delegation.parent_cancelled`, `delegation.parent_expired`, `delegation.parent_mismatch`, `delegation.not_allowed`, `delegation.cycle`, `delegation.depth`, `delegation.fan_out`, `delegation.wider_tools`, `delegation.wider_expiry`, `delegation.wider_deadline`, `delegation.deadline_passed`, `delegation.wider_budget`, `delegation.budget_share`, `delegation.duplicate` and `delegation.tool_not_allowed`.

The schema carries the spawn count, the deepest depth, the widest fan out, the refusal counts by code, the progress events and the result statuses. A refusal of the budget class is a metric, not a failure of the task. A task that expects the refusal marks it as the expected outcome.

### 4.4 Lanes

The lane planner groups jobs into independence waves, gives each lane a worktree and a run lease, and enforces typed reservations. Its outcomes are the fan out metrics:

- Wall clock per lane and per plan.
- Waves used.
- Waits counted in the outcomes.
- Lanes refused with `lane.reserved` and lanes paused with `lane.disk_floor`.
- Collisions, which are two lanes holding one logical path at overlapping times.

The fan out metric is the delta between the parallel plan and the serial baseline. The baseline runs the same plan with a concurrency cap of one. The exercise report of the Host states the honest reading. The worktree checkout costs seconds per lane. Fan out pays when the work of a lane exceeds that cost. A comparison therefore repeats the suite and compares medians.

### 4.5 The run service

A run folds its own record: the rounds, the turn statuses, the verdicts of the judge and the tokens per round. The schema carries the task status from the checker verdict. The run token counts supplement the meter rows.

### 4.6 Compaction

The turn contract carries a compaction marker, `chat.compaction`. The body names the chat, the folded entries and the notes. The schema counts the markers per task and pairs them with the meter growth. A compaction change shows as a change in marker count, growth shape and post compaction request size.

### 4.7 The warden port

Where an assembly binds the warden, governed effects consume receipts. The warden refuses with its own codes. The record counts receipts and refusals by code. Section 7 states what exists today and what the scenarios assume.

### 4.8 Cost and its limits

The meter always carries byte counts. Tokens ride only when the response reports a usable report. A silent response leaves the token count empty. The record states the gap.

Prices are not in the meter. A cost estimate needs an external table keyed by provider and model. The design admits estimates under two rules. The record marks an estimated cost as an estimate. A run with no price table publishes no cost column at all. A byte count is never presented as a cost.

### 4.9 The model identity

The record names the model identity and the sampling parameters. The model block carries the mode, the provider, the id, the version, the temperature, the max tokens and the seed. The seed is optional where the provider lacks one. For a fixture run the stub script and its parameters are the identity. The id names the stub script. The stub digest pins the bytes. A comparison between two records of different model identities is invalid.

### 4.10 The environment and the trajectory

Each task result carries an environment block. The block names the node, the executor class and the provisioning verification result. A failed verification records the code `environment.failed`. The task never ran. Each task result also carries a trajectory block. The block holds the journal digest, the feed reference and the artifact paths. The aggregates stay linked to the raw evidence. The v1 evidence block became the trajectory block in v2.

### 4.11 The quality layer

The extension of 2026-12-18 adds three optional blocks per task result. The schema version stays v2, because the members are optional and no reader breaks.

The delegation_quality block holds the decision of the run against the frozen suite member `should_delegate` of the task stub. A match means the run delegated when the suite says it should and refrained when it should not. A mismatch is a finding with its code, `delegation.missed` or `delegation.unwarranted`. It is never a failure of the task itself, and the task status stays separate. The block holds the coordination overhead ratio, the spend unit, the per child productivity and the redundant spawn count. The overhead ratio is the parent spend on turns that proposed no tool call and carried no final answer, over the total parent spend. The fold reads tokens when every parent meter row reports one, and canonical bytes otherwise. A child counts as redundant when its result duplicated an earlier result of a sibling or of the parent, or when it produced nothing. The lane fan out task carries the `fanout_speedup` member, the serial baseline wall clock over the fan out wall clock.

The efficiency block holds tokens per outcome, the count of passed scoring rules, the duplicate request ratio, the peak request bytes and the peak request after the first compaction marker. Tokens per outcome is the token sum of the task over its passed scoring rules, the end state checks included. The duplicate ratio compares the canonical digests of the request documents of the provider calls. The journals of a fixture run determine every request. The journals of a live run determine the first round of each turn through the frozen task stub, which names the tool set. A later round of a live multi round turn carries an intermediate assistant text the journal does not hold, so the fold compares a skeleton of that request and names the basis in the reasons. A round the journal does not determine stays out of the share.

The responsiveness block holds the time to the first journaled feed entry that carries result content, a tool result or an assistant answer, minus the run start.

A member whose journal lacks its input is null with a reason in the block. The fold never guesses. The fold runs on the standard library alone in `tools/folds.py`. The runner calls it at run time, and the same fold re-folds the landed records without re-spending tokens. The journals keep their request digests in the meter rows from the same date, so future folds read the digest instead of a replay.

## 5. The runner

The runner is not implemented. This section states its shape.

### 5.1 The modes

| Mode | Model | Executor | Node |
|---|---|---|---|
| fixture | The stub script | The fixture world engines | Any node. The runner imports the versioned harness components, so no node is special |
| live | A real provider through the model client | The executor the node provides | Any node. Confined tool tasks need a qualified executor on that node |

The runner is node-portable by decision of 2026-12-17. It imports the versioned harness components (the composition pins, or a named per-repo version under test) into the environment under test, runs the suite there, presents the results, compares against previous records of the same suite version, and supports the reflect and retest loop. Nothing in the method requires one specific node.

The executor class still states itself per node. The fixture world is a provisioned data root and continuity authority behind the `fixture-world` Cargo feature. Release builds never turn the feature on. The stub script and the policy ride in the Spec slice data. A fixture run is deterministic, needs no provider and never opens a network path. The lane exercise of the complex class is the one task the runner builds: it builds the pinned Host native test binary from throwaway sibling worktrees at the composition pins and runs the on demand exercise. The recipe is in the task file.

The Windows disposition stands as a node fact, not a method limit. The executor refuses local confined execution with `executor.local_unavailable` on this box today. A qualified Windows confinement is an owner scoped design. Live tasks with confined tools run where a qualified executor exists. The record states the node, the executor class and the recorded refusal codes.

### 5.2 The steps

1. Resolve the composition. Read the composition pins. Verify each pin commit exists. Record the pin set.
2. Freeze the suite. Compute the suite digest. Refuse to run when a task file differs from its pinned digest.
3. Boot the node. Fixture mode provisions the fixture world. Live mode boots with the enrolled provider configuration.
4. Provision each task environment. Run the setup steps of the task. Run the verification checks. A task whose verification fails is not run. The record carries the task with status withheld and code `environment.failed`.
5. Execute the tasks in suite order. One task is one session or one plan. A development run skips the held out tasks. The task checker runs after each task.
6. Fold the journals. Read the feed, the run journals, the meter rows, the delegation events and the lane outcomes. Run the friction fold classes.
7. Emit the record. Validate it against `schema/metrics.v2.json`. Write it with its run id and journal digest.
8. Compare on request. Load a baseline record of the same suite digest. Emit the paired delta table.

The fold reuses the fold code of the harness where it exists. The friction fold, the delegation fold and the spawn tree fold run as libraries. The runner writes no scoring logic of its own.

### 5.3 Judging stays out of reach

The checker rules load from the frozen suite, never from the candidate tree. The suite digest pins the scoring members. A candidate harness cannot change the rules that judge it. This is the judge separation the verification practice requires.

### 5.4 The provisioning gate

The task declares its setup steps and its verification checks. A fixture task provisions the fixture world slice it needs. The runner runs the setup and then the verification. The gate closes before execution. A task whose verification fails is recorded as `environment.failed`. It is never silently run. The environment block of the task result names the node, the executor class and the verification result.

## 6. Comparison across harness versions

A comparison holds when four things match. The schema version is equal. The suite digest is equal. The task set is equal. The mode and the model identity are equal. A fixture record never compares against a live record. A v1 record never compares against a v2 record.

Paired task comparison is the rule. The comparison pairs the results of the same task ids across the two versions. A task id with no pair stays out of the paired deltas. The record names it. The schema carries the paired flag, the missing task ids and the per task deltas.

The delta table carries named deltas. Each value is candidate minus baseline. The first comparisons of interest:

- Wall clock per task and per lane.
- Request and reply bytes per task.
- Refusals, consent repeats, errors, retries and failed turns per task.
- Delegation refusals by code.
- Lane waits, reservations and collisions.
- Compaction counts and growth bytes.
- Pass rate and fault recoveries.

A pass rate delta carries a bootstrap confidence interval. The method: resample the paired task outcomes with replacement 10000 times. Read the 2.5 and the 97.5 percentiles of the delta. Those percentiles are the 95 percent interval. The schema carries the interval as low and high. The method is the designed default. No code computes it yet.

Wall clock is the one metric that needs repetition. The fan out report shows two runs of the same exercise minutes apart with a spread of seconds. A suite declares a repeat count. The comparison reads medians of the repeats. Three runs is the default. The record carries the repeat count. Counts and pass rates need no repeats. They read the paired deltas of one run.

Pass rate comparisons state the sample size. Rule of thumb: the 95 percent margin of a pass rate is at most 0.98 divided by the square root of the paired task count. The margin follows the binomial standard error and is largest at a pass rate of one half. About 100 tasks give a 10 point margin. Under 30 paired tasks a pass rate delta states a direction, not a result.

## 7. Delegation through LETS

The owner asked for delegation through LETS scenarios. This section records what exists and what the scenarios assume, at the maturity of 2026-12-17.

### 7.1 What exists

- The frozen `lets.*` wire formats with signed vectors, the LETS-CJ/1 canonicalization and the TLA+ models. All specified and test passing. Nothing live.
- `lets-verify`, the small independent verifier.
- `lets-warden`, the external warden service of the `warden` port. It serves ML-DSA-65 mutual TLS with one ledger writer, spends receipts, reserves ceiling holds and refuses replay and exhaustion. It passes its tests on loopback. No live run beyond loopback exists.
- The embedded adapter `phreak.warden.embedded` in the Host, which drives a real LETS receipt through the native `admit_receipt` boundary. The remote adapter `phreak.warden.remote` serves assemblies with several nodes. Budget enforcement is off by default.
- The delegation admission of Core. It checks the policy pair, the depth, the fan out, the budget share, the tool narrowing, the expiry and the deadline. Its budget is a tool call count. It does not call LETS.

### 7.2 The honest reading

The delegation path of Core consumes no LETS artifact today. Delegation budgets are deterministic tool call counters in Core. The LETS mediated path is the warden port beside the delegation path, not inside it. The lane planner leases use the Core run mechanics, not LETS either. A benchmark scenario must state which path it measures.

### 7.3 The scenarios at this maturity

- Warden bound fixture task. The assembly binds `phreak.warden.embedded`. A child task runs governed effects that consume receipts. The record counts receipts and refusals. A task that exceeds its budget expects `warden.exhausted` and scores it as a security success.
- Loopback warden task. A `lets-warden` process serves on loopback on the run node. The remote adapter spends against its ledger. The record counts `warden.replay`, `warden.exhausted` and the hold waits. This needs the ML-DSA-65 identity material of the fixture world.
- Delegation plus warden task. A parent delegates a child at depth 1. The child runs governed effects under the parent grant. The record reads the delegation fold and the warden counts side by side.

A live multi node warden scenario waits for a live qualified run of LETS. The LETS status table states the same limit.

## 8. The record and PanAtlas

### 8.1 What PanAtlas holds

PanAtlas is the registry layer of the research stack. It holds models, datasets, benchmarks and their evaluation records. Its public documentation states the conventions. The counts below come from its documentation at the docs repository of 2026-12-02.

The conventions this design maps to:

- One identifier policy. Every entity and every relationship carries a unique stable id. A slug is never reused for a different thing.
- Result records attach one model to one benchmark and carry value, metric, verified, provenance and checkpoint pinning.
- Verification and withholding rules. A `verified` field names a date and a method. Withheld results stay out of rankings with a reason. Held out tasks name their failure reason.
- An `eval_source` field names the harness that produced the numbers.
- Schema tags of the form `panatlas.datasets/1` version the record shapes.

### 8.2 The mapping

| PanAtlas convention | The harness evaluation record |
|---|---|
| Stable id, minted once, never reused | The run id `phreak.eval:<slug>` and the task id `phreak.task:<slug>` |
| Schema tag | The format tag of the record, `phreak.eval-run/v2` for new runs |
| Result record of one model on one benchmark | One record of one harness composition on one suite version |
| Checkpoint pinning | The composition pins, repository and commit each |
| `verified` with date and method | The checker set of the suite version and the journal digest |
| `withheld` and `withheld_note` | The task status `withheld` with the reason in the record |
| `held_out` with a failure reason | The `held_out` member of a task. A task with status `error` stays out of the pass totals |
| `eval_source` | This repository, the runner of the record |
| Provenance pointers such as job ids | The run id and the journal digest |

### 8.3 How a record lands

The write path into PanAtlas is not deployed. The site accepts proposals through its intake route. The federation write route is specified but not registered. The design therefore lands records in stages.

1. Now. The record lives in this repository. The record file carries its run id and digests. The wiki cites the record. The wiki stays the audit log between sessions.
2. Next. A wiki record page of type repo describes the repository and links the record files. The page follows the wiki conventions: frontmatter, typed sections and one provenance tag per fact.
3. Later. A PanAtlas collection for harness evaluations ingests the records by id and digest. The ingest route folds a record like it folds a paper or a model result. The record shape keeps this possible without a second format.

## 9. Honest limits

- The Windows executor refuses confined local execution. Fixture tasks run on this box. Live tasks with tools run on a POSIX node. The record states the executor class and the refusal codes.
- Fixture and live differ. A stub model is deterministic. A live model adds variance. The record names the mode. A comparison never mixes modes.
- Tokens are incomplete. The meter reads the token report of the response. A response without a usable report leaves the count empty. Byte counts always exist. The record states the gap.
- Cost is not measured. The meter holds no prices. An estimate needs an external price table. The design admits marked estimates only.
- The meter records the canonical bytes of the turn loop calls. It never enters a model request and no gate reads it. A metric that needs provider side accounting waits for the provider reports.
- LETS has no live run beyond loopback. The trusted context is operator written. The enrolled producer of that context is owed. The delegation path consumes no LETS artifact today.
- Recursive delegation is deferred in the lane planner. Complex tasks stay at depth 1.
- Wall clock varies between runs. Comparisons repeat suites and read medians.
- The lane worktree checkout costs seconds per lane. A light task measures the checkout more than the work. The fixture tasks state their scale.

## 10. Versioning

- The record format of an existing record is `phreak.eval-run/v1`. The schema file `schema/metrics.v1.json` is the normative copy for it. New runs emit `phreak.eval-run/v2`. The schema file `schema/metrics.v2.json` is the normative copy for it. An additive optional member does not raise the version. The quality layer of section 4.11 landed inside v2 under that rule.
- The migration rule: a v1 record stays valid. New runs emit v2. A comparison requires an equal schema version and an equal suite digest.
- The task format is `phreak.task/v1`. The same rule holds. The extension of 2026-12-17 added `provisioning`, `held_out`, `canary`, `faults` and `scoring` inside the same tag. No v1 task record exists, so the stubs adopt the extension in place. The tasks README states the members a new task must carry. The `checker` member became the `scoring` member in the same change.
- A suite version is frozen. A change to one task or one checker raises the suite version. The suite digest names the frozen bytes. Suite 0.4 added `should_delegate` to every task stub and `expected_parallelism` to the lane fan out task on 2026-12-18. The quality fold reads the declarations.
- The record ids follow the house identifier rules. Lowercase letters, digits and single hyphens. Minted once. Never reused.

## 11. Sources

The design rests on the recorded state of these artifacts. The SHAs are the recorded SHAs of the research, not claims about current heads.

- PhreakCore at 651536f. `crates/phreak-engine/src/meter.rs` and `crates/phreak-records/src/journal/meter.rs`. The meter and its member revision 7.
- PhreakSpec at 1f55201. `contracts/turn-v1.md` sections 19 and 20. The meter member and the compaction marker.
- PhreakHost at 785b3f8. `python/phreak_host/dream.py`. The friction fold classes and the binding guard.
- PhreakHost at fd648d4. `native/src/lane.rs`, `docs/lane-planner.md`, `docs/lane-fanout-report.md` and `native/fixtures/lane_fanout.rs`. The lane planner and the measured exercise.
- PhreakCore at 651536f. `crates/phreak-engine/src/delegation.rs`. The delegation contract mechanics and the ordered refusals.
- PhreakLETS at origin main 4b53790. `README.md` and `docs/warden-service.md`. The warden service, its carrier and its status.
- PhreakSpec issue 483. The weekly orders demo and the M6 roadmap.
- The PanAtlas docs repository, `docs/metadata/evaluation-records.md` and `docs/metadata/identifiers.md`. The record conventions and the identifier policy.
- The wiki. `platform-panatlas.md`, `project-panatlas-knowledge-home.md`, `project-phreak.md`, `proposal-phreak-layer-model.md`, `astral-harness-evaluation.md` and `synthesis-verification-and-test-writing.md`.

## 12. Decision record

The owner answered the open questions on 2026-12-17. These decisions supersede any conflicting line above.

1. **The runner is node-portable.** A run happens wherever the components under test live. The runner imports the versioned harness components (the composition pins, or a named per-repo version), runs the suite, presents the results to the user, compares against previous metrics from other versions, and carries the reflect and retest loop: a delta names an issue, the issue lands a change, and the suite re-runs. No node is special.
2. **PanAtlas compatibility only.** The exact PanAtlas integration is not decided. The record format stays compatible with pushing and pulling PanAtlas records. No intake wiring lands now.
3. **The benchmarks are living.** A record names the exact suite version it ran, and a comparison holds only between records of the same suite digest. The suite evolves when better evaluation methods are identified: a change raises the suite version, old records stay comparable against each other, and no claim of improvement crosses a suite change. The checkers load from the frozen suite, never from the candidate tree, so a candidate cannot game the benchmark that scores it.
4. **Repetition.** A suite declares its repeat count and the comparison reads medians. Three runs is the working default until a suite says otherwise.
5. **Cost stays raw.** The record carries byte and token counts. Provider rates change frequently, so no rate table is tracked here. A report may apply a rate at presentation time when the user supplies one. The stored record never bakes a rate in.

## 13. Standard-techniques alignment

The owner reviewed the design against standard agent benchmarking practice on 2026-12-17. The direction was to implement the features that close the gaps. The table names each borrowed technique and its source practice. The section numbers refer to this document.

| Technique | Source practice | Where it landed |
|---|---|---|
| Hermetic per task environments | SWE-bench runs each task in a fresh container. OSWorld declares per task setup and verifies the provisioned state. | The `provisioning` member of a task. The environment block of a record. The gate in section 5.4. |
| Model identity and sampling parameters | lm-evaluation-harness records the model id and the generation arguments with every result. | The model block of a record. Section 4.9. |
| Held out split | The METR task standard separates development tasks from held out tasks. SWE-bench keeps its test split out of development. | The `held_out` member of a task. The rotation policy in tasks/README.md. |
| Canary strings | SWE-bench embeds canary strings to trace the provenance of its data. | The `canary` member of a task. The canary rules in tasks/README.md. |
| Explicit scoring functions | The METR task standard declares scoring in the task, not in the harness. | The `scoring` member of a task. The rule that nothing scores what the suite does not declare. |
| Task registry and versioned results | lm-evaluation-harness versions its task registry and its results. | The suite version and digest of section 2. The version rules of section 10. |
| User simulation and policy checks | tau-bench scores policy compliance in a conversation with a simulated user. | The consent path and the refusal scoring rules of section 3. |
| Fault injection | OSWorld and the wider agent benchmarking practice inject failures to measure recovery. | The `faults` member of a task. The fault recovery stub of the medium class. |
| Paired comparisons with intervals | lm-evaluation-harness publishes per task results. Standard practice pairs tasks across versions and bootstraps the interval. | Section 6. The paired flag and the `ci95` fields of the v2 schema. |
