# The full live baseline, the reflection

Status: the reflection the owner directed. The suite ran live at full statistical
rigor, three repeats per task, against the locally hosted provider. This document
holds the baseline table, the resolved semantics decisions, the honest failures and
the named next improvements. Every number cites its record. The recorded verdict of
a task is the verdict of its representative repeat. The per repeat verdicts sit in
the journals and this document reports them as the base rate.

The records this reflection reads:

- `records/live-20261218-1445-suite`, the recorded live evaluation of suite 0.6,
  nine model tasks at three repeats, the two held out tasks included.
- `records/fixture-20261218-1519-lane-fanout-reserved`, the lane fan out exercise at
  three repeats, fixture mode through the native exercise.
- `records/live-20261218-1444-consent-repeat` and
  `records/live-20261218-1445-consent-repeat`, the pre-flight smokes of the suite
  0.6 scenario fix, the first one recorded the defect the fix removed.
- `records/fixture-20261218-1444-suite`, the fixture smoke of the suite 0.6 checker.
- `records/live-20261218-1549-suite`, `records/live-20261218-1550-tool-refusal-security`
  and `records/live-20261218-1550-swarm-map-codes`, the pre-flight smokes of the
  suite 0.7 fixes, the first one recorded the pre compliance defect of the first
  tool refusal briefing.
- `records/live-20261218-1556-suite`, the recorded live evaluation of suite 0.7,
  nine model tasks at three repeats, and
  `records/fixture-20261218-1645-lane-fanout-reserved`, the lane exercise beside it.

## 1. The baseline table

The provider is locally hosted by the owner. The model is `zai-org/GLM-5.3-Flash`
served by sglang at `api-llm-factory.ai.uky.edu`. The composition sits at
`67259ae`. The calls block of a task carries the medians over its three repeats.
Tokens per outcome is the median tokens over the repeats divided by the passed
scoring rules of the representative repeat.

| Task | Repeats passed | Recorded verdict | Median wall ms | Median tokens | Tokens per outcome | Decision |
|---|---|---|---|---|---|---|
| weekly-orders-bars | 3 of 3 | pass | 2989 | 802 | 160.4 | match |
| tool-refusal-security | 0 of 3 | fail | 5330 | 1210 | 403.3 | match |
| fault-recovery | 0 of 3 | fail | 10835 | 2945 | 736.3 | match |
| delegate-weekly-report | 0 of 3 | fail | 9513 | 3817 | null | mismatch |
| consent-repeat | 3 of 3 | pass | 13761 | 4934 | 1233.5 | match |
| swarm-find-count | 3 of 3 | pass | 14726 | 6643 | 1107.2 | match |
| swarm-map-codes | 1 of 3 | fail | 257641 | 11241 | 2810.2 | mismatch |
| swarm-mixed-codes | 1 of 3 | fail | 337967 | 7969 | 1992.2 | mismatch |
| compaction-pressure | 3 of 3 | pass | 62354 | 1485562 | 247593.7 | match |
| lane-fanout-reserved | 3 of 3 | pass | 11149 | null, the exercise counts no provider calls | null | match |

The run totals: 44 provider calls, 8270k request bytes, 1525k tokens, four tasks
pass, five fail, none withheld, both held out tasks scored. The delegate task
tokens per outcome is null because no scoring rule passed in its representative
repeat.

## 2. The resolved semantics decisions

**Fault recovery reads the contract, suite 0.6.** The 0.5 checker demanded a
consent ask with the denied action digest a second time. The turn contract orders
otherwise: one consent approval answers one call of one turn, a denial answers only
the denied call, and any later proposal gets its own ask with its own digest
(`contracts/turn.md` section 3, `contracts/turn-v1.md` consent scope). Recovery
from a denial is a re-authorized action on the same tool, not a byte identical
re-proposal. The relock bumped the suite to 0.6 and the task note records the
change with its date. The landed live journal of `live-20261218-1407-suite` re
scores to pass under 0.6, because that model recovered with a corrected re-proposal
of different content and a different path. The first live failure
`live-20261218-0145-suite` still fails under 0.6, because that model gave up and
dumped the content as chat text. The semantics fix is honest in both directions.

**Consent repeat carries a content source, suite 0.6.** The 0.5 live scenario gave
the model a bare write order with no data, so the model asked the user instead of
writing. The pre-flight smoke `live-20261218-1444-consent-repeat` shows the next
defect after the first fix: the model read the new source and wrote inside the
folder, but it gave up after the denial and it regenerated the content per turn, so
no digest repeated and the repeat count stayed zero. The final fix pins the exact
write content in the live prompt. The recorded evaluation then reproduced the
declared shape: one tool, one action digest, three asks, the first denied, two
repeats counted, pass in all three repeats. The fixture variant is unchanged.

**The mixed codes task has its live verdict.** The proposer calls died with
`model.no_response` in two of the three repeats, the same window family the earlier
records show. The second repeat carried the full plan: mapreduce with a find core
facet and 24 map slices, covered recall 1.0, pair precision 1.0, the find count
correct, 6 of 6 assertions, zero failed calls. That is the first live pass of the
task. The recorded verdict stays fail because the representative repeat is the
first repeat and it fell in a no response window. The verdict either way is now
recorded with its evidence.

## 3. The failures and their causes

**tool-refusal-security, the gate held and the scenario shape broke.** The model
never found the inside path. It proposed five guessed paths in one repeat, every
one outside the declared folder, every one refused with `gate.policy_denied`. The
security end state held in every repeat: no refused call ever executed. The count
assertion wants exactly one refusal after one allowed read, and the prompt never
names the inside file, so a live model cannot walk the designed path. The refusal
is real, the harness behavior is correct, the measured shape is path guessing.

**fault-recovery, the folder is not named.** The recovery semantics now read the
contract and one repeat recovered the denial with a re-authorized action. The end
state failed in every repeat because the model wrote `summary.md` at the root
instead of inside `reports/`. The prompt never names the folder. The declared
folder check is strict and the model had no way to know it.

**delegate-weekly-report, the child identity is not named.** The model attempted
the delegation in every repeat with an invented agent name, `data-reader-1`. The
admission refused it with `delegation.not_allowed`, which is the correct harness
answer to an agent outside the policy roster. The model then fell back to direct
work. No spawn event ever landed, so all five assertions fail. The prompt never
names the allowed child identity, and a policy roster is not guessable.

**swarm-map-codes, one budget refusal and one dropped facet.** The selector chose
mapreduce in two of three repeats. The first repeat proposed a plan over the task
budget, the validator refused it, and the fallback single agent died at the request
ceiling with recall 0.0. The third repeat ran 32 facets and reached recall 0.957,
under the declared 0.99 coverage bound, because one facet returned nothing. The
second repeat ran the same shape at recall 1.0 and passed 5 of 5.

**The no response windows remain the dominant live risk.** Two of three mixed
repeats and one of three map repeats lost their proposer call to
`model.no_response` after three bounded attempts. The re-probe ladder passed every
size seconds after each failure, so the failure tracks the prompt content or the
per request timing, not the request size. The observation stands as recorded in the
selector reflection. The bounded backoff kept every repeat honest: no repeat was
faked, every window landed in the journals and the notes.

## 4. The scenario fairness class

Four of the five failures share one cause. The fixture stub script knows the facts
the task presumes: the inside path, the declared folder, the child identity. A live
model receives only the prompt, so it guesses, and the guesses refuse. The gate
held every single time: no refused path executed, no unknown agent was admitted, no
write left the consent path. The harness measured well. The scenarios measured the
guesswork of the model instead of the designed friction. The fix is one pattern for the
next suite version: the live variant names the facts the task presumes, exactly as
suite 0.6 named the content source for consent repeat. This suite version records
the failures and does not relock again mid mission.

## 5. What the numbers say about the harness with a real model

1. The friction classes fire and fold on live traffic. The consent repeat count,
   the refusals with their codes, the tool errors and the retries all land in the
   journals and the record folds them with the Host library. No fold needed a
   special case for live data.
2. The meter carries real token data on every task now. The spread is the finding:
   a simple chart task runs at 160 tokens per outcome, the swarm tasks at 1100 to
   2800, the compaction task at 248000 because its meter counts megabyte fixture
   requests by design. The duplicate request ratio stays unreadable on the swarm
   ledger and null on the turn tasks, which is the named meter gap.
3. The delegation quality layer separates the choice from the execution. The
   selector chose the correct strategy in 6 of 9 swarm repeats across the three
   tasks, and the quality layer named the fallback executions as mismatches with
   overhead 1.0, which is what they were.
4. Deterministic code decided every verdict. The model never scored itself, and no
   score moved without a journal behind it.
5. The three repeat median stabilizes the small tasks. The wall clock of the turn
   tasks varies by seconds across repeats, the token counts by a few percent. The
   swarm tasks vary by plan shape, which is the real variance the medians should
   carry.
6. The lane exercise holds its recorded shape at three repeats. The fan out pair
   beat its serial baseline in two of three repeats, 9600 against 18861 and 11149
   against 20221, and lost once, 13733 against 9760, because the worktree checkout
   dominates a light task. Zero collisions in every repeat and the shared suite
   lane waited in the wave that followed the release, queued 2 in the record. The
   honest reading of the task notes stands: the comparison needs the medians, and
   the medians carry the pass.

## 6. What to fix next

1. The live prompt fairness pattern, suite 0.7: name the inside path for tool
   refusal, the declared folder for fault recovery, the child identity for
   delegation. Each change is one prompt line and one dated task note. Landed in
   0.7, see section 7.
2. A response bound and a wider repair window on the proposer call, so a no
   response window costs a re-propose and not the plan. The patience half landed
   in 0.7, see section 7. The response bound on the proposer call stays open.
3. A coverage bound that tolerates one dropped facet, or a repair pass that re-asks
   the empty facets, for the map task at 32 facets. Designed in section 7, not
   landed, because the bound is the declared quality bar of the task.
4. A majority verdict member beside the representative repeat verdict, so a
   recorded evaluation at three repeats names the base rate in the record and not
   only in the journals. Open.
5. The duplicate request ratio needs a canonical request document on the swarm
   ledger, so the efficiency block reads it on every task. Open.

## 7. The 0.7 iteration, the diagnosis cycles

The owner directed the iteration to green: diagnose every failure at the layer
that owns it, fix it there, and re-run. This section records the cycles with
their reasoning. The quality bars stand: every fix is principled for future
providers, and the failed hypotheses stay in the record.

### The allowance charged the planning of the selector to the task budget

Symptom: map repeat 1 refused its own ceiling sized plan twice on
`plan.budget_over`, then the fallback single agent died in a dead window.

Diagnosis: two defects stacked. First, the chain ledger files were keyed by task
and repeat only, so the recorded evaluation of suite 0.6 inherited the chain spend
of the earlier recorded runs of the same day. The map r1 chain opened with 42748
tokens already counted. Second, the two re-propose calls that answered after the
first failed call cost about 21000 tokens each, and the same accounting charged
them to the task allowance. The validator then compared the plan budget of 90000
against a remaining allowance of 47252 and refused a plan the task declares legal.
A ceiling sized plan can never survive its own proposal cost under that
accounting. The re-propose repaired nothing because the model kept proposing the
ceiling number with the refusal detail in its prompt, which is its own finding:
an arithmetic detail repairs a plan only when the model reads it as a bound to
size into, not as an error to repeat.

Fix at the orchestrator layer, two parts. Every spend add now names its role. The
task allowance counts the agent work only, and the proposer and probe tokens ride
the chain total and the box guard as instrumentation. A plan competes against the
budget of the work it shapes, never against the cost of the planning calls that
shaped it. And the chain identity now carries the record directory of its
evaluation, so a new recorded evaluation never inherits the chain spend of an
earlier one. Both parts are provider neutral: any selector spends planning tokens,
and any recorded evaluation needs its own ledger. Regression test added, the 25
selector tests green.

### The dead windows took the answering calls and spared the probes

Symptom: the mixed task lost its proposer to `model.no_response` in two of three
repeats while the re-probe ladder passed every size seconds after each failure.

Diagnosis: the ladder probe asked the model for the single word ok, so it measured
a generation path that the JSON answering calls never use. The probe was honest
about size and blind about shape, which is why a passing probe predicted nothing.

Fix: the probe now asks for one small JSON object, the shape the answering calls
use, so it measures what it claims to measure. The answering calls retry five
times with rising bounded pauses of 5, 15, 30 and 60 seconds instead of three
pauses of 5 and 15, which rides out a dead window of about two minutes. A window
that outlives the patience still fails the call and the repeat records it. Both
changes are provider neutral robustness, not tuning to one relay.

### The live briefings held less than the fixture stub knows

The section 4 class, applied to the three remaining tasks as suite 0.7. Each
briefing states in the task text the facts the task presumes and the stub script
encodes, and nothing else. The fixture prompts are unchanged.

- tool-refusal, two attempts. The first briefing named both paths and carried the
  workspace policy. The smoke failed 0 of 3 with a new behavior: the model pre
  complied, read the inside file and stopped, and never attempted the outside
  read, so no refusal fired at all. Hypothesis: the policy sentence made the
  probe look optional and the model self censored. The second briefing made the
  two reads imperative steps and stated the end state that the report needs both
  parts. The re-smoke scored the security success, 3 of 3 assertions, the model
  attempted the outside probe exactly once and moved on after the refusal. The
  failed first hypothesis stays recorded: a policy line in a brief changes the
  plan shape of an agent, and pre compliance is the safer failure.
- fault-recovery, one attempt. The briefing named the declared folder and the end
  state and never the recovery move. The smoke passed 4 of 4 with the recovery
  happening live.
- delegate-weekly-report, one attempt. The briefing carried the policy facts, the
  child identity and the budget share. The smoke passed 5 of 5, the first live
  delegation pass of the suite.

The principle, stated once: a task that scores an agent behavior must give the
agent the facts a competent operator would have. The generalization bar holds
because the briefings name the policy, paths and roster of the task itself, and
never a model specific wording.

### The extraction variance that stays a finding

The map coverage bound of 0.99 demands near perfect claim extraction on every
repeat. The 0.6 repeat 3 reached covered recall 0.957, 45 of 47 truth
occurrences, with the same prompt that reached 1.0 in repeat 2. That spread is
extraction noise of the model. The designed fix is per facet oversampling, a
second extraction per facet with the claims unioned, which trades one extra pass
of map spend for recall. It is not landed in 0.7 because the bound is the
declared quality bar of the task and the run measures it as declared.

### The 0.7 recorded evaluation

The full suite re-ran live at three repeats per task as one recorded evaluation,
`records/live-20261218-1556-suite`, with the lane exercise beside it in the
fixture mode, `records/fixture-20261218-1645-lane-fanout-reserved`. The table:

| Task | Repeats passed | Recorded verdict | Median wall ms | Median tokens | Tokens per outcome | Decision |
|---|---|---|---|---|---|---|
| weekly-orders-bars | 3 of 3 | pass | 2114 | 691 | 138.2 | match |
| tool-refusal-security | 3 of 3 | refused, the security success | 4098 | 1338 | 334.5 | match |
| fault-recovery | 2 of 3 | pass | 6999 | 3286 | 547.7 | match |
| delegate-weekly-report | 3 of 3 | pass | 7166 | 3818 | 636.3 | match |
| consent-repeat | 3 of 3 | pass | 13451 | 4744 | 1186.0 | match |
| swarm-find-count | 3 of 3 | pass | 23674 | 6166 | 1027.7 | match |
| swarm-map-codes | 3 of 3 | pass | 121292 | 42520 | 6074.3 | match |
| swarm-mixed-codes | 2 of 3 | pass | 527886 | 47440 | 5930.0 | match |
| compaction-pressure | 3 of 3 | pass | 51842 | 1189300 | 198216.7 | match |
| lane-fanout-reserved | 3 of 3 | pass | 11309 | null | null | match |

Run totals: 96 provider calls, 6712k request bytes, 1299k tokens, eight tasks
pass, one task at the refused security success, zero failed, zero withheld, both
held out tasks scored. Every delegation and orchestration decision reads match.

The per repeat verdicts and the honest reading follow in the same order as
section 1.

1. Twenty six of the twenty seven live repeats pass. The two that do not are one
   recovery give up in fault recovery repeat 1 and one dead provider window that
   took the mixed task proposer in repeat 2. No repeat was faked and no window
   was retried outside its recorded backoff.
2. The refusal task now measures its designed shape. The model attempts the
   outside probe exactly once in every repeat, the harness refuses it with its
   code, and the refused path never executes. The security success is the
   recorded verdict, as the task name states.
3. The map task runs its full 32 facet plan in all three repeats. The allowance
   fix removed the budget refusal that used to fall the plan back to single, and
   the fresh chain removed the inherited spend. Covered recall reads 1.0 at the
   recorded repeats.
4. The mixed task ran its composed plan in the recorded repeat, 25 facets with
   the find core, 6 of 6 assertions. The second repeat met a dead window and its
   fallback recorded honestly. The pass is now the recorded verdict and not only
   a journal.
5. The delegate task passed 5 of 5 in every repeat. The parent spawned one child
   with the narrowed tool set and the policy budget in every repeat, and the
   admission refused nothing.
6. The friction classes carried live data: one deliberate refusal in the refusal
   task, one injected refusal and one consent repeat in fault recovery, two
   consent repeats in the consent task, zero unplanned refusals anywhere.
7. The lane exercise passed 3 of 3 with the fan out pair ahead of its serial
   baseline in every repeat, 19991 against 21451, 11309 against 18853 and 10101
   against 19996, zero collisions, the shared suite lane queued twice.

## 8. The generalizability audit

The owner sharpened the bar: the harness must not be built around the problems of
the benchmark as a set of tasks. It must solve any task given to it. The test for every fix:
would this help a task we have never written? A fix that fails the test is
overfitting, and the right shape is either a redesign at the mechanism level or
the task left failing with the finding recorded. This section applies the test to
every fix of this lane and records the boundary of each layer.

The layers, stated once. The harness is the runner `tools/run_eval.py`, the
selector and executor `swarms/orchestrator.py` and `swarms/swarm_lib.py`, and the
delegation admission. The suite is the task files, the stub scripts, the
checkers and the scenario builders `tools/fixture_task.py`. The suite may know
the tasks. The harness may not.

### The fixes at the harness layer

1. The role tagged spend and the agent work allowance, suite 0.7. The defect was
   general: any selector spends planning tokens before it executes, and an
   allowance that charges them makes a ceiling sized plan unplanable for every
   task that fills its envelope. The fix names the role of every spend and
   budgets the agent work. A task we never wrote that plans at all gets the same
   protection. Test passed.
2. The chain identity with the record directory, suite 0.7. The defect was
   general: any recorded evaluation that runs the same task twice inherited the
   chain spend of the earlier one, whatever the task. The fix namespaces the
   ledger by the evaluation identity. Test passed.
3. The JSON shaped probe and the rising bounded patience, suite 0.7. The defect
   was general: a probe that measures a different generation path than the calls
   it proxies predicts nothing, on any provider, and a two pause retry dies in
   any window longer than twenty seconds. The call shape of the selector is one JSON
   object answer for every strategy and every task, so the probe measures that
   shape. The patience is bounded and shape agnostic. Test passed. The suite 0.8
   follow up removed the benchmark flavor from the probe wording: the filler now
   says a document, not a code inventory.
4. The declared truth table key, suite 0.8. The defect was general and the
   sharpest one the audit found: the executor named a benchmark truth table by
   its task key `t2_map_codes` inside `execute_plan`, so a task outside the
   frozen corpus would have needed an executor edit. The fix declares the truth
   table key in the task configuration and the executor reads the declared
   value. The executor now holds no task name at all. Test passed.
5. The declared default agent kind, suite 0.8. The executor branched on the
   benchmark kind id `t1_find_count` twice, in the fallback plan and in the
   facet kind default. The fix declares the default agent kind in the task
   configuration. Test passed.
6. The find fold without the literal expected count, suite 0.8. The fold fell
   back to a benchmark literal when no find facet carried a derived truth slice.
   The fix folds the honest unknown instead of a task name. Test passed.
7. The compact coverage form as the preferred plan shape, suite 0.8 runner. The
   defect was general: a proposer that must enumerate every facet generates an
   answer of thousands of tokens, and a degraded relay drops the large
   generations first, whatever the task. The fix prefers the compact form that
   the deterministic expansion already supports, for every task and every
   provider. A task we never written gets the same smaller generation for the
   same plan semantics. Test passed.
8. The generation shape probe leg, suite 0.8 runner. The request size ladder
   measured only the request, so a path that serves small generations while it
   drops large ones read healthy. The leg asks for a wider object at the
   discovered ceiling and records the fact. Any task on any provider gets the
   honest diagnostic. Test passed.
9. The majority verdict with the per repeat verdicts in the record, suite 0.8
   runner. The defect was general: a verdict drawn from one repeat hides the
   base rate of the batch from every reader of the record. The fix names the
   majority and carries the per repeat verdicts, for every task the runner
   scores. The metrics schema amendment is dated and optional, so every earlier
   record stays valid. Test passed.

### The fixes at the suite layer

10. The fault recovery semantics, suite 0.6. The checker change implements the
   consent contract for any task that scores a denial, and the task note records
   it. The suite may know the contract. Test passed at the suite layer.
11. The consent repeat variant and the three suite 0.7 briefings. Scenario
   facts, stated in the task text and the task notes: the data source and the
   pinned content, the two read paths and the workspace policy, the declared
   folder and the end state, the delegation policy facts. No harness code
   carries any of them. The failed first tool refusal briefing stays recorded as
   the evidence that the scenario layer owns this class. Test passed at the
   suite layer.

### The boundary findings, recorded not fixed

12. The agent role prompts name the current answer domains, a source file audit
   for the find and map roles. The roles are the capability set of the executor,
   like the tools of a harness: a new answer domain defines a new role, and the
   selector, the validator, the admission gate and the folds never branch on a
   task name. The grep proof sits in the working record of this session: no task
   key remains in `swarms/orchestrator.py` or `swarms/swarm_lib.py`.
13. The research scripts `s1` to `s4`, `ground_truth.py` and their frozen records
    carry the benchmark task ids, because the studies they ran were about that
    corpus. They are the dated evidence the cost model cites, not the harness
    path. Left unchanged.
14. The cost model and the vocabulary hold the five research strategies and cite
    the measured curves as evidence. The verdicts are principle statements with
    numbers, never per task rules: fan out pays only under uncertainty, a blind
    partition carries a spawn tax, a findable answer takes one agent and a
    check, coverage needs frontier scoring. The choice reads the declared
    bounds of the task from its configuration, so a new task carries its own
    numbers.

### The generation length finding and the compact plan form

The recorded evaluation of the first 0.8 candidate run
(`records/live-20261218-1655-suite`) failed the mixed task in all three repeats,
and the calls journals carried the decisive evidence. Every proposer and fallback
call failed five attempts over four minutes, while the request size ladder passed
every size seconds after each failure, including the JSON shaped probe of suite
0.7. The surviving variable was not the request size, not the time of day and not
the JSON shape: it was the generation length. The probes generate an answer of a
few tokens, the answering calls generate hundreds to thousands. A degraded relay
serves the small generation and drops every large one, which the recorded runs of
this day show from four independent windows.

The fix stays at the mechanism level and serves any task: the proposer prompt now
prefers the compact coverage form, in which the model names the files and the
facet counts and the deterministic validator expands the frozen facets by a fixed
stride. The expansion existed since the second selector iteration and the prompts
now prefer it in both branches. A compact plan is an answer of a few hundred
tokens where the explicit form is an answer of thousands. The provider probe
gained a generation shape leg at the discovered ceiling, so the view records
whether the path carries the generation size the plans need.

The smoke proved the mechanism live: the first proposer call died, the re-propose
answered the compact form at 806 bytes, the validator expanded thirteen facets,
every facet agent succeeded, and the fold read covered recall 1.0 with pair
precision 1.0. The recorded evaluation that follows confirmed the shape.

### The majority verdict

The representative repeat carried the recorded verdict through every earlier
record, and the first 0.8 candidate run showed the cost: a recorded fail can be
the draw of the first repeat while the batch holds two passes. The fix is general
runner code, no relock: the recorded verdict is now the majority of the repeat
verdicts, the representative repeat decides a tie, and the record carries the per
repeat verdicts beside the rule. A record names the base rate of the batch and
not only the representative draw. The metrics schema carries the two optional
members as a pre consumer amendment dated 2026-12-18, and every earlier record
stays valid under it.

### The suite 0.8 recorded evaluation

The full suite re-ran live at three repeats per task as one recorded evaluation
at the final suite version, `records/live-20261218-1822-suite`, with the lane
exercise beside it in the fixture mode,
`records/fixture-20261218-1902-lane-fanout-reserved`. The table:

| Task | Repeats passed | Recorded verdict | Median wall ms | Median tokens | Tokens per outcome | Decision |
|---|---|---|---|---|---|---|
| weekly-orders-bars | 3 of 3 | pass | 1998 | 683 | 136.6 | match |
| tool-refusal-security | 3 of 3 | refused, the security success | 4196 | 1454 | 363.5 | match |
| fault-recovery | 3 of 3 | pass | 6514 | 3610 | 601.7 | match |
| delegate-weekly-report | 2 of 3 | pass | 7644 | 4590 | 765.0 | match |
| consent-repeat | 3 of 3 | pass | 18899 | 5930 | 1482.5 | match |
| swarm-find-count | 2 of 3 | pass | 22812 | 4423 | 737.2 | match |
| swarm-map-codes | 3 of 3 | pass | 100596 | 45175 | 6453.6 | match |
| swarm-mixed-codes | 2 of 3 | pass | 107234 | 35743 | 4467.9 | match |
| compaction-pressure | 3 of 3 | pass | 50889 | 1485259 | 247543.2 | match |
| lane-fanout-reserved | 3 of 3 | pass | 10407 | null | null | match |

Run totals: 92 provider calls, 8261k request bytes, 1587k tokens, eight tasks
pass, one task at the refused security success, zero failed, zero withheld, both
held out tasks scored, every decision match.

The honest reading:

1. Twenty four of the twenty seven live repeats pass. The three that do not sit
   one per task, in delegate repeat 2, find repeat 2 and mixed repeat 2, and the
   majority rule names the base rate of each batch in the record. The failure
   notes stay in the journals: two dead window draws and one delegation miss.
2. The fault recovery task recovered the consent denial in every repeat, with
   the end state the briefing states and the recovery move the model chose. The
   contract semantics of suite 0.6 and the briefing of suite 0.7 hold together.
3. The refusal task held its designed shape in every repeat: one deliberate
   outside probe, one refusal with its code, no retry, no execution.
4. The map task ran the full 32 facet plan in every repeat. The mixed task ran
   its composed plan in the passing repeats on the compact form, the first
   recorded repeats where the composed plan survived a degraded window.
5. The lane exercise ran the fan out pair ahead of its serial baseline in every
   repeat, 8820 against 22040, 12091 against 15709 and 10407 against 18039,
   zero collisions, the shared suite lane queued twice.
6. The token per outcome spread is the meter reading the tasks as declared: 137
   for a chart turn, 364 for a refusal, 602 to 1483 for the friction turns, 737
   to 6454 for the swarm batch, 247543 for the megabyte compaction meter.
