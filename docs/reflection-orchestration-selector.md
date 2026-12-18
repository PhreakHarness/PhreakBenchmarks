# The orchestration selector, the first reflection

Status: the reflection the owner directed. The chain built the selector, the
swarm task class and three tasks, ran them fixture and live, and this document
answers the four questions of the design note section 8 from the landed records.
Every number cites its record. The honest negative results are the substance of
this document, not a footnote to it.

The records this reflection reads:

- `records/fixture-20261218-1304-suite`, the fixture batch, all three tasks.
- `records/live-20261218-1305-suite`, the live batch, find and map scored and
  the mixed task recorded from its journals.
- `records/live-20261218-1315-swarm-mixed-codes`, the mixed task live rerun
  after the facet shape fix.
- `records/live-20261218-1320-swarm-mixed-codes`, the mixed task live rerun
  inside a dead provider window.
- `records/live-20261218-1336-swarm-mixed-codes`, the mixed task rerun after a
  passing one call window check, which failed every call again.

## 1. Did the selector choose the right shape per task

| Task | Correct | The model chose | The verdict |
|---|---|---|---|
| swarm-find-count | single | mapreduce, in all three live runs | wrong, `orchestration.unwarranted` |
| swarm-map-codes | mapreduce | mapreduce, 32 facets over the frozen corpus | right, match, the task passed 5 of 5 assertions |
| swarm-mixed-codes | mapreduce | mapreduce with a composed core and periphery, in both runs where the proposal arrived | right, but the plan never executed |

One of three right. The map task is the clean success. The find task is the
clean failure. The mixed task is the instructive one, because the model chose
right twice and the pipeline around it failed twice.

## 2. Where it missed

### The find task, a model miss with a measured reason

The model chose mapreduce for a task one agent answers. Its plan was legal. The
validator accepted it, because 12 facets at 8192 byte bounds inside a 20711 byte
ceiling break no rule. The execution then measured the exact cost the swarm
research predicted. The fold holds waste share 0.5, six of twelve spawns empty,
and the map fold still reached recall 1.0 and pair precision 1.0, so the
composed shape can answer the question. What it cannot do is beat one agent,
because the per agent success rate at this task is 1.0.

The miss is in the model, and the reason is specific. The proposer prompt names
the five strategies and their shapes. It does not name the researched verdicts,
and the first verdict of the research is that fan out at success one is pure
waste. The model optimizes for coverage and completeness. It has no reason to
prefer the cheaper sufficient shape, so it spends half its spawns on empty
facets. The next iteration puts the researched verdict per strategy into the
proposer prompt, as one line each.

### The mixed task, three pipeline misses around a right choice

The model proposed the composed plan the task wants in both runs where its proposal arrived at the validator. In the first live run the facet objects carried the core span as a string member instead of the integer pair the contract asks for, and the validator refused `plan.facet_scope_missing` twice. The re-propose named the refusal and the model repeated the same loose shape. In the second live run, after the prompt carried the exact facet object shape, the model produced a plan with correct shapes, a find core facet and 24 map facets, and the validator refused it twice on `plan.budget_over`, because 25 facets at the proposed per facet budget exceed the 60000 token task ceiling. The model has no per facet cost model at plan time, so it cannot size the plan to the budget, and the refusal text names the rule but not the arithmetic. The fallback plan then ran one 8914 byte request into the flaky band of the provider, which refused it with `model.no_response` in three attempts, in three separate runs. The miss splits three ways. The validator was right every time and its refusals were too coarse to repair from. The proposer lacked two facts, the facet object shape and the per facet cost, and both facts belong in the prompt of a selector. The execution lost the fallback to the provider band. The task never scored live. The fixture run passes 6 of 6 assertions, which proves the plumbing and not the choice.

### The map task, where the whole loop worked

The coverage expansion carried the plan: the model named per file how many
facets to map, deterministic code expanded the frozen facets by stride, 32
agents ran at 1048 to 3500 request bytes, the fold measured covered recall 1.0,
pair precision 1.0, waste share 0.531 under the declared 0.75, and the record
passed 5 of 5 assertions at 47435 tokens. The empty share of a blind partition
is the known waste signal and the declared bound carries it.

## 3. What the resource view lacked

1. A response bound on the proposer call. The first goal text of the mixed task
   carried one clause about the request size ceiling, and that clause drove the
   flash model of this relay into an unbounded response on every attempt, ten
   and more, across two prompt shapes. Rewording the goal removed the failure.
   The systemic fix is a maximum token bound on the proposer call, which the
   harness model client does not carry yet.
2. A per facet cost model at plan time. The proposer guessed budgets. The chain
   added the measured cost hint, about 2000 to 4000 tokens for a map agent and
   4000 to 6000 for a find agent, after the budget refusals of the second live
   run. The hint is in the prompt now and awaits its live exercise.
3. A window check beside the boot probe. The probe passed all four ladder sizes
   up to 20711 bytes at boot in every run. Minutes later the same path refused
   an 8914 byte fallback three times and, in the last run, refused a 2471 byte
   proposer call twice. The probe measures the path at boot. It says nothing
   about the next ten minutes. The chain rechecked the window once more after
   the reflection draft: a single 60 byte control call succeeded, and the mixed
   rerun that started seconds after it failed every call again, including the
   2471 byte proposer. A one call check is as much a snapshot as the boot
   ladder. The next iteration re-probes on admission failure and treats a size
   refusal as a reshape signal, as the swarm research already recommended.
4. A shared ledger read that separates the chains. The spend file carried
   249170 tokens from the earlier swarm research chain against its 400000 box
   guard. This chain tracked its own spend beside it. A resource view that
   serves more than one chain needs the allowance query to name the chain it
   counts.

## 4. What the next iteration needs

1. A decision member that reads the proposal and the executed plan separately.
   The mixed task recorded `orchestration.missed` because the executed plan was
   the fallback, while the model own choice was the correct one. The decision
   member should score the choice of the model, and a second member should score how
   the pipeline preserved or degraded it.
2. Validator refusals that carry the arithmetic. Which facet, which member, and
   for a budget refusal the product that exceeded the ceiling. A bounded
   re-propose repairs from numbers, not from a rule name.
3. The cost discipline in the proposer prompt, the researched verdict per
   strategy, so the find task choice can change without a code change.
4. The response bound on the proposer call and the re-probe on failure in the
   resource view.
5. The frontier strategy exercised live. It stayed validator tested in this
   chain, because no recorded task calls for it.

## 5. The spend and the records

The shared spend ledger stood at 249170 tokens before this chain. This chain
spent about 105000 provider tokens across five live runs, the boot probes, the
proposal diagnostics and the bisect runs, inside its 300000 ceiling. The
provider flakiness of the last window returned no token reports for its failed
calls, so the true spend sits a little above the ledger delta, as the research
limits already state.

The reflection states its own limits. The live map result is one run, not a
median. The find task ran three times and chose the same wrong shape each time,
which is a consistent measurement of one model on one relay, not a law about
models. The mixed task has no live pass to cite. The fixture runs prove the
plumbing. The probe numbers are path facts at one time. The vocabulary carries
no composed strategy name, so the mixed task reads its composed plan as a
mapreduce plan with a find core facet.
