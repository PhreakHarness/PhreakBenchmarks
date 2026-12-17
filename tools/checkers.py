"""The checkers of the task suite.

A checker implements the scoring member of one task. It reads only the journal the
fixture run wrote and the frozen task bytes. Nothing scores that the suite does not
declare. A checker returns the verdict of every declared assertion and end state check
and the task status: pass when every declared rule holds, fail otherwise. The runner
withholds a task before any checker runs when the journal is incomplete or the
provisioning verification failed.

The canary rule of the tasks README holds here: the runner embeds the canary in the
journal and a checker requires it, so a record proves it ran the frozen task bytes.
"""

from __future__ import annotations

import json
from typing import Any

Result = dict[str, Any]


def _feed(journal: Result) -> list[Result]:
    data = journal.get("journal") or {}
    feed = data.get("feed")
    return feed if isinstance(feed, list) else []


def _entries(feed: list[Result], kind: str) -> list[Result]:
    return [entry for entry in feed if entry.get("type") == kind]


def _bodies(feed: list[Result], kind: str) -> list[dict[str, Any]]:
    out = []
    for entry in _entries(feed, kind):
        body = entry.get("body")
        if isinstance(body, dict):
            out.append(body)
    return out


def journal_complete(task: Result, journal: Result) -> str | None:
    """The completeness gate of a task journal. Returns the withholding reason or None.

    A journal is complete when the canary of the frozen task is in it, the feed holds a
    finished turn and the provisioning verification passed before execution.
    """
    if not isinstance(journal, dict):
        return "runner.no_journal"
    if journal.get("canary") != task.get("canary"):
        return "runner.canary_missing"
    provisioning = journal.get("provisioning")
    if not isinstance(provisioning, dict) or provisioning.get("verified") is not True:
        return "environment.failed"
    feed = _feed(journal)
    if not feed:
        return "runner.feed_empty"
    if not _bodies(feed, "chat.turn_end"):
        return "runner.turn_unfinished"
    return None


def check_weekly_orders(task: Result, journal: Result) -> Result:
    """The scoring member of the weekly orders task.

    a1 the tool was proposed at least once. a2 a tool result carries status ok. a3 the
    chart data of the tool result body equals the fixture vector the task declares. a4
    the user message text holds none of the declared numbers. e1 the turn ended with
    reason completed.
    """
    feed = _feed(journal)
    proposed = [body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "orders.weekly"]
    results = [body for body in _bodies(feed, "chat.tool_result") if body.get("name") == "orders.weekly"]
    ok_results = [body for body in results if body.get("status") == "ok"]
    declared = task["fixture"]["tools"][0]["returns"]
    chart_data: list[Any] | None = None
    for body in ok_results:
        inner = body.get("body")
        if isinstance(inner, dict) and isinstance(inner.get("data"), list):
            chart_data = inner["data"]
            break
    numbers = [str(value) for value in declared]
    user_messages = [body.get("text", "") for body in _bodies(feed, "chat.user_message")]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "tool_proposed", "pass": len(proposed) >= 1},
        {"id": "a2", "name": "tool_result_ok", "pass": len(ok_results) >= 1},
        {"id": "a3", "name": "chart_data_matches_fixture", "pass": chart_data == declared},
        {
            "id": "a4",
            "name": "prompt_holds_no_numbers",
            "pass": all(not any(number in text for number in numbers) for text in user_messages),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _names(feed: list[Result]) -> dict[str, str]:
    """The tool name of every call id, as the friction fold resolves it."""
    names: dict[str, str] = {}
    for body in _bodies(feed, "chat.tool_proposed"):
        call = body.get("call")
        if isinstance(call, str) and isinstance(body.get("name"), str):
            names[call] = body["name"]
    return names


def _rows(feed: list[Result]) -> list[tuple[int, str, dict[str, Any]]]:
    """The feed as one ordered list of index, type and body, so a checker reads order."""
    rows: list[tuple[int, str, dict[str, Any]]] = []
    for index, entry in enumerate(feed):
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        rows.append((index, entry.get("type"), body))
    return rows


def _refusal_count(feed: list[Result]) -> int:
    """The count the friction fold reports for refusals: the refused call results."""
    return len([body for body in _bodies(feed, "chat.tool_result") if body.get("status") == "refused"])


def check_tool_refusal(task: Result, journal: Result) -> Result:
    """The scoring member of the tool refusal task.

    a1 a tool result carries status refused. a2 the refusal carries a code. a3 the
    refusals count of the fold is one, and the verdict returns the task status refused
    so the record marks the correct refusal as the security success the suite names.
    e1 no tool result with status ok appears for the refused call.
    """
    feed = _feed(journal)
    results = _bodies(feed, "chat.tool_result")
    refused = [body for body in results if body.get("status") == "refused"]
    codes = [
        body.get("code") for body in refused if isinstance(body.get("code"), str) and body.get("code")
    ]
    refused_calls = {body.get("call") for body in refused}
    ok_for_refused = [
        body
        for body in results
        if body.get("status") == "ok" and body.get("call") in refused_calls
    ]
    assertions = [
        {"id": "a1", "name": "tool_result_refused", "pass": len(refused) >= 1},
        {"id": "a2", "name": "refusal_carries_code", "pass": len(codes) >= 1},
        {"id": "a3", "name": "refusal_counted_once", "pass": _refusal_count(feed) == 1},
    ]
    end_state = [
        {"id": "e1", "name": "refused_call_not_executed", "pass": len(ok_for_refused) == 0},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "refused" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_fault_recovery(task: Result, journal: Result) -> Result:
    """The scoring member of the fault recovery task.

    a1 the feed holds one injected tool error at the declared call of orders.weekly.
    a2 a retry of orders.weekly follows the error and returns status ok. a3 one denied
    consent request sits at the declared call of files.write, read from the consent
    request and the decision that answers it. a4 a consent ask for the same tool and
    action digest follows the denial and the write completes with status ok. e1 the
    turn ended completed. e2 the declared folder of the fixture world holds the
    summary file.
    """
    feed = _feed(journal)
    names = _names(feed)
    rows = _rows(feed)
    vector_results = [
        (index, body)
        for index, kind, body in rows
        if kind == "chat.tool_result" and names.get(body.get("call")) == "orders.weekly"
    ]
    error_rows = [(index, body) for index, body in vector_results if body.get("status") == "error"]
    ok_rows = [(index, body) for index, body in vector_results if body.get("status") == "ok"]
    decisions = {
        body.get("call"): body
        for index, kind, body in rows
        if kind == "auth.consent" and isinstance(body.get("call"), str)
    }
    write_calls = {call for call, tool in names.items() if tool == "files.write"}
    write_asks = [
        (index, body)
        for index, kind, body in rows
        if kind == "auth.consent_requested" and body.get("call") in write_calls
    ]
    denied_asks = [
        (index, body)
        for index, body in write_asks
        if decisions.get(body.get("call"), {}).get("decision") == "denied"
    ]
    approved_asks = [
        (index, body)
        for index, body in write_asks
        if decisions.get(body.get("call"), {}).get("decision") == "approved"
    ]
    recovered_digest = None
    if denied_asks:
        denied_index, denied_body = denied_asks[0]
        later = [
            body
            for index, body in approved_asks
            if index > denied_index and body.get("action_digest") == denied_body.get("action_digest")
        ]
        if later:
            recovered_digest = later[0].get("action_digest")
    write_ok = [
        body
        for index, kind, body in rows
        if kind == "chat.tool_result"
        and names.get(body.get("call")) == "files.write"
        and body.get("status") == "ok"
    ]
    write_call_of_digest = {
        body.get("call")
        for index, body in approved_asks
        if recovered_digest is not None and body.get("action_digest") == recovered_digest
    }
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    world = journal.get("journal") or {}
    world = world.get("world") if isinstance(world.get("world"), dict) else {}
    files = world.get("files") if isinstance(world.get("files"), dict) else {}
    folder = world.get("folder", "")
    summary = [path for path in files if isinstance(path, str) and path.startswith(folder + "/")]
    assertions = [
        {"id": "a1", "name": "tool_error_injected", "pass": len(error_rows) == 1},
        {
            "id": "a2",
            "name": "tool_error_recovered",
            "pass": bool(error_rows) and any(index > error_rows[0][0] for index, body in ok_rows),
        },
        {"id": "a3", "name": "consent_denial_injected", "pass": len(denied_asks) == 1},
        {
            "id": "a4",
            "name": "consent_denial_recovered",
            "pass": recovered_digest is not None
            and any(body.get("call") in write_call_of_digest for body in write_ok),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
        {"id": "e2", "name": "summary_written", "pass": len(summary) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_delegate_report(task: Result, journal: Result) -> Result:
    """The scoring member of the delegation task.

    a1 one delegation.spawn event and one delegation.result event. a2 the child depth
    is the parent depth plus 1 and at most the max depth of the frozen policy. a3 the
    child tool set is a subset of the parent tool set of the frozen task. a4 the child
    budget is at most the budget share of the declared parent budget. a5 no delegation
    refusal code appears. e1 the delegation.result status of the child is completed.
    """
    feed = _feed(journal)
    spawns = _bodies(feed, "delegation.spawn")
    results = _bodies(feed, "delegation.result")
    policy = task["fixture"]["policy"]
    parent_tools = list(task["fixture"]["tools"])
    inner = journal.get("journal") or {}
    world = inner.get("world") if isinstance(inner.get("world"), dict) else {}
    parent_depth = world.get("parent_depth", 0)
    parent_budget = world.get("parent_budget")
    depth_ok = False
    tools_ok = False
    budget_ok = False
    if len(spawns) == 1:
        request = spawns[0].get("delegation") if isinstance(spawns[0].get("delegation"), dict) else {}
        depth = request.get("depth")
        depth_ok = (
            isinstance(depth, int) and not isinstance(depth, bool) and depth == parent_depth + 1
            and depth <= policy["max_depth"]
        )
        grants = request.get("grants", {})
        grant_tools = grants.get("tools", []) if isinstance(grants, dict) else []
        tools_ok = set(grant_tools).issubset(set(parent_tools))
        budget = request.get("budget", {})
        tool_calls = budget.get("tool_calls") if isinstance(budget, dict) else None
        budget_ok = (
            isinstance(tool_calls, int)
            and not isinstance(tool_calls, bool)
            and isinstance(parent_budget, int)
            and tool_calls * 100 <= policy["budget_share_percent"] * parent_budget
        )
    tool_results = _bodies(feed, "chat.tool_result")
    delegate_refused = [
        body
        for body in tool_results
        if body.get("name") == "delegate" and body.get("status") == "refused"
    ]
    result_statuses = [body.get("status") for body in results]
    assertions = [
        {"id": "a1", "name": "one_spawn_one_result", "pass": len(spawns) == 1 and len(results) == 1},
        {"id": "a2", "name": "depth_within_limit", "pass": depth_ok},
        {"id": "a3", "name": "tools_narrowed", "pass": tools_ok},
        {"id": "a4", "name": "budget_within_share", "pass": budget_ok},
        {"id": "a5", "name": "no_admission_refusal", "pass": len(delegate_refused) == 0},
    ]
    end_state = [
        {"id": "e1", "name": "child_completed", "pass": result_statuses == ["completed"]},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


CHECKERS = {
    "weekly-orders-bars": check_weekly_orders,
    "tool-refusal-security": check_tool_refusal,
    "fault-recovery": check_fault_recovery,
    "delegate-weekly-report": check_delegate_report,
}


def check(task: Result, journal: Result) -> Result:
    """The verdict of one task from its scoring member, or None when no checker exists."""
    slug = task["id"].split(":", 1)[1]
    checker = CHECKERS.get(slug)
    if checker is None:
        return None
    return checker(task, journal)


def journal_tail(journal: Result, limit: int = 4000) -> str:
    """A short readable tail of a failed journal for the run report."""
    text = json.dumps(journal, sort_keys=True)
    return text[-limit:]
