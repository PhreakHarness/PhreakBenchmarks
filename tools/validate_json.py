"""The structural validator of this repository.

It checks the metrics schema file and every task stub by structure. It uses the
standard library only, so the check runs on a bare Python 3.12 or later.

Rules:
- The schema file parses and carries the format tag `phreak.eval-run/v1` in its title.
- A task stub parses and carries the format tag `phreak.task/v1`.
- A task id matches `phreak.task:<slug>` with the slug rules of the house identifier
  policy: lowercase letters, digits and single hyphens.
- A task stub names its class from the taxonomy: simple, medium or complex.
- A task stub names at least one deterministic checker rule.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCHEMA_FORMAT = "phreak.eval-run/v1"
TASK_FORMAT = "phreak.task/v1"
SLUG = re.compile(r"^phreak\.task:[a-z0-9]+(-[a-z0-9]+)*$")
CLASSES = {"simple", "medium", "complex"}
TASK_REQUIRED = ["format", "id", "class", "title", "goal", "checker", "variants"]
VARIANT_KEYS = {"fixture", "live"}


def fail(messages: list[str], message: str) -> None:
    messages.append(message)


def check_schema(path: Path, messages: list[str]) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(messages, f"{path}: does not parse: {error}")
        return
    title = data.get("title")
    if title != SCHEMA_FORMAT:
        fail(messages, f"{path}: title is '{title}' and must be '{SCHEMA_FORMAT}'")
    if data.get("$schema") is None:
        fail(messages, f"{path}: no $schema key")
    if data.get("type") != "object":
        fail(messages, f"{path}: the top level type must be object")


def check_task(path: Path, messages: list[str]) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(messages, f"{path}: does not parse: {error}")
        return
    if data.get("format") != TASK_FORMAT:
        fail(messages, f"{path}: format must be '{TASK_FORMAT}'")
    task_id = data.get("id")
    if not isinstance(task_id, str) or SLUG.fullmatch(task_id) is None:
        fail(messages, f"{path}: id '{task_id}' does not match the slug rule")
    if data.get("class") not in CLASSES:
        fail(messages, f"{path}: class must be one of {sorted(CLASSES)}")
    for key in TASK_REQUIRED:
        if key not in data:
            fail(messages, f"{path}: no '{key}' key")
    checker = data.get("checker")
    if not isinstance(checker, list) or not checker:
        fail(messages, f"{path}: checker must be a non-empty list of rules")
    else:
        for rule in checker:
            if not isinstance(rule, dict) or not isinstance(rule.get("rule"), str):
                fail(messages, f"{path}: each checker entry needs a 'rule' string")
    variants = data.get("variants")
    if not isinstance(variants, dict) or not variants:
        fail(messages, f"{path}: variants must name at least one of fixture or live")
    else:
        for key, value in variants.items():
            if key not in VARIANT_KEYS or not isinstance(value, bool):
                fail(messages, f"{path}: variant '{key}' is not one of {sorted(VARIANT_KEYS)} with a bool")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    messages: list[str] = []
    schema = root / "schema" / "metrics.v1.json"
    if schema.exists():
        check_schema(schema, messages)
    else:
        fail(messages, f"{schema}: missing")
    tasks = sorted((root / "tasks").rglob("*.json"))
    if not tasks:
        fail(messages, "tasks: no task stub found")
    for path in tasks:
        check_task(path, messages)
    for message in messages:
        print(message)
    if messages:
        print(f"json structure: {len(messages)} finding(s)")
        return 1
    print(f"json structure: clean over the schema and {len(tasks)} task stubs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
