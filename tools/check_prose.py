"""The prose gate of this repository.

The house writing standard is Simplified Technical English (ASD-STE100). The working
rules for this box are: short sentences, the active voice, no semicolons, no em dashes,
no en dashes, no double hyphens used as dashes and no contractions. A fenced code
block holds command syntax and never prose, so its lines carry no banned shape. This
tool reads every Markdown and JSON file in the tree and refuses a banned shape. It
states the file, the line and the rule for every finding, so a writer can repair the
text at once.

The journal files under records/ carry the model output of a run verbatim. That output
is quoted source text and evidence, never written prose, so the standard does not
govern it and this gate skips those files. The record files stay gated.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BANNED = [
    ("semicolon", ";"),
    ("em dash", "—"),
    ("en dash", "–"),
    ("double hyphen", "--"),
]

# A contraction is an apostrophe between letters, as in "don't" and "it's".
CONTRACTION = re.compile(r"[A-Za-z]'[A-Za-z]")

# A Markdown table separator row is made of pipes, hyphens, colons and spaces. The
# hyphens of such a row are table syntax and never dashes in prose.
TABLE_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")

# JSON files carry no prose sentences, so the double hyphen rule would read the
# negation of nothing into them. The dash rules hold for both kinds of file.
JSON_BANNED = [
    ("semicolon", ";"),
    ("em dash", "—"),
    ("en dash", "–"),
]


def check_file(path: Path) -> list[str]:
    findings: list[str] = []
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{path}: file is not UTF-8"]
    rules = JSON_BANNED if path.suffix == ".json" else BANNED
    fenced = False
    for line_number, line in enumerate(text.splitlines(), start=1):
        # A fenced code block holds command syntax and never prose. A double hyphen
        # there is a command switch and not a dash, so the shape rules do not apply.
        if path.suffix == ".md" and line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        separator = TABLE_SEPARATOR.fullmatch(line) is not None
        for name, needle in rules:
            if needle in line and not (separator and needle == "--"):
                findings.append(f"{path}:{line_number}: banned {name}")
        if path.suffix == ".md":
            for match in CONTRACTION.finditer(line):
                findings.append(f"{path}:{line_number}: banned contraction '{match.group(0)}'")
    return findings


def is_journal(path: Path) -> bool:
    """A journal file of a run record: verbatim model output, never written prose."""
    return path.suffix == ".json" and path.name.endswith(".journal.json")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = sorted(
        list(root.rglob("*.md"))
        + list(root.rglob("*.json"))
    )
    files = [path for path in files if ".git" not in path.parts and not is_journal(path)]
    findings: list[str] = []
    for path in files:
        findings.extend(check_file(path))
    for finding in findings:
        print(finding)
    if findings:
        print(f"prose gate: {len(findings)} finding(s)")
        return 1
    print(f"prose gate: clean over {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
