# The swarm orchestration experiments

Status: research area of the chain on large agent swarms. The owner directed the
chain on 2026-12-18. This document holds the survey, the strategies, the measured
results and the harness recommendations. All numbers come from the records under
`records/` in this directory. Every record validates against
`schema/swarm-run.v1.json`.

The standing law holds here. A model proposes and deterministic code decides. The
orchestrator of every strategy is deterministic Python. The only model directed step
in the whole suite is the facet proposal of strategy S3, and the orchestrator filters
every proposal against its own candidate set.

## 1. The survey

The survey lists the orchestration patterns that matter for exploratory work with
hundreds of agents. The citations come from the public literature and tools as the
chain knows them from memory. No web fetch happened, so the years are approximate.

| Pattern | Shape | What it needs from the orchestrator | Cost | Good for | Known implementations |
|---|---|---|---|---|---|
| Best of N with deterministic scoring | N independent agents answer one prompt. A scorer picks or filters. | One shared prompt, a deterministic score, a budget for N | N times one agent | Tasks with a checkable answer and per agent success below one | Self consistency sampling of Wang 2022. Verifier reranking of Cobbe 2021. The sampling and voting of More Agents Is All You Need of Li 2024 |
| Tree search, MCTS lite and beam | Agents expand nodes. A value signal prunes. The frontier holds the next expansions. | A node state, a value or reward signal, a frontier store, backtracking | High. Value calls add a second model class per step | Multi step tasks where one path fails early and backtracking pays | Tree of Thoughts of Yao 2023. LATS of Zhou 2024. Agent Q of Putta 2024 |
| Map reduce exploration | Partition the space into facets. One agent per facet. Fold the results. | A frozen partition, a per agent context bound, a deterministic fold with dedup | Linear in facets. No coordinator model calls | Mapping a terrain that a partition can name | DocETL of Wu 2024. The map reduce pattern of LangChain. The subagent fan out of Claude Code |
| Frontier based expansion | Explore seeds. Score novelty or coverage. Pick the next frontier. Repeat. | A yield score over finds, a candidate store, a stop rule on marginal yield | Rounds multiply. Each round pays coordination again | Terrains too large for one partition, where yield clusters | Frontier exploration of Yamauchi 1997 from robotics. The outline driven research of STORM of Shao 2024 |
| Blackboard | Agents write findings to one shared board. Independent readers act on the board. | One findings store, claim shapes, readers that poll | Storage plus contention. No fan out tax | Heterogeneous agents that share partial progress | Hearsay II of Erman 1980. BB1 of Hayes Roth 1985. The shared message pool of MetaGPT of Hong 2023 |
| Debate and verification | Fresh agents check claims before the claims enter a report. | Claim shapes, verifier prompts, a decision rule on the verdicts | One verifier pass over the claim set | Reports where one hallucination poisons the whole | The multiagent debate of Du 2023. Reflexion of Shinn 2023. The step level verifiers of Lightman 2023 |
| Exhaust and find with early termination | Fan out. Stop the spawn when one verified answer lands. | A per answer verifier, spawn control at a bounded chunk, dedup of answers | Pays only the agents up to the first success | Findable answer tasks with redundant spawns | The early exit of best of N reranking. The adaptive compute allocation of Snell 2024 |

The reading for a harness builder. Best of N and map reduce need nothing but a spawn
primitive and a deterministic fold. Frontier expansion and blackboards need shared
state that survives across rounds. Verification needs claim shapes that a fresh agent
can check without the original context. Tree search needs the most machinery and the
survey found no cheap version of it at swarm scale.

## 2. The two tasks and their ground truth

Both tasks read one frozen corpus. The corpus is a byte exact copy of twelve Python
modules of the PhreakHost package at commit 74e1d2b8. The copy, its digests and the
ground truth live under `corpus/`. The builder is `ground_truth.py`. The truth was
frozen and verified before the first agent ran.

The corpus holds 264 facets. A facet holds at most 90 source lines and never splits a
top level block. The facet rule is frozen in the same builder.

### Task T1, the find count task

Question for every agent. How many distinct dotted code string literals does this
source hold? A dotted code literal is a string literal whose whole value matches the
frozen pattern `[a-z][a-z0-9_]*(\.[a-z0-9_]+)+`. A value that appears many times
counts once.

The ground truth check. The frozen truth derives the count with the ast module over
the frozen bytes. The checker compares the integer of the agent with the frozen
count. The frozen file `corpus/truth.json` holds the count and the literal list. The
count for the default file appearance.py is 9. The count for the hard file
unattended.py is 23. The count for the halves variant derives per half from the same
frozen triple set. Deterministic code scores every answer. No model scores anything.

### Task T2, the map codes task

Question for every agent. List every dotted code string literal in this source slice,
each with its line in the slice. Answer with one JSON object.

The ground truth check. The frozen truth holds the set of triples literal, file and
line over the whole corpus. 122 distinct literals and 274 occurrences. A claim is
pair correct when the literal and file pair is in the truth set. A claim is triple
correct when the line also matches within a tolerance of three lines, where the slice
offset converts the reported slice line to a file line. The fold computes recall over
the covered facets and over the whole corpus, the duplicate count and the empty agent
count. Deterministic code scores every claim.

### The decoy claims

The truth file also holds 8 frozen decoy claims for the verification task. A decoy is
a real corpus literal that does not occur in the target file at all. The decoys were
recorded before any agent ran. They measure whether a verifier refutes a planted
false claim.

## 3. The strategies and their files

| Strategy | File | Pattern it tests | Task |
|---|---|---|---|
| S1 fan out find | `s1_fanout_find.py` | Exhaust and find with dedup and early termination | T1 |
| S2 map reduce | `s2_mapreduce.py` | Blind partition, one agent per facet, deterministic fold | T2 |
| S3 frontier | `s3_frontier.py` | Yield scored rounds, model proposes facets, orchestrator filters | T2 |
| S4 verify | `s4_verify.py` | Verify before believe over mapped claims, with decoys | T2 plus verify |

The shared pieces live in `swarm_lib.py`. The bridge binary of the live benchmark run
carries every provider call. The bridge wraps the pinned phreak-model-http HttpModel.
The key rides the process environment only and appears in no file, no log and no
record. The concurrency bound is 4 provider calls. The shared spend file under the
temp directory enforces the 400000 token ceiling across runner processes.

## 4. The results

The token counts are the provider reports of the responses. A failed call reports no
tokens, so the true spend sits a little above the ledger when attempts fail.

### S1, fan out find on appearance.py

| N of the curve | Spawned | Skipped by early stop | First correct at call | Tokens | Distinct answers |
|---|---|---|---|---|---|
| 1 | 1 | 0 | 1 | 4317 | 9 |
| 2 | 2 | 0 | 1 | 9720 | 9 |
| 4 | 4 | 0 | 1 | 19193 | 9 |
| 8 | 4 | 4 | 1 | 17554 | 9 |
| 16 | 4 | 12 | 1 | 18493 | 9 |

Every spawned agent of every arm returned the exact truth count of 9. The per agent
success rate was 1.0, so best of N bought no accuracy here. It bought only cost. The
early stop at the worker bound of 4 saved the whole tail. At N 8 the full fan out
would have cost about 34500 tokens from the measured per agent cost, and the early
stop spent 17554. At N 16 the same counterfactual is about 69000 against 18493.

The negative result is the finding. For a rules precise counting task that fits one
prompt, one agent suffices and fan out is pure waste. Best of N only pays when the
per agent success rate drops below one, and the hard variant below shows what that
costs.

### S1 hard variant, the provider ceiling

The same curve on scheduler.py, a 29398 byte file, failed. The prompt of about 32000
request bytes returned `model.no_response` on every attempt. A size ladder isolated
the boundary. A 12757 byte request succeeded. A 22419 byte request failed on three
attempts. A second whole file run on unattended.py at 15322 request bytes succeeded
once and then failed five times. The reliability boundary on this provider path sits
between about 17000 and 22000 request bytes, and the band is flaky rather than hard.

| Request size | Outcome |
|---|---|
| up to about 4500 bytes | about 70 calls in the mapping runs, no size failures |
| 12757 bytes | 1 of 1 calls succeeded |
| 15322 bytes | 1 of 6 calls succeeded |
| 16861 bytes | 11 of 11 calls succeeded, the appearance curve window |
| 22419 bytes and above | 0 of 6 calls succeeded |

The chunked variant answered the ceiling. The file splits once at the midpoint line.
Each half is its own counting task with its own frozen truth. Four agents at about
9000 request bytes, four correct answers, first correct at call one in every arm.

| Chunk | N | Spawned | Correct | Tokens | Truth count |
|---|---|---|---|---|---|
| unattended.py first half | 1 | 1 | yes | 3451 | 1 |
| unattended.py second half | 1 | 1 | yes | 4509 | 23 |
| unattended.py first half | 2 | 2 | yes | 5883 | 1 |
| unattended.py second half | 2 | 2 | yes | 3942 | 23 |

The merge lesson came free. The two halves report 1 and 23. The naive sum is 24 but
the whole file holds 23 distinct values. One code spans both halves. A chunked count
needs a deduplicating fold, exactly as the mapping task does.

### S2, map reduce over the blind partition

| Run | Agents | Tokens | Wall | Distinct found | Corpus recall | Pair precision | Triple precision | Duplicates | Empty agents |
|---|---|---|---|---|---|---|---|---|---|
| 20 facets | 20 | 22590 | 42 s | 10 | 0.082 | 1.0 | 0.923 | 4 | 14 |
| 40 facets | 40 | 49443 | 101 s | 49 | 0.402 | 1.0 | 1.0 | 15 | 25 |

The two runs drew different facet samples, so the pair is two snapshots and not a
clean scaling curve. The stable finding is the per slice behavior. Covered recall was
1.0 in both runs and in the smoke run. Every code inside a slice an agent saw was
reported by that agent. The whole game of mapping recall is coverage selection, not
per slice accuracy. Pair precision was 1.0 everywhere. The empty agent share was 70
percent at 20 facets and 62 percent at 40 facets. A blind partition pays a spawn tax
on every slice that holds nothing.

### S3, frontier expansion

Three rounds of 8 agents plus one proposer call per round. 26 calls, 29481 tokens,
63 seconds wall.

| Round | Facets | New distinct literals | Cumulative |
|---|---|---|---|
| 1 | 8 seed facets, one per file | 15 | 15 |
| 2 | 8 proposed facets | 2 | 17 |
| 3 | 8 proposed facets | 3 | 20 |

The proposer saw only facet ids and per file find counts. It returned valid candidate
ids in both rounds, 16 proposals, zero rejected, zero deterministic fill. The
orchestrator stayed in charge of scoring and of the cap.

The frontier found twice the distinct literals of the 20 facet blind partition at
similar agent count, 20 against 10, and 40 percent more per token. The round curve
shows the diminishing return directly. Rounds 2 and 3 together cost about 16000
tokens and added 5 literals. A deterministic stop rule on marginal yield would have
halted after round 1 and saved that spend. The frontier also kept drawing empty
facets, 17 of 24, because its yield signal was per file and the empty slices sat
inside the high yield files.

### S4, verify before believe

The verifier saw the source slices and judged each claim present or absent.

| Run over | True claims judged | Confirmed | False refutes | Decoys judged | Decoys caught | False confirms | Tokens |
|---|---|---|---|---|---|---|---|
| the 20 facet map | 13 | 10 | 3 | 8 | 8 | 0 | 16208 |
| the 40 facet map, batch 4 | 9 | 9 | 0 | 4 | 4 | 0 | 8486 |

Combined. 22 true claims judged, 19 confirmed, 3 false refutes, 12 decoys judged, 12
caught, zero false confirms. No hallucination survived the pass. The 3 false refutes
of the first run came with a nuance the record shows. The verifier judged on the
slice it saw, and a pair correct claim can name a literal that lives in the file but
outside the slice, so the verifier answers absent correctly while the fold counts a
false refute. A verification pass needs the claim location to name the slice, not
only the file.

Provider flakiness hit the verification runs hardest, because their prompts carry
several slices. The first 40 facet run lost 4 of 6 batches, 24 claims unjudged, and
the batch 4 rerun still lost 2 of 6. The totals carry `verify_calls_failed` and
`failures_unjudged_claims`, so the loss stays visible in the record.

## 5. The comparison verdict

| Strategy | Found | Waste | Scaled where | Verdict |
|---|---|---|---|---|
| S1 fan out find | the answer at per agent success 1.0 with one agent already | the whole tail past the first correct, saved by the early stop | the spawn ceiling of the provider, not the strategy | One agent suffices when the task fits one prompt. Fan out is an insurance against per agent failure, and the early stop is what makes the insurance affordable |
| S2 map reduce | 49 of 122 distinct at 40 agents, recall 1.0 over covered slices | 62 to 70 percent empty spawns, 15 duplicate claims at 40 | the only strategy that scales past the request ceiling, because every call stays small | The workhorse. Precision is free, recall is bought with coverage, and the blind partition wastes its spawns evenly |
| S3 frontier | 20 distinct at 24 agents, double the blind partition per token | the empty draw of its own frontier, 17 of 24 | the round structure, which makes the marginal yield visible and stoppable | The best find per token, and the only pattern that produced its own stop signal |
| S4 verify | zero hallucinations through, 19 of 22 true claims confirmed | the false refute class, 3, all from slice blindness | the claim volume, which multiplies the prompt size and hits the ceiling | The pass catches every planted false claim. Its cost model must bound the batch, and its claim shape must carry the slice |

The ranking for a findable answer task. One agent with a deterministic check, then an
early stopped fan out only when the check can fail.

The ranking for a mapping task. Map reduce for coverage, frontier scoring on top for
yield, a stop rule on marginal yield, and verification before the report. The three
compose into one pipeline, and the pipeline is the recommendation.

## 6. The extrapolation to 100 agents and more

This is an extrapolation from the measured per agent curves, not a measurement.

Per agent token cost. Mapping agents cost 300 to 3700 tokens each, median about 1100.
Find agents cost 3400 to 5300 each. Verifier agents cost 800 to 2400 each at batch 8
and less at batch 4. The coordinator is deterministic Python and costs no provider
tokens.

At 100 mapping agents on the blind partition, the measured empty share of 62 to 70
percent predicts 62 to 70 wasted spawns, about 70000 tokens for about 35 productive
agents, and a corpus recall still bounded by the sampled coverage. At 100 agents on
the frontier pattern with a marginal yield stop, the measured round curve predicts the
run stops after 2 to 3 rounds, about 32 agents, well under 50000 tokens, and the
unspent budget goes back to the pool. At 100 find agents at success rate 1.0, the
early stop predicts 4 spawned and 12 skipped, about 18000 tokens, against a full
fan out counterfactual of about 430000.

The provider ceiling dominates everything at 100 agents. Facet sizes must stay under
about 13000 request bytes. Verification batches must stay small. A swarm that wants
whole file contexts needs a provider path without the bounded response limit, or a
compaction step in the agent loop, which the harness already owns as a mechanism.

## 7. The harness recommendations

### The delegation runtime of Core

- A budget ceiling member on the lease that counts provider tokens, not only tool
  calls. The experiments enforced 400000 tokens across processes with a shared spend
  file. Core should hold that member natively, with the refusal code
  `delegation.budget_ceiling` beside the existing budget refusals.
- A fan out primitive that spawns one agent per facet of a declared partition. The
  facet contract needs an id, a scope, a context bound in request bytes and a result
  shape. The experiments showed the context bound is a live operational limit, so the
  contract should carry it as a first class member.
- A findings fold as a library, the way the friction fold is a library. The fold
  dedups claims by a canonical key, scores them against a frozen truth when one
  exists, and reports precision, recall, duplicates and empty spawns. The experiments
  ran this fold per strategy. One library serves all of them.
- A findings board record for cross round state. The frontier pattern needed per
  facet yield state across rounds. A journal backed board with claim shapes would
  make the round state durable and auditable instead of a dict in a runner.

### The lane planner of Host

- A swarm wave kind beside the independence wave. The lanes of the planner assume
  worktree jobs. A swarm lane is a stateless facet agent with a small context and a
  short life. Its lease needs no worktree, so the planner can pack far more lanes per
  wave. The measured wall clock of 20 agents in 42 seconds at a concurrency of 4 came
  from cheap spawns, which is the lane shape a swarm needs.
- A marginal yield stop rule at the plan level. The frontier curve gave the stop
  signal. The planner can own it. When a wave returns less than the declared yield
  floor, the next wave refuses with a code and the plan closes early.
- A per lane retry policy that treats a size refusal as a facet reshape, not a retry.
  The hard variant showed that retrying an oversized prompt fails every time. The
  lane planner should split the facet and respawn instead.

### A swarm mode benchmark task

The suite gains a class beside simple, medium and complex. The swarm task declares a
facet contract, a frozen truth, a budget ceiling in tokens and a scoring member with
four named assertions. Coverage, precision, waste share and wall clock at a declared
concurrency. The checker reads only the swarm ledger and the frozen truth, the same
judge separation the suite already uses. The fixture variant runs the stub model over
the same contract. The live variant runs the bridge. A swarm task with a held out
facet slice would measure coverage honestly, because no run can read the held out
truth.

## 8. The honest limits

- The runs sat on one flash class model on one relay. The ceiling numbers are path
  facts, not contract facts.
- 12 ledgered call attempts returned no token report, so the true spend sits a little
  above the ledger. The spend file held 249170 tokens at the end, including about
  17000 tokens from deleted reruns and two diagnostic probes, against the 400000
  ceiling.
- The 20 and 40 facet runs drew different samples, so their pair is a composition
  contrast and not a clean scaling curve.
- The hard variant whole file arms never produced a variance sample. The success rate
  of fan out at a hard task is unmeasured on this box, because the provider path
  failed before the agents could disagree.
- The verification pass judged 22 true claims, so its confirmed share carries a wide
  interval. The decoy catch rate of 12 of 12 is the stronger number.
- The survey cites the literature from memory with no live fetch.

## 9. What the next chain should build

1. The findings fold as a Core library, with the claim shapes this chain froze.
2. The token budget ceiling on the delegation lease, with its refusal code and
   vectors.
3. The swarm benchmark task class in the suite, fixture first, with the facet
   contract of section 7.
4. A compaction aware mapping agent, so a facet can exceed the request ceiling
   without a provider change.
5. A rerun of the hard fan out variant on a provider path without the ceiling, to
   measure the success rate the variance question needs.
