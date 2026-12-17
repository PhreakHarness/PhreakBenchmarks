"""The fixture task driver of the eval runner.

One subprocess runs one repeat of one task in fixture mode. The orchestrator starts
this file with the Python of the Host virtual environment and passes the pinned Host
package directory first on the import path. The driver boots the fixture runtime, runs
the scenario of the task, folds nothing and scores nothing. It writes one journal file
with the feed, the meter rows and the provisioning result. The orchestrator reads the
journal, calls the friction fold of the Host as a library and applies the scoring
member of the frozen task.

The fixture runtime follows the stand-in runtime pattern of the Host test suite. The
feed entries carry the turn contract shapes the fold reads. The meter rows carry the
request bytes of what the model received, the reply bytes of what it answered and no
token report, because the stub model reports none.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

MAX_TOOL_ROUNDS = 4


def canonical(value: Any) -> bytes:
    import phreak_core

    return phreak_core.canonical_json(json.dumps(value, sort_keys=True))


def digest_of(value: Any) -> str:
    import phreak_core

    return phreak_core.digest(canonical(value))


class FixtureRuntime:
    """The fixture turn engine: a feed, the stub script model and the tool fixtures.

    The feed entries follow the shapes the dream fold reads. Every entry carries its
    clock stamp, so the fold reads a wall clock. The meter keeps one row per provider
    call of a turn.
    """

    def __init__(self, tools: dict[str, Any], stub: dict[str, Any], device: str) -> None:
        import phreak_core

        self._core = phreak_core
        self.tools = tools
        self.stub = stub
        self.device = device
        self.feed_id = phreak_core.digest(f"feed:{device}".encode())
        self.entries: list[dict[str, Any]] = []
        self.meter: dict[str, list[dict[str, Any]]] = {}
        self.chats: list[str] = []

    def append(self, kind: str, body: dict[str, Any]) -> str:
        stamp = {"ms": int(time.time() * 1000), "n": len(self.entries)}
        header = {
            "type": kind,
            "body": body,
            "feed": self.feed_id,
            "seq": len(self.entries) + 1,
            "clock": stamp,
        }
        entry_id = self._core.digest(self._core.canonical_json(json.dumps(header, sort_keys=True)))
        self.entries.append({**header, "id": entry_id})
        return entry_id

    def create_chat(self) -> str:
        chat = self.append("chat.create", {})
        self.chats.append(chat)
        return chat

    def read_log(self, after_seq: int | None = None) -> str:
        rows = [
            entry for entry in self.entries if after_seq is None or entry["seq"] > after_seq
        ]
        return json.dumps(rows)

    def turn_meter(self, turn: str) -> str:
        return json.dumps(self.meter.get(turn, []))

    def run_turn(self, chat: str, text: str) -> str:
        return self._turn(chat, text)

    def _history(self, chat: str) -> list[dict[str, str]]:
        turn_chat: dict[str, str] = {}
        for entry in self.entries:
            if entry["type"] == "chat.turn_start":
                turn_chat[entry["id"]] = entry["body"]["chat"]
        out: list[dict[str, str]] = []
        for entry in self.entries:
            body = entry["body"]
            if entry["type"] == "chat.user_message" and body.get("chat") == chat:
                out.append({"role": "user", "content": body["text"]})
            elif entry["type"] == "chat.assistant_message" and turn_chat.get(body.get("turn")) == chat:
                out.append({"role": "assistant", "content": body["text"]})
            elif entry["type"] == "chat.tool_result" and body.get("chat") == chat:
                out.append({"role": "tool", "content": json.dumps(body.get("body"), sort_keys=True)})
        return out

    def _respond(self, state: dict[str, Any]) -> dict[str, Any]:
        for rule in self.stub.get("rules", []):
            if self._matches(rule.get("when", {}), state):
                return rule.get("respond", {})
        return {"text": "No rule matched.", "tool_calls": []}

    def _matches(self, when: dict[str, Any], state: dict[str, Any]) -> bool:
        if when.get("always") is True:
            return True
        role = when.get("last_role")
        if role is not None and state["last_role"] != role:
            return False
        needle = when.get("last_user_contains")
        if needle is not None and needle not in state["last_user"]:
            return False
        name = when.get("last_tool_name")
        if name is not None and state["last_tool_name"] != name:
            return False
        status = when.get("last_tool_status")
        if status is not None and state["last_tool_status"] != status:
            return False
        return True

    def _turn(self, chat: str, text: str) -> str:
        turn = self.append("chat.turn_start", {"chat": chat, "message": None})
        self.append("chat.user_message", {"chat": chat, "text": text})
        self.meter[turn] = []
        state = {
            "last_role": "user",
            "last_user": text,
            "last_tool_name": None,
            "last_tool_status": None,
        }
        messages = [{"role": "user", "content": text}]
        status = "completed"
        code = None
        for round_number in range(1, MAX_TOOL_ROUNDS + 1):
            request_bytes = len(self._core.canonical_json(json.dumps(messages, sort_keys=True)))
            respond = self._respond(state)
            calls = respond.get("tool_calls") or []
            reply = respond.get("text")
            if calls:
                for proposed in calls:
                    name = proposed.get("name")
                    call_id = self.append(
                        "chat.tool_proposed",
                        {
                            "turn": turn,
                            "chat": chat,
                            "call": digest_of({"turn": turn, "n": len(self.entries), "name": name}),
                            "name": name,
                            "arguments": proposed.get("arguments", {}),
                        },
                    )
                    result = self.tools[name].call(proposed.get("arguments", {}))
                    self.append(
                        "chat.tool_result",
                        {
                            "turn": turn,
                            "chat": chat,
                            "call": call_id,
                            "name": name,
                            "status": result["status"],
                            "code": result.get("code"),
                            "body": result.get("body"),
                        },
                    )
                    state["last_role"] = "tool"
                    state["last_tool_name"] = name
                    state["last_tool_status"] = result["status"]
                    messages.append(
                        {
                            "role": "tool",
                            "content": json.dumps(result.get("body"), sort_keys=True),
                        }
                    )
                self.meter[turn].append(
                    {
                        "round": round_number,
                        "request_bytes": request_bytes,
                        "reply_bytes": 0,
                        "tokens": None,
                    }
                )
                continue
            text_reply = self._fill(reply or "", state)
            self.meter[turn].append(
                {
                    "round": round_number,
                    "request_bytes": request_bytes,
                    "reply_bytes": len(text_reply.encode("utf-8")),
                    "tokens": None,
                }
            )
            self.append("chat.assistant_message", {"turn": turn, "text": text_reply})
            self.append("chat.turn_end", {"turn": turn, "reason": "completed", "code": code})
            return json.dumps({"status": status, "turn": turn, "pending": None, "code": code})
        status = "failed"
        code = "turn.loop_exhausted"
        self.append("chat.turn_end", {"turn": turn, "reason": status, "code": code})
        return json.dumps({"status": status, "turn": turn, "pending": None, "code": code})

    def _fill(self, text: str, state: dict[str, Any]) -> str:
        return text.replace("{{last_user}}", state["last_user"] or "")


class EchoVectorTool:
    """One tool fixture: returns its declared vector as the chart data."""

    def __init__(self, returns: list[int]) -> None:
        self.returns = returns

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": {"data": list(self.returns)}}


def probe_tool(tool: EchoVectorTool, expected: list[int]) -> bool:
    """The provisioning probe: one direct call compares the return against the declared vector."""
    result = tool.call({})
    return result["status"] == "ok" and result.get("body", {}).get("data") == expected


def run_weekly_orders(task: dict[str, Any], stub: dict[str, Any], device: str) -> dict[str, Any]:
    """The scenario of the weekly orders task, from the frozen fixture declaration."""
    declared = task["fixture"]["tools"][0]
    tool = EchoVectorTool(declared["returns"])
    checks = [
        {
            "check": "a probe call to orders.weekly returns the declared vector",
            "pass": probe_tool(tool, declared["returns"]),
        }
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime({"orders.weekly": tool}, stub, device)
    chat = runtime.create_chat()
    outcome = json.loads(runtime.run_turn(chat, "Show the weekly orders as a bar chart."))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
    }
    return {"verified": True, "checks": checks, "journal": journal}


SCENARIOS = {
    "weekly-orders-bars": run_weekly_orders,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, help="the frozen task JSON file")
    parser.add_argument("--stub", required=True, help="the stub script JSON file of the model identity")
    parser.add_argument("--out", required=True, help="the journal file to write")
    parser.add_argument("--repeat", type=int, default=1, help="the one-based repeat number")
    parser.add_argument("--host-python", required=True, help="the pinned Host package directory")
    args = parser.parse_args()

    sys.path.insert(0, args.host_python)
    import phreak_core
    import phreak_host

    bound = str(Path(phreak_host.__file__).resolve()).replace("\\", "/")
    pinned = str(Path(args.host_python).resolve()).replace("\\", "/")
    if not bound.startswith(pinned):
        print(f"host binding mismatch: {bound} is not under {pinned}", file=sys.stderr)
        return 2

    task_path = Path(args.task)
    task = json.loads(task_path.read_text(encoding="utf-8"))
    stub_path = Path(args.stub)
    stub = json.loads(stub_path.read_text(encoding="utf-8"))
    slug = task["id"].split(":", 1)[1]
    scenario = SCENARIOS.get(slug)
    if scenario is None:
        print(f"no fixture scenario registered for {slug}", file=sys.stderr)
        return 3
    device = "sha256:" + phreak_core.digest(f"eval:{slug}:{args.repeat}".encode()).removeprefix("sha256:")
    started = int(time.time() * 1000)
    provisioned = scenario(task, stub, device)
    ended = int(time.time() * 1000)
    journal = {
        "v": 1,
        "task": task["id"],
        "canary": task["canary"],
        "mode": "fixture",
        "repeat": args.repeat,
        "host_tree": {"python": pinned},
        "stub": {"file": stub_path.name, "model": stub.get("model")},
        "provisioning": {"verified": provisioned["verified"], "checks": provisioned["checks"]},
        "started_ms": started,
        "ended_ms": ended,
        "journal": provisioned["journal"],
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(phreak_core.canonical_json(json.dumps(journal, sort_keys=True)) + b"\n")
    print(f"journal written: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
