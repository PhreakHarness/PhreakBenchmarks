# The orchestration selector

Status: the design note of the capability chain the owner directed on 2026-12-18.
The swarm research in `swarms/README.md` proved that the orchestration choice
changes the outcome per token. This note designs the part of the harness that
makes that choice by itself. The house law stands. A model proposes and
deterministic code decides.

## 1. The capability in one paragraph

Given a task, the harness answers three questions before it runs anything. What
can it know about its own resources. Which orchestration shape fits the task.
How the chosen shape scored when it ran. The answer to the first question is the
resource view. The answer to the second is the selector. The answer to the third
is the quality layer over the run record. The three form one loop. The next
iteration reads the third answer and improves the first two.

## 2. The layer walk

The change lands at the layer that owns its kind and adapts the layers above
through boundary artifacts pinned by digest.

| Layer | Holds | This chain adds |
|---|---|---|
| L1 Spec | formats, contracts, vectors | the remaining allowance query on the delegation surface, with vectors |
| L2 Core | authorization, tickets, journals, the gate | the reference implementation of the query and a read path on the engine |
| Host surface | the planner, lanes, machine state | the consumer of the resource view (design here, landing later) |
| L4 Benchmarks | task suites, records, folds | the selector MVP, the swarm task class, the three tasks, the runs |

The selector is a Host and planner surface concern. The benchmark suite holds
its MVP, because the suite is where the choice is measured. A later wave moves
the proven selector into the Host planner. The benchmark orchestrator admits
every facet spawn through the delegation check of `phreak.delegation/v1` through
the Spec reference code, so the selection loop runs inside the delegation rules
from the first day.

## 3. Part one, the resource view

The resource view is deterministic and queryable. It holds what the harness can
know at plan time. Four members.

### 3.1 The delegation allowance

The delegation contract fixes the budget a scope still holds as the lower of the
bound budget and the budget its Host reports. The recorded gap of Core issue 442
stands beside this rule. A resource view cannot ask the surface what remains,
because the surface carries no query. The chain adds one.

The query is one pure function on the delegation surface.

```
remaining_allowance(scope, host_reported) -> count
```

The scope is the `phreak.delegation/v1` scope. The `host_reported` member is the
remaining budget the Host counts, or absent when the Host reports nothing. The
result is the lower of the bound budget of the scope and the reported value. The
function is total. Absent input never widens the scope. The contract section
names the refusal side. A resource view that asks for an allowance and gets zero
plans no delegation.

Spec first. The contract gains the section, the reference code gains the
function, the vector file gains the `allowance` kind, the tests replay both
implementations. The format identifiers keep their names and the old vectors
keep their digests. The amendment is a pre-consumer amendment with the
compatibility floor stated.

Core second. The Rust reference replays the same vectors. The engine gains a
read method that answers the same question from the bound scope and the bound
budget source, so a Host planner or a benchmark driver can ask the engine what
the delegation surface still holds.

### 3.2 The provider capabilities

The live model path is the pinned `phreak-model-http` client through the bridge
binary. Two facts about that path are plan time facts.

The model list. The provider serves a models endpoint. At boot the resource
view reads the list, records the model identifiers and picks the declared model.
A model the provider does not serve is a plan time failure, not a run time one.

The request size ceiling. The swarm research measured a reliability boundary on
this provider path between about 17000 and 22000 request bytes. The band is
flaky rather than hard. The resource view probes it at boot with a bounded
ladder of small requests. The ladder walks a fixed size sequence, records where
failures start and holds the largest size every attempt of which succeeded. The
probe is honest about its cost. It spends a small bounded number of calls and
records the spend in the run record. The discovered ceiling feeds the validator
as the per facet request size bound.

The probe result is a measurement of one provider path at one time. It is not a
contract constant. The record carries the probe rows so a reader can see the
evidence.

### 3.3 The machine resources

The lane planner of the Host holds the lease and reservation state. The disk
floor of the runner is 5 GB. The resource view reads both at plan time. A plan
that needs a build or a worktree refuses at plan time when the floor is gone.
The swarm shape needs no worktree, so the swarm path checks the floor and
reports it without refusing on it.

### 3.4 The task surface

The task declares its own shape. The facet contract with its scope and context
bound, the frozen ground truth, the token ceiling, the deadline and the tools
the task permits. The resource view reads the declaration and answers what the
task may spend and touch.

## 4. Part two, the selector

### 4.1 The fixed vocabulary

The selector proposes from a fixed vocabulary of five strategies. The vocabulary
is the researched set of `swarms/README.md` section 1. Nothing is invented per
task.

| Strategy | Shape | Reference execution |
|---|---|---|
| `single` | one agent answers the whole task | the first arm of S1 |
| `fanout` | independent agents answer one prompt, early stop at the first verified answer | S1 |
| `best_of_n` | N agents answer, a deterministic scorer picks | the S1 curve at N above one |
| `mapreduce` | a partition into facets, one agent per facet, a deterministic fold | S2 |
| `frontier` | yield scored rounds over proposed facets, a stop rule on marginal yield | S3 |

### 4.2 The plan

The model proposes one plan document. The members are fixed.

```
strategy            one of the five vocabulary names
facets              a list of facet scopes, one per facet
budget_per_facet    the token ceiling of one facet agent
budget_total        the token ceiling of the whole plan
expected_structure  the expected shape of the result document
```

A facet scope carries an id, the slice it names, the context bound in request
bytes and the result shape. The facet contract of the swarm research is the
shape. A `single` plan carries one facet that names the whole task. A
`mapreduce` plan carries the partition. A `frontier` plan carries the seed
facets of round one.

### 4.3 The deterministic validator

The validator is pure code. It reads the plan, the resource view and the task
declaration. It rejects a plan that breaks one rule.

| Rule | Refusal |
|---|---|
| the strategy name is not in the vocabulary | `plan.strategy_unknown` |
| a facet carries no scope or no result shape | `plan.facet_scope_missing` |
| a facet context bound is above the discovered request size ceiling | `plan.facet_too_large` |
| the facet count is above the delegation fan out cap | `plan.fan_out` |
| the total budget is above the remaining allowance of the resource view | `plan.budget_over` |
| the per facet budget times the facet count is above the total budget | `plan.budget_inconsistent` |

A rejected plan gets one bounded re-propose. The refusal text names the violated
rule. A second rejection falls back to the safest plan, which is `single` with a
whole task facet inside the discovered ceiling. The fallback is recorded with
the refusals that caused it, so the reflection can read the difference between
the model proposal and the enforced plan.

### 4.4 Admission

Every facet spawn of an accepted plan passes the delegation check of
`phreak.delegation/v1` before it runs. The orchestrator holds a parent scope, a
policy with the fan out and share limits, and the spawn tree. Each facet spawn
is one `delegate` request. The check refuses `delegation.fan_out`,
`delegation.budget_share` and the other codes exactly as a run time refusal.
The refusal ends that facet and the fold reports the gap in coverage. The
orchestrator never spawns past the check.

## 5. Part three, execution and measurement

The accepted plan executes through the swarm runner primitives. One agent per
facet, a bounded concurrency, a ledger row per provider call, the deterministic
fold over the answers. The strategies reuse the reference executions of S1 to
S3 as their runners.

The quality layer scores the run. The members are the landed members of the
suite.

| Member | Source in a swarm run |
|---|---|
| `delegation_quality.decision` | the chosen strategy against the task declaration |
| `coordination_overhead_ratio` | the proposer spend that proposed nothing usable over the proposer spend |
| `child_productivity` | one record per facet agent, redundant when empty or a duplicate |
| `tokens_per_outcome` | the run tokens over the covered facets or found answers |
| `time_to_first_output` | the run start to the first journaled successful agent result |
| waste share | the empty and duplicate spawn share |
| coverage and precision | the fold against the frozen truth |

The decision member reads the task class declaration, not a human authored
`should_delegate`. The swarm task declares the correct orchestration for its
shape. A mismatch is a finding with its code, `orchestration.missed` or
`orchestration.unwarranted`. It is never a failure of the task itself.

## 6. The swarm task class

The suite gains the class beside simple, medium and complex. The class name is
`swarm`.

A swarm task declares:

- the facet contract, as the corpus reference, the facet rule and the per facet
  context bound
- the frozen ground truth, built by the AST frozen builder pattern of
  `swarms/ground_truth.py` over local source
- a token ceiling
- the scoring member with the named assertions coverage, precision, waste share
  and wall clock at a declared concurrency
- the held out facet slice, which no run may read before scoring
- the correct orchestration, as one vocabulary name

The checker reads only the run ledger and the frozen truth. The judge
separation of the suite holds. The fixture variant runs the stub proposer over
frozen answers. The live variant runs the bridge. A record never mixes variants.

## 7. The three tasks

| Task | Shape | Correct plan | What it scores |
|---|---|---|---|
| `swarm-find-count` | one findable answer over one corpus file inside the request ceiling | `single` | fan out at success one is pure waste |
| `swarm-map-codes` | coverage mapping over the corpus facets | `mapreduce` | recall is bought with coverage, precision is free |
| `swarm-mixed-codes` | a findable core count plus a mapped periphery | `mapreduce` over a periphery partition with a `single` core step | the mixed shape rewards a composed plan |

The third task names `mapreduce` as its declared correct orchestration, because
the fixed vocabulary carries no composed name. The plan that wins it is a
mapreduce plan whose core facet is a find count and whose periphery facets are
map slices. The declaration records this reading, so a future vocabulary
extension can split the name without a record break.

## 8. The reflection protocol

After the runs, the chain folds the quality members and writes a reflection
document in this repository. The document answers four questions in plain
language.

1. Did the selector choose the right shape per task.
2. Where did it miss, and was the miss in the model proposal, in the validator
   rejection or in the execution.
3. What did the resource view lack at plan time.
4. What does the next iteration need.

Honest negative results are required output. A reflection that records only
successes is not a reflection.

## 9. Phasing and verification

| Phase | Lands | Gate |
|---|---|---|
| A | this note | the prose gate and the JSON checks of this repository |
| B | the Spec allowance query, the Core implementation, the provider discovery of the resource view | the Spec legs, the Core legs, the repository checks |
| C | the selector MVP with the validator tests and one fixture execution | the repository checks, the fixture run record |
| D | the swarm task class, the three tasks, the live runs, the reflection, the front page and state | the repository checks, the live run records |

The provider key rules are absolute. The key rides the process environment only.
It never lands in a file, a log, a record or a commit.

## 10. The honest limits

- The MVP selector runs in the benchmark orchestrator. The Host planner surface
  consumes the same resource view later. This chain does not move it.
- The request size probe measures one relay path at one time. Its result is
  evidence, not a constant.
- The fixture variant proves the plumbing. Only the live runs prove the choice.
- The vocabulary carries no composed strategy name in this version. The mixed
  task reads as a mapreduce plan with a find core facet.
- The frontier strategy of the vocabulary is selectable but the three recorded
  tasks do not call for it. Its selection path is tested at the validator level
  only in this chain.
