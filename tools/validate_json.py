"""The structural validator of this repository.

It checks the metrics schema files and every task stub by structure. It uses the
standard library only, so the check runs on a bare Python 3.12 or later.

Rules:
- A schema file parses and carries its format tag in the title. The v1 file
  carries `phreak.eval-run/v1`. The v2 file carries `phreak.eval-run/v2`.
- A task stub parses and carries the format tag `phreak.task/v1`.
- A task id matches `phreak.task:<slug>` with the slug rules of the house identifier
  policy: lowercase letters, digits and single hyphens.
- A task stub names its class from the taxonomy: simple, medium or complex.
- A task stub carries the members every task must carry since the 2026-12-17
  extension: provisioning, canary and scoring.
- The scoring member carries named assertions. Nothing scores that the suite
  does not declare.
- The optional members held_out and faults are checked by shape when present.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCHEMA_FORMATS = {
    "metrics.v1.json": "phreak.eval-run/v1",
    "metrics.v2.json": "phreak.eval-run/v2",
}
TASK_FORMAT = "phreak.task/v1"
SLUG = re.compile(r"^phreak\.task:[a-z0-9]+(-[a-z0-9]+)*$")
CLASSES = {"simple", "medium", "complex"}
FAULT_KINDS = {"tool_error", "consent_denied", "reservation_conflict"}
TASK_REQUIRED = [
    "format",
    "id",
    "class",
    "title",
    "goal",
    "variants",
    "provisioning",
    "canary",
    "scoring",
]
VARIANT_KEYS = {"fixture", "live"}


def fail(messages: list[str], message: str) -> None:
    messages.append(message)


def check_schema(path: Path, expected: str, messages: list[str]) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(messages, f"{path}: does not parse: {error}")
        return
    title = data.get("title")
    if title != expected:
        fail(messages, f"{path}: title is '{title}' and must be '{expected}'")
    if data.get("$schema") is None:
        fail(messages, f"{path}: no $schema key")
    if data.get("type") != "object":
        fail(messages, f"{path}: the top level type must be object")
    defs = data.get("$defs")
    if not isinstance(defs, dict) or not defs:
        fail(messages, f"{path}: no $defs block")


def check_provisioning(data: dict, path: Path, messages: list[str]) -> None:
    provisioning = data.get("provisioning")
    if not isinstance(provisioning, dict):
        fail(messages, f"{path}: provisioning must be an object with setup and verify")
        return
    setup = provisioning.get("setup")
    if not isinstance(setup, list) or not setup:
        fail(messages, f"{path}: provisioning.setup must be a non-empty list of steps")
    else:
        for step in setup:
            if not isinstance(step, dict) or not isinstance(step.get("step"), str):
                fail(messages, f"{path}: each provisioning.setup entry needs a 'step' string")
    verify = provisioning.get("verify")
    if not isinstance(verify, list) or not verify:
        fail(messages, f"{path}: provisioning.verify must be a non-empty list of checks")
    else:
        for check in verify:
            if not isinstance(check, dict) or not isinstance(check.get("check"), str):
                fail(messages, f"{path}: each provisioning.verify entry needs a 'check' string")


def check_scoring(data: dict, path: Path, messages: list[str]) -> None:
    scoring = data.get("scoring")
    if not isinstance(scoring, dict):
        fail(messages, f"{path}: scoring must be an object with assertions")
        return
    assertions = scoring.get("assertions")
    if not isinstance(assertions, list) or not assertions:
        fail(messages, f"{path}: scoring.assertions must be a non-empty list")
    else:
        for rule in assertions:
            if not isinstance(rule, dict):
                fail(messages, f"{path}: each scoring.assertions entry needs an 'id' and an 'assert' string")
                continue
            if not isinstance(rule.get("id"), str) or not isinstance(rule.get("assert"), str):
                fail(messages, f"{path}: each scoring.assertions entry needs an 'id' and an 'assert' string")
    end_state = scoring.get("end_state")
    if end_state is not None:
        if not isinstance(end_state, list):
            fail(messages, f"{path}: scoring.end_state must be a list when present")
        else:
            for rule in end_state:
                if not isinstance(rule, dict) or not isinstance(rule.get("check"), str):
                    fail(messages, f"{path}: each scoring.end_state entry needs a 'check' string")
    weights = scoring.get("weights")
    if weights is not None and not isinstance(weights, dict):
        fail(messages, f"{path}: scoring.weights must be an object when present")


def check_faults(data: dict, path: Path, messages: list[str]) -> None:
    faults = data.get("faults")
    if faults is None:
        return
    if not isinstance(faults, list) or not faults:
        fail(messages, f"{path}: faults must be a non-empty list when present")
        return
    for fault in faults:
        if not isinstance(fault, dict):
            fail(messages, f"{path}: each faults entry needs id, kind, hits and expects")
            continue
        for key in ("id", "kind", "hits", "expects"):
            if not isinstance(fault.get(key), str):
                fail(messages, f"{path}: each faults entry needs a '{key}' string")
        if fault.get("kind") not in FAULT_KINDS:
            fail(messages, f"{path}: fault kind must be one of {sorted(FAULT_KINDS)}")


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
    canary = data.get("canary")
    if not isinstance(canary, str) or not canary:
        fail(messages, f"{path}: canary must be a non-empty string")
    held_out = data.get("held_out")
    if held_out is not None and not isinstance(held_out, bool):
        fail(messages, f"{path}: held_out must be a bool when present")
    check_provisioning(data, path, messages)
    check_scoring(data, path, messages)
    check_faults(data, path, messages)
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
    schema_count = 0
    for name, expected in sorted(SCHEMA_FORMATS.items()):
        schema = root / "schema" / name
        if schema.exists():
            check_schema(schema, expected, messages)
            schema_count += 1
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
    print(f"json structure: clean over {schema_count} schemas and {len(tasks)} task stubs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
