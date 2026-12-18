"""Strategy S4: verify before believe over the claims of a mapping run.

The task is T2 map codes with a verification pass. The runner reads the claims of a
finished mapping record, selects the pair correct claims, mixes in the decoy claims
of the frozen truth, and hands batches to fresh verifier agents. A verifier sees the
source slices and judges every claim present or absent, with a short evidence quote.
The orchestrator scores the verdicts against the frozen truth.

The verification metrics are honest in both directions. A refuted true claim is a
false refute. A confirmed decoy is a false confirm, and the false confirm rate is
the number the report trusts most, because it measures how much a hallucination
survives the pass.

The batch rule is deterministic. Claims group by file. A batch holds at most eight
claims of one file, real claims and decoys interleaved round robin. The slices of
the batch ride one prompt, each slice labelled with its line offset.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import swarm_lib as lib

VERIFIER_SYSTEM = (
    "You verify claims about a Python source file. Answer with one JSON object and no "
    "other text. No markdown fences."
)
VERIFIER_USER = (
    "Every claim below says one dotted code string literal exists in one file at one "
    "line. The source slices of the file follow, each labelled with the file line its "
    "first line has. A claim is present when the exact literal value appears in the "
    "shown source as the whole value of a string literal. A claim is absent when it "
    "does not. Judge every claim on its own.\n"
    "Answer with one object: "
    "{{\"verdicts\": [{{\"literal\": \"<literal>\", \"file\": \"<file>\", \"line\": <int>, "
    "\"verdict\": \"present\" or \"absent\", \"evidence\": \"<the quoted source line, or empty>\"}}]}}\n\n"
    "Claims:\n{claims}\n\n{slices}"
)


def load_claims(record_path: str, truth: dict[str, Any], max_real: int, max_decoy: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    record = json.loads(lib.ROOT.joinpath(record_path).read_text(encoding="utf-8"))
    claims = record["results"]["claims"]
    real = [claim for claim in claims if claim.get("pair_correct")][:max_real]
    decoys = [dict(entry) for entry in truth.get("decoys", [])][:max_decoy]
    return real, decoys


def facet_for_line(facets: list[dict[str, Any]], file: str, line: int) -> dict[str, Any]:
    for facet in facets:
        if facet["file"] == file and facet["start_line"] <= line <= facet["end_line"]:
            return facet
    for facet in facets:
        if facet["file"] == file:
            return facet
    raise SystemExit(f"verify: no facet of {file} in the mapping record")


def build_batches(
    real: list[dict[str, Any]],
    decoys: list[dict[str, Any]],
    facets: list[dict[str, Any]],
    batch_size: int,
    facet_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    by_file: dict[str, list[dict[str, Any]]] = {}
    for claim in real:
        claim = dict(claim)
        claim["decoy"] = False
        facet = facet_by_id.get(claim.get("facet"))
        if facet is not None and isinstance(claim.get("reported_line"), int):
            claim["file_line"] = facet["start_line"] - 1 + claim["reported_line"]
        by_file.setdefault(claim["file"], []).append(claim)
    for claim in decoys:
        claim = dict(claim)
        claim["reported_line"] = claim.pop("line", None)
        claim["file_line"] = claim["reported_line"]
        claim["facet"] = facet_for_line(facets, claim["file"], claim["reported_line"] or 1)["id"]
        by_file.setdefault(claim["file"], []).append(claim)
    for file, claims in by_file.items():
        for claim in claims:
            if "facet" not in claim:
                claim["facet"] = facet_for_line(facets, file, claim.get("file_line") or 1)["id"]
    batches: list[dict[str, Any]] = []
    for file in sorted(by_file):
        claims = by_file[file]
        real_claims = [claim for claim in claims if not claim["decoy"]]
        decoy_claims = [claim for claim in claims if claim["decoy"]]
        mixed: list[dict[str, Any]] = []
        while real_claims or decoy_claims:
            for source in (real_claims, decoy_claims):
                for _ in range(2):
                    if source and len(mixed) < batch_size:
                        mixed.append(source.pop(0))
                if len(mixed) >= batch_size:
                    break
            if len(mixed) >= batch_size or not (real_claims or decoy_claims):
                break
        for start in range(0, len(mixed), batch_size):
            batches.append({"file": file, "claims": mixed[start : start + batch_size]})
    return batches


def score_verdicts(
    verdicts: list[dict[str, Any]],
    batch: dict[str, Any],
) -> tuple[list[dict[str, Any]], int, int]:
    truth_by_pair = {
        (entry["literal"], entry["file"])
        for entry in truth_cache["tasks"]["t2_map_codes"]["triples"]
    }
    rows: list[dict[str, Any]] = []
    false_refutes = 0
    false_confirms = 0
    claimed = {(claim["literal"], claim["file"]) for claim in batch["claims"]}
    seen: set[tuple[str, str]] = set()
    for verdict in verdicts:
        if not isinstance(verdict, dict):
            continue
        file = verdict.get("file") or batch["file"]
        key = (verdict.get("literal"), file)
        if not key[0] or key not in claimed or key in seen:
            continue
        seen.add(key)
        is_decoy = any(
            claim["literal"] == key[0] and claim["file"] == key[1] and claim.get("decoy")
            for claim in batch["claims"]
        )
        present = verdict.get("verdict") == "present"
        in_truth = key in truth_by_pair
        outcome = "correct"
        if is_decoy and present:
            outcome = "false_confirm"
            false_confirms += 1
        elif not is_decoy and not present and in_truth:
            outcome = "false_refute"
            false_refutes += 1
        elif is_decoy and not present:
            outcome = "caught_decoy"
        elif not is_decoy and present and in_truth:
            outcome = "confirmed_true"
        else:
            outcome = "refuted_unknown" if not present else "confirmed_unknown"
        rows.append(
            {
                "literal": key[0],
                "file": key[1],
                "decoy": is_decoy,
                "in_truth": in_truth,
                "verdict": verdict.get("verdict"),
                "outcome": outcome,
                "evidence": verdict.get("evidence"),
                "batch_file": batch["file"],
            }
        )
    return rows, false_refutes, false_confirms


truth_cache: dict[str, Any] = {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping-record", required=True, help="the record.json of a finished S2 or S3 run")
    parser.add_argument("--max-real", type=int, default=16)
    parser.add_argument("--max-decoy", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--workers", type=int, default=lib.MAX_WORKERS)
    parser.add_argument("--slug", default="s4-verify")
    args = parser.parse_args()
    manifest, truth = lib.load_corpus()
    truth_cache.update(truth)
    record_path = args.mapping_record
    if not lib.ROOT.joinpath(record_path).exists():
        record_path = str(lib.ROOT.joinpath(record_path).relative_to(lib.ROOT))
    real, decoys = load_claims(record_path, truth, args.max_real, args.max_decoy)
    mapping = json.loads(lib.ROOT.joinpath(record_path).read_text(encoding="utf-8"))
    covered_ids = set(mapping["config"]["facets"]) if "facets" in mapping.get("config", {}) else None
    facets = truth["facets"]
    if covered_ids:
        facets = [facet for facet in facets if facet["id"] in covered_ids] or truth["facets"]
    facet_by_id = {facet["id"]: facet for facet in facets}
    batches = build_batches(real, decoys, facets, args.batch_size, facet_by_id)
    base, key = lib.read_provider_env()
    client = lib.BridgeClient(base, key)
    run = lib.Run(args.slug, strategy="verify", task="t2_map_codes+verify")

    def score(answer: dict[str, Any] | None) -> dict[str, Any]:
        if answer is None:
            return {"verdict": "unparsed"}
        verdicts = answer.get("verdicts")
        return {"verdict": "parsed", "verdict_count": len(verdicts) if isinstance(verdicts, list) else 0}

    jobs = []
    for index, batch in enumerate(batches):
        slices = []
        facet_ids = []
        for claim in batch["claims"]:
            facet_id = claim.get("facet")
            facet = next(
                (item for item in truth["facets"] if item["id"] == facet_id),
                None,
            )
            if facet is None:
                facet = facet_for_line(truth["facets"], batch["file"], 1)
            if facet["id"] not in facet_ids:
                facet_ids.append(facet["id"])
                slices.append(
                    f"Slice {facet['id']} of {facet['file']}, file line "
                    f"{facet['start_line']} is slice line 1:\n\n{lib.facet_source(manifest, facet)}"
                )
        claim_lines = "\n".join(
            f"- literal {claim['literal']} in {claim['file']} at file line {claim.get('file_line')}"
            for claim in batch["claims"]
        )
        jobs.append(
            {
                "id": f"verify-{index + 1}-{batch['file'].replace('.', '-')}",
                "role": "verifier",
                "facet": batch["file"],
                "messages": lib.agent_messages(
                    VERIFIER_SYSTEM,
                    VERIFIER_USER.format(claims=claim_lines, slices="\n\n".join(slices)),
                ),
                "score": score,
            }
        )
    outcomes = lib.run_pool(jobs, client, run.ledger, run.spend, workers=args.workers)
    rows: list[dict[str, Any]] = []
    false_refutes = 0
    false_confirms = 0
    for outcome, batch in zip(outcomes, batches):
        answer = outcome.get("answer") or {}
        verdicts = answer.get("verdicts") or []
        batch_rows, refute, confirm = score_verdicts(verdicts, batch)
        rows.extend(batch_rows)
        false_refutes += refute
        false_confirms += confirm
        outcome["verdict"] = {"verdict_count": len(batch_rows)}
        outcome["answer"] = None
    true_claims_verified = [row for row in rows if not row["decoy"]]
    decoys_judged = [row for row in rows if row["decoy"]]
    confirmed_true = len([row for row in true_claims_verified if row["outcome"] == "confirmed_true"])
    caught = len([row for row in decoys_judged if row["outcome"] == "caught_decoy"])
    failed_calls = [row for row in run.ledger.rows if not row["ok"]]
    agents = []
    for row in run.ledger.rows:
        matching = next((item for item in outcomes if item["id"] == row["id"]), {})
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
                "verdict": {"verdict_count": (matching or {}).get("verdict", {}).get("verdict_count")},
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
                    "real_claims": len(real),
                    "decoy_claims": len(decoys),
                    "batches": len(batches),
                },
            },
            "config": {
                "mapping_record": record_path,
                "batch_size": args.batch_size,
                "workers": args.workers,
                "decoy_source": "the frozen decoy claims of truth.json",
            },
            "results": {
                "totals": {
                    "true_claims_judged": len(true_claims_verified),
                    "confirmed_true": confirmed_true,
                    "false_refutes": false_refutes,
                    "decoys_judged": len(decoys_judged),
                    "decoys_caught": caught,
                    "false_confirms": false_confirms,
                    "confirm_precision_on_true": (
                        round(confirmed_true / len(true_claims_verified), 3) if true_claims_verified else None
                    ),
                    "decoy_catch_rate": round(caught / len(decoys_judged), 3) if decoys_judged else None,
                    "verify_calls_failed": len(failed_calls),
                    "failures_unjudged_claims": (
                        sum(
                            1
                            for batch in batches
                            for claim in batch["claims"]
                            if not any(
                                row["literal"] == claim["literal"] and row["file"] == claim["file"]
                                for row in rows
                            )
                        )
                    ),
                },
                "verdicts": rows,
            },
            "limits": [
                "The verifier sees only the slices of the mapping record, never the frozen truth.",
                "A claim the mapping record reported as pair correct can still be a triple miss, so confirmed_true counts pair level confirmations.",
                "The decoy claims are frozen before the run and carry no model provenance.",
            ],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
