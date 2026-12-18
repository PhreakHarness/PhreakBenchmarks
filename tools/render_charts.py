"""Render the README benchmark charts from the state file.

The tool reads docs/state/readme-state.json and writes three SVG files to
docs/assets. It uses the standard library only. The output is deterministic.
The same state file renders the same bytes, so a regeneration produces a
diff only when the state changed.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "docs" / "state" / "readme-state.json"
ASSETS_DIR = ROOT / "docs" / "assets"

WIDTH = 720
TEXT = "#1f2937"
MUTED = "#6b7280"
TRACK = "#e5e7eb"
LINE = "#f3f4f6"
FULL = "#16a34a"
PARTIAL = "#d97706"
HELD = "#334155"
CLASS_COLORS = {
    "simple": "#2563eb",
    "medium": "#8b5cf6",
    "complex": "#0d9488",
}
LEVEL_COLORS = {
    "full": FULL,
    "partial": PARTIAL,
    "not consumed": "#9ca3af",
}
SHORT_REPO = {
    "PhreakSpec": "Spec",
    "PhreakCore": "Core",
    "PhreakHost": "Host",
}
SOURCE_NOTE = "Source: docs/state/readme-state.json"
SANS = "system-ui, Segoe UI, sans-serif"
MONO = "ui-monospace, Consolas, Menlo, monospace"


def rect(x: int, y: int, w: float, h: int, fill: str, rx: int = 3) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" '
        f'rx="{rx}" fill="{fill}"/>'
    )


def text(
    x: float,
    y: int,
    body: str,
    size: int = 13,
    fill: str = TEXT,
    weight: str = "normal",
    anchor: str = "start",
    mono: bool = False,
) -> str:
    family = MONO if mono else SANS
    return (
        f'<text x="{x:.2f}" y="{y}" font-size="{size}" fill="{fill}" '
        f'font-weight="{weight}" text-anchor="{anchor}" '
        f'font-family="{family}">{escape(body)}</text>'
    )


def svg_document(height: int, label: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
        f'height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-label="{escape(label)}">\n{body}\n</svg>\n'
    )


def footer(y: int, generated: str) -> str:
    state = f"State of {generated}."
    return text(WIDTH - 24, y, f"{state} {SOURCE_NOTE}", size=11, fill=MUTED, anchor="end")


def title(y: int, body: str) -> str:
    return text(24, y, body, size=16, weight="600")


def render_donut(state: dict) -> str:
    suite = state["suite"]
    by_class = suite["by_class"]
    total = suite["tasks_total"]
    generated = state["generated"]
    cx, cy, radius, stroke = 150, 192, 92, 40
    circumference = 2 * math.pi * radius
    gap = 3.0
    parts = [title(36, "Task coverage by class")]
    start = 0.0
    for name in ("simple", "medium", "complex"):
        count = by_class[name]
        fraction = count / total
        dash = fraction * circumference - gap
        offset = -(start * circumference + gap / 2)
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" '
            f'stroke="{CLASS_COLORS[name]}" stroke-width="{stroke}" '
            f'stroke-dasharray="{dash:.2f} {circumference - dash:.2f}" '
            f'stroke-dashoffset="{offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})"/>'
        )
        start += fraction
    parts.append(text(cx, cy - 4, str(total), size=34, weight="600", anchor="middle"))
    parts.append(text(cx, cy + 18, "tasks", size=13, fill=MUTED, anchor="middle"))
    y = 150
    for name in ("simple", "medium", "complex"):
        parts.append(rect(300, y - 12, 14, 14, CLASS_COLORS[name]))
        parts.append(text(322, y, f"{name} {by_class[name]}"))
        y += 30
    parts.append(rect(300, y - 12, 14, 14, HELD))
    parts.append(text(322, y, f"held out {suite['held_out_total']}", weight="600"))
    parts.append(
        text(322, y + 18, "Scored only in a recorded evaluation.", size=11, fill=MUTED)
    )
    parts.append(text(24, 318, "Comparisons require equal suite digest.", size=12, fill=MUTED))
    parts.append(footer(318, generated))
    return svg_document(330, "Task coverage by class", "\n".join(parts))


def render_roadmap(state: dict) -> str:
    generated = state["generated"]
    stages = state["roadmap"]
    parts = [title(36, "Roadmap progress")]
    y = 66
    for stage in stages:
        progress = stage["progress"]
        parts.append(text(24, y + 18, stage["stage"]))
        parts.append(text(24, y + 32, stage["status"], size=11, fill=MUTED))
        parts.append(rect(200, y + 6, 380, 14, TRACK, rx=7))
        if progress > 0:
            color = FULL if progress >= 100 else PARTIAL
            parts.append(rect(200, y + 6, 380 * progress / 100, 14, color, rx=7))
        parts.append(text(592, y + 18, f"{progress}%", weight="600"))
        y += 40
    parts.append(rect(24, 306, 14, 14, FULL))
    parts.append(text(44, 317, "complete", size=11))
    parts.append(rect(140, 306, 14, 14, PARTIAL))
    parts.append(text(160, 317, "staged", size=11))
    parts.append(rect(250, 306, 14, 14, TRACK))
    parts.append(text(270, 317, "not started", size=11))
    parts.append(footer(338, generated))
    return svg_document(350, "Roadmap progress", "\n".join(parts))


def render_components(state: dict) -> str:
    generated = state["generated"]
    rows = state["components"]
    parts = [title(36, "Harness component coverage")]
    parts.append(text(24, 62, "Component", size=11, fill=MUTED))
    parts.append(text(330, 62, "Landed at", size=11, fill=MUTED))
    parts.append(text(628, 62, "Level", size=11, fill=MUTED))
    y = 74
    for row in rows:
        landed = ", ".join(
            f"{SHORT_REPO.get(item['repository'], item['repository'])} {item['commit']}"
            for item in row["landed"]
        )
        color = LEVEL_COLORS[row["level"]]
        parts.append(text(24, y + 17, row["name"], weight="600"))
        parts.append(text(24, y + 34, row["note"], size=11, fill=MUTED))
        parts.append(text(330, y + 17, landed, size=10, mono=True))
        parts.append(rect(628, y + 2, 68, 18, color, rx=9))
        parts.append(
            text(662, y + 15, row["level"], size=11, fill="#ffffff", weight="600", anchor="middle")
        )
        parts.append(
            f'<line x1="24" y1="{y + 44}" x2="{WIDTH - 24}" y2="{y + 44}" '
            f'stroke="{LINE}" stroke-width="1"/>'
        )
        y += 46
    parts.append(
        text(
            24,
            368,
            "Spec is PhreakSpec. Core is PhreakCore. Host is PhreakHost. "
            "Levels run full, partial, not consumed.",
            size=11,
            fill=MUTED,
        )
    )
    parts.append(footer(386, generated))
    return svg_document(400, "Harness component coverage", "\n".join(parts))


def render_eval_run(state: dict) -> str:
    """The chart of the landed eval-run records. Rendered only when the state carries
    an eval_run section, so the chart shows real records and never a placeholder."""
    eval_run = state["eval_run"]
    records = eval_run.get("records") or []
    newest = records[-1]
    generated = state["generated"]
    mode = newest.get("mode") or "fixture"
    rows = newest.get("results") or []
    parts = [title(36, f"Eval-run results ({mode})")]
    parts.append(text(24, 60, f"Run {newest['run_id']}", size=12, mono=True))
    if mode == "live":
        model = newest.get("model") or "live model"
        provider = newest.get("provider")
        place = f" at provider {provider}" if provider else ""
        note = f"Record of {newest['date']}. Live mode. Model {model}{place}."
    else:
        note = f"Record of {newest['date']}. Fixture mode. The stub model reports no tokens."
    parts.append(text(24, 78, note, size=11, fill=MUTED))
    y = 104
    for row in rows:
        parts.append(text(24, y + 17, row["task"], weight="600"))
        parts.append(text(24, y + 34, f"wall {row['wall_clock_ms']} ms, request {row['request_bytes']} bytes", size=11, fill=MUTED))
        color = FULL if row["status"] == "pass" else ("#9ca3af" if row["status"] == "withheld" else PARTIAL)
        parts.append(rect(620, y + 2, 76, 18, color, rx=9))
        parts.append(
            text(658, y + 15, row["status"], size=11, fill="#ffffff", weight="600", anchor="middle")
        )
        parts.append(
            f'<line x1="24" y1="{y + 44}" x2="{WIDTH - 24}" y2="{y + 44}" '
            f'stroke="{LINE}" stroke-width="1"/>'
        )
        y += 46
    parts.append(
        text(
            24,
            y + 20,
            f"Tasks {newest['tasks']}, passed {newest['passed']}, withheld {newest['withheld']}, "
            f"request bytes {newest['request_bytes']}.",
            size=12,
            weight="600",
        )
    )
    parts.append(
        text(24, y + 38, "Every number comes from the journals the runs wrote.", size=11, fill=MUTED)
    )
    parts.append(footer(y + 62, generated))
    return svg_document(y + 74, f"Eval-run results ({mode})", "\n".join(parts))


def render_eval_efficiency(state: dict) -> str:
    """The efficiency panel of the newest record. It shows tokens per outcome per
    task and, beside each row, the duplicate request ratio and the coordination
    overhead where the record carries them. A member the record does not carry
    shows as n a, never as a guess."""
    eval_run = state["eval_run"]
    records = eval_run.get("records") or []
    newest = records[-1]
    generated = state["generated"]
    mode = newest.get("mode") or "fixture"
    efficiency = newest.get("efficiency") or {}
    rows = [(name, values) for name, values in efficiency.items()]
    parts = [title(36, f"Eval-run efficiency ({mode})")]
    parts.append(text(24, 60, f"Run {newest['run_id']}", size=12, mono=True))
    if mode == "live":
        model = newest.get("model") or "live model"
        note = f"Record of {newest['date']}. Live mode. Model {model}. Tokens per passed scoring rule."
    else:
        note = f"Record of {newest['date']}. Fixture mode. The stub model reports no tokens."
    parts.append(text(24, 78, note, size=11, fill=MUTED))
    parts.append(text(330, 78, "duplicate requests", size=11, fill=MUTED, anchor="middle"))
    parts.append(text(490, 78, "coordination overhead", size=11, fill=MUTED, anchor="middle"))
    y = 100
    scaled = [
        values.get("tokens_per_outcome")
        for _, values in rows
        if isinstance(values.get("tokens_per_outcome"), (int, float))
    ]
    top = max(scaled) if scaled else 0.0
    for name, values in rows:
        tokens = values.get("tokens_per_outcome")
        if isinstance(tokens, (int, float)) and top > 0:
            width = 280 * tokens / top
            parts.append(rect(24, y + 6, max(width, 2), 14, PARTIAL, rx=3))
            label = f"{tokens:.0f}"
        else:
            parts.append(rect(24, y + 6, 280, 14, TRACK, rx=3))
            label = "n a"
        parts.append(text(24, y + 40, name, weight="600"))
        parts.append(text(24 + 288, y + 17, label, size=11, fill=MUTED))
        duplicate = values.get("duplicate_request_ratio")
        duplicate_text = f"{duplicate * 100:.0f}%" if isinstance(duplicate, (int, float)) else "n a"
        overhead = values.get("coordination_overhead_ratio")
        overhead_text = f"{overhead * 100:.0f}%" if isinstance(overhead, (int, float)) else "n a"
        parts.append(text(330, y + 17, duplicate_text, size=12, anchor="middle"))
        parts.append(text(490, y + 17, overhead_text, size=12, anchor="middle"))
        decision = values.get("decision")
        if decision:
            color = FULL if decision == "match" else "#dc2626"
            parts.append(rect(620, y + 4, 76, 16, color, rx=8))
            parts.append(
                text(658, y + 15, decision, size=10, fill="#ffffff", weight="600", anchor="middle")
            )
        parts.append(
            f'<line x1="24" y1="{y + 50}" x2="{WIDTH - 24}" y2="{y + 50}" '
            f'stroke="{LINE}" stroke-width="1"/>'
        )
        y += 62
    parts.append(
        text(
            24,
            y + 20,
            "Tokens per outcome is the token sum over the passed scoring rules. Overhead is the parent spend on turns with no tool call and no answer.",
            size=11,
            fill=MUTED,
        )
    )
    parts.append(
        text(24, y + 38, "Every number folds the journals. A null member shows as n a with its reason in the record.", size=11, fill=MUTED)
    )
    parts.append(footer(y + 62, generated))
    return svg_document(y + 74, f"Eval-run efficiency ({mode})", "\n".join(parts))


def write_chart(path: Path, document: str) -> None:
    path.write_bytes(document.encode("utf-8"))


def main() -> int:
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"state file: cannot read {STATE_PATH}: {error}")
        return 1
    for key in ("generated", "suite", "components", "roadmap"):
        if key not in state:
            print(f"state file: no '{key}' key")
            return 1
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    charts = {
        "tasks-coverage.svg": render_donut(state),
        "roadmap-progress.svg": render_roadmap(state),
        "harness-coverage.svg": render_components(state),
    }
    if "eval_run" in state and state["eval_run"].get("records"):
        charts["eval-run.svg"] = render_eval_run(state)
        if (state["eval_run"]["records"][-1] or {}).get("efficiency"):
            charts["eval-efficiency.svg"] = render_eval_efficiency(state)
    for name, document in charts.items():
        write_chart(ASSETS_DIR / name, document)
    print(f"rendered {len(charts)} charts from state of {state['generated']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
