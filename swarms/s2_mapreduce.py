"""Strategy S2: map reduce space mapping over a frozen facet partition.

The task is T2 map codes over the frozen corpus. The corpus holds 264 facets of at
most 90 lines each. The partition is the frozen facet list. The runner samples K
facets with a fixed stride, so the sample never reads the ground truth. One agent
maps one facet. The fold is deterministic: it parses the claims, dedups them across
agents by the (literal, file) pair and scores every claim against the frozen triple
set. The line member scores with the frozen tolerance.

The runner measures: agents, tokens, wall clock, claims, claim precision at the pair
level and at the triple level, recall over the covered facets, recall over the whole
corpus, duplicate claims, and the empty facets that spawned an agent for nothing.
The empty facets are the waste signal of a blind partition: the partition cannot
know which slices hold codes.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import swarm_lib as lib

SYSTEM = (
    "You map one slice of a Python source file for a code inventory. Answer with one "
    "JSON object and no other text. No markdown fences."
)
USER_TEMPLATE = (
    "List every dotted code string literal in the source slice below. A dotted code "
    "literal is a string literal whose whole value follows one shape. It starts with a "
    "lowercase letter. The rest is lowercase letters, digits or underscores. It holds at "
    "least one dot, and every segment between dots follows the same shape. "
    "Examples: tool.missing_file and gate.policy_denied. A version like 1.2 is not one.\n"
    "Ignore dotted names that are not string literals. Report the line of each literal "
    "counting from the start of the slice, where the first line of the slice is line 1.\n"
    "If the slice holds none, return an empty list.\n"
    "Answer with one object: "
    "{\"codes\": [{\"literal\": \"<literal>\", \"line\": <int>}], \"notes\": \"<short>\"}\n\n"
    "{slice}"
)

# The answer shape carries literal braces, so the template never passes through str.format.
def fill_template(template: str, slice_text: str) -> str:
    return template.replace("{slice}", slice_text)


def normalize_claims(answer: dict[str, Any] | None) -> list[dict[str, Any]] | None:
    if answer is None:
        return None
    codes = answer.get("codes")
    if not isinstance(codes, list):
        return []
    claims = []
    for entry in codes:
        if not isinstance(entry, dict):
            continue
        literal = entry.get("literal")
        line = entry.get("line")
        if not isinstance(literal, str) or not literal:
            continue
        if not isinstance(line, int) or isinstance(line, bool):
            line = None
        claims.append({"literal": literal, "line": line})
    return claims


def fold_claims(
    agents: list[dict[str, Any]],
    truth: dict[str, Any],
    covered: list[dict[str, Any]],
) -> dict[str, Any]:
    facet_truth = truth["facet_truth"]
    triples = truth["tasks"]["t2_map_codes"]["triples"]
    pair_keys = {(entry["literal"], entry["file"]) for entry in triples}
    lines_by_pair: dict[tuple[str, str], list[int]] = {}
    for entry in triples:
        lines_by_pair.setdefault((entry["literal"], entry["file"]), []).append(entry["line"])
    tolerance = truth["tasks"]["t2_map_codes"]["line_tolerance"]
    facet_by_id = {facet["id"]: facet for facet in covered}
    covered_truth = sum(len(facet_truth[facet["id"]]) for facet in covered)
    claims: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    duplicate_claims = 0
    empty_agents = 0
    pair_correct = 0
    triple_correct = 0
    found_pairs: set[tuple[str, str]] = set()
    for agent in agents:
        claims_now = agent.get("claims") or []
        if not claims_now:
            empty_agents += 1
        facet = facet_by_id.get(agent["facet"]) if isinstance(agent["facet"], str) else agent["facet"]
        for claim in claims_now:
            literal = claim["literal"]
            pair = (literal, facet["file"])
            if pair in seen_pairs:
                duplicate_claims += 1
                continue
            seen_pairs.add(pair)
            reported = claim.get("line")
            in_truth = pair in pair_keys
            line_ok = False
            if in_truth and isinstance(reported, int):
                absolute = facet["start_line"] - 1 + reported
                line_ok = any(abs(absolute - real) <= tolerance for real in lines_by_pair[pair])
            claims.append(
                {
                    "literal": literal,
                    "file": facet["file"],
                    "facet": facet["id"],
                    "reported_line": reported,
                    "pair_correct": in_truth,
                    "line_correct": line_ok,
                    "agent": agent["id"],
                }
            )
            if in_truth:
                pair_correct += 1
                if line_ok:
                    triple_correct += 1
                found_pairs.add(pair)
    covered_found = 0
    for facet in covered:
        for entry in facet_truth[facet["id"]]:
            if (entry["literal"], facet["file"]) in found_pairs:
                covered_found += 1
    distinct_found = len({literal for literal, _ in found_pairs})
    corpus_distinct = truth["tasks"]["t2_map_codes"]["distinct_literals"]
    return {
        "claims": claims,
        "totals": {
            "claims": len(claims),
            "duplicate_claims": duplicate_claims,
            "pair_correct": pair_correct,
            "triple_correct": triple_correct,
            "claim_precision_pair": round(pair_correct / len(claims), 3) if claims else None,
            "claim_precision_triple": round(triple_correct / len(claims), 3) if claims else None,
            "covered_truth_occurrences": covered_truth,
            "covered_recall": round(covered_found / covered_truth, 3) if covered_truth else None,
            "distinct_literals_found": distinct_found,
            "corpus_recall": round(distinct_found / corpus_distinct, 3) if corpus_distinct else None,
            "empty_agents": empty_agents,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--facets", type=int, default=20, help="how many facets the partition samples")
    parser.add_argument("--workers", type=int, default=lib.MAX_WORKERS)
    parser.add_argument("--slug", default="s2-mapreduce")
    args = parser.parse_args()
    manifest, truth = lib.load_corpus()
    facets = truth["facets"]
    step = max(1, len(facets) // args.facets)
    covered = [facets[index] for index in range(0, len(facets), step)][: args.facets]
    base, key = lib.read_provider_env()
    client = lib.BridgeClient(base, key)
    run = lib.Run(args.slug, strategy="mapreduce", task="t2_map_codes")

    def score(answer: dict[str, Any] | None) -> dict[str, Any]:
        claims = normalize_claims(answer)
        if claims is None:
            return {"verdict": "unparsed"}
        return {"verdict": "parsed", "claim_count": len(claims)}

    jobs = []
    for facet in covered:
        jobs.append(
            {
                "id": f"map-{facet['id'].replace('#', '-').replace('.', '-')}",
                "role": "mapper",
                "facet": facet["id"],
                "messages": lib.agent_messages(SYSTEM, fill_template(USER_TEMPLATE, lib.corpus_block(manifest, facet))),
                "score": score,
            }
        )
    agents_out = lib.run_pool(jobs, client, run.ledger, run.spend, workers=args.workers)
    for outcome in agents_out:
        outcome["claims"] = normalize_claims(outcome.get("answer"))
        outcome["answer"] = None
    fold = fold_claims(agents_out, truth, covered)
    agents = []
    for row in run.ledger.rows:
        matching = next((item for item in agents_out if item["id"] == row["id"]), {})
        agents.append(
            {
                "id": row["id"],
                "role": row["role"],
                "facet": row["facet"],
                "ok": row["ok"],
                "code": row["code"],
                "tokens": row["tokens"],
                "request_bytes": row["request_bytes"],
                "reply_bytes": row["reply_bytes"],
                "latency_ms": row["latency_ms"],
                "attempts": row["attempts"],
                "parse_ok": row["parse_ok"],
                "answer": None,
                "verdict": {"claim_count": matching.get("verdict", {}).get("claim_count")},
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
                    "covered_facets": len(covered),
                },
            },
            "config": {
                "facet_sample_rule": f"every {step}th facet of the frozen list",
                "facets": [facet["id"] for facet in covered],
                "workers": args.workers,
            },
            "results": {
                "fold": fold["totals"],
                "claims": fold["claims"],
                "facet_yield": [
                    {
                        "facet": facet["id"],
                        "file": facet["file"],
                        "lines": facet["lines"],
                        "truth_codes": len(truth["facet_truth"][facet["id"]]),
                        "claims": sum(
                            1 for claim in fold["claims"] if claim["facet"] == facet["id"]
                        ),
                    }
                    for facet in covered
                ],
            },
            "limits": [
                "The fold dedups claims by the literal and file pair and keeps the first report.",
                "The line member of a claim scores against the slice start offset with the frozen tolerance.",
                "The facet sample never reads the ground truth, so empty facets are a measured waste signal.",
            ],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
