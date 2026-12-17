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


CHECKERS = {
    "weekly-orders-bars": check_weekly_orders,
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
