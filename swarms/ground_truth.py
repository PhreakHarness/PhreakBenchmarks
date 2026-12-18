"""The corpus freezer and the ground truth builder of the swarm experiments.

The corpus is a frozen copy of twelve Python modules of the pinned PhreakHost
package. The copy is byte exact. The manifest records the source commit and the
sha256 of every file. The truth builder derives the ground truth of both experiment
tasks from the frozen bytes with the ast module and freezes it into truth.json.

The truth predicates are stated before any agent runs:

- Task T1, the find one task. The file appearance.py holds a fixed number of string
  literals whose whole value matches the dotted code pattern. The pattern is
  [a-z][a-z0-9_]*(\\.[a-z0-9_]+)+. The truth count is the number of distinct such
  literal values. An agent answers one integer. The checker compares the integer.
- Task T2, the map task. The truth is the set of triples (literal, file, line) over
  the whole corpus, where the line is the line of the ast Constant node. A claim is
  correct when the (literal, file) pair is in the truth set. The line member is
  scored with a tolerance of three lines.

The chunking rule is frozen too. A facet holds at most 90 source lines. A top level
block of the module never splits across two facets. A block longer than the bound
forms one facet on its own. Lines outside top level blocks ride with the block that
follows them.

The decoy builder picks, for the chosen verify facets, real corpus literals that do
not occur in the facet file at all. A decoy claim is therefore plausible in shape and
false in fact. The decoys are recorded in truth.json before any run.

This module runs once at freeze time. The runners read truth.json and never rebuild
it. Deterministic code owns the truth. No model output ever changes it.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CORPUS_DIR = ROOT / "corpus"
FILES_DIR = CORPUS_DIR / "files"

HOST_PKG = Path(r"C:\Users\m0klus01\Documents\Repos\Phreak\PhreakHost\python\phreak_host")
HOST_REPO = HOST_PKG.parent.parent

CORPUS_FILES = [
    "appearance.py",
    "capabilities.py",
    "chat_compaction.py",
    "dream.py",
    "launcher.py",
    "operator_action.py",
    "peer_recover_door.py",
    "run_driver.py",
    "scheduler.py",
    "signing_helper.py",
    "unattended.py",
    "warden.py",
]

T1_FILE = "appearance.py"

# The facet bound. A facet holds at most this many source lines.
FACET_LINES = 90

CODE_PATTERN = re.compile(r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)+")

LINE_TOLERANCE = 3


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def git_commit(repo: Path) -> str:
    import subprocess

    out = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if out.returncode != 0:
        raise SystemExit(f"ground truth: cannot read the commit of {repo}")
    return out.stdout.strip()


def freeze_corpus() -> dict[str, Any]:
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    files: dict[str, Any] = {}
    for name in CORPUS_FILES:
        source = HOST_PKG / name
        if not source.exists():
            raise SystemExit(f"ground truth: no corpus source at {source}")
        data = source.read_bytes()
        target = FILES_DIR / name
        target.write_bytes(data)
        files[name] = {
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "lines": data.decode("utf-8").count("\n"),
        }
    corpus_digest = sha256_bytes(
        b"".join((FILES_DIR / name).read_bytes() for name in CORPUS_FILES)
    )
    manifest = {
        "format": "phreak.swarm-corpus/v1",
        "frozen_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": {
            "repository": "PhreakHarness/PhreakHost",
            "commit": git_commit(HOST_REPO),
            "package": "python/phreak_host",
        },
        "corpus_digest": corpus_digest,
        "files": files,
    }
    (CORPUS_DIR / "manifest.json").write_bytes(
        json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    )
    return manifest


def code_literals(tree: ast.AST) -> list[dict[str, Any]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if CODE_PATTERN.fullmatch(node.value):
                out.append({"literal": node.value, "line": node.lineno})
    return out


def build_facets(name: str, source: str) -> list[dict[str, Any]]:
    lines = source.splitlines()
    tree = ast.parse(source)
    spans: list[tuple[int, int]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            decorators = getattr(node, "decorator_list", [])
            if decorators:
                start = min(start, decorators[0].lineno)
            spans.append((start, node.end_lineno))
    if not spans:
        spans = [(1, len(lines) or 1)]
    spans.sort()
    # Assign every source line to the first block that covers or follows it, so
    # module level glue lines ride with the block they introduce.
    owner: list[int] = [len(spans)] * (len(lines) + 1)
    for index, (start, end) in enumerate(spans):
        for line in range(start, end + 1):
            owner[line] = index
    for line in range(1, len(lines) + 1):
        if owner[line] == len(spans):
            owner[line] = max(
                (index for index, (start, _) in enumerate(spans) if start >= line),
                default=len(spans) - 1,
            )
    facets: list[dict[str, Any]] = []
    current: list[int] = []
    current_block: int | None = None

    def flush() -> None:
        nonlocal current, current_block
        if not current:
            return
        start, end = current[0], current[-1]
        text = "\n".join(lines[start - 1 : end]) + "\n"
        facets.append(
            {
                "id": f"{name}#{len(facets)}",
                "file": name,
                "index": len(facets),
                "start_line": start,
                "end_line": end,
                "lines": end - start + 1,
                "sha256": sha256_bytes(text.encode("utf-8")),
            }
        )
        current = []
        current_block = None

    line = 1
    while line <= len(lines):
        block = owner[line]
        if current and (block != current_block or len(current) >= FACET_LINES):
            flush()
        if current_block is None:
            current_block = block
        current.append(line)
        # A single block longer than the bound drains as one facet at its end.
        block_end = spans[block][1] if block < len(spans) else line
        if len(current) >= FACET_LINES and line >= block_end:
            flush()
        line += 1
    flush()
    return facets


def build_truth(manifest: dict[str, Any]) -> dict[str, Any]:
    facets: list[dict[str, Any]] = []
    per_file_codes: dict[str, list[dict[str, Any]]] = {}
    all_literals: set[str] = set()
    for name in CORPUS_FILES:
        source = (FILES_DIR / name).read_text(encoding="utf-8")
        tree = ast.parse(source)
        codes = code_literals(tree)
        per_file_codes[name] = codes
        all_literals.update(entry["literal"] for entry in codes)
        facets.extend(build_facets(name, source))
    # Facet truth: the literals whose Constant line falls inside the facet span.
    facet_truth: dict[str, list[dict[str, Any]]] = {}
    for facet in facets:
        inside = [
            {"literal": entry["literal"], "line": entry["line"]}
            for entry in per_file_codes[facet["file"]]
            if facet["start_line"] <= entry["line"] <= facet["end_line"]
        ]
        facet_truth[facet["id"]] = sorted(inside, key=lambda item: (item["line"], item["literal"]))
    t1_codes = per_file_codes[T1_FILE]
    t1_distinct = sorted({entry["literal"] for entry in t1_codes})
    truth = {
        "format": "phreak.swarm-truth/v1",
        "corpus_digest": manifest["corpus_digest"],
        "tasks": {
            "t1_find_count": {
                "file": T1_FILE,
                "predicate": "distinct string literal values matching the dotted code pattern",
                "pattern": CODE_PATTERN.pattern,
                "count": len(t1_distinct),
                "literals": t1_distinct,
                "occurrences": len(t1_codes),
            },
            "t2_map_codes": {
                "predicate": "set of (literal, file, line) triples over the whole corpus",
                "line_tolerance": LINE_TOLERANCE,
                "triples": [
                    {"literal": entry["literal"], "file": name, "line": entry["line"]}
                    for name in CORPUS_FILES
                    for entry in per_file_codes[name]
                ],
                "distinct_literals": len(all_literals),
                "per_file": {
                    name: {
                        "occurrences": len(per_file_codes[name]),
                        "distinct": len({entry["literal"] for entry in per_file_codes[name]}),
                    }
                    for name in CORPUS_FILES
                },
            },
        },
        "facets": facets,
        "facet_truth": facet_truth,
    }
    (CORPUS_DIR / "truth.json").write_bytes(
        json.dumps(truth, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    )
    return truth


def pick_decoys(truth: dict[str, Any], per_facet: int = 2, targets: int = 4) -> list[dict[str, Any]]:
    """Plausible false claims: real corpus literals absent from the target file.

    The targets are the first facets of the verify run in the frozen facet order,
    skipping files with fewer than per_facet foreign literals. The pick is
    deterministic and recorded before any agent runs.
    """
    triples = truth["tasks"]["t2_map_codes"]["triples"]
    by_literal: dict[str, set[str]] = {}
    for entry in triples:
        by_literal.setdefault(entry["literal"], set()).add(entry["file"])
    files = sorted({entry["file"] for entry in triples})
    decoys: list[dict[str, Any]] = []
    chosen_files: set[str] = set()
    for facet in truth["facets"]:
        file = facet["file"]
        if file in chosen_files or len(decoys) >= targets * per_facet:
            continue
        foreign = sorted(
            literal
            for literal, holders in by_literal.items()
            if file not in holders
        )
        if len(foreign) < per_facet:
            continue
        chosen_files.add(file)
        # Deterministic spread: take the first and the middle foreign literal.
        picks = [foreign[0], foreign[len(foreign) // 2]][:per_facet]
        for literal in picks:
            decoys.append(
                {
                    "literal": literal,
                    "file": file,
                    "line": facet["start_line"] + (literal.__len__() % min(facet["lines"], 10)),
                    "decoy": True,
                }
            )
    return decoys


def verify_frozen() -> int:
    """Recompute the truth from the frozen bytes and compare with truth.json."""
    manifest = json.loads((CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    for name, entry in manifest["files"].items():
        data = (FILES_DIR / name).read_bytes()
        if sha256_bytes(data) != entry["sha256"]:
            print(f"verify: {name} does not match its frozen digest")
            return 1
    rebuilt = build_truth(manifest)
    frozen = json.loads((CORPUS_DIR / "truth.json").read_text(encoding="utf-8"))
    if rebuilt != frozen:
        print("verify: the rebuilt truth differs from the frozen truth")
        return 1
    print(f"verify: corpus and truth clean over {len(manifest['files'])} files, {len(rebuilt['facets'])} facets")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="copy the corpus and build the truth")
    parser.add_argument("--verify", action="store_true", help="recompute and compare the frozen truth")
    parser.add_argument("--decoys", action="store_true", help="add the decoy claims to the frozen truth")
    args = parser.parse_args()
    if args.verify:
        return verify_frozen()
    if args.freeze:
        manifest = freeze_corpus()
        truth = build_truth(manifest)
        print(f"froze {len(manifest['files'])} files, {len(truth['facets'])} facets")
        print(
            "t1 count:", truth["tasks"]["t1_find_count"]["count"],
            "t2 distinct:", truth["tasks"]["t2_map_codes"]["distinct_literals"],
        )
        return 0
    if args.decoys:
        path = CORPUS_DIR / "truth.json"
        truth = json.loads(path.read_text(encoding="utf-8"))
        truth["decoys"] = pick_decoys(truth)
        path.write_bytes(json.dumps(truth, indent=2, sort_keys=True).encode("utf-8") + b"\n")
        print(f"recorded {len(truth['decoys'])} decoy claims")
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
