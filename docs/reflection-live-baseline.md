# The full live baseline, the reflection

Status: the reflection the owner directed. The suite ran live at full statistical
rigor, three repeats per task, against the locally hosted provider. This document
holds the baseline table, the resolved semantics decisions, the honest failures and
the named next improvements. Every number cites its record. The recorded verdict of
a task is the verdict of its representative repeat. The per repeat verdicts sit in
the journals and this document reports them as the base rate.

The records this reflection reads:

- `records/live-20261218-1445-suite`, the recorded live evaluation, nine model tasks
  at three repeats, the two held out tasks included, suite 0.6.
- `records/fixture-20261218-1519-lane-fanout-reserved`, the lane fan out exercise at
  three repeats, fixture mode through the native exercise.
- `records/live-20261218-1444-consent-repeat` and
  `records/live-20261218-1445-consent-repeat`, the pre-flight smokes of the suite
  0.6 scenario fix, the first one recorded the defect the fix removed.
- `records/fixture-20261218-1444-suite`, the fixture smoke of the suite 0.6 checker.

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
   delegation. Each change is one prompt line and one dated task note.
2. A response bound and a wider repair window on the proposer call, so a no
   response window costs a re-propose and not the plan.
3. A coverage bound that tolerates one dropped facet, or a repair pass that re-asks
   the empty facets, for the map task at 32 facets.
4. A majority verdict member beside the representative repeat verdict, so a
   recorded evaluation at three repeats names the base rate in the record and not
   only in the journals.
5. The duplicate request ratio needs a canonical request document on the swarm
   ledger, so the efficiency block reads it on every task.
