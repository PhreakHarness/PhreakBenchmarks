"""The unattended run rules of PhreakSpec `contracts/mesh/docs/unattended.md` (addendum to `phreak.runs/v1`).

This is the Host's reading of the schedule record, the owner entries and their fold, the admission checks, the
charge of a finished turn, the restart rule and the synthesis rule. `tests/test_unattended_rules.py` replays
every case of the shared `unattended.json` vectors against it, so it cannot drift from the contract. Every
rule denies when a fact is missing or unclear. Nothing here starts a turn or writes a file.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import phreak_core

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1
# The most tokens one turn may report. A larger number cannot be true and is charged as a missing report.
TOKEN_REPORT_MAX = 2**32 - 1
MAX_PROMPT_BYTES = 8192
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
AGENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
KINDS = ("run", "synthesis")
STORE_OPS = ("add", "pause", "resume", "remove")
SCHEDULE_FIELDS = ("interval_ms", "anchor_ms", "catch_up", "grace_ms", "max_catch_up", "precheck")
BUDGET_FIELDS = ("max_runs", "max_tokens_per_run", "max_tokens_total")
RECORD_FIELDS = ("agent", "budget", "id", "kind", "memory_scope", "policy", "prompt", "schedule", "v")
# The Unicode White_Space set. `str.strip` also removes a few separators outside it, so it is not used.
WHITESPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000"
    + "".join(chr(c) for c in range(0x2000, 0x200B))
)


class Refusal(Exception):
    """A refusal with a stable dotted code, the shape of every Host refusal."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def canonical(value: Any) -> bytes:
    """The canonical JSON bytes (LETS-CJ/1) of a value, from the trust core's own canonicalizer."""
    return bytes(phreak_core.canonical_json(json.dumps(value, ensure_ascii=False)))


def sha256_id(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _is_int(value: Any, upper: int = U64_MAX) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= upper


def _scope_ok(scope: Any) -> bool:
    return (
        isinstance(scope, dict)
        and set(scope) == {"project", "tool"}
        and all(v is None or (isinstance(v, str) and v != "") for v in scope.values())
    )


def validate_record(record: Any) -> None:
    """Raises `unattended.invalid` unless the record is exactly the shape of section 1."""
    ok = (
        isinstance(record, dict)
        and set(record) == set(RECORD_FIELDS)
        and record["v"] == 1
        and type(record["v"]) is int
        and isinstance(record["id"], str)
        and ID_RE.fullmatch(record["id"]) is not None
        and isinstance(record["agent"], str)
        and AGENT_RE.fullmatch(record["agent"]) is not None
        and record["kind"] in KINDS
        and isinstance(record["prompt"], str)
        and not all(c in WHITESPACE for c in record["prompt"])
        and len(record["prompt"].encode("utf-8")) <= MAX_PROMPT_BYTES
        and isinstance(record["policy"], str)
        and DIGEST_RE.fullmatch(record["policy"]) is not None
        and _scope_ok(record["memory_scope"])
    )
    if ok:
        schedule, budget = record["schedule"], record["budget"]
        ok = (
            isinstance(schedule, dict)
            and set(schedule) == set(SCHEDULE_FIELDS)
            and _is_int(schedule["interval_ms"])
            and schedule["interval_ms"] > 0
            and _is_int(schedule["anchor_ms"])
            and _is_int(schedule["grace_ms"])
            and _is_int(schedule["max_catch_up"], U32_MAX)
            and isinstance(schedule["catch_up"], bool)
            and isinstance(schedule["precheck"], bool)
            and isinstance(budget, dict)
            and set(budget) == set(BUDGET_FIELDS)
            and all(_is_int(budget[name]) and budget[name] > 0 for name in BUDGET_FIELDS)
            and budget["max_tokens_per_run"] <= budget["max_tokens_total"]
        )
    if not ok:
        raise Refusal("unattended.invalid", "the schedule record does not match its shape")


def record_digest(record: dict[str, Any]) -> str:
    validate_record(record)
    return sha256_id(canonical(record))


def action_digest(op: str, schedule_id: str, digest: str | None) -> str:
    """The digest the owner approves for one entry."""
    return sha256_id(canonical({"id": schedule_id, "kind": "run.schedule." + op, "record": digest, "v": 1}))


def entry(op: str, schedule_id: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    """An owner entry for `op`, with the approval digest of exactly that action."""
    made: dict[str, Any] = {
        "approval": action_digest(op, schedule_id, record_digest(record) if record is not None else None),
        "id": schedule_id,
        "op": op,
    }
    if record is not None:
        made["record"] = record
    return made


def store_fold(entries: list[Any], policy: str | None) -> dict[str, Any]:
    """The schedules the owner entries leave, with the entries that were refused and the removed ids."""
    schedules: dict[str, dict[str, Any]] = {}
    removed: list[str] = []
    refused: list[dict[str, Any]] = []
    for index, owner_entry in enumerate(entries):
        try:
            _apply(owner_entry, policy, schedules, removed)
        except Refusal as error:
            refused.append({"code": error.code, "index": index})
    live = [
        {"id": sid, "record": item["record"], "state": item["state"]}
        for sid, item in sorted(schedules.items())
    ]
    return {"refused": refused, "removed": sorted(removed), "schedules": live}


def _apply(entry_: Any, policy: str | None, schedules: dict[str, dict[str, Any]], removed: list[str]) -> None:
    if (
        not isinstance(entry_, dict)
        or entry_.get("op") not in STORE_OPS
        or not isinstance(entry_.get("id"), str)
    ):
        raise Refusal("unattended.invalid", "the entry is not an owner entry")
    op, sid = entry_["op"], entry_["id"]
    record = entry_.get("record")
    digest = None
    if op == "add":
        validate_record(record)
        if record["id"] != sid:
            raise Refusal("unattended.invalid", "the record names another id")
        digest = record_digest(record)
    elif record is not None:
        raise Refusal("unattended.invalid", "only an add carries a record")
    if entry_.get("approval") != action_digest(op, sid, digest):
        raise Refusal("unattended.approval_mismatch", "the approval is not the digest of this action")
    if op == "add":
        if sid in removed:
            raise Refusal("unattended.id_removed", "a removed id is never used again")
        if sid in schedules:
            raise Refusal("unattended.exists", "the id is in use")
        if policy is None or record["policy"] != policy:
            raise Refusal("unattended.policy_changed", "the record names another approved policy")
        schedules[sid] = {"record": record, "state": "active"}
        return
    if sid in removed or sid not in schedules:
        raise Refusal("unattended.unknown", "no such schedule")
    if op == "remove":
        del schedules[sid]
        removed.append(sid)
    else:
        schedules[sid]["state"] = "paused" if op == "pause" else "active"


def admit(facts: dict[str, Any]) -> dict[str, Any]:
    """May this slot start an unattended turn? The first failing check is the refusal."""
    item = facts.get("schedule")
    if facts.get("removed") or item is None:
        raise Refusal("unattended.removed", "the schedule is not in the store")
    if item["state"] != "active":
        raise Refusal("unattended.paused", "the schedule is paused")
    record = item["record"]
    validate_record(record)
    if facts.get("policy") is None or record["policy"] != facts["policy"]:
        raise Refusal("unattended.policy_changed", "the record names another approved policy")
    if facts.get("armed_agent") != record["agent"]:
        raise Refusal("unattended.agent_not_armed", "the node is not armed as this agent")
    if facts.get("budgets_on") is not True:
        raise Refusal("unattended.budget_off", "an unattended run needs budgets on")
    if facts.get("lease_held") is not True:
        raise Refusal("unattended.no_lease", "this device does not hold the run lease")
    status = facts.get("run_status")
    if not isinstance(status, dict) or status.get("state") != "active":
        if (
            isinstance(status, dict)
            and status.get("state") == "paused"
            and status.get("reason") == "needs_owner"
        ):
            raise Refusal("unattended.waiting_consent", "an earlier round waits on an owner decision")
        raise Refusal("unattended.run_not_active", "the run is not active")
    usage, budget = facts["usage"], record["budget"]
    if usage["runs"] >= budget["max_runs"]:
        raise Refusal("unattended.budget_spent", "limit.rounds")
    if usage["tokens"] >= budget["max_tokens_total"]:
        raise Refusal("unattended.budget_spent", "limit.tokens")
    return {
        "admit": True,
        "token_cap": min(budget["max_tokens_per_run"], budget["max_tokens_total"] - usage["tokens"]),
    }


def token_cap(budget: dict[str, int], usage: dict[str, int]) -> int:
    return min(budget["max_tokens_per_run"], max(budget["max_tokens_total"] - usage["tokens"], 0))


def charge(reported_tokens: int | None, budget: dict[str, int], usage: dict[str, int]) -> dict[str, Any]:
    """The usage after a finished turn and the stop it causes. A turn that reported nothing, zero, a negative
    or fractional number, a boolean or more than `TOKEN_REPORT_MAX` is charged its whole cap. Any other report
    is charged as it is, also when it is more than the cap (`unattended.md` section 4).
    """
    cap = token_cap(budget, usage)
    usable = _is_int(reported_tokens, TOKEN_REPORT_MAX) and reported_tokens >= 1
    spent = reported_tokens if usable else cap
    new_usage = {"runs": usage["runs"] + 1, "tokens": min(usage["tokens"] + spent, U64_MAX)}
    stop = None
    if new_usage["runs"] >= budget["max_runs"]:
        stop = "limit.rounds"
    elif new_usage["tokens"] >= budget["max_tokens_total"]:
        stop = "limit.tokens"
    return {"stop": stop, "usage": new_usage}


def restart_state(events: list[dict[str, Any]]) -> dict[str, Any]:
    """`last_slot` and the open slot of a run journal. An open slot is a fire no round or status follows."""
    last_slot: int | None = None
    open_slot: int | None = None
    for event in events:
        body = event.get("body", {})
        if event.get("type") == "run.schedule" and body.get("op") in ("fired", "skipped"):
            slot = body.get("slot")
            if _is_int(slot):
                last_slot = slot if last_slot is None else max(last_slot, slot)
            open_slot = slot if body.get("op") == "fired" and _is_int(slot) else open_slot
        elif event.get("type") == "run.goal" and body.get("op") in ("round", "status"):
            open_slot = None
    return {
        "action": "pause_interrupted" if open_slot is not None else "plan",
        "last_slot": last_slot,
        "open_slot": open_slot,
    }


def synthesis_effect(
    event_type: str, op: str | None, record: dict[str, Any], candidate: dict[str, Any] | None
) -> None:
    """A synthesis run may stage inside its memory scope and write nothing else."""
    if record["kind"] != "synthesis":
        raise Refusal("unattended.not_synthesis", "only a synthesis schedule stages")
    if (event_type, op) != ("learn.proposal", "stage"):
        raise Refusal("unattended.adoption_forbidden", "an unattended run only stages")
    if (
        candidate is None
        or candidate.get("scope") != record["memory_scope"]
        or candidate.get("wider") is not False
    ):
        raise Refusal("unattended.scope_wider", "a candidate stays in the schedule memory scope")


def replay(kind: str, case_input: dict[str, Any]) -> dict[str, Any]:
    """One vector case, as `{ok: ...}` or `{error: code}`. The conformance test compares it to the vector."""
    try:
        if kind == "unattended_record_digest":
            return {"ok": {"digest": record_digest(case_input["record"])}}
        if kind == "unattended_action_digest":
            return {
                "ok": {
                    "digest": action_digest(
                        case_input["op"], case_input["id"], case_input.get("record_digest")
                    )
                }
            }
        if kind == "unattended_store_fold":
            return {"ok": store_fold(case_input["entries"], case_input.get("policy"))}
        if kind == "unattended_admit":
            return {"ok": admit(case_input)}
        if kind == "unattended_charge":
            return {"ok": charge(case_input.get("tokens"), case_input["budget"], case_input["usage"])}
        if kind == "unattended_restart_state":
            return {"ok": restart_state(case_input["events"])}
        if kind == "unattended_synthesis_effect":
            synthesis_effect(
                case_input["type"], case_input.get("op"), case_input["record"], case_input.get("candidate")
            )
            return {"ok": {"allowed": True}}
    except Refusal as error:
        return {"error": error.code}
    raise Refusal("unattended.unknown_vector", kind)
