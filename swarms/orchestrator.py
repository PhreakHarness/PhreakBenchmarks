"""The orchestration selector MVP.

The loop the owner directed. A model proposes an orchestration plan from a fixed
vocabulary of five strategies. Deterministic code validates the plan against the
resource view and refuses what breaks a rule. The accepted plan executes through
the swarm runner primitives, with every facet spawn admitted through the
delegation check of `phreak.delegation/v1` through the Spec reference code. The
quality layer scores the run.

The module is the Phase C selector of docs/design-orchestration-selector.md. The
resource view, the validator, the proposer and the executor live here. The
record assembly lives in tools/run_eval.py and the folds live in tools/folds.py.

The provider key rules are absolute. The key rides the process environment of
the bridge subprocess only. It never lands in a record, a log or this file.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SWARMS = ROOT / "swarms"
# The pairing rule of the box: consumer code imports the sibling Spec checkout
# directly. The admission gate refuses to run without the reference code.
SPEC_PYTHON = ROOT.parent / "PhreakSpec" / "python"
if str(SPEC_PYTHON) not in sys.path and SPEC_PYTHON.exists():
    sys.path.insert(0, str(SPEC_PYTHON))

from phreak_spec import delegation  # noqa: E402

sys.path.insert(0, str(SWARMS))
import swarm_lib as lib  # noqa: E402
from s1_fanout_find import SYSTEM as FIND_SYSTEM, USER_TEMPLATE as FIND_USER_TEMPLATE, fill_prompt, score_count  # noqa: E402
from s2_mapreduce import SYSTEM as MAP_SYSTEM, USER_TEMPLATE as MAP_USER_TEMPLATE, fill_template, normalize_claims, fold_claims  # noqa: E402

STRATEGIES = ("single", "fanout", "best_of_n", "mapreduce", "frontier")
MAX_FACETS = 32
PROBE_SIZES = (8192, 12288, 16384, 20480)
FRONTIER_ROUNDS = 3
FRONTIER_YIELD_FLOOR = 2

# The measured cost model of the recorded swarm research, encoded as data the
# proposer prompt carries (swarms/README.md section 4). The numbers are path
# facts of the recorded runs, not contract constants. The verdicts answer the
# first question of a plan: when does a shape pay for itself.
COST_MODEL = {
    "per_agent_tokens": {"map": "2000-4000", "find": "4000-6000"},
    "verdicts": {
        "single": (
            "one agent with a deterministic check is the cheapest sufficient shape "
            "for a findable answer: the research answer cost 4317 tokens with one agent"
        ),
        "fanout": (
            "pure waste when the per agent success rate is 1.0: the research curve "
            "paid 18493 tokens at N=16 for an answer one agent already held"
        ),
        "best_of_n": (
            "buys accuracy only when the per agent success rate drops below 1.0, "
            "otherwise it buys cost only"
        ),
        "mapreduce": (
            "buys coverage recall at a spawn tax: 62 to 70 percent of the blind "
            "partition spawns held nothing in the research"
        ),
        "frontier": (
            "the highest information per token: twice the distinct literals per "
            "token of the blind partition at equal precision"
        ),
    },
}


def sha256_of_truth() -> str:
    return lib.sha256_bytes((SWARMS / "corpus" / "truth.json").read_bytes())


def load_corpus() -> tuple[dict[str, Any], dict[str, Any]]:
    return lib.load_corpus()


# ----- the resource view -----


def discover_models(base: str, key: str, timeout_s: int = 30) -> dict[str, Any]:
    """The model list of the provider. The key rides one request header in memory."""
    url = base.rstrip("/") + "/models"
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            document = json.loads(response.read().decode("utf-8"))
    except Exception as error:  # noqa: BLE001 - the discovery records the failure kind
        return {"ok": False, "code": "provider.models_unavailable", "detail": type(error).__name__}
    models = document.get("data") if isinstance(document, dict) else None
    ids = sorted(
        entry.get("id") for entry in models if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    ) if isinstance(models, list) else []
    return {"ok": True, "models": ids, "count": len(ids)}


def probe_request_size(client: Any, sizes: tuple[int, ...] = PROBE_SIZES) -> dict[str, Any]:
    """The bounded ladder that finds where failures start on this provider path.

    One attempt per size. The ladder stops at the first failure. The ceiling is
    the largest size every attempt of which succeeded. The measurement is a path
    fact at one time, never a contract constant.

    The probe answers with one small JSON object, the shape the answering calls
    of the selector use. A filler probe that asks for one word measures a
    different generation path and passes inside windows where every JSON
    answering call fails, which the recorded runs of 2026-12-18 show.
    """
    filler_base = (
        "You audit a document. Answer with one JSON object and nothing else."
        "\n\nThe text:\n"
    )
    rows: list[dict[str, Any]] = []
    ceiling: int | None = None
    for size in sizes:
        filler = "x" * max(0, size - len(filler_base) - 2)
        messages = lib.agent_messages(
            "You audit source text. Answer with one JSON object and no other text.",
            filler_base + filler + "\n\nAnswer with one object: {\"seen\": true}",
        )
        row = client.call(messages)
        rows.append(
            {
                "request_bytes": row["request_bytes"],
                "ok": row["ok"],
                "code": row["code"],
                "attempts": row["attempts"],
                "latency_ms": row["latency_ms"],
                "tokens": row["tokens"],
            }
        )
        if row["ok"]:
            ceiling = row["request_bytes"]
        else:
            break
    # The generation shape leg. The answering calls of the selector generate JSON
    # objects far larger than the tiny probe answer, and a degraded relay can
    # serve the small generation while every large generation dies. The leg asks
    # for an object of thirty keys at the discovered ceiling, so the view records
    # whether the path carries the generation size the plans need, not only the
    # request size.
    keys = ", ".join(f'"k{index}": "v{index}"' for index in range(30))
    generation_ask = "Answer with one object: {" + keys + "}"
    filler = "x" * max(0, (ceiling or PROBE_SIZES[0]) - len(filler_base) - len(generation_ask) - 8)
    messages = lib.agent_messages(
        "You audit source text. Answer with one JSON object and no other text.",
        filler_base + filler + "\n\n" + generation_ask,
    )
    row = client.call(messages)
    rows.append(
        {
            "id": "generation-shape",
            "request_bytes": row["request_bytes"],
            "ok": row["ok"],
            "code": row["code"],
            "attempts": row["attempts"],
            "latency_ms": row["latency_ms"],
            "tokens": row["tokens"],
        }
    )
    return {
        "rows": rows,
        "ceiling_bytes": ceiling,
        "sizes": list(sizes),
        "generation_shape_ok": row["ok"],
    }


def build_resource_view(
    spend: lib.Spend,
    task: dict[str, Any],
    provider: dict[str, Any] | None,
    probe: dict[str, Any] | None,
    chain_id: str | None = None,
) -> dict[str, Any]:
    """What the harness knows at plan time. Deterministic and queryable.

    The allowance names the chain it counts: the per chain ledger carries the
    spend of this selector run, the box guard carries the whole box spend, and
    the remaining headroom the planner plans against is the task ceiling minus
    the agent work spend of the chain. The proposer and the probe calls are the
    instrumentation of the selector, so their tokens ride the chain total and
    the box guard, never the task allowance: a plan competes against the budget
    of the work it shapes, not against the cost of the planning calls.
    """
    config = task["fixture"]["orchestration"]
    ceiling = None
    if probe is not None and probe.get("ceiling_bytes") is not None:
        ceiling = probe["ceiling_bytes"]
    else:
        ceiling = config.get("request_ceiling_default")
    chain_tokens = spend.chain_tokens()
    agent_tokens = spend.chain_agent_tokens()
    task_ceiling = config["token_ceiling"]
    return {
        "allowance": {
            "chain": chain_id,
            "tokens_total_ceiling": lib.HARD_CEILING_TOKENS,
            "tokens_spent": agent_tokens,
            "instrumentation_tokens": chain_tokens - agent_tokens,
            "tokens_remaining": max(0, task_ceiling - agent_tokens),
            "task_token_ceiling": task_ceiling,
            "box_guard": {
                "tokens_spent": spend.total_tokens(),
                "tokens_ceiling": lib.HARD_CEILING_TOKENS,
            },
            "delegation_surface": delegation.remaining_allowance.__name__,
        },
        "provider": {
            "models_discovered": provider,
            "request_size_probe": probe,
            "request_ceiling_bytes": ceiling,
            "model": lib.MODEL_NAME,
        },
        "machine": {
            "concurrency_bound": lib.MAX_WORKERS,
            "platform": "windows",
            "executor": "bridge-subprocess",
        },
        "task": {
            "task_kind": config["task_kind"],
            "subjects": config["subjects"],
            "facet_rule": "at most 90 source lines, a top level block never splits",
            "deadline_declared": config.get("deadline_s"),
        },
    }


# ----- the deterministic validator -----


def plan_refusals(plan: dict[str, Any], view: dict[str, Any]) -> list[dict[str, str]]:
    """Every rule the plan breaks, with the arithmetic of the refusal.

    One entry per finding: the code and a detail string that names the facet, the
    member or the numbers behind the refusal. A bounded re-propose repairs from
    numbers, so the detail carries requested against available, not a rule name.
    """
    refusals: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        refusals.append({"code": code, "detail": detail})

    strategy = plan.get("strategy")
    if strategy not in STRATEGIES:
        add("plan.strategy_unknown", f"strategy {strategy!r} is outside the vocabulary {', '.join(STRATEGIES)}")
    facets = plan.get("facets")
    if not isinstance(facets, list) or not facets:
        add("plan.facet_scope_missing", "the plan names no facets: every plan carries a facets list")
        facets = []
    ceiling = (view["provider"].get("request_ceiling_bytes")) or 0
    for facet in facets:
        if not isinstance(facet, dict):
            add("plan.facet_scope_missing", "a facet entry is not an object")
            continue
        facet_id = facet.get("id")
        facet_name = facet_id if isinstance(facet_id, str) and facet_id else "?"
        if not isinstance(facet_id, str) or not facet_id:
            add("plan.facet_scope_missing", f"facet {facet_name}: the member id is missing or empty")
        bound = facet.get("context_bound")
        if not isinstance(bound, int) or isinstance(bound, bool) or bound <= 0:
            add(
                "plan.facet_scope_missing",
                f"facet {facet_name}: the member context_bound must be a positive integer",
            )
        elif ceiling and bound > ceiling:
            add(
                "plan.facet_too_large",
                f"facet {facet_name}: context_bound {bound} exceeds the request ceiling {ceiling} bytes",
            )
    if isinstance(facets, list) and len(facets) > MAX_FACETS:
        add("plan.fan_out", f"{len(facets)} facets exceed the fan out cap {MAX_FACETS}")
    budget_total = plan.get("budget_total")
    allowance = view["allowance"]["tokens_remaining"]
    task_ceiling = view["allowance"]["task_token_ceiling"]
    per_facet = plan.get("budget_per_facet")
    facet_count = len(facets) if isinstance(facets, list) else 0
    if not isinstance(budget_total, int) or isinstance(budget_total, bool) or budget_total <= 0:
        add("plan.budget_inconsistent", "the member budget_total must be a positive integer")
    else:
        if allowance is not None and budget_total > allowance:
            add(
                "plan.budget_over",
                f"budget_total {budget_total} exceeds the remaining allowance {allowance} tokens",
            )
        if task_ceiling is not None and budget_total > task_ceiling:
            add(
                "plan.budget_over",
                f"budget_total {budget_total} exceeds the task ceiling {task_ceiling} tokens",
            )
        if not isinstance(per_facet, int) or isinstance(per_facet, bool) or per_facet <= 0:
            add("plan.budget_inconsistent", "the member budget_per_facet must be a positive integer")
        elif per_facet * max(1, facet_count) > budget_total:
            add(
                "plan.budget_inconsistent",
                f"budget_per_facet {per_facet} x {facet_count} facets = {per_facet * max(1, facet_count)} "
                f"exceeds budget_total {budget_total}",
            )
    if strategy in ("single",) and isinstance(facets, list) and len(facets) != 1:
        add("plan.facet_scope_missing", f"the single strategy carries exactly one facet, the plan carries {len(facets)}")
    arithmetic = plan.get("budget_arithmetic")
    if not isinstance(arithmetic, str) or not arithmetic.strip():
        add(
            "plan.budget_arithmetic_missing",
            "the plan states no budget arithmetic: add a budget_arithmetic string that names the "
            "facet count, the per facet cost and the total, e.g. "
            f"'{facet_count} facets x {per_facet if isinstance(per_facet, int) and not isinstance(per_facet, bool) else 4000} "
            f"tokens = {budget_total if isinstance(budget_total, int) and not isinstance(budget_total, bool) else 0}, "
            f"inside the {task_ceiling} ceiling'",
        )
    unique = sorted({(entry["code"], entry["detail"]) for entry in refusals})
    return [{"code": code, "detail": detail} for code, detail in unique]


def validate_plan(plan: dict[str, Any], view: dict[str, Any]) -> list[str]:
    """The refusal codes of every rule the plan breaks, in a stable order.

    The detailed form with the arithmetic sits in plan_refusals.
    """
    return sorted({entry["code"] for entry in plan_refusals(plan, view)})


def fallback_plan(view: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    """The safest plan: one facet, the whole task, inside the discovered ceiling."""
    config = task["fixture"]["orchestration"]
    kind = config["default_agent_kind"]
    subject = config["subjects"][0]
    bound = min(
        subject["bytes"] + 2048,
        view["provider"].get("request_ceiling_bytes") or subject["bytes"] + 2048,
    )
    return {
        "strategy": "single",
        "facets": [
            {
                "id": "fallback-whole-task",
                "kind": kind,
                "file": subject["file"],
                "start_line": subject["start_line"],
                "end_line": subject["end_line"],
                "context_bound": bound,
                "result_shape": '{"count": <int>}' if kind == "find" else '{"codes": [...]}',
            }
        ],
        "budget_per_facet": config["token_ceiling"],
        "budget_total": config["token_ceiling"],
        "budget_arithmetic": (
            f"1 facet x {config['token_ceiling']} tokens = {config['token_ceiling']}, "
            f"inside the {config['token_ceiling']} ceiling"
        ),
        "expected_structure": "one agent answer",
    }


# ----- the admission gate -----


class AdmissionGate:
    """Every facet spawn passes the delegation check of phreak.delegation/v1.

    The gate holds the parent scope, the policy and the spawn tree. One facet
    spawn is one delegate request with a budget of one call. A refusal ends that
    facet and the fold reports the coverage gap. The gate never spawns past the
    check.
    """

    def __init__(self, facet_count: int, now_s: int | None = None) -> None:
        self.now_s = now_s if now_s is not None else int(time.time())
        self.policy = {
            "format": delegation.POLICY_FORMAT,
            "delegators": ["swarm-orchestrator"],
            "delegates": ["swarm-facet-agent"],
            "max_depth": 1,
            "max_fan_out": MAX_FACETS,
            "budget_share_percent": 100,
        }
        # One plan is one parent turn. Every facet spawn is one delegate call of
        # that turn, so the fan out cap and the budget share hold across the plan.
        self.parent = {
            "agent": "swarm-orchestrator",
            "turn": "plan-call-1",
            "ticket": "sha256:" + "11" * 32,
            "depth": 0,
            "lineage": ["swarm-orchestrator"],
            "tools": [],
            "expires_s": self.now_s + 3600,
            "budget": {"tool_calls": max(1, facet_count)},
        }
        self.tree: list[dict[str, Any]] = []
        self.spawns: list[dict[str, Any]] = []
        self.refusals: list[dict[str, Any]] = []

    def admit(self, facet: dict[str, Any], index: int) -> str | None:
        arguments = {
            "agent": "swarm-facet-agent",
            "task": f"facet {facet.get('id')} of the swarm task",
            "tools": [],
            "budget": 1,
            "expires_s": self.now_s + 1800,
            "deadline_s": self.now_s + 900,
        }
        request = delegation.request_of(arguments, self.parent, self.parent["turn"], f"c1.{index + 1}")
        try:
            node_id = delegation.check(request, self.parent, self.policy, self.tree, self.now_s, False)
        except delegation.SpecError as error:
            self.refusals.append({"facet": facet.get("id"), "code": error.code})
            return None
        self.tree.append(delegation.fold([{"type": "delegation.spawn", "body": {"id": node_id, "delegation": request}}])[0])
        self.tree[-1]["status"] = "completed"
        self.spawns.append({"facet": facet.get("id"), "id": node_id, "request": request})
        return node_id

    def remaining(self) -> int:
        """The allowance the delegation surface still holds, per the Spec reference query."""
        reported = self.parent["budget"]["tool_calls"] - len(self.tree)
        return delegation.remaining_allowance(self.parent, reported)


# ----- the proposer -----


PROPOSER_SYSTEM = (
    "You are the orchestration selector of a swarm harness. Propose one orchestration "
    "plan. Answer with one JSON object and no other text. No markdown fences."
)


def facet_rows(facets: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{facet['id']} {facet['file']} {facet['start_line']}-{facet['end_line']} lines={facet['lines']}"
        for facet in facets
    )


COMPACT_ROW_LIMIT = 40


def file_summary_rows(facets: list[dict[str, Any]]) -> list[str]:
    """One row per file: how many frozen facets the file holds and the span they cover."""
    by_file: dict[str, list[dict[str, Any]]] = {}
    for facet in facets:
        by_file.setdefault(facet["file"], []).append(facet)
    rows = []
    for file in sorted(by_file):
        held = by_file[file]
        rows.append(
            f"{file}: {len(held)} frozen facets, spans {held[0]['start_line']}-{held[-1]['end_line']}"
        )
    return rows


def cost_model_rows() -> str:
    """The cost model block the proposer prompt carries, one line per strategy."""
    costs = COST_MODEL["per_agent_tokens"]
    lines = [
        f"- {name}: {COST_MODEL['verdicts'][name]}"
        for name in ("single", "fanout", "best_of_n", "mapreduce", "frontier")
    ]
    return (
        "\nMeasured cost model, from the recorded swarm research (swarms/README.md section 4):\n"
        + "\n".join(lines)
        + f"\nOne map facet agent costs about {costs['map']} tokens and one find facet agent "
        f"about {costs['find']}."
    )


def proposer_user_text(task: dict[str, Any], view: dict[str, Any], manifest: dict[str, Any]) -> str:
    config = task["fixture"]["orchestration"]
    ceiling = view["provider"].get("request_ceiling_bytes")
    allowance = view["allowance"]
    subjects = "\n".join(
        f"- {subject['file']} lines {subject['start_line']}-{subject['end_line']} "
        f"({subject['bytes']} bytes, kind {subject['kind']})"
        for subject in config["subjects"]
    )
    candidates = manifest_facets(config)
    arithmetic_rule = (
        "State the budget arithmetic of the plan in the budget_arithmetic member: "
        "name the facet count, the per facet cost and the total, e.g. "
        "'3 facets x 4000 tokens = 12000, inside the 30000 ceiling'. "
        "The validator refuses a plan whose budget_arithmetic member is missing or empty."
    )
    if len(candidates) > COMPACT_ROW_LIMIT:
        coverage = (
            "\nFrozen facet supply of the corpus, per file:\n"
            + "\n".join(file_summary_rows(candidates))
            + "\n\nName the map coverage per file with a coverage member instead of naming "
            "every facet. Deterministic code expands each coverage entry to that many frozen "
            "facets of the file by a fixed stride."
        )
        ask = (
            "\n\nPrefer the compact coverage form: name the files and the facet counts in"
            " the coverage member, and the validator expands them from the frozen facets"
            " by a fixed stride. Carry explicit facet objects only for spans the frozen"
            " partition does not hold. Every explicit facet object carries exactly these"
            " members: "
            '{"id": "<facet id>", "kind": "find|map", "file": "<file>", "start_line": <int>, '
            '"end_line": <int>, "context_bound": <int bytes>, "result_shape": "<short>"}. '
            "A find facet names its span with the integer members start_line and end_line. "
            "Never write a span as a string.\n"
            "\nAnswer with one object:\n"
            '{"strategy": "<name>", "facets": [<explicit facet objects, may be empty>], '
            '"coverage": [{"file": "<file>", "facets": <int>, "kind": "map"}], '
            '"budget_per_facet": <int>, "budget_total": <int>, '
            '"budget_arithmetic": "<short>", "expected_structure": "<short>"}'
        )
    else:
        coverage = (
            "\nFrozen facets of the corpus, id file span (pick ids from this list for map facets):\n"
            + facet_rows(candidates)
        )
        ask = (
            "\n\nPrefer the compact coverage form: name the files and the facet counts in"
            " the coverage member, and the validator expands them from the frozen facets"
            " by a fixed stride. Carry explicit facet objects only for spans the frozen"
            " partition does not hold.\n"
            '\nAnswer with one object:\n'
            '{"strategy": "<name>", "facets": [<explicit facet objects, may be empty>], '
            '"coverage": [{"file": "<file>", "facets": <int>, "kind": "map"}], '
            '"budget_per_facet": <int>, "budget_total": <int>, '
            '"budget_arithmetic": "<short>", "expected_structure": "<short>"}'
        )
    return (
        "Strategies, the fixed vocabulary:\n"
        "- single: one agent answers the whole task.\n"
        "- fanout: independent agents answer the same prompt, early stop at the first verified answer.\n"
        "- best_of_n: N agents answer, a deterministic scorer picks.\n"
        "- mapreduce: a partition into facets, one agent per facet, a deterministic fold.\n"
        "- frontier: yield scored rounds over proposed facets with a stop rule on marginal yield.\n"
        + cost_model_rows()
        + "\n\nTask goal: " + task["goal"] + "\n"
        "\nSubjects:\n" + subjects + "\n"
        + coverage
        + f"\n\nResources: request size ceiling {ceiling} bytes per facet context. "
        f"Token budget {allowance['task_token_ceiling']} for the task. At most {MAX_FACETS} facets. "
        "The validator refuses a plan whose budget_per_facet times the facet count exceeds budget_total. "
        + arithmetic_rule
        + "\nOne find facet asks for the count of distinct dotted code literals in its span. "
        "One map facet lists such literals with their line in the slice."
        + ask
    )


def manifest_facets(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The frozen facet rows the proposer may pick from, restricted to the declared subjects."""
    _, truth = load_corpus()
    wanted = {subject["file"] for subject in config["subjects"]}
    return [facet for facet in truth["facets"] if facet["file"] in wanted]


def expand_plan(plan: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Expand a coverage proposal to explicit facets. The model proposes the shape,
    deterministic code picks the exact frozen facets by a fixed stride per file."""
    coverage = plan.get("coverage")
    if not isinstance(coverage, list):
        return plan
    candidates = manifest_facets(config)
    by_file: dict[str, list[dict[str, Any]]] = {}
    for facet in candidates:
        by_file.setdefault(facet["file"], []).append(facet)
    facets = [facet for facet in plan.get("facets") or [] if isinstance(facet, dict)]
    for entry in coverage:
        if not isinstance(entry, dict):
            continue
        file = entry.get("file")
        wanted = entry.get("facets")
        kind = entry.get("kind") or "map"
        if not isinstance(file, str) or file not in by_file:
            continue
        if not isinstance(wanted, int) or isinstance(wanted, bool) or wanted <= 0:
            continue
        held = by_file[file]
        step = max(1, len(held) // wanted)
        picked = [held[i] for i in range(0, len(held), step)][:wanted]
        for facet in picked:
            facets.append(
                {
                    "id": facet["id"],
                    "kind": kind,
                    "file": facet["file"],
                    "start_line": facet["start_line"],
                    "end_line": facet["end_line"],
                    "context_bound": 8192,
                    "result_shape": '{"codes": [...]}',
                }
            )
    expanded = {key: value for key, value in plan.items() if key != "coverage"}
    expanded["facets"] = facets
    return expanded


def parse_plan(text: str | None) -> dict[str, Any] | None:
    """The lenient reader of a plan document. The same shape rules as the agent answers."""
    answer = lib.parse_answer(text)
    return answer if isinstance(answer, dict) else None


def propose_plan(
    task: dict[str, Any],
    view: dict[str, Any],
    client: Any,
    manifest: dict[str, Any],
    ledger: lib.Ledger | None,
    spend: lib.Spend | None,
    reprobe: Any = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """One model proposal, one bounded re-propose with the refusals named, then the fallback.

    Returns the plan and the proposal meta: the attempts, the refusals with their
    arithmetic details and whether the fallback fired. The proposer of the fixture
    variant is the frozen stub. A failed provider call re-runs the request size
    probe through the `reprobe` hook once, and the hook runs again before the
    fallback decision, because the boot probe goes stale inside a flaky window.
    """
    config = task["fixture"]["orchestration"]
    attempts: list[dict[str, Any]] = []
    if client is None:
        plan = json.loads(json.dumps(config["stub_proposal"]))
        attempts.append({"source": "stub", "plan": plan, "refusals": []})
        return plan, {"attempts": attempts, "refusals": [], "refusal_details": [], "fallback": False, "source": "stub"}
    messages = lib.agent_messages(PROPOSER_SYSTEM, proposer_user_text(task, view, manifest))
    refusals: list[str] = []
    refusal_details: list[dict[str, str]] = []
    reprobed = False
    failed_call = False
    for round_index in range(2):
        row = client.call(messages)
        if ledger is not None:
            ledger.append({"id": f"proposer-r{round_index + 1}", "role": "proposer", **{
                key: row[key] for key in ("ok", "code", "tokens", "request_bytes", "reply_bytes", "latency_ms", "attempts")
            }})
            if isinstance(row.get("tokens"), int) and spend is not None:
                spend.add(row["tokens"], role="proposer")
        if not row["ok"]:
            failed_call = True
            if reprobe is not None and not reprobed:
                reprobe("proposer-call-failed")
                reprobed = True
        parsed = parse_plan(row.get("text"))
        plan = expand_plan(parsed, config) if parsed is not None else None
        if row["ok"] and plan is not None:
            found = plan_refusals(plan, view)
            attempts.append({"source": "model", "plan": plan, "refusals": sorted({item["code"] for item in found})})
            if not found:
                return plan, {"attempts": attempts, "refusals": [], "refusal_details": [], "fallback": False, "source": "model", "expanded": parsed is not plan}
            refusals = sorted({item["code"] for item in found})
            refusal_details = found
            detail_lines = "\n".join(f"- {item['code']}: {item['detail']}" for item in found)
            messages = lib.agent_messages(
                PROPOSER_SYSTEM,
                proposer_user_text(task, view, manifest)
                + "\n\nYour previous plan was refused by the deterministic validator. The refused rules "
                "and their arithmetic:\n"
                + detail_lines
                + "\nPropose one corrected plan that breaks none of them. State its budget_arithmetic.",
            )
        else:
            attempts.append({"source": "model", "plan": None, "refusals": [row.get("code") or "model.no_response"]})
            refusals = [row.get("code") or "model.no_response"]
            refusal_details = [
                {"code": refusals[0], "detail": str(row.get("detail") or "the provider call returned no answer")}
            ]
            messages = lib.agent_messages(
                PROPOSER_SYSTEM,
                proposer_user_text(task, view, manifest)
                + "\n\nYour previous answer did not parse as one plan object. Answer with one JSON object.",
            )
    if failed_call and reprobe is not None and not reprobed:
        reprobe("before-fallback")
    safe = fallback_plan(view, task)
    attempts.append({"source": "fallback", "plan": safe, "refusals": refusals})
    return safe, {"attempts": attempts, "refusals": refusals, "refusal_details": refusal_details, "fallback": True, "source": "fallback"}


# ----- the executor -----


def facet_messages(kind: str, facet: dict[str, Any], manifest: dict[str, Any]) -> list[dict[str, str]]:
    """The prompt of one facet agent, built from the frozen corpus bytes."""
    if kind == "find":
        source = (SWARMS / "corpus" / "files" / facet["file"]).read_text(encoding="utf-8")
        lines = source.splitlines()[facet["start_line"] - 1 : facet["end_line"]]
        name = f"{facet['file']} lines {facet['start_line']}-{facet['end_line']}"
        return lib.agent_messages(FIND_SYSTEM, fill_prompt(name, "\n".join(lines) + "\n"))
    slice_facet = {
        "id": facet["id"],
        "file": facet["file"],
        "start_line": facet["start_line"],
        "end_line": facet["end_line"],
    }
    return lib.agent_messages(MAP_SYSTEM, fill_template(MAP_USER_TEMPLATE, lib.corpus_block(manifest, slice_facet)))


def execute_plan(
    plan: dict[str, Any],
    task: dict[str, Any],
    view: dict[str, Any],
    client: Any,
    manifest: dict[str, Any],
    truth: dict[str, Any],
    ledger: lib.Ledger,
    spend: lib.Spend,
) -> dict[str, Any]:
    """The accepted plan through the swarm runner primitives, one delegation per facet."""
    config = task["fixture"]["orchestration"]
    task_kind = config["task_kind"]
    # The frozen truth corpus names its own task tables. Which table scores this
    # task is a fact of the task declaration, so the executor reads the declared
    # key and holds no task name of its own.
    triples = truth["tasks"][config["truth_task_key"]]["triples"]
    facets = [dict(facet) for facet in plan["facets"]]
    strategy = plan["strategy"]
    gate = AdmissionGate(facet_count=len(facets))
    for index, facet in enumerate(facets):
        node_id = gate.admit(facet, index)
        facet["node_id"] = node_id
    runnable = [facet for facet in facets if facet.get("node_id") is not None]
    jobs: list[dict[str, Any]] = []
    truth_counts: dict[str, int] = {}
    for facet in runnable:
        kind = facet.get("kind") or config["default_agent_kind"]
        if kind == "find":
            distinct = {
                entry["literal"]
                for entry in triples
                if entry["file"] == facet["file"]
                and facet["start_line"] <= entry["line"] <= facet["end_line"]
            }
            truth_counts[facet["id"]] = len(distinct)
        jobs.append(
            {
                "id": f"agent-{facet['id']}",
                "role": kind,
                "facet": facet["id"],
                "messages": facet_messages(kind, facet, manifest),
                "score": (
                    (lambda answer, _t=truth_counts[facet["id"]]: score_count(answer, _t))
                    if kind == "find"
                    else (lambda answer: _map_score(answer))
                ),
            }
        )
    outcomes = run_jobs(jobs, strategy, client, ledger, spend, truth_counts, truth, runnable, view, task, manifest)
    # A facet the frozen truth does not name, the fallback whole task facet for one,
    # derives its truth slice from the frozen triples, so the fold scores every
    # runnable facet against the same frozen bytes.
    work_truth = dict(truth)
    facet_truth = dict(truth["facet_truth"])
    for facet in runnable:
        if facet["id"] not in facet_truth:
            facet_truth[facet["id"]] = sorted(
                (
                    {"literal": entry["literal"], "line": entry["line"]}
                    for entry in triples
                    if entry["file"] == facet["file"]
                    and facet["start_line"] <= entry["line"] <= facet["end_line"]
                ),
                key=lambda item: (item["line"], item["literal"]),
            )
    work_truth["facet_truth"] = facet_truth
    fold = fold_outcomes(outcomes, runnable, truth_counts, work_truth, task_kind, strategy)
    return {
        "gate": gate,
        "outcomes": outcomes,
        "fold": fold,
        "facets": facets,
    }


def run_jobs(
    jobs: list[dict[str, Any]],
    strategy: str,
    client: Any,
    ledger: lib.Ledger,
    spend: lib.Spend,
    truth_counts: dict[str, int],
    truth: dict[str, Any],
    runnable: list[dict[str, Any]],
    view: dict[str, Any],
    task: dict[str, Any],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    """The runner of each strategy over the admitted facet jobs.

    single runs one job. fanout runs identical copies of the first job with an
    early stop at the first verified answer. best_of_n runs N copies and the
    deterministic scorer picks. mapreduce runs every facet once. frontier runs
    rounds over the partition with a stop on marginal yield.
    """
    if strategy in ("single", "mapreduce"):
        return lib.run_pool(jobs, client, ledger, spend, workers=lib.MAX_WORKERS)
    if strategy in ("fanout", "best_of_n"):
        first = dict(jobs[0])
        copies = []
        for index in range(min(MAX_FACETS, max(2, len(jobs)))):
            copy = dict(first)
            copy["id"] = f"{first['id']}-copy{index + 1}"
            copies.append(copy)
        outcomes: list[dict[str, Any]] = []
        chunk = lib.MAX_WORKERS
        for start in range(0, len(copies), chunk):
            if spend.over_hard():
                break
            batch = copies[start : start + chunk]
            outcomes.extend(lib.run_pool(batch, client, ledger, spend, workers=chunk))
            if strategy == "fanout" and any(
                outcome.get("verdict", {}).get("verdict") == "correct" for outcome in outcomes
            ):
                break
        return outcomes
    if strategy == "frontier":
        return run_frontier(jobs, truth, client, ledger, spend, task, manifest, view)
    return []


def run_frontier(
    jobs: list[dict[str, Any]],
    truth: dict[str, Any],
    client: Any,
    ledger: lib.Ledger,
    spend: lib.Spend,
    task: dict[str, Any],
    manifest: dict[str, Any],
    view: dict[str, Any],
) -> list[dict[str, Any]]:
    """Rounds over the frozen partition. Round one takes the plan seeds. A proposer
    call picks the next facets from the unseen candidates. The stop rule refuses the
    next round when the marginal yield of the last round sits under the floor."""
    config = task["fixture"]["orchestration"]
    _, truth_all = load_corpus()
    all_facets = [facet for facet in truth_all["facets"] if facet["file"] in {s["file"] for s in config["subjects"]}]
    covered_ids = {job["facet"] for job in jobs}
    facet_by_id = {facet["id"]: facet for facet in all_facets}
    outcomes: list[dict[str, Any]] = []
    seed_map = {job["facet"]: job for job in jobs}
    round_facets: list[str] = [job["facet"] for job in jobs]
    previous_yield: int | None = None
    for round_index in range(FRONTIER_ROUNDS):
        if round_index > 0:
            candidates = [facet for facet in all_facets if facet["id"] not in covered_ids]
            if not candidates or spend.over_hard():
                break
            pick_ids = frontier_pick(round_index, candidates, view, client, ledger, spend, config)
            round_facets = [facet_id for facet_id in pick_ids if facet_id in facet_by_id][: lib.MAX_WORKERS]
            if not round_facets:
                break
        batch = []
        for facet_id in round_facets:
            covered_ids.add(facet_id)
            job = seed_map.get(facet_id)
            if job is None:
                facet = facet_by_id[facet_id]
                job = {
                    "id": f"agent-{facet_id}",
                    "role": "map",
                    "facet": facet_id,
                    "messages": facet_messages("map", facet, manifest),
                    "score": lambda answer: _map_score(answer),
                }
            batch.append(job)
        round_outcomes = lib.run_pool(batch, client, ledger, spend, workers=lib.MAX_WORKERS)
        outcomes.extend(round_outcomes)
        yield_now = sum(
            1
            for outcome in round_outcomes
            if (outcome.get("answer") or {}).get("codes")
        )
        if previous_yield is not None and yield_now < FRONTIER_YIELD_FLOOR:
            break
        previous_yield = yield_now
    return outcomes


def frontier_pick(
    round_index: int,
    candidates: list[dict[str, Any]],
    view: dict[str, Any],
    client: Any,
    ledger: lib.Ledger,
    spend: lib.Spend,
    config: dict[str, Any],
) -> list[str]:
    """The facet pick of one frontier round: the model proposes from candidate ids,
    the deterministic code filters to valid ids. The stub variant takes the frozen pick."""
    pick = config.get("stub_frontier_picks", {}).get(str(round_index))
    if client is None and isinstance(pick, list):
        return [str(item) for item in pick]
    rows = "\n".join(
        f"{facet['id']} {facet['file']} {facet['start_line']}-{facet['end_line']}"
        for facet in candidates[:64]
    )
    messages = lib.agent_messages(
        PROPOSER_SYSTEM,
        "Pick the next facets to map for coverage of the corpus. Candidate facets:\n"
        + rows
        + '\n\nAnswer with one object: {"facets": ["<id>", "<id>"]}',
    )
    row = client.call(messages)
    ledger.append({"id": f"frontier-r{round_index}", "role": "proposer", **{
        key: row[key] for key in ("ok", "code", "tokens", "request_bytes", "reply_bytes", "latency_ms", "attempts")
    }})
    if isinstance(row.get("tokens"), int):
        spend.add(row["tokens"], role="proposer")
    answer = lib.parse_answer(row.get("text"))
    ids = (answer or {}).get("facets")
    valid = {facet["id"] for facet in candidates}
    if isinstance(ids, list):
        return [str(item) for item in ids if isinstance(item, str) and item in valid]
    return []


# ----- the fold -----


def fold_outcomes(
    outcomes: list[dict[str, Any]],
    runnable: list[dict[str, Any]],
    truth_counts: dict[str, int],
    truth: dict[str, Any],
    task_kind: str,
    strategy: str,
) -> dict[str, Any]:
    """The deterministic fold of the run: the find counts or the map claims, with the
    waste share of empty and duplicate spawns."""
    fold: dict[str, Any] = {"strategy": strategy, "task_kind": task_kind}
    find_outcomes = [outcome for outcome in outcomes if outcome["role"] == "find"]
    map_outcomes = [outcome for outcome in outcomes if outcome["role"] == "map"]
    if find_outcomes:
        counts = []
        correct = 0
        first_correct_index = None
        seen: dict[int, int] = {}
        duplicates = 0
        for index, outcome in enumerate(find_outcomes):
            verdict = outcome.get("verdict") or {}
            count = verdict.get("count")
            if isinstance(count, int) and not isinstance(count, bool):
                counts.append(count)
                seen[count] = seen.get(count, 0) + 1
                if seen[count] > 1:
                    duplicates += 1
            if verdict.get("verdict") == "correct":
                correct += 1
                if first_correct_index is None:
                    first_correct_index = index
        # The expected count of a find facet comes from the truth slice the
        # executor derived for it. A find outcome without a derived slice folds
        # with no expected count, which is the honest unknown.
        expected = sum(truth_counts.values()) if truth_counts else None
        fold["find"] = {
            "answers": counts,
            "correct": correct,
            "first_correct_index": first_correct_index,
            "distinct_answers": len(set(counts)),
            "duplicate_answers": duplicates,
            "expected_count": expected,
        }
    if map_outcomes:
        agents = []
        for outcome in map_outcomes:
            agents.append({"id": outcome["id"], "facet": outcome["facet"], "claims": normalize_claims(outcome.get("answer"))})
        covered = [facet for facet in runnable if any(agent["facet"] == facet["id"] for agent in agents)]
        map_fold = fold_claims(agents, truth, covered)
        fold["map"] = map_fold["totals"]
        fold["claims"] = map_fold["claims"]
    spawned = len(outcomes)
    productive = 0
    for outcome in outcomes:
        verdict = outcome.get("verdict") or {}
        answer = outcome.get("answer") or {}
        if verdict.get("verdict") == "correct" or (
            verdict.get("verdict") == "parsed" and verdict.get("claim_count", 0) > 0
        ):
            productive += 1
    fold["waste"] = {
        "spawned": spawned,
        "productive": productive,
        "waste_share": round((spawned - productive) / spawned, 3) if spawned else None,
    }
    return fold


# ----- the fixture model client and the per repeat runner -----


def _map_score(answer: dict[str, Any] | None) -> dict[str, Any]:
    """The deterministic score of a map agent: parsed, with the claim count."""
    claims = normalize_claims(answer)
    if claims is None:
        return {"verdict": "unparsed"}
    return {"verdict": "parsed", "claim_count": len(claims)}


class StubClient:
    """The fixture model client of a swarm task. Answers from the frozen stub
    script of the task. The routing key is the facet id of a map prompt or the
    file span of a find prompt, so the answer follows the content and never the
    call order. The stub reports no token usage, as every fixture stub does."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls = 0

    def call(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        self.calls += 1
        text = messages[-1]["content"] if messages else ""
        key = None
        slice_match = SLICE_ANCHOR.search(text)
        if slice_match is not None:
            key = slice_match.group(1)
        else:
            file_match = FILE_ANCHOR.search(text)
            if file_match is not None:
                key = file_match.group(1).strip()
        answer = self.answers.get(key, self.answers.get("*"))
        request = {"messages": messages, "model": "fixture-stub", "tools": []}
        return {
            "ok": True,
            "code": None,
            "text": json.dumps(answer) if answer is not None else None,
            "tool_calls": [],
            "tokens": None,
            "request_bytes": len(lib.canonical_json(request)),
            "reply_bytes": len(lib.canonical_json(answer or {})),
            "latency_ms": 1,
            "attempts": 1,
        }


SLICE_ANCHOR = re.compile(r"Source slice (\S+)")
FILE_ANCHOR = re.compile(r"The whole file (.+?):")


class StampLedger(lib.Ledger):
    """The ledger that stamps every row with the run clock, so the fold can read
    the time to the first successful agent output."""

    def __init__(self, path: Path, started_ms: int) -> None:
        super().__init__(path)
        self.started_ms = started_ms

    def append(self, row: dict[str, Any]) -> None:
        row["appended_ms"] = max(0, int(time.time() * 1000) - self.started_ms)
        super().append(row)


def verify_corpus(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The provisioning check of a swarm task: every frozen file matches its digest."""
    checks = []
    for name, entry in manifest["files"].items():
        data = (SWARMS / "corpus" / "files" / name).read_bytes()
        checks.append({"check": f"{name} matches its frozen digest", "pass": lib.sha256_bytes(data) == entry["sha256"]})
    truth_path = SWARMS / "corpus" / "truth.json"
    checks.append({"check": "the frozen truth file exists", "pass": truth_path.exists()})
    return checks


def run_swarm_once(
    task: dict[str, Any],
    out_dir: Path,
    repeat: int,
    live_config: dict[str, Any] | None,
    discovery: dict[str, Any] | None,
    stub_answers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One repeat of a swarm task: discover, view, propose, validate, execute, fold.

    The fixture variant needs no provider. The live variant shares the provider
    discovery of its batch through the `discovery` argument, so one probe serves
    every repeat of the task. The key rides the bridge subprocess environment only.
    """
    started_ms = int(time.time() * 1000)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest, truth = load_corpus()
    slug = task["id"].split(":", 1)[1]
    # The chain identity carries the record directory of its evaluation, so a new
    # recorded evaluation never inherits the chain spend of an earlier one. The
    # record directory name is minted once per run, which makes the chain file
    # unique to this evaluation, this task and this repeat.
    chain_id = f"swarm-{out_dir.parent.name}-{slug}-r{repeat}"
    chain_path = lib.TEMP_ROOT / "chains" / f"{chain_id}.json"
    spend = lib.Spend(chain_path=chain_path)
    ledger = StampLedger(out_dir / f"repeat-{repeat}.calls.journal.json", started_ms)
    client: Any = None
    provider = None
    probe = None
    if live_config is None:
        # The fixture variant answers through the frozen stub script. No provider call.
        client = StubClient(stub_answers or {})
    else:
        if live_config.get("bridge") is not None:
            lib.BRIDGE_PATH = Path(live_config["bridge"])
        base, key = lib.read_provider_env()
        client = lib.BridgeClient(base, key, model=live_config["model"])
        if discovery is None:
            provider = discover_models(base, key)
            probe = probe_request_size(client)
        else:
            provider = discovery["provider"]
            probe = discovery["probe"]
    view = build_resource_view(spend, task, provider, probe, chain_id=chain_id)

    def reprobe(reason: str) -> dict[str, Any] | None:
        """The request size probe of the current window, not the boot snapshot.

        The probe rows ride the ledger, the tokens ride the spend, and the view
        carries the fresh ceiling, so a fallback plan sizes against the window
        that is about to receive it.
        """
        nonlocal probe
        fresh = probe_request_size(client)
        for index, row in enumerate(fresh["rows"]):
            ledger.append({
                "id": f"reprobe-r{index}-{row['request_bytes']}",
                "role": "probe",
                "reason": reason,
                **{key_: row.get(key_) for key_ in ("ok", "code", "tokens", "request_bytes", "reply_bytes", "latency_ms", "attempts")},
            })
            if isinstance(row.get("tokens"), int):
                spend.add(row["tokens"], role="probe")
        probe = fresh
        view["provider"]["request_size_probe"] = fresh
        if fresh.get("ceiling_bytes"):
            view["provider"]["request_ceiling_bytes"] = fresh["ceiling_bytes"]
        reprobes = view["provider"].get("reprobes")
        if not isinstance(reprobes, list):
            reprobes = []
        reprobes.append({"reason": reason, "ceiling_bytes": fresh.get("ceiling_bytes")})
        view["provider"]["reprobes"] = reprobes
        return fresh

    plan, meta = propose_plan(
        task, view, client if live_config is not None else None, manifest,
        ledger if live_config is not None else None, spend if live_config is not None else None,
        reprobe if live_config is not None else None,
    )
    executed = execute_plan(plan, task, view, client, manifest, truth, ledger, spend)
    outcomes = []
    for outcome in executed["outcomes"]:
        outcomes.append({key: outcome.get(key) for key in (
            "id", "role", "facet", "ok", "code", "tokens", "request_bytes",
            "reply_bytes", "latency_ms", "attempts", "parse_ok", "verdict", "answer_text",
        )})
        outcomes[-1]["answer"] = None
    first_output_ms = None
    for row in ledger.rows:
        if row.get("ok") is True and row.get("role") != "proposer" and isinstance(row.get("appended_ms"), int):
            first_output_ms = row["appended_ms"]
            break
    gate = executed["gate"]
    return {
        "v": 1,
        "task": task["id"],
        "canary": task["canary"],
        "mode": "live" if live_config is not None else "fixture",
        "kind": "swarm_run",
        "repeat": repeat,
        "provisioning": {"verified": all(check["pass"] for check in verify_corpus(manifest)), "checks": verify_corpus(manifest)},
        "started_ms": started_ms,
        "ended_ms": int(time.time() * 1000),
        "resource_view": view,
        "plan": plan,
        "proposal": meta,
        "admission": {
            "policy": gate.policy,
            "parent_scope": gate.parent,
            "spawns": [{"facet": spawn["facet"], "id": spawn["id"]} for spawn in gate.spawns],
            "refusals": gate.refusals,
            "remaining_allowance": gate.remaining(),
        },
        "outcomes": outcomes,
        "ledger_rows": ledger.rows,
        "fold": executed["fold"],
        "first_output_ms": first_output_ms,
        "totals": {
            "calls": ledger.calls(),
            "tokens": ledger.tokens(),
            "chain": chain_id,
            "chain_tokens": spend.chain_tokens(),
        },
    }
