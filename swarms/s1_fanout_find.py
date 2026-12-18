"""Strategy S1: exhaustive fan-out with dedup and early termination.

The task is T1 find count over the frozen corpus. The file appearance.py holds a
frozen number of distinct dotted code literals. The runner spawns N independent
agents with the same prompt for every N of a curve. Deterministic code scores every
answer against the frozen truth count. The spawn stops early once one answer is
correct, at chunk granularity with the configured workers as the chunk size, so the
waste of in flight agents stays bounded.

The runner measures, per N of the curve: agents spawned, agents skipped by the early
stop, tokens, wall clock, the call index of the first correct answer, distinct
answers, and the duplicate share. The full fan out counterfactual, the cost of the
same N with no early stop, comes from the measured per agent tokens of the same run
and is marked as a counterfactual in the record.

The budget guard reads the shared spend file before every chunk. A runner never
spawns past the soft stop.
"""

from __future__ import annotations

import argparse
import json
import time
from typing import Any

import swarm_lib as lib

SYSTEM = (
    "You audit one Python source file. Answer with one JSON object and no other text. "
    "No markdown fences."
)
USER_TEMPLATE = (
    "A dotted code literal is a string literal in the source whose whole value follows "
    "one shape. It starts with a lowercase letter. The rest is lowercase letters, digits "
    "or underscores. It holds at least one dot, and every segment between dots follows "
    "the same shape. Examples: tool.missing_file and gate.policy_denied. A version like "
    "1.2 is not one, because it starts with a digit.\n"
    "Count every DISTINCT such literal value in the file below. A value that appears "
    "many times counts once. Do not count dotted names that are not string literals.\n"
    "Answer with one object: {\"count\": <integer>}\n\n"
    "The whole file {file}:\n\n{source}"
)


def fill_prompt(file: str, source: str) -> str:
    return USER_TEMPLATE.replace("{file}", file).replace("{source}", source)


def score_count(answer: dict[str, Any] | None, truth_count: int) -> dict[str, Any]:
    if answer is None:
        return {"verdict": "unparsed"}
    count = answer.get("count")
    if not isinstance(count, int) or isinstance(count, bool):
        return {"verdict": "unparsed", "reason": "no integer count member"}
    correct = count == truth_count
    return {"verdict": "correct" if correct else "wrong", "count": count}


def run_curve(
    ns: list[int],
    client: lib.BridgeClient,
    manifest: dict[str, Any],
    truth: dict[str, Any],
    run: lib.Run,
    workers: int,
    task_file: str | None = None,
    halves: bool = False,
) -> list[dict[str, Any]]:
    """One curve per target. With halves the file splits once at the midpoint line and
    every chunk is its own counting task with its own frozen truth count."""
    if halves:
        return run_halves_curve(ns, client, manifest, truth, run, workers, task_file)
    t1 = dict(truth["tasks"]["t1_find_count"])
    if task_file is not None:
        triples = truth["tasks"]["t2_map_codes"]["triples"]
        distinct = sorted({entry["literal"] for entry in triples if entry["file"] == task_file})
        t1["file"] = task_file
        t1["count"] = len(distinct)
        t1["literals"] = distinct
        t1["derived_from"] = "the frozen map triples of the same truth file"
    source = (lib.ROOT / "swarms" / "corpus" / "files" / t1["file"]).read_text(encoding="utf-8")
    prompt = fill_prompt(t1["file"], source)
    messages = lib.agent_messages(SYSTEM, prompt)
    estimate = sum(len(part) for part in prompt.split()) // 4 * 3
    curve: list[dict[str, Any]] = []
    correct_seen = 0
    for n in ns:
        if run.spend.over_hard():
            print(f"curve N={n}: the hard budget ceiling is reached, the curve stops")
            break
        spawned: list[dict[str, Any]] = []
        skipped = 0
        first_correct_index = None
        duplicates = 0
        seen_keys: dict[int, int] = {}
        wall_started = time.time()
        calls_before = run.ledger.calls()
        index = 0
        while index < n:
            if run.spend.projected_over_soft_stop(estimate):
                print(f"curve N={n}: the soft stop holds before agent {index + 1}")
                break
            batch = min(workers, n - index)
            jobs = []
            for offset in range(batch):
                agent_id = f"n{n}-a{index + offset + 1}"
                jobs.append(
                    {
                        "id": agent_id,
                        "role": "finder",
                        "facet": t1["file"],
                        "messages": messages,
                        "score": lambda answer, _t=t1["count"]: score_count(answer, _t),
                    }
                )
            outcomes = lib.run_pool(jobs, client, run.ledger, run.spend, workers=workers)
            for outcome in outcomes:
                spawned.append(outcome)
                index += 1
                verdict = outcome["verdict"]
                if verdict.get("verdict") == "correct":
                    if first_correct_index is None:
                        first_correct_index = index
                    correct_seen += 1
                if verdict.get("verdict") in ("correct", "wrong"):
                    key = verdict["count"]
                    seen_keys[key] = seen_keys.get(key, 0) + 1
            if first_correct_index is not None:
                skipped = n - index
                break
        wall_ms = int((time.time() - wall_started) * 1000)
        rows = run.ledger.rows[calls_before:]
        tokens = sum(row["tokens"] for row in rows if isinstance(row.get("tokens"), int))
        answer_keys = sorted(seen_keys)
        majority = max(seen_keys, key=lambda key: seen_keys[key]) if seen_keys else None
        majority_correct = majority == t1["count"]
        per_agent = tokens / max(1, len(rows))
        curve.append(
            {
                "n": n,
                "spawned": len(rows),
                "skipped_by_early_stop": skipped,
                "calls": len(rows),
                "tokens": tokens,
                "tokens_per_agent": round(per_agent, 1),
                "wall_clock_ms": wall_ms,
                "first_correct_call_index": first_correct_index,
                "correct_found": first_correct_index is not None,
                "distinct_answers": answer_keys,
                "majority_answer": majority,
                "majority_correct": majority_correct,
                "duplicate_agents": sum(value - 1 for value in seen_keys.values() if value > 1),
                "waste_tokens_after_first_correct": (
                    sum(
                        row["tokens"]
                        for row in rows[first_correct_index:]
                        if isinstance(row.get("tokens"), int)
                    )
                    if first_correct_index is not None
                    else None
                ),
                "counterfactual_full_fanout_tokens": int(per_agent * n),
                "truth_count": t1["count"],
            }
        )
        print(
            f"curve N={n}: spawned {len(rows)}, correct {first_correct_index is not None}, "
            f"tokens {tokens}, distinct answers {answer_keys}"
        )
    return curve


def chunk_truth(truth: dict[str, Any], file: str, start_line: int, end_line: int) -> int:
    triples = truth["tasks"]["t2_map_codes"]["triples"]
    distinct = {
        entry["literal"]
        for entry in triples
        if entry["file"] == file and start_line <= entry["line"] <= end_line
    }
    return len(distinct)


def run_halves_curve(
    ns: list[int],
    client: lib.BridgeClient,
    manifest: dict[str, Any],
    truth: dict[str, Any],
    run: lib.Run,
    workers: int,
    task_file: str | None,
) -> list[dict[str, Any]]:
    file = task_file or truth["tasks"]["t1_find_count"]["file"]
    lines = (lib.ROOT / "swarms" / "corpus" / "files" / file).read_text(encoding="utf-8").splitlines()
    midpoint = len(lines) // 2
    chunks = [
        {"part": "first-half", "start": 1, "end": midpoint, "source": "\n".join(lines[:midpoint])},
        {"part": "second-half", "start": midpoint + 1, "end": len(lines), "source": "\n".join(lines[midpoint:])},
    ]
    curve: list[dict[str, Any]] = []
    for chunk in chunks:
        chunk["truth_count"] = chunk_truth(truth, file, chunk["start"], chunk["end"])
    for n in ns:
        if run.spend.over_hard():
            print(f"halves N={n}: the hard budget ceiling is reached")
            break
        for chunk in chunks:
            estimate = len(chunk["source"].split()) // 4 * 3 + 400
            if run.spend.projected_over_soft_stop(estimate):
                print(f"halves N={n} {chunk['part']}: the soft stop holds")
                continue
            prompt = fill_prompt(f"{file} lines {chunk['start']} to {chunk['end']}", chunk["source"])
            messages = lib.agent_messages(SYSTEM, prompt)
            spawned: list[dict[str, Any]] = []
            skipped = 0
            first_correct_index = None
            seen_keys: dict[int, int] = {}
            wall_started = time.time()
            calls_before = run.ledger.calls()
            index = 0
            while index < n:
                batch = min(workers, n - index)
                jobs = []
                for offset in range(batch):
                    jobs.append(
                        {
                            "id": f"half-{chunk['part']}-n{n}-a{index + offset + 1}",
                            "role": "finder",
                            "facet": f"{file}#{chunk['part']}",
                            "messages": messages,
                            "score": lambda answer, _t=chunk["truth_count"]: score_count(answer, _t),
                        }
                    )
                outcomes = lib.run_pool(jobs, client, run.ledger, run.spend, workers=workers)
                for outcome in outcomes:
                    spawned.append(outcome)
                    index += 1
                    verdict = outcome["verdict"]
                    if verdict.get("verdict") == "correct" and first_correct_index is None:
                        first_correct_index = index
                    if verdict.get("verdict") in ("correct", "wrong"):
                        key = verdict["count"]
                        seen_keys[key] = seen_keys.get(key, 0) + 1
                if first_correct_index is not None:
                    skipped = n - index
                    break
            wall_ms = int((time.time() - wall_started) * 1000)
            rows = run.ledger.rows[calls_before:]
            tokens = sum(row["tokens"] for row in rows if isinstance(row.get("tokens"), int))
            per_agent = tokens / max(1, len(rows))
            curve.append(
                {
                    "file": file,
                    "part": chunk["part"],
                    "line_range": [chunk["start"], chunk["end"]],
                    "n": n,
                    "spawned": len(rows),
                    "skipped_by_early_stop": skipped,
                    "tokens": tokens,
                    "tokens_per_agent": round(per_agent, 1),
                    "request_bytes": rows[0]["request_bytes"] if rows else None,
                    "wall_clock_ms": wall_ms,
                    "first_correct_call_index": first_correct_index,
                    "correct_found": first_correct_index is not None,
                    "distinct_answers": sorted(seen_keys),
                    "duplicate_agents": sum(value - 1 for value in seen_keys.values() if value > 1),
                    "truth_count": chunk["truth_count"],
                }
            )
            print(
                f"halves N={n} {chunk['part']}: spawned {len(rows)}, correct "
                f"{first_correct_index is not None}, tokens {tokens}, answers {sorted(seen_keys)}"
            )
    return curve


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ns", default="1,2,4,8", help="the N values of the curve, comma separated")
    parser.add_argument("--workers", type=int, default=lib.MAX_WORKERS)
    parser.add_argument("--slug", default="s1-fanout-find")
    parser.add_argument(
        "--file",
        default=None,
        help="count a different corpus file. The truth count derives from the frozen map triples.",
    )
    parser.add_argument(
        "--halves",
        action="store_true",
        help="split the file once at the midpoint line and run one curve per half",
    )
    args = parser.parse_args()
    ns = [int(part) for part in args.ns.split(",") if part.strip()]
    manifest, truth = lib.load_corpus()
    base, key = lib.read_provider_env()
    client = lib.BridgeClient(base, key)
    run = lib.Run(args.slug, strategy="fanout-find", task="t1_find_count")
    curve = run_curve(ns, client, manifest, truth, run, args.workers, task_file=args.file, halves=args.halves)
    agents = []
    for row in run.ledger.rows:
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
                "verdict": row["verdict"],
            }
        )
    truth_digest = lib.sha256_bytes(
        (lib.ROOT / "swarms" / "corpus" / "truth.json").read_bytes()
    )
    targets = []
    for item in curve:
        target = {"file": item.get("file", truth["tasks"]["t1_find_count"]["file"]), "truth_count": item["truth_count"]}
        if item.get("part"):
            target["part"] = item["part"]
        if target not in targets:
            targets.append(target)
    record = run.record(
        {
            "agents": agents,
            "ground_truth": {
                "corpus_digest": manifest["corpus_digest"],
                "digest": truth_digest,
                "counts": {"count_targets": targets},
            },
            "config": {
                "ns": ns,
                "workers": args.workers,
                "same_prompt_for_every_agent": True,
                "early_termination": "chunk granularity at the worker bound",
            },
            "results": {"curve": curve},
            "limits": [
                "Every agent sees the whole file in its prompt, so the task measures fan out redundancy and not context growth.",
                "The full fan out cost is a counterfactual computed from the measured tokens per agent of the same run.",
                "The curve stops early when the shared spend file crosses its soft stop.",
            ],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
