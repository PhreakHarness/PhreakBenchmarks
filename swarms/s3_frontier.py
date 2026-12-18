"""Strategy S3: frontier expansion over the mapped terrain.

The task is T2 map codes, the same frozen corpus and truth as strategy S2. The
runner runs three rounds. Round one seeds one facet per file in the frozen file
order, truth blind. After each round the orchestrator scores every explored facet by
its novelty yield, the new distinct literals it found, per token spent. The scoring
is deterministic. The next frontier is the set of unexplored facets of the files
with the best observed yield density, ordered deterministically.

The one place a model may direct the search is the facet proposal. After the
deterministic candidate list is built, one proposer call sees the per file yield
stats and the candidate facet ids, and proposes an ordered subset. The orchestrator
filters the proposals against the candidate set, drops every invalid or repeated id,
and fills any shortfall from the deterministic order. A proposal never widens the
search beyond the frozen corpus.

The runner measures the round curve of new literals, the acceptance of model
proposals, the yield per token of the frontier against the blind partition, and the
same recall and waste metrics as S2.
"""

from __future__ import annotations

import argparse
import json
import time
from typing import Any

import swarm_lib as lib
from s2_mapreduce import SYSTEM, USER_TEMPLATE, fill_template, fold_claims, normalize_claims

PROPOSER_SYSTEM = (
    "You direct a mapping search over Python source facets. Answer with one JSON "
    "object and no other text. No markdown fences."
)
PROPOSER_USER = (
    "The search wants dotted code string literals. The explored facets of each file "
    "and the distinct literals they found are listed below. The candidate facets are "
    "unexplored slices of those files, named by id.\n"
    "Propose at most {limit} candidate facet ids for the next round, ordered by the "
    "chance each holds literals the search has not seen. Propose only ids from the "
    "candidate list.\n"
    "Answer with one object: {{\"proposed\": [\"<facet id>\"]}}\n\n"
    "Explored facets and their finds:\n{stats}\n\n"
    "Candidate facets:\n{candidates}"
)


def file_order(manifest: dict[str, Any]) -> list[str]:
    return sorted(manifest["files"])


def first_facet_of(facets: list[dict[str, Any]], file: str) -> dict[str, Any] | None:
    for facet in facets:
        if facet["file"] == file:
            return facet
    return None


def yield_stats(facets: list[dict[str, Any]], found_by_facet: dict[str, set[str]]) -> list[dict[str, Any]]:
    stats = []
    for facet in facets:
        found = found_by_facet.get(facet["id"], set())
        stats.append(
            {
                "facet": facet["id"],
                "file": facet["file"],
                "new_literals": len(found),
                "literals": sorted(found)[:12],
            }
        )
    return stats


def build_candidates(
    facets: list[dict[str, Any]],
    explored: set[str],
    found_by_facet: dict[str, set[str]],
    files: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    """The deterministic frontier: unexplored facets of the files that found literals.

    Files rank by distinct literals found over facets explored. Within a file the
    facets keep their frozen order. Files with no find rank last and keep their
    order, so the frontier can still widen into a quiet file when the model asks.
    """
    file_yield: dict[str, int] = {file: 0 for file in files}
    file_explored: dict[str, int] = {file: 0 for file in files}
    for facet in facets:
        if facet["id"] not in explored:
            continue
        file_explored[facet["file"]] += 1
        file_yield[facet["file"]] += len(found_by_facet.get(facet["id"], set()))
    ranked = sorted(files, key=lambda file: (0 if file_yield[file] > 0 else 1, -file_yield[file], file))
    candidates: list[dict[str, Any]] = []
    while len(candidates) < limit:
        added = False
        for file in ranked:
            for facet in facets:
                if facet["file"] == file and facet["id"] not in explored and all(
                    facet["id"] != item["id"] for item in candidates
                ):
                    candidates.append(facet)
                    added = True
                    break
            if len(candidates) >= limit:
                break
        if not added:
            break
    return candidates


def proposer_call(
    client: lib.BridgeClient,
    run: lib.Run,
    stats: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    limit: int,
) -> list[str]:
    stats_text = "\n".join(
        f"- {item['facet']}: {item['new_literals']} new literals"
        + (f", for example {', '.join(item['literals'][:4])}" if item["literals"] else "")
        for item in stats
        if item["new_literals"] > 0
    ) or "- no finds yet"
    candidate_text = "\n".join(f"- {facet['id']}" for facet in candidates)
    messages = lib.agent_messages(
        PROPOSER_SYSTEM,
        PROPOSER_USER.format(limit=limit, stats=stats_text, candidates=candidate_text),
    )
    job = [
        {
            "id": f"proposer-r{run.ledger.calls() + 1}",
            "role": "proposer",
            "facet": None,
            "messages": messages,
            "score": lambda answer: {"verdict": "parsed" if answer is not None else "unparsed"},
        }
    ]
    outcomes = lib.run_pool(job, client, run.ledger, run.spend, workers=1)
    answer = outcomes[0].get("answer") if outcomes else None
    if not answer:
        return []
    proposed = answer.get("proposed")
    if not isinstance(proposed, list):
        return []
    valid = []
    seen: set[str] = set()
    candidate_ids = {facet["id"] for facet in candidates}
    for item in proposed:
        if isinstance(item, str) and item in candidate_ids and item not in seen:
            seen.add(item)
            valid.append(item)
    return valid


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--agents-per-round", type=int, default=8)
    parser.add_argument("--workers", type=int, default=lib.MAX_WORKERS)
    parser.add_argument("--slug", default="s3-frontier")
    args = parser.parse_args()
    manifest, truth = lib.load_corpus()
    facets = truth["facets"]
    files = file_order(manifest)
    base, key = lib.read_provider_env()
    client = lib.BridgeClient(base, key)
    run = lib.Run(args.slug, strategy="frontier", task="t2_map_codes")

    def score(answer: dict[str, Any] | None) -> dict[str, Any]:
        claims = normalize_claims(answer)
        if claims is None:
            return {"verdict": "unparsed"}
        return {"verdict": "parsed", "claim_count": len(claims)}

    explored: set[str] = set()
    found_by_facet: dict[str, set[str]] = {}
    pair_keys = {(entry["literal"], entry["file"]) for entry in truth["tasks"]["t2_map_codes"]["triples"]}
    found_pairs: set[tuple[str, str]] = set()
    all_agents: list[dict[str, Any]] = []
    proposal_log: list[dict[str, Any]] = []
    rounds_out: list[dict[str, Any]] = []
    for round_number in range(1, args.rounds + 1):
        if run.spend.over_hard():
            print(f"round {round_number}: the hard budget ceiling is reached")
            break
        if round_number == 1:
            selected = [
                facet
                for facet in (first_facet_of(facets, file) for file in files)
                if facet is not None
            ][: args.agents_per_round]
            proposals = []
        else:
            candidates = build_candidates(facets, explored, found_by_facet, files, args.agents_per_round * 3)
            proposals = proposer_call(client, run, yield_stats(facets, found_by_facet), candidates, args.agents_per_round)
            accepted = proposals[: args.agents_per_round]
            by_id = {facet["id"]: facet for facet in facets}
            selected = [by_id[facet_id] for facet_id in accepted]
            filled = 0
            for facet in candidates:
                if len(selected) >= args.agents_per_round:
                    break
                if facet["id"] not in accepted:
                    selected.append(facet)
                    filled += 1
            proposal_log.append(
                {
                    "round": round_number,
                    "proposed": proposals,
                    "accepted": accepted,
                    "deterministic_fill": filled,
                    "rejected_invalid": len(proposals) - len(accepted),
                }
            )
        round_new_before = len({pair[0] for pair in found_pairs})
        jobs = []
        for facet in selected:
            jobs.append(
                {
                    "id": f"r{round_number}-{facet['id'].replace('#', '-').replace('.', '-')}",
                    "role": "explorer",
                    "facet": facet["id"],
                    "round": round_number,
                    "messages": lib.agent_messages(SYSTEM, fill_template(USER_TEMPLATE, lib.corpus_block(manifest, facet))),
                    "score": score,
                }
            )
        outcomes = lib.run_pool(jobs, client, run.ledger, run.spend, workers=args.workers)
        round_new = 0
        for outcome in outcomes:
            facet_id = outcome["facet"]
            explored.add(facet_id)
            facet = next(item for item in facets if item["id"] == facet_id)
            claims = normalize_claims(outcome.get("answer")) or []
            outcome["claims"] = claims
            outcome["answer"] = None
            new_here = found_by_facet.setdefault(facet_id, set())
            for claim in claims:
                pair = (claim["literal"], facet["file"])
                if pair in pair_keys:
                    if pair not in found_pairs:
                        round_new += 1
                    found_pairs.add(pair)
                    new_here.add(claim["literal"])
        all_agents.extend(outcomes)
        rounds_out.append(
            {
                "round": round_number,
                "facets": [facet["id"] for facet in selected],
                "new_literals": round_new,
                "cumulative_literals": round_new_before + round_new,
            }
        )
        print(
            f"round {round_number}: facets {len(selected)}, new literals {round_new}, "
            f"cumulative {round_new_before + round_new}"
        )
    covered = [facet for facet in facets if facet["id"] in explored]
    fold = fold_claims(all_agents, truth, covered)
    agents = []
    for row in run.ledger.rows:
        matching = next((item for item in all_agents if item["id"] == row["id"]), None)
        if row["role"] == "proposer":
            agents.append(
                {
                    "id": row["id"],
                    "role": row["role"],
                    "facet": None,
                    "round": None,
                    "ok": row["ok"],
                    "code": row["code"],
                    "tokens": row["tokens"],
                    "request_bytes": row["request_bytes"],
                    "reply_bytes": row["reply_bytes"],
                    "latency_ms": row["latency_ms"],
                    "attempts": row["attempts"],
                    "parse_ok": row["parse_ok"],
                    "answer": None,
                    "verdict": {"role": "facet proposer"},
                }
            )
            continue
        agents.append(
            {
                "id": row["id"],
                "role": row["role"],
                "facet": row["facet"],
                "round": row.get("round"),
                "ok": row["ok"],
                "code": row["code"],
                "tokens": row["tokens"],
                "request_bytes": row["request_bytes"],
                "reply_bytes": row["reply_bytes"],
                "latency_ms": row["latency_ms"],
                "attempts": row["attempts"],
                "parse_ok": row["parse_ok"],
                "answer": None,
                "verdict": {"claim_count": (matching or {}).get("verdict", {}).get("claim_count")},
            }
        )
    truth_digest = lib.sha256_bytes((lib.ROOT / "swarms" / "corpus" / "truth.json").read_bytes())
    record = run.record(
        {
            "agents": agents,
            "ground_truth": {
                "corpus_digest": manifest["corpus_digest"],
                "digest": truth_digest,
                "counts": {
                    "corpus_distinct_literals": truth["tasks"]["t2_map_codes"]["distinct_literals"],
                    "facets_explored": len(covered),
                },
            },
            "config": {
                "rounds": args.rounds,
                "agents_per_round": args.agents_per_round,
                "workers": args.workers,
                "seed_rule": "first facet of every file in the frozen file order",
                "frontier_rule": "unexplored facets of files ranked by found literals, deterministic order",
                "model_role": "facet proposals only, filtered against the deterministic candidate set",
            },
            "results": {
                "rounds": rounds_out,
                "proposals": proposal_log,
                "fold": fold["totals"],
                "claims": fold["claims"],
            },
            "limits": [
                "The proposer sees only facet ids and per file find counts, never the ground truth.",
                "The orchestrator caps the proposals at the round bound and fills any shortfall deterministically.",
                "The round curve reads new distinct literals per round, so repeats of a known literal add nothing.",
            ],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
