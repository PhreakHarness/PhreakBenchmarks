"""The eval runner of the PhreakBenchmarks repository, fixture and live mode.

The runner resolves one composition, freezes the task suite, executes the tasks
against the pinned PhreakHost fixture machinery in subprocesses, folds the journals
with the friction fold of the Host and emits one record per run, validated against
schema/metrics.v2.json. The runner writes no scoring logic of its own: the folds are
the Host library folds and the verdicts come from the scoring member of the frozen
task through tools/checkers.py.

The runner needs the Python of the PhreakHost virtual environment, because the fold
library imports the built phreak_core binding. It never writes to a sibling
repository. When the local Host checkout is dirty or sits at another commit than the
pin, the runner reads the pinned commit through a throwaway git worktree under the
temp directory and leaves the shared checkout untouched.

The fixture mode binds the stub script model of the task. The live mode binds the
harness model client instead: the bridge binary wraps the pinned phreak-model-http
HttpModel, the Model port client of the composition, and the runner passes the
provider endpoint, the model name and the API key to the subprocesses. The key is
read from the workspace env file one level above this repository and rides the
process environment only. It never lands in a record, a journal, a log or this
repository. The gate, the tools, the folds and the checkers stay the fixture
machinery in both modes. Only the model differs.

The lane fan out task is the one task the runner builds: it builds the pinned Host
native test binary from throwaway sibling worktrees at the composition pins and runs
the on demand exercise in subprocesses. The recipe is in the task file. The build
stays inside the temp workspace and checks the disk floor before it starts.

Held out tasks never run in a development run. The flag --include-held-out marks a
recorded evaluation: the runner then executes the held out tasks with the rest of the
suite and the record totals name how many scored tasks carried held out true.

Steps, in the order of design doc section 5.2:
1. Resolve the composition. Verify every pin exists in its sibling repository.
2. Freeze the suite. Compare every frozen file against tasks/suite-lock.json.
3. The node is this box. Fixture mode needs no boot beyond the pinned package. Live
   mode reads the provider configuration from the workspace env file.
4. Provision each task environment inside the driver. A failed verification withholds.
5. Execute the tasks in suite order, one repeat batch per task.
6. Fold the journals with the friction fold of the Host.
7. Emit the record, validated, under records/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

from validate_json import validate_instance  # noqa: E402
import folds  # noqa: E402

SUITE_ID = "phreak.suite:harness-fixture-v1"
# Suite 0.6, 2026-12-18, is the deliberate relock that carries two semantic fixes.
# The fault recovery checker reads recovery from a denial as a later approved consent
# ask for the same tool, which the turn contract orders, and no longer as the denied
# action digest a second time. The consent repeat live scenario registers a content
# source and directs one read before one write. The task notes and the README record
# both changes.
# Suite 0.7, 2026-12-18, is the deliberate relock that carries the live briefing
# fairness pattern. Three live scenarios state in the task text the facts the task
# presumes and the fixture stub script knows: the two read paths and the workspace
# policy for tool refusal, the declared folder and the end state for fault recovery,
# and the delegation policy facts for delegate weekly report. The selector fixes of
# the same day are runner code and need no relock.
# Suite 0.8, 2026-12-18, is the deliberate relock that carries the generalizability
# separation. The swarm executor held three facts of the benchmark by task name: the
# truth table key, the default agent kind and the literal expected count of the find
# fold. The executor now reads the declared members of the task, the task files name
# their own facts, and the executor holds no task name of its own. The provider probe
# wording lost its benchmark flavor. The reflection section 8 applies the
# generalizability test to every fix of this lane.
# Suite 0.9, 2026-12-18, is the deliberate relock that carries the render3d plate
# fixture task. The task probes the render3d port of Spec issue 497 through two
# fixture tools and no confined tool. The generate tool returns the provider report
# of a declared plate box, the export tool returns the export record with the digest
# of a deterministic STL file, and the journal holds an iso view record beside them.
# Every record validates through the frozen reference of phreak_spec.render3d, in
# provisioning and in scoring.
# Suite 1.0, 2026-12-19, is the deliberate relock that carries the video explainer
# fixture task. The task probes the video port of Spec issue 502 through two fixture
# tools and no confined tool. The produce tool returns the declared produce record of
# a deterministic GIF scene, the revise tool returns the revise record with the parent
# bound to the produce revision, and the checker rebuilds both GIF digests from the
# declared fixture parameters. Every record validates through the frozen reference of
# phreak_spec.video, in provisioning and in scoring.
# Suite 1.1, 2026-12-20, is the deliberate relock that carries the m365 mail fixture
# task. The task probes the M365 capability pack fixtures of Spec issue 524 through
# two fixture tools and no confined tool. No frozen port rides the check. The list
# tool returns the declared recorded envelope with its message_list block and the
# send tool returns the declared sent result. The envelope assertion rides the ui
# reference of phreak_spec.ui. Every envelope item converts to a wire-conforming
# message_list item and the synthesized node validates there.
SUITE_VERSION = "1.1"
LOCK_PATH = ROOT / "tasks" / "suite-lock.json"
RECORDS_DIR = ROOT / "records"
STATE_PATH = ROOT / "docs" / "state" / "readme-state.json"
EVAL_WORK_ROOT = Path(tempfile.gettempdir()) / "kilo" / "phreak" / "eval-host"
LANE_WORK_ROOT = Path(tempfile.gettempdir()) / "kilo" / "phreak" / "fanout-build"
LANE_DISK_FLOOR_BYTES = 5 * 1000 * 1000 * 1000
LANE_BUILD_TIMEOUT_S = 2400
LANE_EXERCISE_TIMEOUT_S = 900
# The workspace env file sits one level above this repository and stays there.
PROVIDER_ENV_PATH = ROOT.parent / ".env"
REPEAT_TIMEOUT_FIXTURE_S = 180
REPEAT_TIMEOUT_LIVE_S = 600

# The stub script of the model identity per task scenario.
STUBS = {
    "weekly-orders-bars": "fixtures/stub-weekly-orders.json",
    "tool-refusal-security": "fixtures/stub-tool-refusal.json",
    "fault-recovery": "fixtures/stub-fault-recovery.json",
    "delegate-weekly-report": "fixtures/stub-delegate-report.json",
    "consent-repeat": "fixtures/stub-consent-repeat.json",
    "compaction-pressure": "fixtures/stub-compaction-pressure.json",
    "render3d-plate": "fixtures/stub-render3d-plate.json",
    "video-explainer": "fixtures/stub-video-explainer.json",
    "m365-mail": "fixtures/stub-m365-mail.json",
    "swarm-find-count": "fixtures/stub-swarm-find-count.json",
    "swarm-map-codes": "fixtures/stub-swarm-map-codes.json",
    "swarm-mixed-codes": "fixtures/stub-swarm-mixed-codes.json",
}

# The tasks the runner executes as a native exercise instead of a fixture scenario.
LANE_TASKS = {"lane-fanout-reserved"}

# The tasks the runner executes through the swarm orchestrator of swarms/orchestrator.py.
SWARM_TASKS = {"swarm-find-count", "swarm-map-codes", "swarm-mixed-codes"}

DEFAULT_COMPOSITION = Path(r"C:\Users\m0klus01\Documents\Repos\Phreak\PhreakAssemblies")
DEFAULT_HOST = Path(r"C:\Users\m0klus01\Documents\Repos\Phreak\PhreakHost")


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read_provider_env(path: Path) -> tuple[str, str]:
    """The provider base URL and the API key of the workspace env file.

    The file stays where it is, outside this repository. The values print never and
    land in no file. Only the subprocess environment carries them.
    """
    if not path.exists():
        raise SystemExit(f"live mode: no provider env file at {path}")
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
        raise SystemExit(
            "live mode: the env file carries no OPENAI_API_PROVIDER base URL or no OPENAI_API_KEY"
        )
    return base.rstrip("/"), key


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if out.returncode != 0:
        raise RuntimeError(f"git -C {repo} {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def resolve_composition(composition: Path, siblings: Path) -> dict[str, Any]:
    """Read the pin manifest of the composition and verify every pin exists."""
    manifest_path = composition / "phreak.repo.json"
    if not manifest_path.exists():
        raise SystemExit(f"composition: no phreak.repo.json under {composition}")
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    if manifest.get("format") != "phreak.repo/v1":
        raise SystemExit(f"composition: format is {manifest.get('format')!r} and must be phreak.repo/v1")
    commit = git(composition, "rev-parse", "HEAD")
    pins: list[dict[str, str]] = []
    for entry in manifest.get("depends_on", []):
        repository = entry["repository"]
        pin = entry["commit"]
        name = repository.rsplit("/", 1)[-1]
        repo_dir = siblings / name
        if not repo_dir.exists():
            raise SystemExit(f"pin {repository}: no sibling checkout at {repo_dir}")
        probe = subprocess.run(
            ["git", "-C", str(repo_dir), "cat-file", "-e", f"{pin}^{{commit}}"],
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            raise SystemExit(f"pin {repository}: commit {pin} does not exist in {repo_dir}")
        pins.append({"repository": repository, "commit": pin})
    if not pins:
        raise SystemExit("composition: the manifest declares no pins")
    host_pin = next((p["commit"] for p in pins if p["repository"].endswith("PhreakHost")), None)
    if host_pin is None:
        raise SystemExit("composition: no PhreakHost pin, so no fixture machinery to drive")
    return {
        "repository": f"PhreakHarness/{manifest.get('name', composition.name)}",
        "commit": commit,
        "composition_digest": sha256_bytes(manifest_bytes),
        "pins": pins,
        "host_pin": host_pin,
    }


def resolve_host(host: Path, pinned: str) -> Path:
    """The Python package directory of the pinned Host state.

    The shared checkout is used only when it sits exactly at the pinned commit and is
    clean. Otherwise a throwaway worktree of the pinned commit carries the code and the
    shared checkout stays untouched.
    """
    head = git(host, "rev-parse", "HEAD")
    dirty = git(host, "status", "--porcelain")
    if head == pinned and not dirty:
        return host / "python"
    worktree = EVAL_WORK_ROOT / f"host-{pinned[:12]}"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    if not worktree.exists():
        git(host, "worktree", "add", "--detach", str(worktree), pinned)
    else:
        current = git(worktree, "rev-parse", "HEAD")
        if current != pinned:
            raise SystemExit(f"host worktree {worktree} sits at {current} and not at the pin")
    return worktree / "python"


def host_venv_python(host: Path, override: Path | None) -> Path:
    python = override if override is not None else host / ".venv" / "Scripts" / "python.exe"
    if not python.exists():
        raise SystemExit(f"host venv: no python at {python}")
    probe = subprocess.run(
        [str(python), "-c", "import phreak_core"],
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0:
        raise SystemExit(
            f"host venv: the python at {python} cannot import phreak_core: {probe.stderr.strip()}"
        )
    return python


LANE_BUILD_INVOCATION = ["cargo", "test", "--lib", "--locked", "--no-run"]
LANE_RUN_INVOCATION = ["cargo", "test", "--lib", "lane_fanout", "--", "--ignored", "--nocapture"]
LANE_REPOS = ("PhreakHost", "PhreakCore", "PhreakServices", "PhreakSpec")


def disk_free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def pin_for(pins: list[dict[str, str]], name: str) -> str:
    for pin in pins:
        if pin["repository"].endswith("/" + name) or pin["repository"] == name:
            return pin["commit"]
    raise SystemExit(f"lane exercise: the composition pins no {name}")


def lane_worktree(repo: Path, path: Path, pin: str) -> str:
    """One throwaway detached worktree of one sibling at its pin, or the existing one
    when it already sits at the pin. The shared checkout stays untouched."""
    if path.exists():
        head = git(path, "rev-parse", "HEAD")
        if head == pin:
            return "reused"
        git(repo, "worktree", "remove", "--force", str(path))
    git(repo, "worktree", "add", "--detach", str(path), pin)
    return "created"


def prepare_lane_ws(siblings: Path, pins: list[dict[str, str]]) -> dict[str, Any]:
    """The pinned sibling workspace of the lane exercise build.

    The Host native crate resolves its path dependencies through sibling folders, so the
    workspace lays the pinned worktrees out as siblings and the relative paths read the
    pinned states. The worktrees are throwaway states under the temp directory. No
    pinned tree is edited.
    """
    ws = LANE_WORK_ROOT / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    free = disk_free_bytes(ws)
    if free < LANE_DISK_FLOOR_BYTES:
        raise SystemExit(
            f"lane exercise: {free} bytes free is under the {LANE_DISK_FLOOR_BYTES} byte floor, "
            "clean the disk before the build"
        )
    worktrees: dict[str, Path] = {}
    states: dict[str, str] = {}
    for name in LANE_REPOS:
        pin = pin_for(pins, name)
        repo = siblings / name
        if not repo.exists():
            raise SystemExit(f"lane exercise: no sibling checkout of {name} at {repo}")
        path = ws / name
        states[name] = lane_worktree(repo, path, pin)
        worktrees[name] = path
    return {"ws": ws, "worktrees": worktrees, "states": states}


def python_dll_dir(python: Path) -> str:
    """The directory of the Python runtime DLL that the Host native test binary links.

    The binary asks Windows for python3.dll at load time. The directory of the venv
    python carries it, or the base prefix of the interpreter does. Without it the test
    binary exits with STATUS_DLL_NOT_FOUND before any test runs.
    """
    probe = subprocess.run(
        [str(python), "-c", "import sys; print(sys.base_prefix)"],
        capture_output=True,
        text=True,
    )
    candidates = [python.parent]
    if probe.returncode == 0 and probe.stdout.strip():
        candidates.append(Path(probe.stdout.strip()))
    for candidate in candidates:
        if any(candidate.glob("python3*.dll")):
            return str(candidate)
    return str(python.parent)


def build_lane_exercise(native_dir: Path, dll_dir: str) -> tuple[int, str]:
    env = dict(os.environ)
    env["CARGO_INCREMENTAL"] = "0"
    env["CARGO_PROFILE_DEV_DEBUG"] = "0"
    env["PATH"] = dll_dir + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        LANE_BUILD_INVOCATION,
        cwd=str(native_dir),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=LANE_BUILD_TIMEOUT_S,
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-4000:]


def suite_files() -> list[Path]:
    files = [path for path in (ROOT / "tasks").rglob("*.json") if path.name != "suite-lock.json"]
    files.append(TOOLS / "checkers.py")
    return sorted(files, key=lambda path: path.relative_to(ROOT).as_posix())


def freeze_suite() -> dict[str, Any]:
    """Hash the frozen suite and compare it against the lock. Creates the lock on first run."""
    files = {
        path.relative_to(ROOT).as_posix(): sha256_bytes(path.read_bytes())
        for path in suite_files()
    }
    digest = sha256_bytes(b"".join((ROOT / name).read_bytes() for name in sorted(files)))
    if LOCK_PATH.exists():
        lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        changed = [
            name
            for name, digest_now in files.items()
            if lock.get("files", {}).get(name) != digest_now
        ]
        missing = sorted(set(lock.get("files", {})) - set(files))
        if changed or missing:
            raise SystemExit(
                "suite freeze: the frozen bytes differ from tasks/suite-lock.json for "
                + ", ".join(changed + missing)
                + ". A suite change raises the version and relocks deliberately."
            )
        if lock.get("digest") != digest:
            raise SystemExit("suite freeze: the lock digest does not match its own files")
        return {"digest": digest, "files": files, "lock": lock}
    lock = {
        "format": "phreak.suite-lock/v1",
        "suite_id": SUITE_ID,
        "suite_version": SUITE_VERSION,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "digest": digest,
        "files": files,
    }
    LOCK_PATH.write_bytes(json.dumps(lock, indent=2, sort_keys=True).encode("utf-8") + b"\n")
    print(f"suite freeze: created {LOCK_PATH.relative_to(ROOT)} with digest {digest}")
    return {"digest": digest, "files": files, "lock": lock}


def load_tasks() -> dict[str, dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for path in sorted((ROOT / "tasks").rglob("*.json")):
        if path.name == "suite-lock.json":
            continue
        task = json.loads(path.read_text(encoding="utf-8"))
        tasks[task["id"].split(":", 1)[1]] = task
    return tasks


def median_int(values: list[int]) -> int | None:
    if not values:
        return None
    return int(statistics.median_low(values))


def majority_status(
    task: dict[str, Any], journals: list[Path], representative: str
) -> tuple[str, dict[str, str]]:
    """The verdict the record carries: the majority over the repeats, the
    representative repeat deciding a tie. One repeat keeps the representative
    verdict. The per repeat verdicts ride the result block, so a record names
    the base rate of the batch and not only the representative draw. The rule is
    provider agnostic and applies to every task the runner scores.
    """
    import checkers

    per_repeat: dict[str, str] = {}
    counts: dict[str, int] = {}
    for path in journals:
        journal = json.loads(path.read_text(encoding="utf-8"))
        verdict = checkers.check(task, journal)
        status_i = verdict["status"] if verdict is not None else "fail"
        per_repeat[path.name] = status_i
        counts[status_i] = counts.get(status_i, 0) + 1
    majority = None
    for status_i, count in counts.items():
        if count * 2 > len(journals) and (majority is None or count > counts[majority]):
            majority = status_i
    return (majority or representative), per_repeat


def run_repeats(
    python: Path,
    task_path: Path,
    stub_path: Path,
    out_dir: Path,
    host_python: Path,
    repeats: int,
    live: dict[str, Any] | None = None,
) -> tuple[list[Path], list[str]]:
    """One subprocess per repeat. Returns the journal paths and the failure notes."""
    journals: list[Path] = []
    notes: list[str] = []
    for number in range(1, repeats + 1):
        out = out_dir / f"repeat-{number}.journal.json"
        command = [
            str(python),
            str(TOOLS / "fixture_task.py"),
            "--task",
            str(task_path),
            "--out",
            str(out),
            "--repeat",
            str(number),
            "--host-python",
            str(host_python),
        ]
        env = dict(os.environ)
        if live is None:
            command += ["--stub", str(stub_path)]
            timeout = REPEAT_TIMEOUT_FIXTURE_S
        else:
            command += [
                "--live",
                "--bridge",
                str(live["bridge"]),
                "--live-endpoint",
                live["endpoint"],
                "--live-model",
                live["model"],
            ]
            env["PHREAK_BENCH_API_KEY"] = live["api_key"]
            timeout = REPEAT_TIMEOUT_LIVE_S
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(ROOT),
            timeout=timeout,
            env=env,
        )
        if proc.returncode != 0:
            note = out_dir / f"repeat-{number}.failed.txt"
            note.write_text(
                f"exit {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr[-4000:]}\n",
                encoding="utf-8",
            )
            notes.append(f"repeat {number} failed with exit {proc.returncode}, see {note.name}")
            continue
        journals.append(out)
    return journals, notes


def fold_journal(journal: dict[str, Any]) -> dict[str, Any] | None:
    """The fold of one journal: the friction fold of the Host over the session window plus
    the meter sums and the compaction count.

    The session window is the union of the windows of the chats of the journal, in feed
    order, because a session that a compaction folded continues in a continuation chat.
    For a journal of one chat the union is the window of that chat, exactly as before.
    """
    from phreak_host.dream import friction_of, session_window

    data = journal.get("journal") or {}
    feed = data.get("feed") or []
    chats = data.get("chats") or []
    if not feed or not chats:
        return None
    meter_rows: dict[str, list[dict[str, Any]]] = data.get("meter") or {}

    def meter(turn: str) -> str:
        return json.dumps(meter_rows.get(turn, []))

    seen: set[str] = set()
    window: list[dict[str, Any]] = []
    for chat in chats:
        for entry in session_window(feed, chat):
            entry_id = entry.get("id")
            if isinstance(entry_id, str) and entry_id in seen:
                continue
            if isinstance(entry_id, str):
                seen.add(entry_id)
            window.append(entry)
    friction = friction_of(window, meter)
    rows = [row for rows_ in meter_rows.values() for row in rows_]
    request_bytes = sum(
        row["request_bytes"] for row in rows if isinstance(row.get("request_bytes"), int)
    )
    reply_bytes = sum(
        row["reply_bytes"] for row in rows if isinstance(row.get("reply_bytes"), int)
    )
    token_rows = [
        row
        for row in rows
        if isinstance(row.get("tokens"), int)
        and not isinstance(row.get("tokens"), bool)
        and row["tokens"] > 0
    ]
    return {
        "friction": friction,
        "window_entries": len(window),
        "calls": {
            "count": len(rows),
            "request_bytes": request_bytes,
            "reply_bytes": reply_bytes,
            "token_reports": len(token_rows),
            "tokens_sum": sum(row["tokens"] for row in token_rows) if token_rows else None,
        },
        "compactions": len([entry for entry in feed if entry.get("type") == "chat.compaction"]),
    }


def zero_friction() -> dict[str, Any]:
    return {
        "refusals": {"count": 0},
        "consent_asks": {"count": 0, "repeats": 0},
        "errors": {"count": 0},
        "retries": {"count": 0},
        "failed_turns": {"count": 0},
    }


def empty_calls() -> dict[str, Any]:
    return {"count": 0, "request_bytes": 0, "reply_bytes": 0, "token_reports": 0, "tokens_sum": None}


def zero_context() -> dict[str, Any]:
    return {"turns": 0, "compactions": 0}


def with_code(count_block: dict[str, Any]) -> dict[str, Any]:
    out = {"count": count_block.get("count", 0)}
    if count_block.get("by_code"):
        out["by_code"] = count_block["by_code"]
    if count_block.get("by_tool"):
        out["by_tool"] = count_block["by_tool"]
    return out


def friction_block(friction: dict[str, Any]) -> dict[str, Any]:
    asks = friction.get("consent_asks", {})
    consent: dict[str, Any] = {
        "count": asks.get("count", 0),
        "repeats": asks.get("repeats", 0),
    }
    if asks.get("by_tool"):
        consent["by_tool"] = asks["by_tool"]
    return {
        "refusals": with_code(friction.get("refusals", {})),
        "consent_asks": consent,
        "errors": with_code(friction.get("errors", {})),
        "retries": with_code(friction.get("retries", {})),
        "failed_turns": with_code(friction.get("failed_turns", {})),
    }


def context_block(friction: dict[str, Any], compactions: int) -> dict[str, Any]:
    context = friction.get("context", {})
    out: dict[str, Any] = {
        "turns": context.get("turns", 0),
        "compactions": compactions,
    }
    for key in ("first_request_bytes", "last_request_bytes", "growth_bytes"):
        if context.get(key) is not None:
            out[key] = context[key]
    return out


def task_result(
    task: dict[str, Any],
    status: str,
    status_code: str | None,
    wall_clock_ms: int | None,
    calls: dict[str, Any],
    friction: dict[str, Any],
    context: dict[str, Any],
    journal_digest: str,
    feed_reference: str,
    feed_entries: int,
    artifacts: list[str],
    provisioning: dict[str, Any],
    variant: str = "fixture",
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "task_id": task["id"],
        "class": task["class"],
        "variant": variant,
        "held_out": bool(task.get("held_out", False)),
        "status": status,
        "calls": calls,
        "friction": friction,
        "context": context,
        "environment": {
            "node": socket.gethostname(),
            "executor": "fixture",
            "provisioning": provisioning,
        },
        "trajectory": {
            "journal_digest": journal_digest,
            "feed_reference": feed_reference,
            "artifacts": artifacts,
            **({"feed_entries": feed_entries} if feed_entries is not None else {}),
        },
    }
    if status_code is not None:
        result["status_code"] = status_code
    if wall_clock_ms is not None:
        result["wall_clock_ms"] = wall_clock_ms
    return result


def execute_task(
    task: dict[str, Any],
    slug: str,
    python: Path,
    host_python: Path,
    out_dir: Path,
    repeats: int,
    live: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One task batch: run the repeats, fold, score and shape the task result."""
    import checkers

    variant = "live" if live is not None else "fixture"
    task_path = next((ROOT / "tasks").rglob(f"{slug}.json"), None)
    stub_rel = STUBS.get(slug)
    if stub_rel is None or task_path is None:
        raise SystemExit(f"task {slug}: no frozen task file or no stub script registered")
    stub_path = ROOT / stub_rel
    out_dir.mkdir(parents=True, exist_ok=True)
    journals, notes = run_repeats(
        python, task_path, stub_path, out_dir, host_python, repeats, live=live
    )
    if not journals:
        notes_paths = sorted(out_dir.glob("repeat-*.failed.txt"))
        note_digest = sha256_bytes(b"".join(p.read_bytes() for p in notes_paths))
        print(f"task {slug}: withheld, {len(notes)} repeat(s) failed to execute")
        for note in notes:
            print(f"  {note}")
        return task_result(
            task,
            "withheld",
            "runner.harness_unavailable",
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            note_digest,
            "none (the runs never wrote a journal)",
            0,
            [p.name for p in notes_paths],
            {
                "verified": False,
                "status_code": "runner.harness_unavailable",
                "failures": ["environment.failed"],
            },
            variant=variant,
        )
    folded = []
    incomplete = None
    for path in journals:
        journal = json.loads(path.read_text(encoding="utf-8"))
        reason = checkers.journal_complete(task, journal)
        if reason is not None:
            incomplete = (path, journal, reason)
            break
        fold = fold_journal(journal)
        if fold is None:
            incomplete = (path, journal, "runner.feed_empty")
            break
        folded.append((path, journal, fold))
    if incomplete is not None:
        path, journal, reason = incomplete
        print(f"task {slug}: withheld, the journal of {path.name} is incomplete: {reason}")
        verified = journal.get("provisioning", {}).get("verified") is True
        provisioning: dict[str, Any] = {"verified": verified}
        if not verified:
            provisioning["status_code"] = "environment.failed"
            provisioning["failures"] = ["environment.failed"]
        return task_result(
            task,
            "withheld",
            reason,
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            sha256_bytes(path.read_bytes()),
            f"{path.name} (withheld before scoring)",
            len((journal.get("journal") or {}).get("feed") or []),
            [path.name],
            provisioning,
            variant=variant,
        )
    walls = [
        item[2]["friction"]["wall_clock_ms"]
        for item in folded
        if item[2]["friction"]["wall_clock_ms"] is not None
    ]
    wall = median_int(walls)
    # The representative repeat carries the fold blocks. The fixture stub is
    # deterministic, so the counts repeat; the median wall clock stands for the batch.
    representative = folded[walls.index(min(walls))] if walls else folded[0]
    path_r, journal_r, fold_r = representative
    calls_list = [item[2]["calls"] for item in folded]
    has_tokens = any(item["tokens_sum"] is not None for item in calls_list)
    calls = {
        "count": median_int([item["count"] for item in calls_list]) or 0,
        "request_bytes": median_int([item["request_bytes"] for item in calls_list]) or 0,
        "reply_bytes": median_int([item["reply_bytes"] for item in calls_list]) or 0,
        "token_reports": median_int([item["token_reports"] for item in calls_list]) or 0,
        "tokens_sum": median_int([item["tokens_sum"] for item in calls_list if item["tokens_sum"] is not None])
        if has_tokens
        else None,
    }
    verdict = checkers.check(task, journal_r)
    status = verdict["status"] if verdict is not None else "fail"
    status, per_repeat = majority_status(task, journals, status)
    journal_digest = sha256_bytes(b"".join(p.read_bytes() for p in journals))
    chat = (journal_r.get("journal") or {}).get("chats", ["?"])[0]
    result = task_result(
        task,
        status,
        None,
        wall,
        calls,
        friction_block(fold_r["friction"]),
        context_block(fold_r["friction"], fold_r["compactions"]),
        journal_digest,
        f"{out_dir.relative_to(ROOT).as_posix()}/repeat-*.journal.json, feed of chat {chat}",
        fold_r["window_entries"],
        [p.name for p in journals],
        {"verified": True},
        variant=variant,
    )
    result["repeat_verdicts"] = per_repeat
    result["verdict_rule"] = "majority of repeats, the representative repeat decides a tie"
    result.update(
        folds.quality_blocks(task, journal_r, verdict=verdict, calls=calls)
    )
    if verdict is not None:
        passed_rules = [rule for rule in verdict["assertions"] if rule["pass"]]
        spread = ", ".join(f"{name[: -len('.journal.json')]} {s}" for name, s in per_repeat.items())
        print(
            f"task {slug}: {status} (majority of repeats) in {variant} mode over {len(journals)} repeat(s)"
            f" [{spread}], representative {len(passed_rules)}/{len(verdict['assertions'])} assertions,"
            f" wall {wall} ms, request bytes {calls['request_bytes']}"
        )
    else:
        print(f"task {slug}: no checker implements the scoring member, recorded as fail")
    return result


def run_lane_repeats(
    ws_host: Path,
    task: dict[str, Any],
    out_dir: Path,
    repeats: int,
    preflight: list[dict[str, Any]],
    dll_dir: str,
) -> tuple[list[Path], list[str], list[int]]:
    """One exercise subprocess per repeat. Returns the journal paths, the failure notes
    and the exit codes."""
    native_dir = ws_host / "native"
    env = dict(os.environ)
    env["CARGO_INCREMENTAL"] = "0"
    env["CARGO_PROFILE_DEV_DEBUG"] = "0"
    env["PATH"] = dll_dir + os.pathsep + env.get("PATH", "")
    journals: list[Path] = []
    notes: list[str] = []
    exits: list[int] = []
    for number in range(1, repeats + 1):
        report_path = out_dir / f"repeat-{number}.report.json"
        env["PHREAK_LANE_REPO"] = str(ws_host)
        env["PHREAK_LANE_REPORT"] = str(report_path)
        started = int(time.time() * 1000)
        try:
            proc = subprocess.run(
                LANE_RUN_INVOCATION,
                cwd=str(native_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=LANE_EXERCISE_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            exits.append(-1)
            note = out_dir / f"repeat-{number}.failed.txt"
            note.write_text(f"the exercise repeat {number} passed the timeout\n", encoding="utf-8")
            notes.append(f"repeat {number} timed out, see {note.name}")
            continue
        ended = int(time.time() * 1000)
        exits.append(proc.returncode)
        if proc.returncode != 0 or not report_path.exists():
            note = out_dir / f"repeat-{number}.failed.txt"
            note.write_text(
                f"exit {proc.returncode}\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}\n",
                encoding="utf-8",
            )
            notes.append(f"repeat {number} failed with exit {proc.returncode}, see {note.name}")
            continue
        report = json.loads(report_path.read_text(encoding="utf-8"))
        journal = {
            "v": 1,
            "task": task["id"],
            "canary": task["canary"],
            "mode": "fixture",
            "kind": "lane_exercise",
            "repeat": number,
            "build": {
                "invocation": " ".join(LANE_BUILD_INVOCATION),
                "locked": True,
                "note": "the plain test build of the pinned Host native crate, with the pinned sibling worktrees as the path dependencies",
            },
            "exercise": {"invocation": " ".join(LANE_RUN_INVOCATION), "report": report_path.name},
            "provisioning": {"verified": True, "checks": preflight},
            "exit_code": proc.returncode,
            "started_ms": started,
            "ended_ms": ended,
            "report": report,
        }
        journal_path = out_dir / f"repeat-{number}.journal.json"
        journal_path.write_bytes(json.dumps(journal, indent=2, sort_keys=True).encode("utf-8") + b"\n")
        journals.append(journal_path)
    return journals, notes, exits


def lane_blocks(report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The calls, friction and lanes blocks of one exercise report.

    The exercise counts the lane tool executions and their collisions, not provider
    meter rows: the byte counts stay zero and the limit block of the record states the
    gap. The friction refusals are the refused outcomes the report lists.
    """
    rework = report.get("rework") if isinstance(report.get("rework"), dict) else {}
    refusals = rework.get("refusals") if isinstance(rework.get("refusals"), list) else []
    by_code: dict[str, int] = {}
    for entry in refusals:
        if isinstance(entry, dict) and isinstance(entry.get("code"), str):
            by_code[entry["code"]] = by_code.get(entry["code"], 0) + 1
    calls = {
        "count": rework.get("executions_total", 0),
        "request_bytes": 0,
        "reply_bytes": 0,
        "token_reports": 0,
        "tokens_sum": None,
    }
    friction = {
        "refusals": {"count": len(refusals), "by_code": by_code} if by_code else {"count": len(refusals)},
        "consent_asks": {"count": 0, "repeats": 0},
        "errors": {"count": 0},
        "retries": {"count": 0},
        "failed_turns": {"count": 0},
    }
    suite_pair = (
        report.get("shared_suite_pair")
        if isinstance(report.get("shared_suite_pair"), dict)
        else {}
    )
    floor = report.get("disk_floor") if isinstance(report.get("disk_floor"), dict) else {}
    baseline = report.get("baseline") if isinstance(report.get("baseline"), dict) else {}
    waves: list[int] = []
    for phase in ("shared_path_pair", "shared_suite_pair"):
        block = report.get(phase)
        if isinstance(block, dict) and isinstance(block.get("waves"), list):
            waves.extend(w for w in block["waves"] if isinstance(w, int))
    lanes = {
        "lanes": len(rework.get("executions") or {}),
        "waves_max": max(waves) if waves else 0,
        "queued": (suite_pair.get("queued", 0) or 0) + (floor.get("queued", 0) or 0),
        "reserved": by_code.get("lane.reserved", 0),
        "disk_floor": by_code.get("lane.disk_floor", 0),
        "collisions": rework.get("collisions", 0),
        "serial_baseline_wall_ms": baseline.get("wall_ms"),
    }
    return calls, friction, lanes


def execute_lane_task(
    task: dict[str, Any],
    slug: str,
    siblings: Path,
    pins: list[dict[str, str]],
    out_dir: Path,
    repeats: int,
    args_host_python: Path,
) -> dict[str, Any]:
    """One lane exercise batch: prepare the pinned workspace, build once, run the
    repeats, fold the report and score the task."""
    import checkers

    out_dir.mkdir(parents=True, exist_ok=True)
    prepared = prepare_lane_ws(siblings, pins)
    ws_host = prepared["worktrees"]["PhreakHost"]
    host_pin = pin_for(pins, "PhreakHost")
    leftover = [
        path.name
        for path in ws_host.parent.glob(ws_host.name + "-lane-*")
        if path.is_dir()
    ]
    preflight = [
        {"check": f"the {name} worktree sits at the composition pin", "pass": True}
        for name in LANE_REPOS
    ]
    preflight.append({"check": "no leftover lane tree of an earlier run stands", "pass": not leftover})
    free = disk_free_bytes(ws_host)
    preflight.append({"check": "the drive holds more free bytes than the floor", "pass": free >= LANE_DISK_FLOOR_BYTES})
    if not all(check["pass"] for check in preflight):
        reason = "environment.failed"
        print(f"task {slug}: withheld, the preflight verification failed")
        return task_result(
            task,
            "withheld",
            reason,
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            sha256_bytes(json.dumps(preflight, sort_keys=True).encode("utf-8")),
            "none (the preflight verification failed)",
            0,
            [],
            {"verified": False, "status_code": "environment.failed", "failures": ["environment.failed"]},
        )
    code, tail = build_lane_exercise(ws_host / "native", python_dll_dir(args_host_python))
    if code != 0:
        note = out_dir / "build.failed.txt"
        note.write_text(f"exit {code}\n{tail}\n", encoding="utf-8")
        print(f"task {slug}: withheld, the pinned build failed with exit {code}, see {note.name}")
        return task_result(
            task,
            "withheld",
            "runner.build_failed",
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            sha256_bytes(note.read_bytes()),
            f"{note.name} (withheld before execution)",
            0,
            [note.name],
            {"verified": False, "status_code": "environment.failed", "failures": ["environment.failed"]},
        )
    journals, notes, exits = run_lane_repeats(
        ws_host, task, out_dir, repeats, preflight, python_dll_dir(args_host_python)
    )
    if not journals:
        notes_paths = sorted(out_dir.glob("repeat-*.failed.txt"))
        note_digest = sha256_bytes(b"".join(p.read_bytes() for p in notes_paths))
        print(f"task {slug}: withheld, {len(notes)} repeat(s) failed to execute")
        for note in notes:
            print(f"  {note}")
        return task_result(
            task,
            "withheld",
            "runner.exercise_failed",
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            note_digest,
            "none (the exercise repeats never wrote a report)",
            0,
            [p.name for p in notes_paths],
            {"verified": True},
        )
    folded = []
    for path in journals:
        journal = json.loads(path.read_text(encoding="utf-8"))
        reason = checkers.journal_complete(task, journal)
        if reason is not None:
            print(f"task {slug}: withheld, the journal of {path.name} is incomplete: {reason}")
            return task_result(
                task,
                "withheld",
                reason,
                None,
                empty_calls(),
                zero_friction(),
                zero_context(),
                sha256_bytes(path.read_bytes()),
                f"{path.name} (withheld before scoring)",
                0,
                [path.name],
                {"verified": True},
            )
        folded.append((path, journal))
    representative = folded[exits.index(0)] if 0 in exits else folded[0]
    path_r, journal_r = representative
    report_r = journal_r["report"]
    calls_list = [lane_blocks(j["report"])[0] for _, j in folded]
    calls = {
        "count": median_int([item["count"] for item in calls_list]) or 0,
        "request_bytes": 0,
        "reply_bytes": 0,
        "token_reports": 0,
        "tokens_sum": None,
    }
    walls = []
    for _, journal in folded:
        fanout = journal["report"].get("fanout") or {}
        if isinstance(fanout.get("wall_ms"), int):
            walls.append(fanout["wall_ms"])
    wall = median_int(walls)
    _, friction, lanes = lane_blocks(report_r)
    verdict = checkers.check(task, journal_r)
    status = verdict["status"] if verdict is not None else "fail"
    journal_digest = sha256_bytes(b"".join(p.read_bytes() for p in journals))
    result = task_result(
        task,
        status,
        None,
        wall,
        calls,
        friction,
        zero_context(),
        journal_digest,
        f"{out_dir.relative_to(ROOT).as_posix()}/repeat-*.journal.json, report of repeat {journal_r['repeat']}",
        None,
        [p.name for p in journals] + [f"repeat-{journal_r['repeat']}.report.json"],
        {"verified": True},
    )
    result["lanes"] = lanes
    result.update(
        folds.quality_blocks(
            task,
            journal_r,
            verdict=verdict,
            calls=calls,
            fanout_wall_ms=wall,
            serial_baseline_ms=lanes["serial_baseline_wall_ms"],
        )
    )
    if verdict is not None:
        passed_rules = [rule for rule in verdict["assertions"] if rule["pass"]]
        print(
            f"task {slug}: {status} over {len(journals)} repeat(s), "
            f"{len(passed_rules)}/{len(verdict['assertions'])} assertions pass, "
            f"fanout wall {wall} ms, baseline {lanes['serial_baseline_wall_ms']} ms"
        )
    else:
        print(f"task {slug}: no checker implements the scoring member, recorded as fail")
    return result


def orchestrator_models(base: str, key: str) -> dict[str, Any]:
    """The provider model list through the orchestrator discovery. The key rides memory only."""
    sys.path.insert(0, str(ROOT / "swarms"))
    import orchestrator

    return orchestrator.discover_models(base, key)


def orchestrator_probe(live_config: dict[str, Any], base: str, key: str) -> dict[str, Any]:
    """The request size probe of the provider path, once per run."""
    sys.path.insert(0, str(ROOT / "swarms"))
    import swarm_lib as swarmlib
    import orchestrator

    held = swarmlib.BRIDGE_PATH
    if live_config.get("bridge") is not None:
        swarmlib.BRIDGE_PATH = Path(live_config["bridge"])
    try:
        client = swarmlib.BridgeClient(base, key, model=live_config["model"])
        return orchestrator.probe_request_size(client)
    finally:
        swarmlib.BRIDGE_PATH = held


def execute_swarm_task(
    task: dict[str, Any],
    slug: str,
    out_dir: Path,
    repeats: int,
    live_config: dict[str, Any] | None,
    discovery: dict[str, Any],
) -> dict[str, Any]:
    """One swarm task batch: run the repeats through the orchestrator, fold and score.

    The orchestrator runs in process. The fixture variant answers through the frozen
    stub script and needs no provider. The live variant answers through the bridge and
    shares one provider discovery across the whole run, so one probe serves every task.
    """
    import checkers

    sys.path.insert(0, str(ROOT / "swarms"))
    import orchestrator

    out_dir.mkdir(parents=True, exist_ok=True)
    stub_rel = STUBS.get(slug)
    stub_answers: dict[str, Any] = {}
    if stub_rel is not None:
        stub = json.loads((ROOT / stub_rel).read_text(encoding="utf-8"))
        stub_answers = stub.get("answers") or {}
    journals: list[Path] = []
    notes: list[str] = []
    for number in range(1, repeats + 1):
        try:
            journal = orchestrator.run_swarm_once(
                task, out_dir, number, live_config, discovery or None, stub_answers
            )
        except Exception as error:  # noqa: BLE001 - the repeat failure is recorded, not raised
            note = out_dir / f"repeat-{number}.failed.txt"
            note.write_text(f"{type(error).__name__}: {error}\n", encoding="utf-8")
            notes.append(f"repeat {number} failed, see {note.name}")
            continue
        path = out_dir / f"repeat-{number}.journal.json"
        path.write_bytes(json.dumps(journal, indent=2, sort_keys=True).encode("utf-8") + b"\n")
        journals.append(path)
    if not journals:
        notes_paths = sorted(out_dir.glob("repeat-*.failed.txt"))
        note_digest = sha256_bytes(b"".join(p.read_bytes() for p in notes_paths))
        print(f"task {slug}: withheld, every swarm repeat failed")
        return task_result(
            task,
            "withheld",
            "runner.swarm_failed",
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            note_digest,
            "none (the swarm repeats never wrote a journal)",
            0,
            [p.name for p in notes_paths],
            {"verified": True},
            variant="live" if live_config is not None else "fixture",
        )
    journal_r = json.loads(journals[0].read_text(encoding="utf-8"))
    reason = checkers.journal_complete(task, journal_r)
    if reason is not None:
        print(f"task {slug}: withheld, the journal is incomplete: {reason}")
        return task_result(
            task,
            "withheld",
            reason,
            None,
            empty_calls(),
            zero_friction(),
            zero_context(),
            sha256_bytes(journals[0].read_bytes()),
            f"{journals[0].name} (withheld before scoring)",
            0,
            [journals[0].name],
            {"verified": journal_r.get("provisioning", {}).get("verified") is True},
            variant="live" if live_config is not None else "fixture",
        )
    rows = journal_r.get("ledger_rows") or []
    sized = [
        row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("request_bytes"), int)
    ]
    token_rows = [
        row.get("tokens")
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("tokens"), int)
    ]
    calls = {
        "count": len(rows),
        "request_bytes": sum(row["request_bytes"] for row in sized),
        "reply_bytes": sum(
            row.get("reply_bytes")
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("reply_bytes"), int)
        ),
        "token_reports": len(token_rows),
        "tokens_sum": sum(token_rows) if token_rows else None,
    }
    wall = journal_r["ended_ms"] - journal_r["started_ms"]
    verdict = checkers.check(task, journal_r)
    status = verdict["status"] if verdict is not None else "fail"
    status, per_repeat = majority_status(task, journals, status)
    journal_digest = sha256_bytes(b"".join(p.read_bytes() for p in journals))
    plan = journal_r.get("plan") or {}
    proposal = journal_r.get("proposal") or {}
    admission = journal_r.get("admission") or {}
    result = task_result(
        task,
        status,
        None,
        wall,
        calls,
        zero_friction(),
        zero_context(),
        journal_digest,
        f"{out_dir.relative_to(ROOT).as_posix()}/repeat-*.journal.json, swarm fold of repeat {journal_r['repeat']}",
        None,
        [p.name for p in journals],
        {"verified": journal_r.get("provisioning", {}).get("verified") is True},
        variant="live" if live_config is not None else "fixture",
    )
    result["repeat_verdicts"] = per_repeat
    result["verdict_rule"] = "majority of repeats, the representative repeat decides a tie"
    # The record carries the deterministic facts of the orchestration only. The plan
    # document and the proposal attempts hold model text, so they stay in the journal
    # file, which the prose gate reads as verbatim run evidence.
    facets = plan.get("facets") or []
    result["orchestration"] = {
        "strategy": plan.get("strategy"),
        "fallback": bool(proposal.get("fallback")),
        "plan_summary": {
            "facet_count": len(facets),
            "budget_per_facet": plan.get("budget_per_facet"),
            "budget_total": plan.get("budget_total"),
        },
        "validator_refusals": proposal.get("refusals") or [],
        "validator_details": proposal.get("refusal_details") or [],
        "admission_refusals": admission.get("refusals") or [],
        "resource_view": journal_r.get("resource_view") or {},
    }
    result.update(folds.quality_blocks(task, journal_r, verdict=verdict, calls=calls))
    if verdict is not None:
        passed_rules = [rule for rule in verdict["assertions"] if rule["pass"]]
        spread = ", ".join(f"{name[: -len('.journal.json')]} {s}" for name, s in per_repeat.items())
        print(
            f"task {slug}: {status} (majority of repeats) over {len(journals)} repeat(s) [{spread}],"
            f" strategy {plan.get('strategy')},"
            f" representative {len(passed_rules)}/{len(verdict['assertions'])} assertions,"
            f" tokens {calls['tokens_sum']}"
        )
    else:
        print(f"task {slug}: no checker implements the scoring member, recorded as fail")
    return result


def mint_run_dir(selected: list[str], mode: str = "fixture") -> tuple[str, str, Path]:
    """Mint the run id and create the record directory. A run id is minted once."""
    slugs = "-".join(selected) if len(selected) == 1 else "suite"
    stamp = time.strftime("%Y%m%d-%H%M", time.gmtime())
    run_slug = f"{mode}-{stamp}-{slugs}"
    run_id = f"phreak.eval:{run_slug}"
    out_dir = RECORDS_DIR / run_slug
    if out_dir.exists():
        raise SystemExit(f"record: {out_dir} exists, a run id is minted once")
    out_dir.mkdir(parents=True)
    return run_id, run_slug, out_dir


def build_record(
    run_id: str,
    composition: dict[str, Any],
    suite: dict[str, Any],
    tasks_all: dict[str, dict[str, Any]],
    results: list[dict[str, Any]],
    v2: tuple[dict, dict],
    mode: str = "fixture",
    model_id: str | None = None,
    provider_host: str | None = None,
) -> dict[str, Any]:
    stub_slug = results[0]["task_id"].split(":", 1)[1] if len(results) == 1 else None
    stub_rel = STUBS.get(stub_slug) if stub_slug else None
    if mode == "live":
        model: dict[str, Any] = {
            "mode": "live",
            "provider": provider_host,
            "id": model_id or "live-model",
            "version": None,
            "temperature": None,
            "max_tokens": None,
        }
    else:
        model = {
            "mode": "fixture",
            "provider": None,
            "id": "fixture-suite",
            "version": None,
            "temperature": None,
            "max_tokens": None,
        }
        if stub_rel:
            stub = json.loads((ROOT / stub_rel).read_text(encoding="utf-8"))
            model["id"] = stub.get("model", "fixture-suite")
            model["stub_digest"] = sha256_bytes((ROOT / stub_rel).read_bytes())
    scored = [r for r in results if r["status"] != "withheld"]
    tokens_present = any(r["calls"]["tokens_sum"] is not None for r in scored)
    totals_calls = {
        "count": sum(r["calls"]["count"] for r in scored),
        "request_bytes": sum(r["calls"]["request_bytes"] for r in scored),
        "reply_bytes": sum(r["calls"]["reply_bytes"] for r in scored),
        "tokens_sum": (
            sum(r["calls"]["tokens_sum"] for r in scored if r["calls"]["tokens_sum"] is not None)
            if tokens_present
            else None
        ),
    }
    walls = [r["wall_clock_ms"] for r in scored if r["wall_clock_ms"] is not None]
    if mode == "live":
        limits = [
            "The harness model client sends no sampling parameters, so the run set no temperature and no max tokens and the provider defaults applied.",
            "The meter of a live run counts the canonical bytes of the port request and of the port response, so the byte counts of a live run and of a fixture run differ in kind and never compare.",
            "A provider response without a usable token report leaves the token count of its call empty.",
            "The live repeats ran three per task and the calls block of a task carries the medians over its repeats. The verdict of a task is the majority verdict over its repeats and the representative repeat decides a tie. The per repeat verdicts ride the result block.",
            "The fixture tools ran in process. The executor.local_unavailable refusal covers confined local execution of arbitrary tools and does not apply to the in-process fixture tools.",
            "The runner drove the pinned Host package in subprocesses.",
        ]
    else:
        limits = [
            "The stub model reports no token usage, so the token counts of this run stay empty.",
            "The lane exercise counts lane tool executions and not provider meter rows: the byte counts of the lane task stay zero and the report carries the execution and token estimate counts.",
            "The runner drove the pinned Host package in subprocesses. The lane exercise built the pinned Host native test binary from throwaway pinned sibling worktrees.",
        ]
    record = {
        "format": "phreak.eval-run/v2",
        "run_id": run_id,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "harness": {
            "composition": {
                "repository": composition["repository"],
                "commit": composition["commit"],
            },
            "composition_digest": composition["composition_digest"],
            "pins": composition["pins"],
        },
        "suite": {
            "id": SUITE_ID,
            "version": SUITE_VERSION,
            "digest": suite["digest"],
            "task_count": len(tasks_all),
            "held_out_count": len([t for t in tasks_all.values() if t.get("held_out") is True]),
        },
        "model": model,
        "node": {
            "platform": "windows",
            "executor": "fixture",
            "limits": ["executor.local_unavailable"],
        },
        "results": results,
        "totals": {
            "tasks": len(results),
            "passed": len([r for r in results if r["status"] == "pass"]),
            "failed": len([r for r in results if r["status"] == "fail"]),
            "refused": len([r for r in results if r["status"] == "refused"]),
            "withheld": len([r for r in results if r["status"] == "withheld"]),
            "held_out": len(
                [
                    r
                    for r in results
                    if r.get("held_out") is True and r["status"] != "withheld"
                ]
            ),
            "calls": totals_calls,
            "wall_clock_ms": sum(walls) if walls else None,
            "refusals": sum(r["friction"]["refusals"]["count"] for r in scored),
            "errors": sum(r["friction"]["errors"]["count"] for r in scored),
        },
        "limits": limits,
    }
    findings = validate_instance(record, v2[0], v2[1], "record")
    if findings:
        for finding in findings:
            print(f"record: {finding}")
        raise SystemExit("record: the record does not validate against schema/metrics.v2.json")
    return record


def update_state(record: dict[str, Any], out_dir: Path, pending: list[dict[str, str]]) -> None:
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    state["suite"]["suite_digest"] = record["suite"]["digest"]
    state["suite"]["digest_note"] = "The runner froze the suite and computed the digest."
    state["runner"] = {
        "status": "fixture_runner",
        "note": "The fixture runner tools/run_eval.py executes the fixture tasks against the pinned Host package and emits phreak.eval-run/v2 records. The live mode and the full batch wait for the harness lanes.",
    }
    results = record["results"]
    state["eval_run"] = {
        "record_schema": "phreak.eval-run/v2",
        "records": [
            {
                "run_id": record["run_id"],
                "path": f"{out_dir.relative_to(ROOT).as_posix()}/record.json",
                "date": record["created_utc"][:10],
                "suite_digest": record["suite"]["digest"],
                "tasks": record["totals"]["tasks"],
                "passed": record["totals"]["passed"],
                "withheld": record["totals"]["withheld"],
                "wall_clock_ms": record["totals"]["wall_clock_ms"],
                "request_bytes": record["totals"]["calls"]["request_bytes"],
                "results": [
                    {
                        "task": r["task_id"].split(":", 1)[1],
                        "status": r["status"],
                        "wall_clock_ms": r.get("wall_clock_ms"),
                        "request_bytes": r["calls"]["request_bytes"],
                    }
                    for r in results
                ],
            }
        ],
        "tasks_run": [r["task_id"] for r in results if r["status"] == "pass"],
        "tasks_pending": pending,
        "note": "Fixture mode only. The numbers come from the journals the fixture runs wrote.",
    }
    for stage in state["roadmap"]:
        if stage["stage"] == "Runner":
            stage["progress"] = 60
            stage["status"] = "staged"
            stage["note"] = "The fixture runner executes one task batch end to end. The live mode, the remaining scenarios and the comparison table wait."
        if stage["stage"] == "First eval-run":
            stage["progress"] = 30
            stage["status"] = "staged"
            stage["note"] = "The first fixture record landed for one simple task. The full 7 task run waits for the harness lanes and the final pins train."
    state["notes"] = [
        "The first eval-run record holds one fixture task. Six tasks wait for the harness lanes.",
        "The charts show readiness, coverage and the landed fixture record. They show no live model score.",
        "Each component commit names the main commit where the capability landed.",
    ]
    STATE_PATH.write_bytes(json.dumps(state, indent=2, sort_keys=False).encode("utf-8") + b"\n")
    print(f"state updated: {STATE_PATH.relative_to(ROOT)}")


def update_state(record: dict[str, Any], out_dir: Path, pending: list[dict[str, str]], pins: list[dict[str, str]]) -> None:
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    state["suite"]["suite_digest"] = record["suite"]["digest"]
    state["suite"]["digest_note"] = "The runner froze the suite and computed the digest."
    mode = record["model"]["mode"]
    if mode == "live":
        state["runner"] = {
            "status": "runner",
            "note": "The runner executes the suite in the fixture mode and in the live mode. The live mode binds the harness model client, the pinned phreak-model-http HttpModel, through a bridge subprocess and reads the provider configuration from the workspace env file that stays outside this repository.",
        }
    else:
        state["runner"] = {
            "status": "fixture_runner",
            "note": "The fixture runner tools/run_eval.py executes the full seven task suite against the pinned Host package and emits phreak.eval-run/v2 records. The lane exercise builds the pinned Host native test binary from throwaway pinned sibling worktrees. The live mode waits for a recorded live run.",
        }
    short = {
        pin["repository"].rsplit("/", 1)[-1]: pin["commit"][:7]
        for pin in pins
    }
    for component in state.get("components", []):
        for landed in component.get("landed", []):
            name = landed["repository"]
            if name in short:
                landed["commit"] = short[name]
    results = record["results"]
    prior = state.get("eval_run", {}).get("records", [])
    prior.append(
        {
            "run_id": record["run_id"],
            "path": f"{out_dir.relative_to(ROOT).as_posix()}/record.json",
            "date": record["created_utc"][:10],
            "mode": mode,
            "model": record["model"]["id"],
            "provider": record["model"].get("provider"),
            "suite_digest": record["suite"]["digest"],
            "tasks": record["totals"]["tasks"],
            "passed": record["totals"]["passed"],
            "withheld": record["totals"]["withheld"],
            "held_out": record["totals"].get("held_out", 0),
            "wall_clock_ms": record["totals"]["wall_clock_ms"],
            "request_bytes": record["totals"]["calls"]["request_bytes"],
            "results": [
                {
                    "task": r["task_id"].split(":", 1)[1],
                    "status": r["status"],
                    "wall_clock_ms": r.get("wall_clock_ms"),
                    "request_bytes": r["calls"]["request_bytes"],
                }
                for r in results
            ],
            "efficiency": {
                r["task_id"].split(":", 1)[1]: {
                    "tokens_per_outcome": (r.get("efficiency") or {}).get("tokens_per_outcome"),
                    "duplicate_request_ratio": (r.get("efficiency") or {}).get("duplicate_request_ratio"),
                    "coordination_overhead_ratio": (r.get("delegation_quality") or {}).get(
                        "coordination_overhead_ratio"
                    ),
                    "decision": (r.get("delegation_quality") or {}).get("decision"),
                }
                for r in results
                if r.get("efficiency") is not None or r.get("delegation_quality") is not None
            }
            or None,
        }
    )
    if mode == "live":
        eval_note = (
            "The latest record ran in the live mode against the provider named in its model block. "
            "The fixture records and the live records stay separate and never compare."
        )
    else:
        eval_note = (
            "Fixture mode. The numbers come from the journals the fixture runs wrote and from the report the lane exercise wrote. The held out tasks scored in this recorded evaluation."
        )
    state["eval_run"] = {
        "record_schema": "phreak.eval-run/v2",
        "records": prior,
        "tasks_run": [r["task_id"] for r in results if r["status"] != "withheld"],
        "tasks_pending": pending,
        "note": eval_note,
    }
    scored_held_out = record["totals"].get("held_out", 0)
    for stage in state["roadmap"]:
        if stage["stage"] == "Runner":
            if mode == "live":
                stage["progress"] = 95
                stage["status"] = "staged"
                stage["note"] = "The runner executes the suite in the fixture mode and in the live mode. The comparison table and the delta tool wait."
            else:
                stage["progress"] = 90
                stage["status"] = "staged"
                stage["note"] = "The fixture runner executes the full seven task suite end to end, the lane exercise included. The live mode and the comparison table wait."
        if stage["stage"] == "First eval-run":
            stage["progress"] = 100
            stage["status"] = "complete"
            stage["note"] = (
                f"The full seven task suite ran as one recorded evaluation at composition "
                f"{record['harness']['composition']['commit'][:7]}. The two held out tasks scored there."
                if scored_held_out
                else stage["note"]
            )
    if mode == "live":
        state["notes"] = [
            "The latest eval-run record ran in the live mode through the harness model client.",
            "The charts show readiness, coverage and the landed records. The live record and the fixture records stay separate.",
            "Each component commit names the main commit where the capability landed.",
        ]
    else:
        state["notes"] = [
            "The latest eval-run record holds the full seven task suite as one recorded evaluation.",
            "The charts show readiness, coverage and the landed fixture record. They show no live model score.",
            "Each component commit names the main commit where the capability landed.",
        ]
    STATE_PATH.write_bytes(json.dumps(state, indent=2, sort_keys=False).encode("utf-8") + b"\n")
    print(f"state updated: {STATE_PATH.relative_to(ROOT)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--composition", type=Path, default=DEFAULT_COMPOSITION)
    parser.add_argument("--siblings", type=Path, default=None)
    parser.add_argument("--host", type=Path, default=DEFAULT_HOST)
    parser.add_argument("--host-venv", type=Path, default=None)
    parser.add_argument("--task", action="append", default=None, help="the task slug to run, repeatable")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--mode", choices=["fixture", "live"], default="fixture")
    parser.add_argument("--model", default=None, help="the model name at the provider, live mode")
    parser.add_argument(
        "--bridge", type=Path, default=None, help="the bridge binary of the harness model client, live mode"
    )
    parser.add_argument("--relock", action="store_true", help="rewrite the suite lock deliberately")
    parser.add_argument("--update-state", action="store_true", help="update the README chart state file")
    parser.add_argument(
        "--include-held-out",
        action="store_true",
        help="mark this run a recorded evaluation and execute the held out tasks with the rest of the suite",
    )
    args = parser.parse_args()
    if args.repeats < 1:
        raise SystemExit("--repeats must be at least 1")
    live_config: dict[str, Any] | None = None
    provider_host = None
    if args.mode == "live":
        if not args.model or args.bridge is None:
            raise SystemExit("live mode needs --model and --bridge")
        base, key = read_provider_env(PROVIDER_ENV_PATH)
        provider_host = urlparse(base).hostname or "unknown"
        live_config = {
            "endpoint": base + "/chat/completions",
            "model": args.model,
            "api_key": key,
            "bridge": args.bridge,
        }
        print(f"live mode: provider host {provider_host}, model {args.model}")
    if args.relock:
        if LOCK_PATH.exists():
            LOCK_PATH.unlink()
        print("suite freeze: the lock removed, the next freeze rewrites it deliberately")

    siblings = args.siblings if args.siblings is not None else args.host.parent
    print(f"composition: {args.composition}")
    composition = resolve_composition(args.composition, siblings)
    print(f"composition commit {composition['commit']}, {len(composition['pins'])} pins verified")

    host_python = resolve_host(args.host, composition["host_pin"])
    print(f"host package: {host_python}")
    python = host_venv_python(args.host, args.host_venv)

    suite = freeze_suite()
    tasks_all = load_tasks()
    held_out = sorted(slug for slug, task in tasks_all.items() if task.get("held_out") is True)

    selected = args.task
    if selected is None:
        selected = sorted(
            slug
            for slug, task in tasks_all.items()
            if task.get("variants", {}).get("fixture") is True
            and (slug in STUBS or slug in LANE_TASKS or slug in SWARM_TASKS)
            and (args.include_held_out or task.get("held_out") is not True)
        )
    if not selected:
        raise SystemExit("task: no task selected and no fixture scenario registered yet")
    unknown = [slug for slug in selected if slug not in tasks_all]
    if unknown:
        raise SystemExit(f"task: unknown slug(s) {', '.join(unknown)}")
    skipped = [slug for slug in selected if tasks_all[slug].get("held_out") is True]
    if skipped and not args.include_held_out:
        raise SystemExit(
            f"task: {', '.join(skipped)} held out, a development run never executes them. "
            "Pass --include-held-out for a recorded evaluation."
        )
    unregistered = [
        slug for slug in selected if slug not in STUBS and slug not in LANE_TASKS and slug not in SWARM_TASKS
    ]
    if unregistered:
        raise SystemExit(
            f"task: no stub script registered for {', '.join(unregistered)}. "
            "Register the scenario or run the registered tasks."
        )
    if live_config is not None:
        lane_selected = [slug for slug in selected if slug in LANE_TASKS]
        if lane_selected:
            raise SystemExit(
                f"task: {', '.join(lane_selected)} carries no model, the live mode runs the turn based tasks only"
            )
        not_live = [
            slug for slug in selected if tasks_all[slug].get("variants", {}).get("live") is not True
        ]
        if not_live:
            raise SystemExit(
                f"task: {', '.join(not_live)} declares no live variant"
            )
    print(f"tasks: {', '.join(selected)}")
    if args.include_held_out:
        print("recorded evaluation: the held out tasks run with the rest of the suite")
    elif held_out:
        print(f"held out, skipped in this development run: {', '.join(held_out)}")

    sys.path.insert(0, str(host_python))
    v2_data = json.loads((ROOT / "schema" / "metrics.v2.json").read_text(encoding="utf-8"))
    v2 = (v2_data, v2_data.get("$defs", {}))

    run_id, run_slug, out_dir = mint_run_dir(selected, mode=args.mode)
    results = []
    swarm_discovery: dict[str, Any] = {}
    for slug in selected:
        if slug in SWARM_TASKS:
            if live_config is not None and not swarm_discovery:
                base, key = read_provider_env(PROVIDER_ENV_PATH)
                print("swarm discovery: reading the provider model list and probing the request size ceiling")
                swarm_discovery["provider"] = orchestrator_models(base, key)
                swarm_discovery["probe"] = orchestrator_probe(live_config, base, key)
            results.append(
                execute_swarm_task(
                    tasks_all[slug],
                    slug,
                    out_dir / slug,
                    args.repeats,
                    live_config,
                    swarm_discovery,
                )
            )
        elif slug in LANE_TASKS:
            results.append(
                execute_lane_task(
                    tasks_all[slug],
                    slug,
                    siblings,
                    composition["pins"],
                    out_dir / slug,
                    args.repeats,
                    python,
                )
            )
        else:
            results.append(
                execute_task(
                    tasks_all[slug],
                    slug,
                    python,
                    host_python,
                    out_dir / slug,
                    args.repeats,
                    live=live_config,
                )
            )
    record = build_record(
        run_id,
        composition,
        suite,
        tasks_all,
        results,
        v2,
        mode=args.mode,
        model_id=args.model,
        provider_host=provider_host,
    )
    (out_dir / "record.json").write_bytes(
        json.dumps(record, indent=2, sort_keys=False).encode("utf-8") + b"\n"
    )
    print(f"record written: {out_dir.relative_to(ROOT)} (run id {record['run_id']})")

    pending = []
    for slug in sorted(tasks_all):
        if slug in selected:
            continue
        task = tasks_all[slug]
        if task.get("held_out") is True:
            reason = "held out, scored only in a recorded evaluation"
        elif task.get("status") == "withheld":
            reason = task.get("withheld_reason") or "withheld"
        else:
            reason = "no fixture scenario registered yet, the harness lanes are in flight"
        pending.append({"task": f"phreak.task:{slug}", "reason": reason})
    if args.update_state:
        update_state(record, out_dir, pending, composition["pins"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
