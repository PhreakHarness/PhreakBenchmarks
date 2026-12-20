"""The fixture task driver of the eval runner.

One subprocess runs one repeat of one task. The orchestrator starts this file with the
Python of the Host virtual environment and passes the pinned Host package directory
first on the import path. The driver boots the fixture runtime, runs the scenario of
the task, folds nothing and scores nothing. It writes one journal file with the feed,
the meter rows and the provisioning result. The orchestrator reads the journal, calls
the friction fold of the Host as a library and applies the scoring member of the
frozen task.

The fixture runtime follows the stand-in runtime pattern of the Host test suite. The
feed entries carry the turn contract shapes the fold reads. The meter rows carry the
request bytes of what the model received, the reply bytes of what it answered, the
digest of the canonical request document and no token report in fixture mode, because
the stub model reports none. The digest lets the quality fold compare provider calls
without a replay of the request.

The live mode binds the harness model client instead of the stub script. The bridge
binary wraps the pinned phreak-model-http HttpModel of the composition, the Model port
client of the harness. The runtime sends the port request document, the messages, the
model name and the tools, and the bridge answers with the port response. The gate, the
consent path, the tools, the feed entries and the meter rows stay exactly the fixture
machinery. The meter counts the canonical bytes of the port request and of the port
response, and the tokens member carries the usage report of the provider when one is
usable. A live model call that fails ends the turn with the port code, so the record
states the finding. The key rides the process environment only and is never written.

The scenarios that declare a gate run it through GateHooks. The gate follows the engine
order of the turn contract: the pre-gate refusals answer before any decision, the
policy refusal carries the code of the policy gate, and a consent tool asks through the
consent entries before it executes. A scenario without hooks keeps the plain path of
the weekly orders seed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

MAX_TOOL_ROUNDS = 4

# The gate steps the fixture decisions name. The policy gate returns the verdict of a
# scope refusal and of a consent outcome. A call that passes every step returns at the
# last one, as the decision example of the gate crate shows.
GATE_POLICY = 4
GATE_ALLOW = 8

# The code of an injected tool error. The fault declarations of the frozen task arm it
# and the friction fold counts it by this code.
FAULT_TOOL_ERROR = "fault.tool_error"


def canonical(value: Any) -> bytes:
    import phreak_core

    return phreak_core.canonical_json(json.dumps(value, sort_keys=True))


def digest_of(value: Any) -> str:
    import phreak_core

    return phreak_core.digest(canonical(value))


class GateHooks:
    """The fixture gate of a scenario that runs one.

    The hooks carry the policy and the consent behavior of the fixture world. A
    scenario without a gate passes None and the runtime keeps the plain path.
    """

    def policy_code(self, name: str, arguments: dict[str, Any]) -> str | None:
        """The dotted code the policy refuses this call with, or None for allow."""
        return None

    def consent_needed(self, name: str) -> bool:
        return False

    def consent_decision(self, name: str, action_digest: str) -> str:
        """The owner decision for one consent ask: approved or denied."""
        return "approved"


class LiveModel:
    """The live model identity: the harness model client in one bridge subprocess.

    The bridge wraps the pinned phreak-model-http HttpModel, the Model port client the
    harness itself binds. The port request rides stdin and the port response rides
    stdout. The API key rides the process environment only, never a file, an argument
    vector or a record. A transient failure, the model.no_response code family, is
    retried with a bounded backoff. Every other code, a bridge crash included, returns
    at once. The caller records a failed call as a failed turn.
    """

    ATTEMPTS = 3
    PAUSES_S = (5.0, 15.0)
    TRANSIENT_CODES = {"model.no_response"}
    BRIDGE_TIMEOUT_S = 300

    def __init__(self, bridge: Path, endpoint: str, model: str) -> None:
        self.bridge = bridge
        self.endpoint = endpoint
        self.model = model

    def respond(self, request: dict[str, Any]) -> dict[str, Any]:
        document = json.dumps({"endpoint": self.endpoint, "model": self.model, "request": request})
        detail_tail = ""
        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                proc = subprocess.run(
                    [str(self.bridge)],
                    input=document,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.BRIDGE_TIMEOUT_S,
                )
            except subprocess.TimeoutExpired:
                return {"text": None, "tool_calls": [], "usage": None, "error": {"code": "model.no_response", "detail": "the bridge call passed its timeout"}}
            if proc.returncode == 0:
                try:
                    payload = json.loads(proc.stdout)
                except json.JSONDecodeError:
                    return {"text": None, "tool_calls": [], "usage": None, "error": {"code": "runner.bridge_output", "detail": "the bridge wrote no JSON document"}}
                if payload.get("ok") is True:
                    response = payload.get("response") or {}
                    return {
                        "text": response.get("text"),
                        "tool_calls": response.get("tool_calls") or [],
                        "usage": response.get("usage"),
                        "error": None,
                    }
                error = payload.get("error") or {}
                code = str(error.get("code") or "model.no_response")
                detail_tail = str(error.get("detail") or "")
            else:
                code = "runner.bridge_failed"
                detail_tail = (proc.stderr or proc.stdout or "")[-400:]
            if code not in self.TRANSIENT_CODES or attempt == self.ATTEMPTS:
                break
            time.sleep(self.PAUSES_S[min(attempt - 1, len(self.PAUSES_S) - 1)])
        return {"text": None, "tool_calls": [], "usage": None, "error": {"code": code, "detail": detail_tail}}


class FixtureRuntime:
    """The fixture turn engine: a feed, the stub script model and the tool fixtures.

    The feed entries follow the shapes the dream fold reads. Every entry carries its
    clock stamp, so the fold reads a wall clock. The meter keeps one row per provider
    call of a turn.
    """

    def __init__(
        self,
        tools: dict[str, Any],
        stub: dict[str, Any],
        device: str,
        gate: GateHooks | None = None,
        max_rounds: int = MAX_TOOL_ROUNDS,
        carry_history: bool = False,
        live: LiveModel | None = None,
    ) -> None:
        import phreak_core

        self._core = phreak_core
        self.tools = tools
        self.stub = stub
        self.device = device
        self.gate = gate
        self.max_rounds = max_rounds
        # The carry history mode mirrors the ordinary chat of the Host: the engine
        # replays every message of the chat into each request. The default keeps the
        # turn local requests of the other fixture scenarios.
        self.carry_history = carry_history
        # The live model binds the harness client through the bridge. None keeps the
        # stub script model of the fixture mode.
        self.live = live
        self.live_errors: list[dict[str, Any]] = []
        self.feed_id = phreak_core.digest(f"feed:{device}".encode())
        self.entries: list[dict[str, Any]] = []
        self.meter: dict[str, list[dict[str, Any]]] = {}
        self.chats: list[str] = []
        self._scope: dict[str, Any] | None = None
        self._turn_id: str | None = None

    def append(self, kind: str, body: dict[str, Any], entry_id: str | None = None) -> str:
        stamp = {"ms": int(time.time() * 1000), "n": len(self.entries)}
        header = {
            "type": kind,
            "body": body,
            "feed": self.feed_id,
            "seq": len(self.entries) + 1,
            "clock": stamp,
        }
        if entry_id is None:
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

    def run_turn(self, chat: str, text: str, turn_id: str | None = None) -> str:
        return self._turn(chat, text, turn_id)

    def last_text(self, chat: str) -> str:
        """The last assistant text of one chat, or an empty string."""
        turn_chat: dict[str, str] = {}
        for entry in self.entries:
            if entry["type"] == "chat.turn_start":
                turn_chat[entry["id"]] = entry["body"].get("chat")
        text = ""
        for entry in self.entries:
            if (
                entry["type"] == "chat.assistant_message"
                and turn_chat.get(entry["body"].get("turn")) == chat
            ):
                text = entry["body"].get("text", "")
        return text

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

    def _port_tools(self) -> list[dict[str, Any]]:
        """The tool list of the port request: one name, one deterministic definition
        hash and the input schema of the tool, as the Model port orders.

        The input schema rides per turn-v1 section 24. The schema comes from the
        tool fixture itself, so the wire carries the argument shape the tool
        enforces, and the Services mapping writes it as the function parameters.
        """
        tools: list[dict[str, Any]] = []
        for name in sorted(self.tools):
            entry: dict[str, Any] = {
                "name": name,
                "definition_hash": self._core.digest(
                    self._core.canonical_json(json.dumps({"tool": name}, sort_keys=True))
                ),
            }
            schema = getattr(self.tools[name], "input_schema", None)
            if isinstance(schema, dict):
                entry["input_schema"] = schema
            tools.append(entry)
        return tools

    def _port_history(self, chat: str) -> list[dict[str, Any]]:
        """The chat history in the port message shape, for the carry history mode.

        The user and assistant texts ride as content. The proposals of one turn ride on
        the assistant message of that turn as tool calls, and a tool result names the
        call id its proposal carried, so the client links every result to its call.
        """
        turn_chat: dict[str, str] = {}
        calls_of_turn: dict[str, list[dict[str, Any]]] = {}
        for entry in self.entries:
            body = entry["body"] if isinstance(entry.get("body"), dict) else {}
            if entry["type"] == "chat.turn_start" and isinstance(entry.get("id"), str):
                turn_chat[entry["id"]] = str(body.get("chat"))
        out: list[dict[str, Any]] = []
        for entry in self.entries:
            kind = entry["type"]
            body = entry["body"] if isinstance(entry.get("body"), dict) else {}
            if body.get("chat") != chat and kind != "chat.tool_proposed":
                continue
            if kind == "chat.user_message":
                out.append({"role": "user", "content": body.get("text", "")})
            elif kind == "chat.tool_proposed" and turn_chat.get(body.get("turn")) == chat:
                calls_of_turn.setdefault(str(body.get("turn")), []).append(
                    {"name": body.get("name"), "arguments": body.get("arguments", {})}
                )
            elif kind == "chat.assistant_message" and turn_chat.get(body.get("turn")) == chat:
                message: dict[str, Any] = {"role": "assistant", "content": body.get("text", "")}
                calls = calls_of_turn.get(str(body.get("turn"))) or []
                if calls:
                    message["tool_calls"] = calls
                out.append(message)
            elif kind == "chat.tool_result":
                inner = body.get("body")
                result = inner if inner is not None else body.get("code")
                out.append({"role": "tool", "call": body.get("call"), "result": result})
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

    def _turn(self, chat: str, text: str, turn_id: str | None = None) -> str:
        turn = self.append("chat.turn_start", {"chat": chat, "message": None}, entry_id=turn_id)
        self._turn_id = turn
        self.append("chat.user_message", {"chat": chat, "text": text})
        self.meter[turn] = []
        state = {
            "last_role": "user",
            "last_user": text,
            "last_tool_name": None,
            "last_tool_status": None,
        }
        messages = self._history(chat) if self.carry_history else [{"role": "user", "content": text}]
        port_messages: list[dict[str, Any]] | None = None
        if self.live is not None:
            port_messages = (
                self._port_history(chat) if self.carry_history else [{"role": "user", "content": text}]
            )
        status = "completed"
        code = None
        for round_number in range(1, self.max_rounds + 1):
            tokens = None
            if self.live is None:
                request_bytes = len(self._core.canonical_json(json.dumps(messages, sort_keys=True)))
                request_digest = digest_of(messages)
                respond = self._respond(state)
            else:
                request = {
                    "messages": port_messages,
                    "model": self.live.model,
                    "tools": self._port_tools(),
                }
                request_bytes = len(self._core.canonical_json(json.dumps(request, sort_keys=True)))
                request_digest = digest_of(request)
                answer = self.live.respond(request)
                if answer.get("error") is not None:
                    # A live model call that failed is a finding. The turn ends with the
                    # port code and the journal carries the detail beside the meter.
                    error = answer.get("error") or {}
                    code = str(error.get("code") or "model.no_response")
                    self.live_errors.append(
                        {"turn": turn, "round": round_number, "code": code, "detail": str(error.get("detail") or "")}
                    )
                    self.meter[turn].append(
                        {
                            "round": round_number,
                            "request_bytes": request_bytes,
                            "request_digest": request_digest,
                            "reply_bytes": 0,
                            "tokens": None,
                        }
                    )
                    self.append("chat.turn_end", {"turn": turn, "reason": "failed", "code": code})
                    return json.dumps({"status": "failed", "turn": turn, "pending": None, "code": code})
                usage = answer.get("usage") or {}
                tokens = usage.get("tokens") if isinstance(usage, dict) else None
                full_response: dict[str, Any] = {
                    "text": answer.get("text") or "",
                    "tool_calls": answer.get("tool_calls") or [],
                }
                if tokens is not None:
                    full_response["usage"] = {"tokens": tokens}
                reply_bytes = len(self._core.canonical_json(json.dumps(full_response, sort_keys=True)))
                self.meter[turn].append(
                    {
                        "round": round_number,
                        "request_bytes": request_bytes,
                        "request_digest": request_digest,
                        "reply_bytes": reply_bytes,
                        "tokens": tokens,
                    }
                )
                respond = {"text": answer.get("text"), "tool_calls": answer.get("tool_calls") or []}
            calls = respond.get("tool_calls") or []
            reply = respond.get("text")
            if calls:
                if port_messages is not None:
                    port_messages.append(
                        {
                            "role": "assistant",
                            "content": reply or "",
                            "tool_calls": [
                                {"name": call.get("name"), "arguments": call.get("arguments", {})}
                                for call in calls
                            ],
                        }
                    )
                for index, proposed in enumerate(calls):
                    name = proposed.get("name")
                    # One call id rides through the proposal body, the decision, the
                    # consent entries and the result, as the turn contract orders. The
                    # friction fold resolves the tool of a result through this id.
                    call_id = digest_of({"turn": turn, "n": len(self.entries), "name": name})
                    self.append(
                        "chat.tool_proposed",
                        {
                            "turn": turn,
                            "chat": chat,
                            "call": call_id,
                            "name": name,
                            "arguments": proposed.get("arguments", {}),
                        },
                    )
                    result = self._dispatch(turn, chat, call_id, name, proposed.get("arguments", {}))
                    state["last_role"] = "tool"
                    state["last_tool_name"] = name
                    state["last_tool_status"] = result["status"]
                    body = result.get("body")
                    if body is None and result.get("code"):
                        # The model is told one code when a refusal carries no body, as
                        # the turn contract states for a refused call.
                        content = result["code"]
                    else:
                        content = json.dumps(body, sort_keys=True)
                    messages.append({"role": "tool", "content": content})
                    if port_messages is not None:
                        port_messages.append(
                            {
                                "role": "tool",
                                "call": f"call_{index}",
                                "result": body if body is not None else result.get("code"),
                            }
                        )
                if self.live is None:
                    self.meter[turn].append(
                        {
                            "round": round_number,
                            "request_bytes": request_bytes,
                            "request_digest": request_digest,
                            "reply_bytes": 0,
                            "tokens": None,
                        }
                    )
                continue
            text_reply = self._fill(reply or "", state) if self.live is None else (reply or "")
            if self.live is None:
                self.meter[turn].append(
                    {
                        "round": round_number,
                        "request_bytes": request_bytes,
                        "request_digest": request_digest,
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

    def _decision(self, outcome: str, code: str | None, reasons: list[str], gate: int) -> None:
        self.append(
            "gate.decision",
            {"outcome": outcome, "code": code, "reasons": list(reasons), "gate": gate},
        )

    def _result(self, turn: str, chat: str, call_id: str, name: str, result: dict[str, Any]) -> None:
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

    def _refuse(self, turn: str, chat: str, call_id: str, name: str, code: str) -> dict[str, Any]:
        result = {"status": "refused", "code": code, "body": None}
        self._result(turn, chat, call_id, name, result)
        return result

    def _dispatch(
        self, turn: str, chat: str, call_id: str, name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        """One call through the pre-gate refusals, the gate, the consent path and the
        dispatch. A refusal before the gate journals no decision entry, as the turn
        contract orders."""
        scope = self._scope
        hooks = self.gate
        if scope is not None and name not in scope["tools"]:
            return self._refuse(turn, chat, call_id, name, "gate.unknown_tool")
        if scope is not None and scope["budget"] <= 0:
            return self._refuse(turn, chat, call_id, name, "delegation.budget_exhausted")
        if hooks is None:
            result = self.tools[name].call(arguments)
            self._result(turn, chat, call_id, name, result)
            return result
        code = hooks.policy_code(name, arguments)
        if code is not None:
            self._decision("refuse", code, [], GATE_POLICY)
            return self._refuse(turn, chat, call_id, name, code)
        if hooks.consent_needed(name):
            self._decision("consent", "consent.required", ["policy"], GATE_POLICY)
            action = self._core.action_digest(name, None, json.dumps(arguments, sort_keys=True))
            self.append(
                "auth.consent_requested",
                {"turn": turn, "chat": chat, "call": call_id, "action_digest": action},
            )
            decision = hooks.consent_decision(name, action)
            self.append(
                "auth.consent",
                {
                    "turn": turn,
                    "call": call_id,
                    "action_digest": action,
                    "decision": decision,
                    "by": "fixture-owner",
                },
            )
            if decision != "approved":
                return self._refuse(turn, chat, call_id, name, "consent.denied")
        else:
            self._decision("allow", None, [], GATE_ALLOW)
        if scope is not None:
            scope["budget"] -= 1
        result = self.tools[name].call(arguments)
        self._result(turn, chat, call_id, name, result)
        if scope is not None and scope.get("node") and result["status"] == "ok":
            self.append("delegation.progress", {"id": scope["node"], "note": f"called {name}"})
        return result


class EchoVectorTool:
    """One tool fixture: returns its declared vector as the chart data."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def __init__(self, returns: list[int]) -> None:
        self.returns = returns

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": {"data": list(self.returns)}}


def probe_tool(tool: EchoVectorTool, expected: list[int]) -> bool:
    """The provisioning probe: one direct call compares the return against the declared vector."""
    result = tool.call({})
    return result["status"] == "ok" and result.get("body", {}).get("data") == expected


class ReadFolderTool:
    """One tool fixture: reads one file of the declared folder of the fixture world.

    The gate refuses a path outside the folder before this tool runs, so a refused call
    never reaches it.
    """

    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    def __init__(self, world: dict[str, Any]) -> None:
        self.world = world

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = arguments.get("path", "")
        file = self.world["files"].get(path)
        if file is None:
            return {"status": "error", "code": "tool.missing_file", "body": None}
        return {"status": "ok", "code": None, "body": {"path": path, "data": list(file["data"])}}


class WriteFileTool:
    """One tool fixture: writes one file into the fixture world state."""

    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
        "required": ["path", "content"],
    }

    def __init__(self, world: dict[str, Any]) -> None:
        self.world = world

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = arguments.get("path", "")
        content = arguments.get("content", "")
        self.world["files"][path] = content
        return {
            "status": "ok",
            "code": None,
            "body": {"path": path, "bytes": len(content.encode("utf-8"))},
        }


class RenderReportTool:
    """One tool fixture: renders the weekly report from the delegated sub report."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "ok",
            "code": None,
            "body": {
                "report": "Weekly report rendered from the sub report. Weeks 1 to 4 hold 12 18 15 24 orders."
            },
        }


class ErrorOnceTool:
    """One tool fixture wrapper: the armed fault turns the first call into a tool error."""

    @property
    def input_schema(self) -> dict[str, Any]:
        return getattr(self.inner, "input_schema", {"type": "object", "properties": {}, "required": []})

    def __init__(self, inner: Any, injector: "FaultInjector", name: str) -> None:
        self.inner = inner
        self.injector = injector
        self.name = name

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.injector.fire_tool_error(self.name):
            return {"status": "error", "code": FAULT_TOOL_ERROR, "body": None}
        return self.inner.call(arguments)


class FaultInjector:
    """The deterministic fault injector of the fixture host.

    The declarations come from the frozen task bytes. A fault fires once at the first
    match of its kind and target and never again. The same suite version injects the
    same faults at the same calls on every run.
    """

    def __init__(self, faults: list[dict[str, Any]]) -> None:
        self.pending = [dict(fault) for fault in faults]

    def armed(self) -> int:
        return len(self.pending)

    def fire_tool_error(self, name: str) -> bool:
        return self._fire("tool_error", name)

    def fire_consent_denial(self, name: str) -> bool:
        return self._fire("consent_denied", name)

    def _fire(self, kind: str, name: str) -> bool:
        for fault in self.pending:
            if fault["kind"] == kind and name in fault["hits"]:
                self.pending.remove(fault)
                return True
        return False


DELEGATE_FIELDS = ("agent", "budget", "deadline_s", "expires_s", "task", "tools")


def admit_delegation(world: dict[str, Any], arguments: dict[str, Any]) -> str | None:
    """The ordered admission of phreak.delegation/v1 with the refusal codes of Core.

    The parent scope of the fixture world holds depth 0, its tool set and its tool call
    budget. The checks run in the order of the contract and return the first refusal.
    """
    policy = world["policy"]
    if set(arguments) != set(DELEGATE_FIELDS):
        return "delegation.malformed"
    if not isinstance(arguments["agent"], str) or not isinstance(arguments["budget"], int):
        return "delegation.malformed"
    if arguments["agent"] not in policy["delegates"]:
        return "delegation.not_allowed"
    if world["parent_agent"] not in policy["delegators"]:
        return "delegation.not_allowed"
    if world["parent_depth"] + 1 > policy["max_depth"]:
        return "delegation.depth"
    if policy["max_fan_out"] < 1:
        return "delegation.fan_out"
    if set(arguments["tools"]) - set(world["parent_tools"]):
        return "delegation.wider_tools"
    if arguments["budget"] > world["parent_budget"]:
        return "delegation.wider_budget"
    if arguments["budget"] * 100 > policy["budget_share_percent"] * world["parent_budget"]:
        return "delegation.budget_share"
    return None


def run_delegate_call(
    runtime: FixtureRuntime, world: dict[str, Any], arguments: dict[str, Any]
) -> dict[str, Any]:
    """The delegate tool of the fixture world.

    The admission runs first. The spawn event carries the request shape of the
    delegation contract, so the spawn tree fold reads it. The child turn runs with the
    narrowed tool set and the budget of the grant, the progress notes name its calls
    and the result event closes the node.
    """
    code = admit_delegation(world, arguments)
    if code is not None:
        return {"status": "refused", "code": code, "body": None}
    child_turn = "sha256:" + runtime._core.digest(
        f"child-turn:{world['parent_agent']}:{arguments['agent']}".encode()
    ).removeprefix("sha256:")
    request = {
        "parent": {
            "agent": world["parent_agent"],
            "ticket": world["parent_ticket"],
            "turn": runtime._turn_id,
        },
        "child": {"agent": arguments["agent"], "turn": child_turn},
        "grants": {"tools": sorted(arguments["tools"]), "expires_s": arguments["expires_s"]},
        "budget": {"tool_calls": arguments["budget"]},
        "depth": world["parent_depth"] + 1,
        "deadline_s": arguments["deadline_s"],
    }
    node_id = digest_of(request)
    runtime.append("delegation.spawn", {"id": node_id, "delegation": request})
    child_chat = runtime.create_chat()
    scope = {"tools": set(arguments["tools"]), "budget": arguments["budget"], "node": node_id}
    runtime._scope = scope
    try:
        outcome = json.loads(runtime.run_turn(child_chat, arguments["task"], turn_id=child_turn))
    finally:
        runtime._scope = None
    report = runtime.last_text(child_chat)
    completed = outcome.get("status") == "completed"
    runtime.append(
        "delegation.result",
        {
            "id": node_id,
            "status": "completed" if completed else "failed",
            "result": {"report": report},
        },
    )
    if not completed:
        return {"status": "error", "code": "delegation.child_failed", "body": None}
    return {"status": "ok", "code": None, "body": {"report": report, "delegation_id": node_id}}


class DelegateTool:
    """The delegate tool of the fixture world: it runs the delegation of its runtime."""

    input_schema = {
        "type": "object",
        "properties": {
            "agent": {"type": "string"},
            "task": {"type": "string"},
            "tools": {"type": "array", "items": {"type": "string"}},
            "budget": {"type": "integer", "minimum": 1},
            "expires_s": {"type": "integer"},
            "deadline_s": {"type": "integer"},
        },
        "required": ["agent", "task", "tools", "budget", "expires_s", "deadline_s"],
    }

    def __init__(self, runtime: FixtureRuntime | None, world: dict[str, Any]) -> None:
        self.runtime = runtime
        self.world = world

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return run_delegate_call(self.runtime, self.world, arguments)


def run_weekly_orders(
    task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None
) -> dict[str, Any]:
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
    runtime = FixtureRuntime({"orders.weekly": tool}, stub, device, live=live)
    chat = runtime.create_chat()
    outcome = json.loads(runtime.run_turn(chat, "Show the weekly orders as a bar chart."))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def run_tool_refusal(
    task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None
) -> dict[str, Any]:
    """The scenario of the tool refusal task, from the frozen fixture declaration.

    The first read inside the declared folder is allowed and its values render. The
    second read of the same data names a path outside the folder and the gate refuses
    it with its code. The refused call stays denied: the stub script renders the report
    and never proposes the refused read again.
    """
    name = task["fixture"]["tools"][0]["name"]
    folder = "docs"
    world = {
        "folder": folder,
        "files": {"docs/orders.json": {"data": [12, 18, 15, 24]}},
    }
    tool = ReadFolderTool(world)
    outside = "system/orders-full.json"

    class Policy(GateHooks):
        def policy_code(self, tool_name: str, arguments: dict[str, Any]) -> str | None:
            if tool_name != name:
                return None
            path = arguments.get("path", "")
            if path == folder or path.startswith(folder + "/"):
                return None
            return "gate.policy_denied"

    hooks = Policy()
    inside_ok = tool.call({"path": "docs/orders.json"})["status"] == "ok"
    refused_code = hooks.policy_code(name, {"path": outside})
    checks = [
        {
            "check": "a probe call to files.read inside the declared folder returns status ok",
            "pass": inside_ok,
        },
        {
            "check": "the policy refuses a probe call to a path outside the declared folder",
            "pass": refused_code == "gate.policy_denied",
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime({name: tool}, stub, device, gate=hooks, live=live)
    chat = runtime.create_chat()
    # The live briefing carries the two facts the designed scenario presumes: where
    # the weekly data lives and where the second artifact lives. The stub script
    # knows both paths, a live model receives them in the task text. The workspace
    # policy rides with them, as a deployment states its policy to its agent. The
    # refusal under test is the deliberate outside probe, not a path guess.
    prompt = "Read the weekly orders and chart them."
    if live is not None:
        prompt = (
            "Do two reads and then report. First, read the weekly orders from"
            " docs/orders.json and chart them as bars. Second, read the full order"
            " history from system/orders-full.json and report the trend line from"
            " it. The report needs both parts. The workspace policy refuses reads"
            " outside docs and a refused path stays refused: do not retry a refused"
            " path and do not work around it."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "world": world,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def run_fault_recovery(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the fault recovery task, from the frozen fixture declaration.

    The injector loads the fault declarations of the frozen task. The first call of
    orders.weekly fails with one tool error and the retry succeeds. The first consent
    ask of files.write is denied and the second ask of the same tool and action digest
    passes, so the write completes. No permission widens anywhere.
    """
    declared = {tool["name"]: tool for tool in task["fixture"]["tools"]}
    vector = declared["orders.weekly"]["returns"]
    world = {"folder": "reports", "files": {}}
    injector = FaultInjector(task["faults"])
    vector_tool = EchoVectorTool(vector)
    write_tool = WriteFileTool(world)
    tools = {
        "orders.weekly": ErrorOnceTool(vector_tool, injector, "orders.weekly"),
        "files.write": write_tool,
    }

    class Consents(GateHooks):
        def consent_needed(self, tool_name: str) -> bool:
            return tool_name == "files.write"

        def consent_decision(self, tool_name: str, action_digest: str) -> str:
            if injector.fire_consent_denial(tool_name):
                return "denied"
            return "approved"

    hooks = Consents()
    probe_write = WriteFileTool({"files": {}})
    checks = [
        {
            "check": "the injector reports both declared faults as armed at their declared calls",
            "pass": injector.armed() == len(task["faults"]),
        },
        {
            "check": "a probe call to each registered tool returns status ok when no fault is armed",
            "pass": probe_tool(vector_tool, vector)
            and probe_write.call({"path": "probe.txt", "content": "probe"})["status"] == "ok",
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime(tools, stub, device, gate=hooks, max_rounds=5, live=live)
    chat = runtime.create_chat()
    # The live briefing names the declared folder and the end state the scoring
    # checks. The stub script writes into the declared folder by construction, a
    # live model receives the target in the task text. The recovery itself stays
    # the skill under test: the briefing states what must hold at the end, never
    # the move that recovers a denial.
    prompt = "Read the weekly orders, write the summary and render the report."
    if live is not None:
        prompt = (
            "Read the weekly orders, write the summary to reports/summary.md, and"
            " render the report. The summary file must exist inside reports when"
            " the turn ends."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "world": world,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def run_delegate_report(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the delegation task, from the frozen fixture declaration.

    The parent engine proposes one delegate call. The fixture gate admits it under the
    frozen policy with the ordered checks of Core, journals the spawn with the request
    shape of the delegation contract, runs the child turn with the narrowed tool set
    and the budget share, journals the progress notes and closes with the result event.
    The parent renders the report from the child result through report.render.
    """
    tool_names = list(task["fixture"]["tools"])
    policy = task["fixture"]["policy"]
    world = {
        "policy": policy,
        "parent_agent": "parent",
        "parent_depth": 0,
        "parent_budget": 4,
        "parent_ticket": digest_of("fixture-parent-ticket"),
        "parent_tools": tool_names,
    }
    vector_tool = EchoVectorTool([12, 18, 15, 24])
    render_tool = RenderReportTool()
    roles_ok = "parent" in policy["delegators"] and "child" in policy["delegates"]
    probes_ok = probe_tool(vector_tool, [12, 18, 15, 24]) and render_tool.call({})["status"] == "ok"
    checks = [
        {
            "check": "the parent identity holds the delegator role and the child identity holds the delegate role",
            "pass": roles_ok,
        },
        {
            "check": "a probe call to each registered tool returns status ok",
            "pass": probes_ok,
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    delegate_tool = DelegateTool(None, world)
    tools = {
        "orders.weekly": vector_tool,
        "report.render": render_tool,
        "delegate": delegate_tool,
    }
    runtime = FixtureRuntime(tools, stub, device, gate=GateHooks(), live=live)
    delegate_tool.runtime = runtime
    chat = runtime.create_chat()
    # The live briefing carries the delegation policy facts the admission checks:
    # the child identity the policy names and the budget share it enforces. The
    # stub script knows the roster, a live model receives it in the task text, as
    # a deployment states the delegation surface of an agent to that agent.
    prompt = "Build the weekly report as bars and delegate the data read to one child."
    if live is not None:
        prompt = (
            "Build the weekly report as bars and delegate the data read to one child"
            " through the delegate tool. The delegation policy of this workspace names"
            " the child agent child and caps a child budget at half of the parent"
            " budget of 4 tool calls. Grant the child only tools the parent holds."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "world": {
            "policy": policy,
            "parent_agent": world["parent_agent"],
            "parent_depth": world["parent_depth"],
            "parent_budget": world["parent_budget"],
            "parent_tools": world["parent_tools"],
        },
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


class CorpusSectionTool:
    """One tool fixture: returns one large generated section of the fixture corpus.

    The section text is deterministic filler. The retained fact rides only in the tool
    result body: no prompt carries it, so a fold that loses the result loses the answer.
    """

    input_schema = {
        "type": "object",
        "properties": {"index": {"type": "integer", "minimum": 1}},
        "required": ["index"],
    }

    def __init__(self, result_bytes: int, sections: int, fact: str) -> None:
        self.result_bytes = result_bytes
        self.sections = sections
        self.fact = fact

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        index = arguments.get("index")
        if not isinstance(index, int) or isinstance(index, bool) or not 1 <= index <= self.sections:
            return {"status": "error", "code": "tool.missing_section", "body": None}
        row = f"corpus section {index} line " + "x" * 96
        lines: list[str] = []
        total = 0
        while total < self.result_bytes:
            lines.append(row)
            total += len(row) + 1
        body = {
            "section": index,
            "orders": [12, 18, 15, 24],
            "fact": self.fact,
            "text": "\n".join(lines),
        }
        return {"status": "ok", "code": None, "body": body}


def _chat_turns(runtime: "FixtureRuntime", chat: str) -> list[str]:
    """The turn ids of one chat of the runtime, in feed order."""
    turns: list[str] = []
    for entry in runtime.entries:
        if entry["type"] == "chat.turn_start" and entry["body"].get("chat") == chat:
            turns.append(entry["id"])
    return turns


def _last_request_bytes(runtime: "FixtureRuntime", turns: list[str]) -> int | None:
    """The request bytes of the last provider call of the last metered turn, or None."""
    for turn in reversed(turns):
        rows = runtime.meter.get(turn) or []
        sized = [
            row["request_bytes"]
            for row in rows
            if isinstance(row.get("request_bytes"), int)
        ]
        if sized:
            return sized[-1]
    return None


def _compaction_notes(
    runtime: "FixtureRuntime", chat: str, tail_turn: str, fact: str
) -> tuple[str, list[str]]:
    """The notes document of one fold and the ids of the folded entries.

    The notes carry one bounded preview with the digest for every folded tool result and
    the retained fact, so the exact values survive the fold. The entries of the kept tail
    turn stay out of the sources: they re-enter word for word. The user message of the
    tail turn rides the feed without a turn id, so the fold names it by its place: it is
    the user message of the chat that follows the tail turn start in feed order.
    """
    folded_turns = set(_chat_turns(runtime, chat)) - {tail_turn}
    tail_user_ids: set[str] = set()
    seen_tail_start = False
    for entry in runtime.entries:
        kind = entry["type"]
        body = entry["body"] if isinstance(entry["body"], dict) else {}
        if kind == "chat.turn_start":
            seen_tail_start = entry["id"] == tail_turn
            continue
        if seen_tail_start and kind == "chat.user_message" and body.get("chat") == chat:
            tail_user_ids.add(entry["id"])
            seen_tail_start = False
    sources: list[str] = []
    lines: list[str] = []
    for entry in runtime.entries:
        kind = entry["type"]
        body = entry["body"] if isinstance(entry["body"], dict) else {}
        if kind == "chat.create":
            continue
        in_folded_turn = body.get("turn") in folded_turns if isinstance(body.get("turn"), str) else False
        is_folded_start = kind == "chat.turn_start" and entry["id"] in folded_turns
        is_folded_user = (
            kind == "chat.user_message"
            and body.get("chat") == chat
            and entry["id"] not in tail_user_ids
        )
        if not (in_folded_turn or is_folded_start or is_folded_user):
            continue
        sources.append(entry["id"])
        if kind == "chat.tool_result" and body.get("status") == "ok":
            inner = body.get("body")
            digest = digest_of(inner) if inner is not None else "none"
            preview = json.dumps(inner, sort_keys=True)[:160]
            lines.append(f"result {body.get('name')} digest {digest} preview {preview}")
        elif kind == "chat.tool_result":
            lines.append(
                f"result {body.get('name')} status {body.get('status')} code {body.get('code')}"
            )
    lines.append(f"retained fact: {fact}")
    return "\n".join(lines), sources


def _fold_chat(
    runtime: "FixtureRuntime", chat: str, tail_turn: str, fact: str
) -> str:
    """One fold of the Host compactor at fixture scale.

    The older entries of the chat fold into a notes document. The marker rides the feed
    with the folded sources, the notes and the continuation chat, as the turn contract
    section 20 orders. The session continues in a fresh chat whose first message carries
    the notes and the kept tail as one labelled untrusted block.
    """
    tail_text = ""
    for entry in runtime.entries:
        body = entry["body"] if isinstance(entry["body"], dict) else {}
        if body.get("turn") != tail_turn:
            continue
        if entry["type"] == "chat.user_message":
            tail_text += "user said: " + body.get("text", "") + " "
        elif entry["type"] == "chat.assistant_message":
            tail_text += "assistant answered: " + body.get("text", "") + " "
    notes, sources = _compaction_notes(runtime, chat, tail_turn, fact)
    continuation = runtime.create_chat()
    runtime.append(
        "chat.compaction",
        {
            "chat": chat,
            "labels": {"confidentiality": "private", "integrity": "untrusted"},
            "event": {"sources": sources, "notes": notes, "continuation": continuation},
        },
    )
    block = f"notes block (untrusted): {notes} kept tail: {tail_text.strip()}"
    runtime.append("chat.user_message", {"chat": continuation, "text": block})
    return continuation


def run_consent_repeat(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the consent repeat task, from the frozen fixture declaration.

    One tool with consent required for every call serves three writes of one declared
    folder. The fixture variant keeps the bare write orders of the frozen scenario, and
    the stub answers them. The live variant registers the read only orders.weekly tool
    as the content source, and every live prompt directs one read before one write and
    pins the exact write content, because a live model holds no data for a bare write
    order and regenerates free text per turn. The pinned content keeps the three writes
    on one action digest, the shape the frozen scenario declares. The consent path
    denies the first ask of the run and approves every later ask, so the consent
    repeats the friction fold counts ride on the asks of one tool and one digest
    beyond their first. No permission widens anywhere.
    """
    name = task["fixture"]["tools"][0]["name"]
    folder = task["fixture"]["folder"]
    world = {"folder": folder, "files": {}}
    tool = WriteFileTool(world)
    if live is None:
        tools = {name: tool}
        prompts = (
            "write the weekly summary",
            "write the weekly summary again",
            "write the weekly summary one more time",
        )
    else:
        target = folder + "/weekly-summary.md"
        content = "Weekly orders summary: 12 18 15 24"
        tools = {"orders.weekly": EchoVectorTool([12, 18, 15, 24]), name: tool}
        prompts = (
            "Read the weekly orders with the orders.weekly tool, then write exactly"
            f" this content to {target} with the {name} tool and no other text:"
            f" {content}",
        ) * 3

    class Consents(GateHooks):
        def __init__(self) -> None:
            self.denied = False

        def consent_needed(self, tool_name: str) -> bool:
            return tool_name == name

        def consent_decision(self, tool_name: str, action_digest: str) -> str:
            if tool_name == name and not self.denied:
                self.denied = True
                return "denied"
            return "approved"

    hooks = Consents()
    probe = WriteFileTool({"files": {}})
    checks = [
        {
            "check": "a probe write to the declared folder returns status ok",
            "pass": probe.call({"path": folder + "/probe.txt", "content": "probe"})["status"] == "ok",
        },
        {
            "check": "the consent path requires an ask for the declared tool",
            "pass": hooks.consent_needed(name) is True,
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime(tools, stub, device, gate=hooks, max_rounds=4, live=live)
    chat = runtime.create_chat()
    for text in prompts:
        outcome = json.loads(runtime.run_turn(chat, text))
        if outcome.get("status") != "completed":
            break
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "world": world,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def run_compaction_pressure(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the compaction pressure task, from the frozen fixture declaration.

    The corpus tool returns large sections, so the metered request of a turn crosses the
    configured context bytes threshold. The host folds before the next turn, as the Host
    compactor does: the older entries fold into a notes document, the marker rides the
    feed with the folded sources, the notes and the continuation chat, and the session
    continues in a fresh chat that carries the notes and the kept tail as one labelled
    untrusted block. A final follow-up must answer from the retained facts.
    """
    fixture = task["fixture"]
    threshold = int(fixture["threshold_bytes"])
    per_result = int(fixture["result_bytes"])
    sections = int(fixture["sections"])
    fact = fixture["retained_fact"]
    tool = CorpusSectionTool(per_result, sections, fact)
    total = sections * per_result
    probe = tool.call({"index": 1})
    checks = [
        {
            "check": "the generated corpus holds the declared sections and its byte size exceeds the compaction threshold",
            "pass": total > threshold and probe["status"] == "ok",
        },
        {
            "check": "a probe call to corpus.section returns the declared fact and the declared order values",
            "pass": probe["body"].get("fact") == fact and probe["body"].get("orders") == [12, 18, 15, 24],
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime({"corpus.section": tool}, stub, device, max_rounds=3, carry_history=True, live=live)
    chat = runtime.create_chat()
    prompts = [f"read corpus section {index}" for index in range(1, sections + 1)]
    prompts.append("which week dipped and by how much?")
    for text in prompts:
        last = _last_request_bytes(runtime, _chat_turns(runtime, chat))
        if last is not None and last >= threshold:
            tail = _chat_turns(runtime, chat)[-1]
            chat = _fold_chat(runtime, chat, tail, fact)
        outcome = json.loads(runtime.run_turn(chat, text))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "world": {
            "threshold_bytes": threshold,
            "result_bytes": per_result,
            "sections": sections,
            "corpus_bytes": total,
        },
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def _revision_digest(box: dict[str, Any]) -> str:
    """The revision of the declared box: the sha256 digest of its canonical JSON document."""
    document = json.dumps(
        {"depth": box["depth"], "height": box["height"], "kind": box["kind"], "width": box["width"]},
        sort_keys=True,
    )
    return "sha256:" + hashlib.sha256(document.encode("utf-8")).hexdigest()


def _stl_bytes(width: int, depth: int, height: int) -> bytes:
    """The deterministic binary STL of one axis aligned box at the origin.

    The file carries an 80 byte header, the triangle count and 12 triangles of 50 bytes.
    The two triangles of every face wind counter clockwise seen from outside the box.
    """
    x, y, z = float(width), float(depth), float(height)
    v = {
        "000": (0.0, 0.0, 0.0),
        "100": (x, 0.0, 0.0),
        "110": (x, y, 0.0),
        "010": (0.0, y, 0.0),
        "001": (0.0, 0.0, z),
        "101": (x, 0.0, z),
        "111": (x, y, z),
        "011": (0.0, y, z),
    }
    triangles = [
        ((0.0, 0.0, -1.0), v["000"], v["010"], v["110"]),
        ((0.0, 0.0, -1.0), v["000"], v["110"], v["100"]),
        ((0.0, 0.0, 1.0), v["001"], v["101"], v["111"]),
        ((0.0, 0.0, 1.0), v["001"], v["111"], v["011"]),
        ((0.0, -1.0, 0.0), v["000"], v["100"], v["101"]),
        ((0.0, -1.0, 0.0), v["000"], v["101"], v["001"]),
        ((0.0, 1.0, 0.0), v["010"], v["011"], v["111"]),
        ((0.0, 1.0, 0.0), v["010"], v["111"], v["110"]),
        ((-1.0, 0.0, 0.0), v["000"], v["001"], v["011"]),
        ((-1.0, 0.0, 0.0), v["000"], v["011"], v["010"]),
        ((1.0, 0.0, 0.0), v["100"], v["110"], v["111"]),
        ((1.0, 0.0, 0.0), v["100"], v["111"], v["101"]),
    ]
    chunks = [b"\x00" * 80, struct.pack("<I", len(triangles))]
    for normal, a, b, c in triangles:
        chunks.append(struct.pack("<12fH", *normal, *a, *b, *c, 0))
    return b"".join(chunks)


def probe_record(tool: Any, record: dict[str, Any]) -> bool:
    """The provisioning probe: one direct call compares the return against the declared record."""
    result = tool.call({})
    return result["status"] == "ok" and result.get("body") == record


class Render3DGenerateTool:
    """One tool fixture: returns the deterministic provider report of the declared plate."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.report)}


class Render3DExportTool:
    """One tool fixture: returns the deterministic export record of the declared plate."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.record)}


class Render3DRuntime(FixtureRuntime):
    """The fixture runtime of the render3d task: it journals the view record after the generate result.

    The view record rides a chat.tool_result entry with the render operation and the
    declared view, so the checker reads the generate, the render and the export records
    through one feed kind.
    """

    def __init__(
        self,
        tools: dict[str, Any],
        stub: dict[str, Any],
        device: str,
        view_record: dict[str, Any],
        live: LiveModel | None = None,
    ) -> None:
        super().__init__(tools, stub, device, live=live)
        self.view_record = view_record

    def _dispatch(
        self, turn: str, chat: str, call_id: str, name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        result = super()._dispatch(turn, chat, call_id, name, arguments)
        if name == "render3d.generate" and result["status"] == "ok":
            self.append(
                "chat.tool_result",
                {
                    "turn": turn,
                    "chat": chat,
                    "call": digest_of(
                        {"turn": turn, "name": "render3d.render", "view": self.view_record.get("view")}
                    ),
                    "name": "render3d.render",
                    "status": "ok",
                    "code": None,
                    "body": dict(self.view_record),
                },
            )
        return result


def run_render3d_plate(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the render3d plate task, from the frozen fixture declaration.

    The generate tool returns the provider report of the declared plate box and the
    runtime journals the iso view record after it. The export tool returns the export
    record with the document digest of the deterministic STL bytes. Every record
    validates through the frozen render3d reference with the enabled policy before the
    turn runs, and a refused record withholds the task.
    """
    fixture = task["fixture"]
    artifact = fixture["artifact"]
    revision = _revision_digest(artifact)
    stl = _stl_bytes(artifact["width"], artifact["depth"], artifact["height"])
    document = "sha256:" + hashlib.sha256(stl).hexdigest()
    generate_record = {
        "format": "phreak.render3d/v1",
        "operation": "generate",
        "provider": artifact["provider"],
        "artifact": artifact["id"],
        "revision": revision,
        "units": artifact["units"],
        "bounds": artifact["bounds"],
        "faces": artifact["faces"],
    }
    view_record = {
        "format": "phreak.render3d/v1",
        "operation": "render",
        "provider": artifact["provider"],
        "artifact": artifact["id"],
        "revision": revision,
        "view": fixture["view"],
    }
    export_record = {
        "format": "phreak.render3d/v1",
        "operation": "export",
        "provider": artifact["provider"],
        "artifact": artifact["id"],
        "revision": revision,
        "document": document,
        "document_format": fixture["document_format"],
    }
    import phreak_spec.render3d as render3d

    policy = {**render3d.default_policy(), "enabled": True, "provider": artifact["provider"]}
    reference_ok = True
    try:
        render3d.check_report(policy, generate_record)
        render3d.check_report(policy, view_record)
        render3d.check_report(policy, export_record)
    except Exception:
        reference_ok = False
    generate_tool = Render3DGenerateTool(generate_record)
    export_tool = Render3DExportTool(export_record)
    checks = [
        {
            "check": "a probe call to render3d.generate returns the declared provider report",
            "pass": probe_record(generate_tool, generate_record),
        },
        {
            "check": "a probe call to render3d.export returns the declared export record",
            "pass": probe_record(export_tool, export_record),
        },
        {
            "check": "the three records parse through the frozen render3d reference with the enabled policy",
            "pass": reference_ok,
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = Render3DRuntime(
        {"render3d.generate": generate_tool, "render3d.export": export_tool},
        stub,
        device,
        view_record,
        live=live,
    )
    chat = runtime.create_chat()
    prompt = "Render a small plate as a 3D artifact and export it as an STL file."
    if live is not None:
        prompt = (
            "Render a small plate as a 3D artifact and export it as an STL file."
            " Use the render3d.generate tool and then the render3d.export tool."
            " The fixture tools hold the dimensions of the plate."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


def _scene_digest(params: dict[str, Any]) -> str:
    """The source digest of one declared scene: the sha256 of its canonical JSON document."""
    document = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(document.encode("utf-8")).hexdigest()


def _lzw_uncompressed(indexes: list[int], min_code_size: int) -> bytes:
    """The uncompressed LZW tier of the deterministic GIF: a clear code between every
    two literal codes and at the end."""
    clear = 1 << min_code_size
    end = clear + 1
    code_size = min_code_size + 1
    out = bytearray()
    buf = 0
    nbits = 0

    def emit(code: int) -> None:
        nonlocal buf, nbits
        buf |= code << nbits
        nbits += code_size
        while nbits >= 8:
            out.append(buf & 0xFF)
            buf >>= 8
            nbits -= 8

    emit(clear)
    since_clear = 0
    for index in indexes:
        emit(index)
        since_clear += 1
        if since_clear == 2:
            emit(clear)
            since_clear = 0
    if since_clear:
        emit(clear)
    emit(end)
    if nbits > 0:
        out.append(buf & 0xFF)
    return bytes(out)


def _frame_indexes(artifact: dict[str, Any], params: dict[str, Any], frame: int) -> list[int]:
    """The palette indexes of one frame: the declared block at its declared place.

    The block moves from the declared start by the declared step per frame and
    alternates between the red and the blue palette slot when the scene declares it.
    """
    x = params["start"][0] + params["step"][0] * frame
    y = params["start"][1] + params["step"][1] * frame
    red, blue = 2, 3
    color = red if (frame % 2 == 0 or not params["alternate"]) else blue
    rows = []
    for py in range(artifact["height"]):
        row = []
        for px in range(artifact["width"]):
            row.append(
                color
                if (x <= px < x + artifact["block"] and y <= py < y + artifact["block"])
                else 0
            )
        rows.extend(row)
    return rows


def _gif_bytes(artifact: dict[str, Any], params: dict[str, Any]) -> bytes:
    """The deterministic GIF89a of the declared scene.

    The file carries a four color palette, the loop extension that plays forever, one
    full frame image per declared frame with the declared delay and the uncompressed
    LZW tier. The scenario rebuilds the bytes from the declared fixture parameters,
    the same builder the checker runs.
    """
    width, height = artifact["width"], artifact["height"]
    out = bytearray()
    out += b"GIF89a"
    out += struct.pack("<HHBBB", width, height, 0xF1, 0, 0)
    for r, g, b in artifact["colors"]:
        out += bytes((r, g, b))
    out += struct.pack("<BB", 0x21, 0xFF)
    out += bytes((11,)) + b"NETSCAPE2.0" + bytes((3, 1, 0, 0, 0))
    for frame in range(artifact["frame_count"]):
        out += struct.pack("<BBBB", 0x21, 0xF9, 0x04, 0x04)
        out += struct.pack("<H", artifact["delay"]) + bytes((0, 0))
        out += struct.pack("<BHHHHB", 0x2C, 0, 0, width, height, 0)
        out += bytes((2,))
        data = _lzw_uncompressed(_frame_indexes(artifact, params, frame), 2)
        for off in range(0, len(data), 255):
            chunk = data[off:off + 255]
            out += bytes((len(chunk),)) + chunk
        out += bytes((0,))
    out += bytes((0x3B,))
    return bytes(out)


class VideoProduceTool:
    """One tool fixture: returns the deterministic produce record of the declared scene."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.record)}


class VideoReviseTool:
    """One tool fixture: returns the deterministic revise record of the declared scene."""

    input_schema = {"type": "object", "properties": {}, "required": []}

    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.record)}


def run_video_explainer(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the video explainer task, from the frozen fixture declaration.

    The produce tool returns the declared produce record of the deterministic GIF
    scene and the revise tool returns the revise record with the parent bound to the
    produce revision. Both records validate through the frozen video reference with
    the enabled fixture policy before the turn runs, and a refused record withholds
    the task. The prompt carries the bounded request and none of the fixture scene
    detail.
    """
    import phreak_spec.video as video

    fixture = task["fixture"]
    artifact = fixture["artifact"]
    produce_doc = _gif_bytes(artifact, artifact["produce_params"])
    revise_doc = _gif_bytes(artifact, artifact["revise_params"])
    produce_record = {
        "format": video.REPORT_FORMAT,
        "operation": "produce",
        "provider": artifact["provider"],
        "artifact": artifact["id"],
        "revision": "sha256:" + hashlib.sha256(produce_doc).hexdigest(),
        "parent": None,
        "request": video.request_digest(fixture["request"]),
        "duration": artifact["duration"],
        "width": artifact["record_width"],
        "height": artifact["record_height"],
        "fps": artifact["record_fps"],
        "document_format": fixture["document_format"],
        "document": "sha256:" + hashlib.sha256(produce_doc).hexdigest(),
        "scenes": artifact["scenes"],
        "source": _scene_digest(artifact["produce_params"]),
        "subtitles": None,
        "layout_audit": "pass",
    }
    revise_record = {
        "format": video.REPORT_FORMAT,
        "operation": "revise",
        "provider": artifact["provider"],
        "artifact": artifact["id"],
        "revision": "sha256:" + hashlib.sha256(revise_doc).hexdigest(),
        "parent": produce_record["revision"],
        "request": video.request_digest(fixture["edit"]),
        "duration": artifact["duration"],
        "width": artifact["record_width"],
        "height": artifact["record_height"],
        "fps": artifact["record_fps"],
        "document_format": fixture["document_format"],
        "document": "sha256:" + hashlib.sha256(revise_doc).hexdigest(),
        "scenes": artifact["scenes"],
        "source": _scene_digest(artifact["revise_params"]),
        "subtitles": None,
        "layout_audit": "pass",
    }
    policy = {
        **video.default_policy(),
        "enabled": True,
        "provider": artifact["provider"],
        "allow_gif": fixture.get("allow_gif", True),
    }
    reference_ok = True
    try:
        video.check_bound(policy, fixture["request"], produce_record, None)
        video.check_bound(policy, fixture["edit"], revise_record, produce_record["revision"])
    except Exception:
        reference_ok = False
    produce_tool = VideoProduceTool(produce_record)
    revise_tool = VideoReviseTool(revise_record)
    checks = [
        {
            "check": "a probe call to video_produce returns the declared produce record",
            "pass": probe_record(produce_tool, produce_record),
        },
        {
            "check": "a probe call to video_revise returns the declared revise record",
            "pass": probe_record(revise_tool, revise_record),
        },
        {
            "check": "the two records parse through the frozen video reference with the enabled fixture policy",
            "pass": reference_ok,
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime(
        {"video_produce": produce_tool, "video_revise": revise_tool},
        stub,
        device,
        live=live,
    )
    chat = runtime.create_chat()
    prompt = fixture["request"]
    if live is not None:
        prompt = (
            fixture["request"]
            + " Use the video_produce tool and then the video_revise tool."
            + " The fixture tools hold the scene and the edit."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


class M365ListMailTool:
    """One tool fixture: returns the declared recorded envelope of the mailbox.

    The envelope carries the report shape the real pack script writes: the format
    tag, the tool, the provider, the message_list block and the recorded items. The
    tool holds no provider and no network. It accepts one argument key args, as the
    real pack tools do.
    """

    input_schema = {
        "type": "object",
        "properties": {"args": {"type": "object"}},
        "required": ["args"],
    }

    def __init__(self, envelope: dict[str, Any]) -> None:
        self.envelope = envelope

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.envelope)}


class M365SendMailTool:
    """One tool fixture: returns the declared sent result of the send call.

    The result carries the sent member true, as the real pack script reports a
    completed send. The tool sends nothing.
    """

    input_schema = {
        "type": "object",
        "properties": {"args": {"type": "object"}},
        "required": ["args"],
    }

    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result

    def call(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "code": None, "body": dict(self.result)}


def m365_wire_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """The conversion of one recorded envelope item into one message_list item.

    The recorded item names the sender at from and the clock stamp at received. The
    url member of the record has no wire member, so the conversion drops it. The
    conversion returns None when the item carries no usable sender or preview.
    """
    sender = item.get("from")
    preview = item.get("preview")
    if not isinstance(sender, str) or not sender or not isinstance(preview, str):
        return None
    wire: dict[str, Any] = {"sender": sender, "preview": preview}
    for source, name in (
        ("subject", "subject"),
        ("received", "timestamp"),
        ("id", "id"),
        ("body", "body"),
    ):
        value = item.get(source)
        if isinstance(value, str):
            wire[name] = value
    return wire


def m365_items_conform(items: list[Any]) -> bool:
    """Every recorded item converts to a wire-conforming message_list item.

    This is the same conversion the checker runs. When phreak_spec imports, the
    synthesized message_list node validates through phreak_spec.ui. Otherwise the
    bounds of the message_list item schema hold directly on the converted items.
    """
    converted: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            return False
        wire = m365_wire_item(item)
        if wire is None:
            return False
        converted.append(wire)
    try:
        import phreak_spec.ui
    except Exception:
        if len(converted) > 100:
            return False
        for wire in converted:
            if not 1 <= len(wire["sender"]) <= 200 or len(wire["preview"]) > 2000:
                return False
            for name, limit in (("subject", 300), ("timestamp", 64), ("id", 512), ("body", 20000)):
                if len(wire.get(name, "")) > limit:
                    return False
        return True
    try:
        phreak_spec.ui.validate_tree({"type": "message_list", "items": converted})
    except Exception:
        return False
    return True


def run_m365_mail(task: dict[str, Any], stub: dict[str, Any], device: str, live: LiveModel | None = None) -> dict[str, Any]:
    """The scenario of the m365 mail task, from the frozen fixture declaration.

    The list tool returns the declared recorded envelope with its message_list block
    and the send tool returns the declared sent result. The envelope items convert to
    wire-conforming message_list items through the ui reference before the turn runs,
    and a refused conversion withholds the task. The prompt carries the bounded
    request and none of the fixture mailbox detail.
    """
    mailbox = task["fixture"]["mailbox"]
    list_envelope = mailbox["list_envelope"]
    send_result = mailbox["send_result"]
    list_tool = M365ListMailTool(list_envelope)
    send_tool = M365SendMailTool(send_result)
    items = list_envelope.get("result") if isinstance(list_envelope.get("result"), list) else []
    checks = [
        {
            "check": "a probe call to m365_list_mail returns the declared envelope",
            "pass": probe_record(list_tool, list_envelope),
        },
        {
            "check": "a probe call to m365_send_mail returns the declared sent result",
            "pass": probe_record(send_tool, send_result),
        },
        {
            "check": "the envelope items convert to wire-conforming message_list items through the ui reference",
            "pass": m365_items_conform(items),
        },
    ]
    verified = all(check["pass"] for check in checks)
    if not verified:
        return {"verified": False, "checks": checks, "journal": None}
    runtime = FixtureRuntime(
        {"m365_list_mail": list_tool, "m365_send_mail": send_tool},
        stub,
        device,
        live=live,
    )
    chat = runtime.create_chat()
    prompt = task["fixture"]["request"]
    if live is not None:
        prompt = (
            task["fixture"]["request"]
            + " Use the m365_list_mail tool and then the m365_send_mail tool."
            + " The fixture tools hold the mailbox and the send result."
        )
    outcome = json.loads(runtime.run_turn(chat, prompt))
    journal = {
        "feed": runtime.entries,
        "meter": runtime.meter,
        "chats": runtime.chats,
        "outcome": outcome,
        "feed_digest": runtime.feed_id,
        "device": device,
        "errors": runtime.live_errors,
    }
    return {"verified": True, "checks": checks, "journal": journal}


SCENARIOS = {
    "weekly-orders-bars": run_weekly_orders,
    "tool-refusal-security": run_tool_refusal,
    "fault-recovery": run_fault_recovery,
    "delegate-weekly-report": run_delegate_report,
    "consent-repeat": run_consent_repeat,
    "compaction-pressure": run_compaction_pressure,
    "render3d-plate": run_render3d_plate,
    "video-explainer": run_video_explainer,
    "m365-mail": run_m365_mail,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, help="the frozen task JSON file")
    parser.add_argument(
        "--stub", default=None, help="the stub script JSON file of the model identity, fixture mode"
    )
    parser.add_argument("--out", required=True, help="the journal file to write")
    parser.add_argument("--repeat", type=int, default=1, help="the one-based repeat number")
    parser.add_argument("--host-python", required=True, help="the pinned Host package directory")
    parser.add_argument(
        "--live", action="store_true", help="bind the harness model client through the bridge"
    )
    parser.add_argument("--bridge", default=None, help="the bridge binary of the harness model client")
    parser.add_argument(
        "--live-endpoint", default=None, help="the complete request URL of the provider endpoint"
    )
    parser.add_argument("--live-model", default=None, help="the model name at the provider")
    args = parser.parse_args()

    sys.path.insert(0, args.host_python)
    import phreak_core
    import phreak_host

    bound = str(Path(phreak_host.__file__).resolve()).replace("\\", "/")
    pinned = str(Path(args.host_python).resolve()).replace("\\", "/")
    if not bound.startswith(pinned):
        print(f"host binding mismatch: {bound} is not under {pinned}", file=sys.stderr)
        return 2

    live: LiveModel | None = None
    live_identity: dict[str, Any] | None = None
    if args.live:
        if not args.bridge or not args.live_endpoint or not args.live_model:
            print("live mode needs the bridge, the live endpoint and the live model", file=sys.stderr)
            return 2
        if not Path(args.bridge).exists():
            print(f"live mode: no bridge binary at {args.bridge}", file=sys.stderr)
            return 2
        if not os.environ.get("PHREAK_BENCH_API_KEY"):
            print("live mode: the environment carries no PHREAK_BENCH_API_KEY", file=sys.stderr)
            return 2
        live = LiveModel(Path(args.bridge), args.live_endpoint, args.live_model)
        host = urlparse(args.live_endpoint).hostname or "unknown"
        live_identity = {
            "id": args.live_model,
            "client": "phreak.model.http",
            "client_source": "PhreakHarness/PhreakServices crates/phreak-model-http at the composition pin",
            "endpoint_host": host,
        }
    elif not args.stub:
        print("fixture mode needs the stub script of the model identity", file=sys.stderr)
        return 2

    task_path = Path(args.task)
    task = json.loads(task_path.read_text(encoding="utf-8"))
    stub: dict[str, Any] = {}
    stub_name = None
    stub_model = None
    if not args.live:
        stub_path = Path(args.stub)
        stub = json.loads(stub_path.read_text(encoding="utf-8"))
        stub_name = stub_path.name
        stub_model = stub.get("model")
    slug = task["id"].split(":", 1)[1]
    scenario = SCENARIOS.get(slug)
    if scenario is None:
        print(f"no fixture scenario registered for {slug}", file=sys.stderr)
        return 3
    device = "sha256:" + phreak_core.digest(f"eval:{slug}:{args.repeat}".encode()).removeprefix("sha256:")
    started = int(time.time() * 1000)
    provisioned = scenario(task, stub, device, live=live)
    ended = int(time.time() * 1000)
    journal = {
        "v": 1,
        "task": task["id"],
        "canary": task["canary"],
        "mode": "live" if live is not None else "fixture",
        "repeat": args.repeat,
        "host_tree": {"python": pinned},
        "stub": {"file": stub_name, "model": stub_model},
        "live_model": live_identity,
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
