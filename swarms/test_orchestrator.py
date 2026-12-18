"""The tests of the orchestration selector: the validator violation cases, the
admission gate refusals and one end to end fixture execution per task class.

The tests run with pytest or as a plain script. The fixture execution reads the
frozen task stubs and the frozen stub scripts, so it proves the plumbing of the
selector and never the skill of a model.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "swarms"))
sys.path.insert(0, str(ROOT / "tools"))

import orchestrator as orch  # noqa: E402
import swarm_lib as lib  # noqa: E402


def _view(ceiling: int = 16384, remaining: int = 300000, task_ceiling: int = 60000) -> dict:
    return {
        "allowance": {
            "tokens_total_ceiling": 400000,
            "tokens_spent": 0,
            "tokens_remaining": remaining,
            "task_token_ceiling": task_ceiling,
        },
        "provider": {"request_ceiling_bytes": ceiling, "models_discovered": None, "request_size_probe": None},
        "machine": {"concurrency_bound": 4},
        "task": {"task_kind": "t1_find_count", "subjects": [], "facet_rule": "", "deadline_declared": None},
    }


def _facet(bound: int = 8192, facet_id: str = "f1") -> dict:
    return {
        "id": facet_id,
        "kind": "map",
        "file": "appearance.py",
        "start_line": 1,
        "end_line": 40,
        "context_bound": bound,
        "result_shape": '{"codes": [...]}',
    }


def test_the_vocabulary_is_the_researched_set() -> None:
    assert orch.STRATEGIES == ("single", "fanout", "best_of_n", "mapreduce", "frontier")


def test_a_strategy_outside_the_vocabulary_is_refused() -> None:
    plan = {
        "strategy": "mcts",
        "facets": [_facet()],
        "budget_per_facet": 100,
        "budget_total": 100,
        "budget_arithmetic": "1 facet x 100 tokens = 100, inside the 60000 ceiling",
    }
    assert orch.validate_plan(plan, _view()) == ["plan.strategy_unknown"]


def test_a_facet_without_scope_or_bound_is_refused() -> None:
    no_id = {"strategy": "mapreduce", "facets": [{**_facet(), "id": ""}], "budget_per_facet": 100, "budget_total": 100}
    no_bound = {
        "strategy": "mapreduce",
        "facets": [{key: value for key, value in _facet().items() if key != "context_bound"}],
        "budget_per_facet": 100,
        "budget_total": 100,
    }
    empty = {"strategy": "mapreduce", "facets": [], "budget_per_facet": 100, "budget_total": 100}
    assert "plan.facet_scope_missing" in orch.validate_plan(no_id, _view())
    assert "plan.facet_scope_missing" in orch.validate_plan(no_bound, _view())
    assert "plan.facet_scope_missing" in orch.validate_plan(empty, _view())


def test_a_facet_above_the_discovered_ceiling_is_refused() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet(bound=20000)],
        "budget_per_facet": 100,
        "budget_total": 100,
        "budget_arithmetic": "1 facet x 100 tokens = 100, inside the 60000 ceiling",
    }
    assert orch.validate_plan(plan, _view(ceiling=16384)) == ["plan.facet_too_large"]


def test_a_facet_count_over_the_fan_out_cap_is_refused() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet(facet_id=f"f{i}") for i in range(orch.MAX_FACETS + 1)],
        "budget_per_facet": 100,
        "budget_total": 100000,
    }
    assert "plan.fan_out" in orch.validate_plan(plan, _view())


def test_a_budget_over_the_allowance_is_refused() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet()],
        "budget_per_facet": 50000,
        "budget_total": 50000,
    }
    assert "plan.budget_over" in orch.validate_plan(plan, _view(remaining=30000))


def test_an_inconsistent_budget_is_refused() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet(), _facet(facet_id="f2")],
        "budget_per_facet": 600,
        "budget_total": 1000,
    }
    assert "plan.budget_inconsistent" in orch.validate_plan(plan, _view())


def test_a_single_plan_with_two_facets_is_refused() -> None:
    plan = {
        "strategy": "single",
        "facets": [_facet(), _facet(facet_id="f2")],
        "budget_per_facet": 100,
        "budget_total": 200,
    }
    assert "plan.facet_scope_missing" in orch.validate_plan(plan, _view())


def test_a_valid_plan_carries_no_refusal() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet(), _facet(facet_id="f2")],
        "budget_per_facet": 100,
        "budget_total": 200,
        "budget_arithmetic": "2 facets x 100 tokens = 200, inside the 60000 ceiling",
    }
    assert orch.validate_plan(plan, _view()) == []


def test_a_plan_without_the_budget_arithmetic_is_refused() -> None:
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet()],
        "budget_per_facet": 100,
        "budget_total": 100,
    }
    codes = orch.validate_plan(plan, _view())
    assert "plan.budget_arithmetic_missing" in codes
    details = orch.plan_refusals(plan, _view())
    detail = next(item["detail"] for item in details if item["code"] == "plan.budget_arithmetic_missing")
    assert "budget_arithmetic" in detail


def test_a_refusal_carries_the_arithmetic_of_the_breach() -> None:
    view = _view(ceiling=16384, remaining=30000, task_ceiling=60000)
    plan = {
        "strategy": "mapreduce",
        "facets": [_facet(bound=20000), _facet(facet_id="f2")],
        "budget_per_facet": 50000,
        "budget_total": 90000,
    }
    details = orch.plan_refusals(plan, view)
    texts = {item["code"]: [] for item in details}
    for item in details:
        texts[item["code"]].append(item["detail"])
    assert any("context_bound 20000 exceeds the request ceiling 16384" in text for text in texts["plan.facet_too_large"])
    assert any("budget_total 90000 exceeds the task ceiling 60000" in text for text in texts["plan.budget_over"])
    assert any("budget_total 90000 exceeds the remaining allowance 30000" in text for text in texts["plan.budget_over"])
    assert any("50000 x 2 facets = 100000 exceeds budget_total 90000" in text for text in texts["plan.budget_inconsistent"])


def test_the_proposer_prompt_carries_the_cost_model_and_the_arithmetic_rule() -> None:
    task = json.loads((ROOT / "tasks" / "swarm" / "swarm-find-count.json").read_text(encoding="utf-8"))
    view = _view()
    text = orch.proposer_user_text(task, view, {})
    assert "Measured cost model" in text
    assert "pure waste" in text
    assert "twice the distinct literals per token" in text
    assert "cheapest sufficient shape" in text
    assert "budget_arithmetic" in text
    assert "The validator refuses a plan whose budget_arithmetic member is missing" in text


def test_a_failed_proposer_call_reprobes_once_and_the_fallback_uses_the_fresh_ceiling() -> None:
    task = json.loads((ROOT / "tasks" / "swarm" / "swarm-find-count.json").read_text(encoding="utf-8"))
    view = _view(ceiling=16384, task_ceiling=30000)
    calls = {"n": 0}

    class FailingClient:
        def call(self, messages):
            calls["n"] += 1
            return {"ok": False, "code": "model.no_response", "text": None, "tool_calls": [], "tokens": None,
                    "request_bytes": 100, "reply_bytes": 0, "latency_ms": None, "attempts": 3, "detail": "down"}

    reprobes = []

    def reprobe(reason):
        reprobes.append(reason)
        view["provider"]["request_ceiling_bytes"] = 8192
        return {"rows": [], "ceiling_bytes": 8192, "sizes": []}

    plan, meta = orch.propose_plan(task, view, FailingClient(), {}, None, None, reprobe)
    assert reprobes == ["proposer-call-failed"], "the re-probe runs once, at the first failed call"
    assert meta["fallback"] is True
    assert plan["facets"][0]["context_bound"] == 8192, "the fallback sizes its facet against the fresh ceiling"
    assert plan["budget_arithmetic"]


def test_a_clean_proposal_never_reprobes() -> None:
    task = json.loads((ROOT / "tasks" / "swarm" / "swarm-find-count.json").read_text(encoding="utf-8"))
    view = _view(ceiling=16384, task_ceiling=30000)
    plan_document = {
        "strategy": "single",
        "facets": [{
            "id": "core-find", "kind": "find", "file": "unattended.py",
            "start_line": 154, "end_line": 306, "context_bound": 12288,
            "result_shape": '{"count": <int>}',
        }],
        "budget_per_facet": 30000,
        "budget_total": 30000,
        "budget_arithmetic": "1 facet x 30000 tokens = 30000, inside the 30000 ceiling",
    }

    class OkClient:
        def call(self, messages):
            return {"ok": True, "code": None, "text": json.dumps(plan_document), "tool_calls": [], "tokens": 10,
                    "request_bytes": 100, "reply_bytes": 200, "latency_ms": 1, "attempts": 1}

    reprobes = []

    def reprobe(reason):
        reprobes.append(reason)
        return None

    plan, meta = orch.propose_plan(task, view, OkClient(), {}, None, None, reprobe)
    assert reprobes == []
    assert meta["fallback"] is False
    assert plan["strategy"] == "single"


def test_the_chain_ledger_counts_one_chain_beside_the_box_guard(tmp_path: Path) -> None:
    held = lib.SPEND_PATH
    lib.SPEND_PATH = tmp_path / "spend.json"
    try:
        chain = tmp_path / "chains" / "swarm-task-r1.json"
        spend = lib.Spend(chain_path=chain)
        spend.add(500)
        spend.add(250)
        assert spend.chain_tokens() == 750
        assert spend.total_tokens() == 750
        other = lib.Spend()
        other.add(1000)
        assert lib.Spend(chain_path=chain).chain_tokens() == 750, "the chain ledger keeps its own total"
        assert lib.Spend(chain_path=chain).total_tokens() == 1750, "the box guard counts every chain"
    finally:
        lib.SPEND_PATH = held


def test_the_resource_view_names_the_chain_and_reads_its_ledger(tmp_path: Path) -> None:
    held = lib.SPEND_PATH
    lib.SPEND_PATH = tmp_path / "spend.json"
    try:
        chain = tmp_path / "chains" / "swarm-task-r1.json"
        spend = lib.Spend(chain_path=chain)
        spend.add(7000)
        task = json.loads((ROOT / "tasks" / "swarm" / "swarm-find-count.json").read_text(encoding="utf-8"))
        view = orch.build_resource_view(spend, task, None, None, chain_id="swarm-swarm-find-count-r1")
        allowance = view["allowance"]
        assert allowance["chain"] == "swarm-swarm-find-count-r1"
        assert allowance["tokens_spent"] == 7000
        assert allowance["task_token_ceiling"] == 30000
        assert allowance["tokens_remaining"] == 23000
        assert allowance["box_guard"]["tokens_spent"] == 7000
    finally:
        lib.SPEND_PATH = held


def test_the_task_allowance_never_charges_the_selector_instrumentation(tmp_path: Path) -> None:
    held = lib.SPEND_PATH
    lib.SPEND_PATH = tmp_path / "spend.json"
    try:
        chain = tmp_path / "chains" / "swarm-task-r1.json"
        spend = lib.Spend(chain_path=chain)
        spend.add(21000, role="proposer")
        spend.add(2000, role="probe")
        spend.add(5000, role="map")
        task = json.loads((ROOT / "tasks" / "swarm" / "swarm-map-codes.json").read_text(encoding="utf-8"))
        view = orch.build_resource_view(spend, task, None, None, chain_id="swarm-swarm-map-codes-r1")
        allowance = view["allowance"]
        assert allowance["tokens_spent"] == 5000, "only the agent work consumes the task allowance"
        assert allowance["instrumentation_tokens"] == 23000
        assert allowance["tokens_remaining"] == 85000
        assert allowance["box_guard"]["tokens_spent"] == 28000, "the box guard counts every token"
        assert spend.chain_tokens() == 28000
        assert spend.chain_agent_tokens() == 5000
    finally:
        lib.SPEND_PATH = held


def test_the_fallback_plan_validates_clean() -> None:
    task = json.loads((ROOT / "tasks" / "swarm" / "swarm-find-count.json").read_text(encoding="utf-8"))
    view = _view(ceiling=16384, task_ceiling=30000)
    fallback = orch.fallback_plan(view, task)
    assert orch.validate_plan(fallback, view) == []
    assert fallback["strategy"] == "single"


def test_the_admission_gate_refuses_over_the_fan_out_cap() -> None:
    gate = orch.AdmissionGate(facet_count=orch.MAX_FACETS + 4, now_s=1_800_000_000)
    admitted = 0
    for index in range(orch.MAX_FACETS + 4):
        node = gate.admit(_facet(facet_id=f"f{index}"), index)
        admitted += 1 if node is not None else 0
    assert admitted == orch.MAX_FACETS
    assert gate.refusals[-1]["code"] == "delegation.fan_out"
    # The parent budget carried MAX_FACETS + 4 calls, so four remain unspent.
    assert gate.remaining() == 4


def test_the_admission_gate_never_spends_past_the_share() -> None:
    gate = orch.AdmissionGate(facet_count=2, now_s=1_800_000_000)
    assert gate.admit(_facet(facet_id="f1"), 0) is not None
    assert gate.admit(_facet(facet_id="f2"), 1) is not None
    node = gate.admit(_facet(facet_id="f3"), 2)
    assert node is None
    assert gate.refusals[-1]["code"] == "delegation.budget_share"
    assert gate.remaining() == 0


def _load(slug: str) -> tuple[dict, dict]:
    task = json.loads((ROOT / "tasks" / "swarm" / f"{slug}.json").read_text(encoding="utf-8"))
    stub = json.loads((ROOT / "fixtures" / f"stub-{slug}.json").read_text(encoding="utf-8"))
    return task, stub


def _run_fixture(slug: str, tmp: Path) -> dict:
    task, stub = _load(slug)
    out = tmp / slug
    out.mkdir(parents=True, exist_ok=True)
    return orch.run_swarm_once(task, out, 1, None, None, stub.get("answers") or {})


def test_the_fixture_find_task_runs_end_to_end(tmp_path: Path) -> None:
    journal = _run_fixture("swarm-find-count", tmp_path)
    assert journal["kind"] == "swarm_run"
    assert journal["plan"]["strategy"] == "single"
    assert journal["provisioning"]["verified"] is True
    assert journal["admission"]["refusals"] == []
    assert len(journal["admission"]["spawns"]) == 1
    find = journal["fold"]["find"]
    assert find["correct"] >= 1
    assert find["expected_count"] == 23
    assert journal["fold"]["waste"]["waste_share"] == 0.0
    assert journal["first_output_ms"] is not None


def test_the_fixture_map_task_runs_end_to_end(tmp_path: Path) -> None:
    journal = _run_fixture("swarm-map-codes", tmp_path)
    assert journal["plan"]["strategy"] == "mapreduce"
    assert journal["admission"]["refusals"] == []
    map_fold = journal["fold"]["map"]
    assert map_fold["covered_recall"] >= 0.99
    assert map_fold["claim_precision_pair"] >= 0.9
    # The sampled partition holds empty facets. Their agents are the measured waste
    # share of a blind partition, bounded by the declared waste bound of the task.
    assert journal["fold"]["waste"]["waste_share"] <= 0.75


def test_the_fixture_mixed_task_runs_end_to_end(tmp_path: Path) -> None:
    journal = _run_fixture("swarm-mixed-codes", tmp_path)
    assert journal["plan"]["strategy"] == "mapreduce"
    find = journal["fold"]["find"]
    map_fold = journal["fold"]["map"]
    assert find["correct"] >= 1 and find["expected_count"] == 23
    assert map_fold["covered_recall"] >= 0.99
    assert map_fold["claim_precision_pair"] >= 0.9


def test_the_quality_blocks_read_the_swarm_journal(tmp_path: Path) -> None:
    import folds

    task, _ = _load("swarm-find-count")
    journal = _run_fixture("swarm-find-count", tmp_path)
    blocks = folds.quality_blocks(task, journal, verdict=None, calls={"tokens_sum": None})
    block = blocks["delegation_quality"]
    assert block["correct_orchestration"] == "single"
    assert block["chosen_strategy"] == "single"
    assert block["strategy_decision"] == "match"
    assert block["decision"] == "match"
    assert block["delegated"] is False
    assert blocks["responsiveness"]["time_to_first_output_ms"] is not None


def test_a_wrong_choice_is_a_named_mismatch(tmp_path: Path) -> None:
    import folds

    task, _ = _load("swarm-find-count")
    journal = _run_fixture("swarm-find-count", tmp_path)
    journal["plan"]["strategy"] = "fanout"
    blocks = folds.quality_blocks(task, journal, verdict=None, calls=None)
    block = blocks["delegation_quality"]
    assert block["strategy_decision"] == "mismatch"
    assert block["finding_code"] == "orchestration.unwarranted"


if __name__ == "__main__":
    import tempfile

    failures = 0
    tests = [(name, value) for name, value in sorted(globals().items()) if name.startswith("test_")]
    tmp_root = Path(tempfile.mkdtemp(prefix="orchestrator-tests-"))
    for index, (name, value) in enumerate(tests):
        try:
            if value.__code__.co_argcount:
                value(tmp_root / f"case-{index}")
            else:
                value()
            print(f"pass {name}")
        except AssertionError as error:
            failures += 1
            print(f"FAIL {name}: {error}")
    print(f"{len(tests) - failures}/{len(tests)} pass")
    sys.exit(1 if failures else 0)
