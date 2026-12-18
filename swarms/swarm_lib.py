"""The shared library of the swarm experiments.

This module carries the pieces every swarm strategy runner needs. It follows the
reuse surfaces of tools/run_eval.py and tools/fixture_task.py:

- The provider configuration comes from the workspace env file one level above this
  repository. The API key rides the process environment only. It never lands in a
  record, a log, an argument vector or this repository.
- The model call goes through the bridge binary of the live run. The bridge wraps the
  pinned phreak-model-http HttpModel, the Model port client of the harness. The port
  request rides stdin and the port response rides stdout.
- The ledger records one meter row per provider call. Deterministic code scores every
  agent answer against the frozen ground truth. No model output is ever a control.

The budget guard reads a spend file under the temp directory, so the ceiling holds
across runner processes. A runner refuses to spawn when the projected spend crosses
the soft stop, and the hard ceiling stops every runner at once.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
# The workspace env file sits one level above this repository and stays there.
PROVIDER_ENV_PATH = ROOT.parent / ".env"
TEMP_ROOT = Path(tempfile.gettempdir()) / "kilo" / "phreak" / "swarms"
_env_bridge = os.environ.get("PHREAK_SWARM_BRIDGE", "")
BRIDGE_PATH = Path(_env_bridge) if _env_bridge else TEMP_ROOT / "bridge" / "phreak-model-cli.exe"

SPEND_PATH = TEMP_ROOT / "spend.json"
HARD_CEILING_TOKENS = 400_000
SOFT_STOP_TOKENS = 380_000
MODEL_NAME = "zai-org/GLM-5.3-Flash"
BRIDGE_TIMEOUT_S = 300
# Five attempts with the rising pauses ride out a dead provider window of about
# two minutes. The pauses stay bounded, so a window that outlives them fails the
# call and the repeat records it, exactly as before.
CLIENT_ATTEMPTS = 5
CLIENT_PAUSES_S = (5.0, 15.0, 30.0, 60.0)
TRANSIENT_CODES = {"model.no_response"}
# A bridge process crash under concurrent load is treated as transient with one
# extra attempt, and the attempts count of the row records every retry.
PROCESS_RETRY_CODES = {"runner.bridge_failed"}
MAX_WORKERS = 4


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest_of(value: Any) -> str:
    return sha256_bytes(canonical_json(value))


def read_provider_env(path: Path = PROVIDER_ENV_PATH) -> tuple[str, str]:
    """The provider base URL and the API key. The values print never."""
    if not path.exists():
        raise SystemExit(f"swarms: no provider env file at {path}")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip()] = value.strip().strip('"').strip("'")
    base = values.get("OPENAI_API_PROVIDER")
    key = values.get("OPENAI_API_KEY")
    if not base or not key:
        raise SystemExit("swarms: the env file carries no provider base URL or no key")
    return base.rstrip("/"), key


def bridge_digest() -> str | None:
    if BRIDGE_PATH.exists():
        return sha256_bytes(BRIDGE_PATH.read_bytes())
    return None


class Spend:
    """The cross process token ledger under the temp directory.

    The box guard file carries the whole box spend, so the ceiling holds across
    runner processes. When a chain path is set, every add also maintains that
    chain ledger, and `chain_tokens` reads the spend of the one chain. A chain
    is one selector run sequence, so a resource view that serves more than one
    chain names the chain its numbers count. The files carry no provider values,
    only counts.

    Every add names the role of its call. The roles split the spend of a chain
    into the agent work the task budget plans for and the instrumentation of the
    selector itself, the proposer and the probes. The task allowance counts the
    agent work only: a plan competes against the budget of the work it shapes,
    never against the cost of the planning calls that shaped it. The box guard
    counts every token either way.
    """

    INSTRUMENTATION_ROLES = ("proposer", "probe")

    def __init__(
        self,
        ceiling: int = HARD_CEILING_TOKENS,
        soft_stop: int = SOFT_STOP_TOKENS,
        chain_path: Path | None = None,
    ) -> None:
        SPEND_PATH.parent.mkdir(parents=True, exist_ok=True)
        if chain_path is not None:
            chain_path.parent.mkdir(parents=True, exist_ok=True)
        self.chain_path = chain_path
        self.ceiling = ceiling
        self.soft_stop = soft_stop
        self._started = self.total_tokens()

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _write(path: Path, tokens_total: int, calls_total: int, roles: dict[str, int]) -> None:
        path.write_bytes(
            json.dumps(
                {
                    "tokens_total": tokens_total,
                    "calls_total": calls_total,
                    "roles": roles,
                    "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
                indent=2,
                sort_keys=True,
            ).encode("utf-8")
            + b"\n"
        )

    @staticmethod
    def _roles(path: Path) -> dict[str, int]:
        roles = Spend._read(path).get("roles")
        return dict(roles) if isinstance(roles, dict) else {}

    @staticmethod
    def _instrumentation(roles: dict[str, int]) -> int:
        return sum(int(roles.get(role, 0)) for role in Spend.INSTRUMENTATION_ROLES)

    def total_tokens(self) -> int:
        return int(self._read(SPEND_PATH).get("tokens_total", 0))

    def chain_tokens(self) -> int:
        if self.chain_path is None:
            return self.total_tokens()
        return int(self._read(self.chain_path).get("tokens_total", 0))

    def chain_agent_tokens(self) -> int:
        """The chain spend of the agent work, the instrumentation roles removed.

        The planner plans against this number. The proposer and the probe calls
        of the selector are the harness overhead of the planning, so the task
        allowance never charges them to the plan.
        """
        path = self.chain_path if self.chain_path is not None else SPEND_PATH
        return max(0, self.chain_tokens() - self._instrumentation(self._roles(path)))

    def add(self, tokens: int, role: str | None = None) -> None:
        amount = max(0, int(tokens))
        box = self._read(SPEND_PATH)
        box_roles = self._roles(SPEND_PATH)
        if role is not None:
            box_roles[role] = int(box_roles.get(role, 0)) + amount
        self._write(SPEND_PATH, int(box.get("tokens_total", 0)) + amount, int(box.get("calls_total", 0)) + 1, box_roles)
        if self.chain_path is not None:
            chain = self._read(self.chain_path)
            chain_roles = self._roles(self.chain_path)
            if role is not None:
                chain_roles[role] = int(chain_roles.get(role, 0)) + amount
            self._write(
                self.chain_path,
                int(chain.get("tokens_total", 0)) + amount,
                int(chain.get("calls_total", 0)) + 1,
                chain_roles,
            )

    def projected_over_soft_stop(self, estimate_per_agent: int) -> bool:
        return self.total_tokens() + estimate_per_agent > self.soft_stop

    def over_hard(self) -> bool:
        return self.total_tokens() >= self.ceiling

    def session_tokens(self) -> int:
        return self.total_tokens() - self._started


class BridgeClient:
    """One provider call through the bridge binary, with the fixture retry discipline.

    The request is the Model port request value: messages, model and tools. The
    response value carries text, tool_calls and the usage report when one is usable.
    A transient model.no_response is retried with the bounded pauses of the fixture
    LiveModel. Every other code returns at once. The key rides the subprocess
    environment only.
    """

    def __init__(self, endpoint: str, key: str, model: str = MODEL_NAME) -> None:
        self.endpoint = endpoint.rstrip("/") + "/chat/completions"
        self.model = model
        self._env = dict(os.environ)
        self._env["PHREAK_BENCH_API_KEY"] = key

    def call(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        request = {"messages": messages, "model": self.model, "tools": []}
        request_bytes = len(canonical_json(request))
        document = json.dumps({"endpoint": self.endpoint, "model": self.model, "request": request})
        detail_tail = ""
        code = None
        attempts_used = 0
        for attempt in range(1, CLIENT_ATTEMPTS + 1):
            attempts_used = attempt
            started = time.time()
            try:
                proc = subprocess.run(
                    [str(BRIDGE_PATH)],
                    input=document,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=BRIDGE_TIMEOUT_S,
                    env=self._env,
                )
            except subprocess.TimeoutExpired:
                code = "model.no_response"
                detail_tail = "the bridge call passed its timeout"
            else:
                latency_ms = int((time.time() - started) * 1000)
                # The bridge contract prints the port error document on stdout even
                # when the process exits nonzero, so stdout parses first.
                parsed_exit = None
                if proc.returncode != 0:
                    try:
                        candidate = json.loads(proc.stdout)
                        if isinstance(candidate, dict) and candidate.get("ok") is False:
                            parsed_exit = candidate.get("error") or {}
                    except json.JSONDecodeError:
                        parsed_exit = None
                if parsed_exit is not None:
                    code = str(parsed_exit.get("code") or "model.no_response")
                    detail_tail = str(parsed_exit.get("detail") or "")
                elif proc.returncode == 0:
                    try:
                        payload = json.loads(proc.stdout)
                    except json.JSONDecodeError:
                        code = "runner.bridge_output"
                        detail_tail = "the bridge wrote no JSON document"
                    else:
                        if payload.get("ok") is True:
                            response = payload.get("response") or {}
                            usage = response.get("usage") or {}
                            tokens = usage.get("tokens") if isinstance(usage, dict) else None
                            row = {
                                "ok": True,
                                "code": None,
                                "text": response.get("text"),
                                "tool_calls": response.get("tool_calls") or [],
                                "tokens": tokens,
                                "request_bytes": request_bytes,
                                "reply_bytes": len(canonical_json(response)),
                                "latency_ms": latency_ms,
                                "attempts": attempts_used,
                            }
                            return row
                        error = payload.get("error") or {}
                        code = str(error.get("code") or "model.no_response")
                        detail_tail = str(error.get("detail") or "")
                else:
                    code = "runner.bridge_failed"
                    detail_tail = (proc.stderr or proc.stdout or "")[-400:]
            max_attempts = CLIENT_ATTEMPTS
            if code in PROCESS_RETRY_CODES:
                max_attempts = min(max_attempts, 2)
            if code not in TRANSIENT_CODES and code not in PROCESS_RETRY_CODES:
                break
            if attempt >= max_attempts:
                break
            time.sleep(CLIENT_PAUSES_S[min(attempt - 1, len(CLIENT_PAUSES_S) - 1)])
        return {
            "ok": False,
            "code": code,
            "text": None,
            "tool_calls": [],
            "tokens": None,
            "request_bytes": request_bytes,
            "reply_bytes": 0,
            "latency_ms": None,
            "attempts": attempts_used,
            "detail": detail_tail,
        }


JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_answer(text: str | None) -> dict[str, Any] | None:
    """The lenient reader of an agent answer.

    The agents are told to answer with one JSON object and no other text. A wrapped
    object inside a code fence still reads. Anything else returns None and the call
    counts as unparsed.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    body = text.strip()
    if body.startswith("```"):
        body = re.sub(r"^```[a-zA-Z0-9]*\n?", "", body)
        body = re.sub(r"\n?```\s*$", "", body)
    match = JSON_OBJECT.search(body)
    if match is None:
        return None
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


class Ledger:
    """The JSONL meter of one run, written next to its record.

    One row per provider call. The rows carry no provider values. The journal file
    name ends with .journal.json, so the prose gate of the repository reads it as
    verbatim model output evidence and skips it.
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.rows: list[dict[str, Any]] = []

    def append(self, row: dict[str, Any]) -> None:
        self.rows.append(row)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    def tokens(self) -> int:
        return sum(row["tokens"] for row in self.rows if isinstance(row.get("tokens"), int))

    def calls(self) -> int:
        return len(self.rows)


def agent_messages(system: str, user: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


class Run:
    """One run directory under swarms/records with its ledger and wall clock.

    A run id follows the house identifier policy and is minted once. The record is
    validated against swarms/schema/swarm-run.v1.json with the structural validator
    of the repository before the runner writes it.
    """

    def __init__(self, slug: str, strategy: str, task: str) -> None:
        stamp = time.strftime("%Y%m%d-%H%M", time.gmtime())
        self.dir = ROOT / "swarms" / "records" / f"{slug}-{stamp}"
        if self.dir.exists():
            raise SystemExit(f"run: {self.dir} exists, a run id is minted once")
        self.dir.mkdir(parents=True)
        self.run_id = f"phreak.swarm:{slug}-{stamp}"
        self.strategy = strategy
        self.task = task
        self.started_ms = int(time.time() * 1000)
        self.spend = Spend()
        self._spend_at_start = self.spend.total_tokens()
        self.ledger = Ledger(self.dir / "calls.journal.json")

    def record(self, extra: dict[str, Any]) -> dict[str, Any]:
        base, _ = read_provider_env()
        from urllib.parse import urlparse

        record = {
            "format": "phreak.swarm-run/v1",
            "run_id": self.run_id,
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "strategy": self.strategy,
            "task": self.task,
            "model": {
                "id": MODEL_NAME,
                "mode": "live",
                "provider": urlparse(base).hostname or "unknown",
                "client": "phreak.model.http",
                "bridge_sha256": bridge_digest(),
            },
            "node": {
                "platform": "windows",
                "executor": "bridge-subprocess",
                "concurrency_bound": MAX_WORKERS,
            },
            "wall_clock_ms": int(time.time() * 1000) - self.started_ms,
            "totals": {
                "calls": self.ledger.calls(),
                "tokens": self.ledger.tokens(),
                "session_tokens_before_run": self._spend_at_start,
            },
        }
        record.update(extra)
        findings = validate_swarm_record(record)
        if findings:
            for finding in findings:
                print(f"record: {finding}")
            raise SystemExit("record: the record does not validate against swarms/schema/swarm-run.v1.json")
        (self.dir / "record.json").write_bytes(
            json.dumps(record, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        )
        print(f"record written: {self.dir.relative_to(ROOT)} ({record['totals']['tokens']} tokens)")
        return record


def validate_swarm_record(record: dict[str, Any]) -> list[str]:
    sys.path.insert(0, str(ROOT / "tools"))
    from validate_json import validate_instance  # noqa: E402

    schema_path = ROOT / "swarms" / "schema" / "swarm-run.v1.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return validate_instance(record, schema, schema.get("$defs", {}), "record")


def load_corpus() -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = json.loads((ROOT / "swarms" / "corpus" / "manifest.json").read_text(encoding="utf-8"))
    truth = json.loads((ROOT / "swarms" / "corpus" / "truth.json").read_text(encoding="utf-8"))
    return manifest, truth


def facet_source(manifest: dict[str, Any], facet: dict[str, Any]) -> str:
    files_dir = ROOT / "swarms" / "corpus" / "files"
    lines = (files_dir / facet["file"]).read_text(encoding="utf-8").splitlines()
    return "\n".join(lines[facet["start_line"] - 1 : facet["end_line"]])


def corpus_block(manifest: dict[str, Any], facet: dict[str, Any]) -> str:
    header = (
        f"Source slice {facet['id']} of file {facet['file']}, "
        f"lines {facet['start_line']} to {facet['end_line']}:"
    )
    return header + "\n\n" + facet_source(manifest, facet)


def run_pool(jobs: list[dict[str, Any]], client: BridgeClient, ledger: Ledger, spend: Spend, workers: int = MAX_WORKERS) -> list[dict[str, Any]]:
    """Run agent jobs with a bounded thread pool and return the outcomes in job order.

    Each job carries id, role, facet, messages and scoring. The scoring callable
    receives the parsed answer document and returns a verdict dict. The pool never
    exceeds the concurrency bound of the chain.
    """
    from concurrent.futures import ThreadPoolExecutor

    outcomes: list[dict[str, Any] | None] = [None] * len(jobs)

    def one(index: int) -> None:
        job = jobs[index]
        row = client.call(job["messages"])
        answer = parse_answer(row.get("text"))
        verdict = job["score"](answer) if answer is not None else {"verdict": "unparsed"}
        outcome = {
            "id": job["id"],
            "role": job["role"],
            "facet": job.get("facet"),
            "round": job.get("round"),
            "ok": row["ok"],
            "code": row["code"],
            "tokens": row["tokens"],
            "request_bytes": row["request_bytes"],
            "reply_bytes": row["reply_bytes"],
            "latency_ms": row["latency_ms"],
            "attempts": row["attempts"],
            "parse_ok": answer is not None,
            "answer": answer,
            "verdict": verdict,
            "answer_text": row.get("text"),
        }
        outcomes[index] = outcome
        ledger.append(
            {
                "id": job["id"],
                "role": job["role"],
                "facet": job.get("facet"),
                "round": job.get("round"),
                "ok": row["ok"],
                "code": row["code"],
                "tokens": row["tokens"],
                "request_bytes": row["request_bytes"],
                "reply_bytes": row["reply_bytes"],
                "latency_ms": row["latency_ms"],
                "attempts": row["attempts"],
                "parse_ok": answer is not None,
                "answer_digest": digest_of(answer) if answer is not None else None,
                "answer_text": row.get("text"),
                "verdict": verdict,
            }
        )
        if isinstance(row.get("tokens"), int):
            spend.add(row["tokens"], role=job["role"])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, range(len(jobs))))
    return [outcome for outcome in outcomes if outcome is not None]
