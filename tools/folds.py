"""The quality fold of the eval records.

The fold computes the quality layer members of one task result from the journals
the run wrote. The members are the delegation decision quality, the efficiency
ratios and the responsiveness of the task. Every number is journal derived and
deterministic. No member carries a self reported score. The fold reads only the
frozen task stub, the journal of the representative repeat and the blocks the
record already carries. Where a journal lacks what a member needs, the member is
null and the reasons member of the block states why. The fold never guesses.

The fold runs on the standard library alone, so the re-fold of the landed
records needs no harness binding. The runner calls the same fold at run time.

The request replay. The duplicate ratio compares the provider calls of one task
by the canonical digest of their request documents. The journals of a fixture
run determine every request, because the driver builds each request from the
feed alone. The journals of a live run determine the round one request of each
turn through the frozen task stub, which names the tool set. A later round of a
live multi round turn carries an intermediate assistant text the journal does
not hold. That text rides as a null content member, and the fold names such a
round a skeleton. The fold corroborates every reconstructible request against
the metered request bytes. A corroborated round or a skeleton enters the
duplicate share. A round the journal does not determine stays out of the share,
and the reasons state the exclusion.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "metrics.v2.json"
STATE_PATH = ROOT / "docs" / "state" / "readme-state.json"

# The content member of an intermediate live assistant message, which the
# journal does not carry. A null marks it in a skeleton projection.
UNKNOWN_TEXT = None


def canonical_bytes(value: Any) -> bytes:
    """The canonical bytes of one value, in the form the harness canonical writer emits."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest_of(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def _bodies(feed: list[dict[str, Any]], kind: str) -> list[tuple[Any, dict[str, Any]]]:
    out = []
    for entry in feed:
        if entry.get("type") == kind and isinstance(entry.get("body"), dict):
            out.append((entry.get("seq"), entry.get("body")))
    return out


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


# ----- the turn scan -----


def _scan_turns(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The turns of one journal in feed order, with their user text, proposals,
    results, meter rows and end body.

    The scan attributes every entry by the turn id its body carries, so the
    entries of a parent turn that follow a nested child turn stay with the
    parent. A user message carries no turn id, so the scan gives it to the
    latest turn start of its chat.
    """
    feed = data.get("feed") or []
    meter = data.get("meter") or {}
    child_turns: set[str] = set()
    for _, body in _bodies(feed, "delegation.spawn"):
        request = body.get("delegation") if isinstance(body.get("delegation"), dict) else {}
        child = request.get("child") if isinstance(request.get("child"), dict) else {}
        turn = child.get("turn")
        if isinstance(turn, str):
            child_turns.add(turn)
    turns: list[dict[str, Any]] = []
    index_by_id: dict[str, dict[str, Any]] = {}
    for entry in feed:
        if entry.get("type") != "chat.turn_start":
            continue
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        turn_id = entry.get("id")
        model = {
            "id": turn_id,
            "chat": body.get("chat"),
            "seq": entry.get("seq"),
            "child": turn_id in child_turns,
            "user_text": None,
            "user_seq": None,
            "proposals": [],
            "results": [],
            "end": None,
        }
        turns.append(model)
        if isinstance(turn_id, str):
            index_by_id[turn_id] = model
    last_start: dict[Any, dict[str, Any]] = {}
    for entry in feed:
        kind = entry.get("type")
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        seq = entry.get("seq")
        if kind == "chat.turn_start":
            turn_id = entry.get("id")
            if isinstance(turn_id, str):
                last_start[body.get("chat")] = index_by_id[turn_id]
            continue
        turn_id = body.get("turn")
        if kind in ("chat.tool_proposed", "chat.tool_result", "chat.assistant_message", "chat.turn_end"):
            turn = index_by_id.get(turn_id) if isinstance(turn_id, str) else None
            if turn is None:
                continue
            if kind == "chat.tool_proposed":
                turn["proposals"].append({"name": body.get("name"), "arguments": body.get("arguments", {})})
            elif kind == "chat.tool_result":
                turn["results"].append(
                    {
                        "seq": seq,
                        "name": body.get("name"),
                        "status": body.get("status"),
                        "code": body.get("code"),
                        "body": body.get("body"),
                    }
                )
            elif kind == "chat.turn_end":
                turn["end"] = body
        elif kind == "chat.user_message":
            turn = last_start.get(body.get("chat"))
            if turn is not None and turn["user_text"] is None:
                turn["user_text"] = body.get("text", "")
                turn["user_seq"] = seq
    for turn in turns:
        rows = meter.get(turn["id"]) or []
        sized = [row for row in rows if isinstance(row, dict) and isinstance(row.get("round"), int)]
        turn["rows"] = sorted(sized, key=lambda row: row["round"])
    return turns


def _history_messages(
    feed: list[dict[str, Any]], chat: Any, upto_seq: int | None, live: bool
) -> list[dict[str, Any]]:
    """The chat history at one feed position, in the shape the driver rebuilt it.

    The fixture shape carries tool results as content strings. The live port
    shape carries the call id on a tool message and the tool calls on the
    assistant message of their turn. The walk mirrors the driver order, so the
    byte lengths agree with the meter rows.
    """
    turn_ids: set[str] = set()
    for entry in feed:
        seq = entry.get("seq")
        if seq is not None and upto_seq is not None and seq > upto_seq:
            break
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        if (
            entry.get("type") == "chat.turn_start"
            and body.get("chat") == chat
            and isinstance(entry.get("id"), str)
        ):
            turn_ids.add(entry["id"])
    calls_of_turn: dict[str, list[dict[str, Any]]] = {}
    out: list[dict[str, Any]] = []
    for entry in feed:
        seq = entry.get("seq")
        if seq is not None and upto_seq is not None and seq > upto_seq:
            break
        kind = entry.get("type")
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        if kind == "chat.user_message" and body.get("chat") == chat:
            out.append({"role": "user", "content": body.get("text", "")})
        elif kind == "chat.tool_proposed" and body.get("turn") in turn_ids:
            calls_of_turn.setdefault(str(body.get("turn")), []).append(
                {"name": body.get("name"), "arguments": body.get("arguments", {})}
            )
        elif kind == "chat.tool_result" and body.get("chat") == chat:
            inner = body.get("body")
            if live:
                out.append(
                    {
                        "role": "tool",
                        "call": body.get("call"),
                        "result": inner if inner is not None else body.get("code"),
                    }
                )
            else:
                out.append({"role": "tool", "content": json.dumps(inner, sort_keys=True)})
        elif kind == "chat.assistant_message" and body.get("turn") in turn_ids:
            if live:
                calls = calls_of_turn.get(str(body.get("turn"))) or []
                message: dict[str, Any] = {"role": "assistant", "content": body.get("text", "")}
                if calls:
                    message["tool_calls"] = [
                        {"name": call["name"], "arguments": call["arguments"]} for call in calls
                    ]
                out.append(message)
            else:
                out.append({"role": "assistant", "content": body.get("text", "")})
    return out


def _tool_result_content(result: dict[str, Any]) -> Any:
    """The content the driver appended to the fixture messages for one dispatched call."""
    inner = result.get("body")
    if inner is None:
        return result.get("code")
    return json.dumps(inner, sort_keys=True)


def _port_result_value(result: dict[str, Any]) -> Any:
    inner = result.get("body")
    if inner is None:
        return result.get("code")
    return inner


def _round_blocks(turn: dict[str, Any], start: int, count: int, live: bool) -> list[dict[str, Any]]:
    """The messages the dispatch of one tool round appended, for its count calls."""
    blocks: list[dict[str, Any]] = []
    if count <= 0:
        return blocks
    batch = turn["proposals"][start : start + count]
    results = turn["results"][start : start + count]
    if live:
        blocks.append(
            {
                "role": "assistant",
                "content": UNKNOWN_TEXT,
                "tool_calls": [{"name": call["name"], "arguments": call["arguments"]} for call in batch],
            }
        )
        for index, result in enumerate(results):
            blocks.append({"role": "tool", "call": f"call_{index}", "result": _port_result_value(result)})
    else:
        for result in results:
            blocks.append({"role": "tool", "content": _tool_result_content(result)})
    return blocks


def _blocks_before(turn: dict[str, Any], split: list[int], upto: int, live: bool) -> list[dict[str, Any]]:
    """The dispatch messages of the rounds before round upto plus one, from the split."""
    blocks: list[dict[str, Any]] = []
    start = 0
    for round_index in range(min(upto, len(split))):
        count = split[round_index]
        blocks.extend(_round_blocks(turn, start, count, live))
        start += count
    return blocks


def _request_document(
    messages: list[dict[str, Any]], live: bool, model_id: str | None, tools: list[str]
) -> Any:
    if not live:
        return messages
    port_tools = [{"name": name, "definition_hash": digest_of({"tool": name})} for name in sorted(tools)]
    return {"messages": messages, "model": model_id, "tools": port_tools}


def _has_unknown(messages: list[dict[str, Any]]) -> bool:
    for message in messages:
        if (
            isinstance(message, dict)
            and message.get("role") == "assistant"
            and message.get("content") is UNKNOWN_TEXT
        ):
            return True
    return False


def _splits(total: int, rounds: int, cap: int = 500) -> list[list[int]]:
    """The ways to distribute total proposals over rounds. Every round before the
    last one proposes at least one call. The last round may propose none."""
    out: list[list[int]] = []

    def walk(remaining: int, left: int, acc: list[int]) -> None:
        if len(out) > cap:
            return
        if left == 1:
            out.append(acc + [remaining])
            return
        room = remaining - (left - 2)
        for part in range(1, room + 1):
            walk(remaining - part, left - 1, acc + [part])

    if rounds >= 1:
        walk(total, rounds, [])
    return out


def _task_tools(task: dict[str, Any]) -> list[str]:
    tools = (task.get("fixture") or {}).get("tools")
    names: list[str] = []
    if isinstance(tools, list):
        for entry in tools:
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict) and isinstance(entry.get("name"), str):
                names.append(entry["name"])
    return names


def replay_requests(
    journal: dict[str, Any], task: dict[str, Any], model_id: str | None
) -> tuple[list[dict[str, Any]], list[str]]:
    """The request replay of one journal.

    Returns one entry per metered provider call, in feed order of the turns and
    in round order inside a turn. An entry carries the round, the digest when
    the journal determines the request, the corroboration flag and the basis.
    The second return value holds the replay reasons, keyed by the member they
    concern.
    """
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    live = journal.get("mode") == "live"
    tools = _task_tools(task)
    reasons: list[str] = []
    calls: list[dict[str, Any]] = []

    def length(messages: list[dict[str, Any]]) -> int:
        return len(canonical_bytes(_request_document(messages, live, model_id, tools)))

    for turn in _scan_turns(data):
        rows = turn["rows"]
        if not rows:
            continue
        turn_tag = str(turn["id"])[:16]
        if turn["user_text"] is None:
            reasons.append(
                f"the turn {turn_tag} holds no user message, so the fold replayed no request of the turn"
            )
            for row in rows:
                calls.append({"round": _int(row.get("round")), "digest": None, "corroborated": False})
            continue
        base_plain = [{"role": "user", "content": turn["user_text"]}]
        base_history = _history_messages(feed, turn["chat"], turn["user_seq"], live)
        first_bytes = _int(rows[0].get("request_bytes"))
        base = None
        if first_bytes is not None and length(base_plain) == first_bytes:
            base = base_plain
        elif first_bytes is not None and length(base_history) == first_bytes:
            base = base_history
        if base is None:
            reasons.append(
                f"no base of the turn {turn_tag} matches the metered first request, so the fold replayed no request of the turn"
            )
            for row in rows:
                calls.append({"round": _int(row.get("round")), "digest": None, "corroborated": False})
            continue
        proposals = len(turn["proposals"])
        rounds = len(rows)
        chosen: list[int] | None = None
        if live and rounds > 1:
            if proposals == rounds - 1:
                chosen = [1] * (rounds - 1) + [0]
            else:
                reasons.append(
                    f"the live round split of the turn {turn_tag} is not journal determined, so the fold replayed round one only"
                )
        else:
            accepted = []
            for split in _splits(proposals, rounds):
                ok = True
                for index in range(rounds):
                    messages = base + _blocks_before(turn, split, index, live)
                    if _has_unknown(messages):
                        continue
                    expected = _int(rows[index].get("request_bytes"))
                    if expected is None or length(messages) != expected:
                        ok = False
                        break
                if ok:
                    accepted.append(split)
            if len(accepted) == 1:
                chosen = accepted[0]
            elif len(accepted) > 1:
                reasons.append(
                    f"the proposal split of the turn {turn_tag} is ambiguous against the metered bytes, so the fold replayed round one only"
                )
            else:
                reasons.append(
                    f"no proposal split of the turn {turn_tag} matches the metered bytes, so the fold replayed round one only"
                )
        for index, row in enumerate(rows):
            if index > 0 and chosen is None:
                calls.append({"round": _int(row.get("round")), "digest": None, "corroborated": False})
                continue
            messages = base if index == 0 else base + _blocks_before(turn, chosen, index, live)
            skeleton = _has_unknown(messages)
            corroborated = False
            if not skeleton:
                expected = _int(row.get("request_bytes"))
                corroborated = expected is not None and length(messages) == expected
            calls.append(
                {
                    "round": _int(row.get("round")),
                    "digest": digest_of(_request_document(messages, live, model_id, tools)),
                    "corroborated": corroborated,
                }
            )
    return calls, reasons


def duplicate_ratio(calls: list[dict[str, Any]]) -> tuple[float | None, int, int]:
    """The duplicate share over the calls the journal determines, with the counts."""
    digests = [call["digest"] for call in calls if call["digest"] is not None]
    seen: set[str] = set()
    duplicates = 0
    for value in digests:
        if value in seen:
            duplicates += 1
        else:
            seen.add(value)
    if not digests:
        return None, 0, 0
    return duplicates / len(digests), duplicates, len(digests)


# ----- the fold members -----


def coordination_overhead(
    turns: list[dict[str, Any]]
) -> tuple[float | None, str | None, str | None]:
    """The parent spend on turns that proposed no tool call and carried no final
    answer, over the total parent spend. Returns the ratio, the spend unit and
    a reason when the fold computed none."""
    parent_turns = [turn for turn in turns if not turn["child"]]
    rows = [row for turn in parent_turns for row in turn["rows"]]
    if not rows:
        return None, None, "the journal holds no parent meter row"
    completed = [
        turn
        for turn in parent_turns
        if isinstance(turn["end"], dict) and turn["end"].get("reason") == "completed"
    ]
    answer_id = completed[-1]["id"] if completed else None
    token_rows = 0
    for row in rows:
        if isinstance(row.get("tokens"), int) and not isinstance(row.get("tokens"), bool):
            token_rows += 1
    all_tokens = token_rows == len(rows)

    def spend_of(turn: dict[str, Any]) -> int:
        if all_tokens:
            return sum(row["tokens"] for row in turn["rows"])
        return sum(
            (row.get("request_bytes") or 0) + (row.get("reply_bytes") or 0)
            for row in turn["rows"]
            if isinstance(row.get("request_bytes"), int) and not isinstance(row.get("request_bytes"), bool)
            or isinstance(row.get("reply_bytes"), int) and not isinstance(row.get("reply_bytes"), bool)
        )

    overhead = 0
    total = 0
    for turn in parent_turns:
        spend = spend_of(turn)
        total += spend
        if not turn["proposals"] and turn["id"] != answer_id:
            overhead += spend
    unit = "tokens" if all_tokens else "bytes"
    if total <= 0:
        return None, unit, "the parent meter rows carry no spend"
    return overhead / total, unit, None


def child_productivity(
    journal: dict[str, Any], turns: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """The per child records of the delegation tree, with the redundant count.

    A child counts as redundant when its result duplicated an earlier result of
    a sibling or of the parent, or when it produced no result content.
    """
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    reasons: list[str] = []
    spawns = _bodies(feed, "delegation.spawn")
    results_by_id: dict[str, dict[str, Any]] = {}
    for _, body in _bodies(feed, "delegation.result"):
        node = body.get("id")
        if isinstance(node, str):
            results_by_id[node] = body
    rows_of_turn = {turn["id"]: turn["rows"] for turn in turns}
    parent_results: list[tuple[Any, dict[str, Any]]] = []
    for turn in turns:
        if turn["child"]:
            continue
        for result in turn["results"]:
            if result.get("body") is not None:
                parent_results.append((result.get("seq"), result["body"]))
    children: list[dict[str, Any]] = []
    seen_digests: set[str] = set()
    redundant = 0
    for spawn_seq, body in spawns:
        node = body.get("id")
        request = body.get("delegation") if isinstance(body.get("delegation"), dict) else {}
        child = request.get("child") if isinstance(request.get("child"), dict) else {}
        turn_id = child.get("turn")
        result = results_by_id.get(node) if isinstance(node, str) else None
        result_value = result.get("result") if isinstance(result, dict) else None
        completed = isinstance(result, dict) and result.get("status") == "completed"
        useful = None
        if isinstance(result, dict):
            useful = False
            if isinstance(result_value, dict):
                useful = any(isinstance(value, str) and value for value in result_value.values())
            elif result_value is not None:
                useful = bool(result_value)
        tokens = None
        rows = rows_of_turn.get(turn_id) or []
        token_rows = [
            row.get("tokens")
            for row in rows
            if isinstance(row.get("tokens"), int) and not isinstance(row.get("tokens"), bool)
        ]
        if rows and len(token_rows) == len(rows):
            tokens = sum(token_rows)
        tag = str(node)[:16]
        redundant_here = False
        if useful is False:
            redundant_here = True
            reasons.append(f"the child {tag} produced no result content, so the spawn counts as redundant")
        if isinstance(result_value, (dict, list, str)):
            digest = digest_of(result_value)
            parent_before = {
                digest_of(parent_body)
                for parent_seq, parent_body in parent_results
                if parent_seq is not None and spawn_seq is not None and parent_seq < spawn_seq
            }
            if digest in seen_digests:
                redundant_here = True
                reasons.append(
                    f"the result digest of the child {tag} equals an earlier sibling result, so the spawn counts as redundant"
                )
            elif digest in parent_before:
                redundant_here = True
                reasons.append(
                    f"the result digest of the child {tag} equals a parent tool result before the spawn, so the spawn counts as redundant"
                )
            seen_digests.add(digest)
        if redundant_here:
            redundant += 1
        children.append(
            {
                "id": node if isinstance(node, str) else "unknown",
                "completed": bool(completed),
                "tokens": tokens,
                "useful": useful,
                "redundant": redundant_here,
            }
        )
    return children, redundant, reasons


def first_output_ms(journal: dict[str, Any]) -> int | None:
    """The clock of the first feed entry that carries result content, minus the run start."""
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    started = journal.get("started_ms")
    for entry in feed:
        kind = entry.get("type")
        if kind in ("chat.tool_result", "chat.assistant_message"):
            clock = entry.get("clock")
            if isinstance(clock, dict) and isinstance(clock.get("ms"), int) and isinstance(started, int):
                return clock["ms"] - started
            return None
    return None


def _compaction_peaks(journal: dict[str, Any]) -> tuple[int | None, int | None, str | None]:
    """The largest metered request of the task and the largest one after the first
    compaction marker."""
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    turns = _scan_turns(data)
    peaks: list[int] = []
    for turn in turns:
        for row in turn["rows"]:
            value = _int(row.get("request_bytes"))
            if value is not None:
                peaks.append(value)
    peak = max(peaks) if peaks else None
    markers = [entry for entry in feed if entry.get("type") == "chat.compaction"]
    if not markers:
        return peak, None, "the feed holds no chat.compaction marker"
    marker_seq = markers[0].get("seq")
    after: list[int] = []
    for turn in turns:
        if turn["seq"] is not None and marker_seq is not None and turn["seq"] > marker_seq:
            for row in turn["rows"]:
                value = _int(row.get("request_bytes"))
                if value is not None:
                    after.append(value)
    if not after:
        return peak, None, "no metered turn follows the first chat.compaction marker"
    return peak, max(after), None


# ----- the blocks -----


def _passed_count(verdict: dict[str, Any] | None) -> int | None:
    if not isinstance(verdict, dict):
        return None
    passed = 0
    for group in ("assertions", "end_state"):
        rules = verdict.get(group)
        if isinstance(rules, list):
            passed += len([rule for rule in rules if isinstance(rule, dict) and rule.get("pass") is True])
    return passed


def swarm_quality_blocks(
    task: dict[str, Any],
    journal: dict[str, Any],
    verdict: dict[str, Any] | None,
    calls: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """The quality blocks of a swarm run, from the journal the orchestrator wrote.

    The decision member reads the declared correct orchestration of the task class
    against the strategy the selector chose, not a human authored should_delegate.
    A mismatch is a finding with its code. The overhead ratio folds the proposer
    spend that proposed nothing usable over the whole proposer spend. A facet agent
    counts as redundant when it produced nothing usable or duplicated an earlier
    answer of a sibling.
    """
    plan = journal.get("plan") if isinstance(journal.get("plan"), dict) else {}
    chosen = plan.get("strategy") if isinstance(plan.get("strategy"), str) else None
    correct = task.get("correct_orchestration")
    reasons: dict[str, str] = {}
    delegated = chosen is not None and chosen != "single"
    should_delegate = correct is not None and correct != "single"
    if chosen is None or correct is None:
        decision = "mismatch"
        finding = "orchestration.missed"
        reasons["decision"] = "the journal or the task carries no strategy to compare"
    elif chosen == correct:
        decision = "match"
        finding = None
    elif should_delegate and not delegated:
        decision = "mismatch"
        finding = "orchestration.missed"
    elif delegated and not should_delegate:
        decision = "mismatch"
        finding = "orchestration.unwarranted"
    else:
        decision = "mismatch"
        finding = "orchestration.missed"
        reasons["decision"] = f"the task declares {correct} and the selector chose {chosen}"
    block: dict[str, Any] = {
        "should_delegate": should_delegate,
        "delegated": delegated,
        "decision": decision,
        "correct_orchestration": correct,
        "chosen_strategy": chosen,
        "strategy_decision": decision,
    }
    if finding is not None:
        block["finding_code"] = finding
    proposal = journal.get("proposal") if isinstance(journal.get("proposal"), dict) else {}
    attempts = proposal.get("attempts") if isinstance(proposal.get("attempts"), list) else []
    overhead_rows = []
    total_rows = []
    for row in journal.get("ledger_rows") or []:
        if not isinstance(row, dict) or row.get("role") != "proposer":
            continue
        spend_value = row.get("tokens")
        unit_value = None
        if not isinstance(spend_value, int) or isinstance(spend_value, bool):
            spend_value = (row.get("request_bytes") or 0) + (row.get("reply_bytes") or 0)
            unit_value = "bytes"
        else:
            unit_value = "tokens"
        total_rows.append((spend_value, unit_value))
        index = len(overhead_rows)
        attempt = attempts[index] if index < len(attempts) else {}
        usable = isinstance(attempt, dict) and attempt.get("refusals") == [] and attempt.get("source") == "model"
        if not usable:
            overhead_rows.append((spend_value, unit_value))
    unit = "tokens"
    if total_rows and any(unit_value == "bytes" for _, unit_value in total_rows):
        unit = "bytes"
    total_spend = sum(value for value, _ in total_rows)
    overhead_spend = sum(value for value, _ in overhead_rows)
    ratio: float | None = None
    if total_spend > 0:
        ratio = round(overhead_spend / total_spend, 3)
    else:
        reasons["coordination_overhead_ratio"] = "the journal holds no proposer spend row"
    block["coordination_overhead_ratio"] = ratio
    if ratio is not None:
        block["spend_unit"] = unit
    outcomes = [row for row in journal.get("outcomes") or [] if isinstance(row, dict)]
    children: list[dict[str, Any]] = []
    redundant = 0
    seen_answers: set[str] = set()
    fold = journal.get("fold") if isinstance(journal.get("fold"), dict) else {}
    find_fold = fold.get("find") if isinstance(fold.get("find"), dict) else {}
    duplicate_answers = find_fold.get("duplicate_answers")
    duplicate_seen = 0
    for outcome in outcomes:
        verdict_row = outcome.get("verdict") if isinstance(outcome.get("verdict"), dict) else {}
        answer = outcome.get("answer")
        useful = verdict_row.get("verdict") == "correct" or (
            verdict_row.get("verdict") == "parsed" and verdict_row.get("claim_count", 0) > 0
        )
        digest = None
        if useful:
            digest = digest_of(verdict_row.get("count") if verdict_row.get("verdict") == "correct" else answer)
        redundant_here = not useful
        if digest is not None and digest in seen_answers:
            redundant_here = True
        if digest is not None:
            seen_answers.add(digest)
        if redundant_here:
            redundant += 1
        children.append(
            {
                "id": str(outcome.get("id") or "unknown"),
                "completed": outcome.get("ok") is True,
                "tokens": outcome.get("tokens") if isinstance(outcome.get("tokens"), int) else None,
                "useful": bool(useful),
                "redundant": redundant_here,
            }
        )
    if duplicate_answers:
        # The duplicate answers of a fan out stay visible in the fold. The per child
        # list marks the empty and the repeated answers as redundant above.
        reasons["redundant_spawn_count"] = (
            f"the fold holds {duplicate_answers} duplicate answers beyond the first of their value"
        )
    block["child_productivity"] = children
    block["redundant_spawn_count"] = redundant
    block["reasons"] = reasons
    passed = _passed_count(verdict)
    tokens = (calls or {}).get("tokens_sum")
    tokens_per_outcome = None
    if isinstance(tokens, int) and not isinstance(tokens, bool) and passed is not None and passed > 0:
        tokens_per_outcome = round(tokens / passed, 1)
    rows = [row for row in journal.get("ledger_rows") or [] if isinstance(row, dict)]
    peaks = [
        row.get("request_bytes")
        for row in rows
        if isinstance(row.get("request_bytes"), int) and not isinstance(row.get("request_bytes"), bool)
    ]
    efficiency: dict[str, Any] = {
        "tokens_per_outcome": tokens_per_outcome,
        "passed_assertions": passed,
        "duplicate_request_ratio": None,
        "peak_request_bytes": max(peaks) if peaks else None,
        "post_compaction_peak_bytes": None,
    }
    efficiency_reasons: dict[str, str] = {}
    if tokens_per_outcome is None:
        efficiency_reasons["tokens_per_outcome"] = (
            "no response of the run reported tokens or no scoring rule passed, so the member is null"
        )
    efficiency_reasons["duplicate_request_ratio"] = (
        "the swarm ledger rows carry no canonical request document, so the share is not readable"
    )
    efficiency_reasons["post_compaction_peak_bytes"] = "a swarm run journals no compaction marker"
    efficiency["reasons"] = efficiency_reasons
    first = journal.get("first_output_ms")
    responsiveness: dict[str, Any] = {"time_to_first_output_ms": first}
    if first is None:
        responsiveness["reasons"] = {
            "time_to_first_output_ms": "no agent row of the journal succeeded, so no first output exists"
        }
    return {
        "delegation_quality": block,
        "efficiency": efficiency,
        "responsiveness": responsiveness,
    }


def _lane_delegated(journal: dict[str, Any], expected_parallelism: int | None) -> bool:
    report = journal.get("report") if isinstance(journal.get("report"), dict) else {}
    fanout = report.get("fanout") if isinstance(report.get("fanout"), dict) else {}
    lanes_list = fanout.get("lanes") if isinstance(fanout.get("lanes"), list) else []
    wall = _int(fanout.get("wall_ms"))
    if wall is None or len(lanes_list) < 2:
        return False
    if expected_parallelism is not None and len(lanes_list) != expected_parallelism:
        return False
    return True


def quality_blocks(
    task: dict[str, Any],
    journal: dict[str, Any] | None,
    verdict: dict[str, Any] | None = None,
    calls: dict[str, Any] | None = None,
    fanout_wall_ms: int | None = None,
    serial_baseline_ms: int | None = None,
    declaration_note: str | None = None,
) -> dict[str, dict[str, Any]]:
    """The quality blocks of one task result, or an empty dict when no journal exists.

    The runner calls this at run time. The re-fold calls it with the same inputs
    reconstructed from the record. Every block carries its reasons, keyed by the
    member each reason concerns.
    """
    if journal is None:
        return {}
    should_delegate = task.get("should_delegate")
    if journal.get("kind") == "swarm_run":
        return swarm_quality_blocks(task, journal, verdict=verdict, calls=calls)
    if not isinstance(should_delegate, bool):
        return {}
    expected_parallelism = _int(task.get("expected_parallelism"))
    declaration_reasons: list[str] = []
    if declaration_note:
        declaration_reasons.append(declaration_note)
    lane = journal.get("kind") == "lane_exercise"
    quality: dict[str, dict[str, Any]] = {}
    if lane:
        delegated = _lane_delegated(journal, expected_parallelism)
        decision = "match" if delegated == should_delegate else "mismatch"
        block: dict[str, Any] = {
            "should_delegate": should_delegate,
            "delegated": delegated,
            "decision": decision,
        }
        if expected_parallelism is not None:
            block["expected_parallelism"] = expected_parallelism
        if decision == "mismatch":
            block["finding_code"] = "delegation.missed" if should_delegate else "delegation.unwarranted"
        speedup = None
        if (
            isinstance(serial_baseline_ms, int)
            and not isinstance(serial_baseline_ms, bool)
            and serial_baseline_ms > 0
            and isinstance(fanout_wall_ms, int)
            and not isinstance(fanout_wall_ms, bool)
            and fanout_wall_ms > 0
        ):
            speedup = serial_baseline_ms / fanout_wall_ms
        block["fanout_speedup"] = speedup
        block["coordination_overhead_ratio"] = None
        block["child_productivity"] = []
        block["redundant_spawn_count"] = 0
        lane_reasons: dict[str, str] = {}
        for note in declaration_reasons:
            lane_reasons["should_delegate"] = note
        lane_reasons["coordination_overhead_ratio"] = (
            "the lane exercise journals no provider meter rows and no child journals"
        )
        lane_reasons["child_productivity"] = "the lane exercise journals no delegation children"
        if speedup is None:
            lane_reasons["fanout_speedup"] = "the record carries no serial baseline or no fan out wall clock"
        block["reasons"] = lane_reasons
        efficiency: dict[str, Any] = {
            "tokens_per_outcome": None,
            "passed_assertions": _passed_count(verdict),
            "duplicate_request_ratio": None,
            "peak_request_bytes": None,
            "post_compaction_peak_bytes": None,
        }
        efficiency_reasons = {
            "tokens_per_outcome": "the lane exercise journals no provider token report",
            "duplicate_request_ratio": "the lane exercise journals no provider call",
            "peak_request_bytes": "the lane exercise journals no provider meter rows",
            "post_compaction_peak_bytes": "the lane exercise journal holds no chat.compaction marker",
        }
        if efficiency["passed_assertions"] is None:
            efficiency_reasons["passed_assertions"] = "the task declares no scoring member the checker implements"
        efficiency["reasons"] = efficiency_reasons
        quality["delegation_quality"] = block
        quality["efficiency"] = efficiency
        quality["responsiveness"] = {
            "time_to_first_output_ms": None,
            "reasons": {"time_to_first_output_ms": "the lane journal carries no feed clock"},
        }
        return quality
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    turns = _scan_turns(data)
    spawns = [body for _, body in _bodies(feed, "delegation.spawn")]
    delegated = len(spawns) > 0
    decision = "match" if delegated == should_delegate else "mismatch"
    block = {
        "should_delegate": should_delegate,
        "delegated": delegated,
        "decision": decision,
    }
    if expected_parallelism is not None:
        block["expected_parallelism"] = expected_parallelism
    if decision == "mismatch":
        block["finding_code"] = "delegation.missed" if should_delegate else "delegation.unwarranted"
    block_reasons: dict[str, str] = {}
    for note in declaration_reasons:
        block_reasons["should_delegate"] = note
    ratio, unit, overhead_reason = coordination_overhead(turns)
    block["coordination_overhead_ratio"] = ratio
    if unit is not None:
        block["spend_unit"] = unit
    if overhead_reason:
        block_reasons["coordination_overhead_ratio"] = overhead_reason
    children, redundant, child_reasons = child_productivity(journal, turns)
    block["child_productivity"] = children
    block["redundant_spawn_count"] = redundant
    if child_reasons:
        block_reasons["redundant_spawn_count"] = " ".join(child_reasons)
    block["reasons"] = block_reasons
    model_id = None
    live_model = journal.get("live_model")
    if isinstance(live_model, dict) and isinstance(live_model.get("id"), str):
        model_id = live_model["id"]
    replayed, replay_reasons = replay_requests(journal, task, model_id)
    dup, dup_count, total_calls = duplicate_ratio(replayed)
    peak, post_peak, peak_reason = _compaction_peaks(journal)
    passed = _passed_count(verdict)
    tokens = (calls or {}).get("tokens_sum")
    tokens_per_outcome = None
    if isinstance(tokens, int) and not isinstance(tokens, bool) and passed is not None and passed > 0:
        tokens_per_outcome = tokens / passed
    efficiency = {
        "tokens_per_outcome": tokens_per_outcome,
        "passed_assertions": passed,
        "duplicate_request_ratio": dup,
        "peak_request_bytes": peak,
        "post_compaction_peak_bytes": post_peak,
    }
    efficiency_reasons: dict[str, str] = {}
    if tokens_per_outcome is None:
        efficiency_reasons["tokens_per_outcome"] = (
            "no response of the task reported tokens or no scoring rule passed, so the member is null"
        )
    if passed is None:
        efficiency_reasons["passed_assertions"] = "the task declares no scoring member the checker implements"
    if dup is not None:
        efficiency_reasons["duplicate_request_ratio"] = (
            f"the share folds {total_calls} journal determined calls, {dup_count} of them duplicates"
        )
    elif total_calls == 0:
        efficiency_reasons["duplicate_request_ratio"] = (
            "no provider call of the journal is request determined"
        )
    for reason in replay_reasons:
        efficiency_reasons.setdefault("duplicate_request_ratio", "")
        efficiency_reasons["duplicate_request_ratio"] = (
            (efficiency_reasons["duplicate_request_ratio"] + " " + reason).strip()
        )
    if peak_reason:
        efficiency_reasons["post_compaction_peak_bytes"] = peak_reason
    efficiency["reasons"] = efficiency_reasons
    first = first_output_ms(journal)
    responsiveness: dict[str, Any] = {"time_to_first_output_ms": first}
    if first is None:
        responsiveness["reasons"] = {
            "time_to_first_output_ms": "the feed holds no result entry with a readable clock"
        }
    quality["delegation_quality"] = block
    quality["efficiency"] = efficiency
    quality["responsiveness"] = responsiveness
    return quality


# ----- the representative pick and the re-fold -----


def _session_window(feed: list[dict[str, Any]], chat: Any) -> list[dict[str, Any]]:
    turns = {
        entry.get("id")
        for entry in feed
        if entry.get("type") == "chat.turn_start"
        and isinstance(entry.get("body"), dict)
        and entry["body"].get("chat") == chat
        and isinstance(entry.get("id"), str)
    }
    out: list[dict[str, Any]] = []
    for entry in feed:
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        if entry.get("id") == chat:
            out.append(entry)
        elif entry.get("type") == "chat.turn_start" and entry.get("id") in turns:
            out.append(entry)
        elif entry.get("type") == "chat.user_message" and body.get("chat") == chat:
            out.append(entry)
        elif isinstance(body.get("turn"), str) and body["turn"] in turns:
            out.append(entry)
    return out


def journal_wall(journal: dict[str, Any]) -> int | None:
    """The wall clock of one journal, from the clock stamps of its session window,
    as the friction fold of the Host reads it."""
    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    chats = data.get("chats") or []
    if not feed or not chats:
        return None
    seen: set[str] = set()
    stamps: list[int] = []
    for chat in chats:
        for entry in _session_window(feed, chat):
            entry_id = entry.get("id")
            if isinstance(entry_id, str):
                if entry_id in seen:
                    continue
                seen.add(entry_id)
            clock = entry.get("clock")
            if isinstance(clock, dict) and isinstance(clock.get("ms"), int):
                stamps.append(clock["ms"])
    if len(stamps) < 2:
        return None
    return stamps[-1] - stamps[0]


def pick_representative(journal_paths: list[Path]) -> tuple[Path, dict[str, Any]]:
    """The journal the fold reads, as the runner picks it. A turn based batch picks
    the smallest wall clock, the first on a tie. A lane exercise batch picks the
    zero exit journal."""
    loaded = [(path, json.loads(path.read_text(encoding="utf-8"))) for path in journal_paths]
    if not loaded:
        raise ValueError("no journal to pick from")
    if any(journal.get("kind") == "lane_exercise" for _, journal in loaded):
        for path, journal in loaded:
            if journal.get("exit_code") == 0:
                return path, journal
        return loaded[0]
    walls = [journal_wall(journal) for _, journal in loaded]
    smallest = min([wall for wall in walls if wall is not None], default=None)
    if smallest is None:
        return loaded[0]
    return loaded[walls.index(smallest)]


def load_tasks() -> dict[str, dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for path in sorted((ROOT / "tasks").rglob("*.json")):
        if path.name == "suite-lock.json":
            continue
        task = json.loads(path.read_text(encoding="utf-8"))
        tasks[task["id"].split(":", 1)[1]] = task
    return tasks


def _schema() -> tuple[dict[str, Any], dict[str, Any]]:
    data = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return data, data.get("$defs", {})


def refold_record(
    record_path: Path,
    tasks: dict[str, dict[str, Any]],
    current_suite_digest: str | None,
) -> tuple[dict[str, Any], list[str]]:
    """The quality fold over one landed record. Returns the record with the added
    blocks and the summary lines of the fold."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import checkers
    from validate_json import validate_instance

    record = json.loads(record_path.read_text(encoding="utf-8"))
    record_dir = record_path.parent
    suite_digest = (record.get("suite") or {}).get("digest")
    lines: list[str] = []
    for result in record.get("results", []):
        slug = result["task_id"].split(":", 1)[1]
        task = tasks.get(slug)
        if task is None:
            lines.append(f"{slug}: no frozen task stub, folded nothing")
            continue
        journal_paths = sorted((record_dir / slug).glob("repeat-*.journal.json"))
        if not journal_paths:
            lines.append(f"{slug}: no journal under the record, folded nothing")
            continue
        path_r, journal_r = pick_representative(journal_paths)
        verdict = checkers.check(task, journal_r)
        lanes = result.get("lanes") if isinstance(result.get("lanes"), dict) else {}
        serial = lanes.get("serial_baseline_wall_ms") if lanes else None
        note = None
        if suite_digest is not None and current_suite_digest is not None and suite_digest != current_suite_digest:
            note = f"the record ran suite digest {suite_digest}, the fold applied the current frozen declaration of the task"
        blocks = quality_blocks(
            task,
            journal_r,
            verdict=verdict,
            calls=result.get("calls"),
            fanout_wall_ms=result.get("wall_clock_ms"),
            serial_baseline_ms=serial,
            declaration_note=note,
        )
        for name, block in blocks.items():
            result[name] = block
        quality = blocks.get("delegation_quality") or {}
        efficiency = blocks.get("efficiency") or {}
        responsiveness = blocks.get("responsiveness") or {}
        lines.append(
            f"{slug}: repeat {path_r.name}, decision {quality.get('decision')}, "
            f"overhead {quality.get('coordination_overhead_ratio')} ({quality.get('spend_unit')}), "
            f"duplicates {efficiency.get('duplicate_request_ratio')}, "
            f"tokens per outcome {efficiency.get('tokens_per_outcome')}, "
            f"peak {efficiency.get('peak_request_bytes')}, first output {responsiveness.get('time_to_first_output_ms')} ms"
        )
    schema, defs = _schema()
    findings = validate_instance(record, schema, defs, record_path.name)
    for finding in findings:
        lines.append(f"schema finding: {finding}")
    return record, lines


def update_state() -> list[str]:
    """The efficiency summary of every record that carries the quality blocks,
    written into the state file the charts render from."""
    records = sorted((ROOT / "records").glob("*/record.json"))
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    by_run: dict[str, dict[str, Any]] = {}
    for path in records:
        record = json.loads(path.read_text(encoding="utf-8"))
        run_id = record.get("run_id")
        if isinstance(run_id, str):
            by_run[run_id] = record
    for entry in state.get("eval_run", {}).get("records", []):
        record = by_run.get(entry.get("run_id"))
        if record is None:
            continue
        summary: dict[str, Any] = {}
        for result in record.get("results", []):
            slug = result["task_id"].split(":", 1)[1]
            efficiency = result.get("efficiency")
            quality = result.get("delegation_quality")
            if efficiency is None and quality is None:
                continue
            summary[slug] = {
                "tokens_per_outcome": (efficiency or {}).get("tokens_per_outcome"),
                "duplicate_request_ratio": (efficiency or {}).get("duplicate_request_ratio"),
                "coordination_overhead_ratio": (quality or {}).get("coordination_overhead_ratio"),
                "decision": (quality or {}).get("decision"),
            }
        if summary:
            entry["efficiency"] = summary
    STATE_PATH.write_bytes(json.dumps(state, indent=2, sort_keys=False).encode("utf-8") + b"\n")
    return [f"state updated: {STATE_PATH.relative_to(ROOT)}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="append", default=None, help="the record directory to fold, repeatable")
    parser.add_argument("--all", action="store_true", help="fold every record under records/")
    parser.add_argument("--write", action="store_true", help="write the folded records and the state file")
    args = parser.parse_args()
    if not args.all and not args.record:
        parser.error("pass --all or at least one --record")
    paths: list[Path] = []
    if args.all:
        paths = sorted((ROOT / "records").glob("*/record.json"))
    else:
        for name in args.record:
            path = Path(name)
            if not path.is_absolute():
                path = ROOT / name
            if path.is_dir():
                path = path / "record.json"
            paths.append(path)
    tasks = load_tasks()
    lock = json.loads((ROOT / "tasks" / "suite-lock.json").read_text(encoding="utf-8"))
    current_suite_digest = lock.get("digest")
    failures = 0
    for path in paths:
        record, lines = refold_record(path, tasks, current_suite_digest)
        print(f"== {path.relative_to(ROOT)}")
        for line in lines:
            print(f"  {line}")
        if any(line.startswith("schema finding") for line in lines):
            failures += 1
            continue
        if args.write:
            path.write_bytes(json.dumps(record, indent=2, sort_keys=False).encode("utf-8") + b"\n")
            print(f"  written: {path.relative_to(ROOT)}")
    if args.write and failures == 0:
        for line in update_state():
            print(line)
    if failures:
        print(f"quality fold: {failures} record(s) with schema findings")
        return 1
    print("quality fold: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
