"""The structural validator of this repository.

It checks the metrics schema files, every task stub and every eval-run record by
structure. It uses the standard library only, so the check runs on a bare Python 3.12
or later.

Rules:
- A schema file parses and carries its format tag in the title. The v1 file
  carries `phreak.eval-run/v1`. The v2 file carries `phreak.eval-run/v2`.
- A task stub parses and carries the format tag `phreak.task/v1`.
- A task id matches `phreak.task:<slug>` with the slug rules of the house identifier
  policy: lowercase letters, digits and single hyphens.
- A task stub names its class from the taxonomy: simple, medium or complex.
- A task stub carries the members every task must carry since the 2026-12-17
  extension: provisioning, canary and scoring.
- The scoring member carries named assertions. Nothing scores that the suite does not
  declare.
- The optional members held_out and faults are checked by shape when present.
- The optional suite expectation members should_delegate and expected_parallelism
  are checked by shape when present. The quality fold reads them.
- The suite lock file tasks/suite-lock.json is skipped by the task rules and checked
  by the lock rules.
- A record file records/**/record.json validates against the v2 schema with the
  structural validator of this module.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_FORMATS = {
    "metrics.v1.json": "phreak.eval-run/v1",
    "metrics.v2.json": "phreak.eval-run/v2",
}
TASK_FORMAT = "phreak.task/v1"
LOCK_FORMAT = "phreak.suite-lock/v1"
SLUG = re.compile(r"^phreak\.task:[a-z0-9]+(-[a-z0-9]+)*$")
CLASSES = {"simple", "medium", "complex", "swarm"}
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
LOCK_NAME = "suite-lock.json"
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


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
    should_delegate = data.get("should_delegate")
    if should_delegate is not None and not isinstance(should_delegate, bool):
        fail(messages, f"{path}: should_delegate must be a bool when present")
    expected_parallelism = data.get("expected_parallelism")
    if expected_parallelism is not None:
        if not isinstance(expected_parallelism, int) or isinstance(expected_parallelism, bool):
            fail(messages, f"{path}: expected_parallelism must be an integer when present")
        elif expected_parallelism < 1:
            fail(messages, f"{path}: expected_parallelism must be at least 1")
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


def check_lock(path: Path, messages: list[str]) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(messages, f"{path}: does not parse: {error}")
        return
    if data.get("format") != LOCK_FORMAT:
        fail(messages, f"{path}: format must be '{LOCK_FORMAT}'")
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        fail(messages, f"{path}: files must be a non-empty object of path to digest")
        return
    for name, digest in files.items():
        if not isinstance(digest, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None:
            fail(messages, f"{path}: file '{name}' carries no sha256 digest")
    digest = data.get("digest")
    if not isinstance(digest, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None:
        fail(messages, f"{path}: digest must be a sha256 digest")
    version = data.get("suite_version")
    if not isinstance(version, str) or re.fullmatch(r"[0-9]+\.[0-9]+", version) is None:
        fail(messages, f"{path}: suite_version must match major.minor")


# ----- the structural validator for the record schema -----

TYPES = {
    "object": dict,
    "string": str,
    "boolean": bool,
    "array": list,
    "null": type(None),
}


def _type_ok(value: Any, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    expected = TYPES.get(name)
    if expected is None:
        return False
    return isinstance(value, expected)


def validate_instance(value: Any, schema: dict, defs: dict, where: str) -> list[str]:
    """Validate one value against one schema subset. Returns the findings."""
    findings: list[str] = []
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        name = ref.rsplit("/", 1)[1]
        target = defs.get(name)
        if not isinstance(target, dict):
            return [f"{where}: unknown $defs target '{ref}'"]
        return validate_instance(value, target, defs, where)
    types = schema.get("type")
    if types is not None:
        names = types if isinstance(types, list) else [types]
        if not any(_type_ok(value, name) for name in names):
            # A wrong type carries no shape to check further.
            return [f"{where}: type is not one of {names}"]
    if "const" in schema and value != schema["const"]:
        findings.append(f"{where}: value is not the const {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        findings.append(f"{where}: value is not in {schema['enum']}")
    if isinstance(value, str):
        pattern = schema.get("pattern")
        if pattern is not None and re.search(pattern, value) is None:
            findings.append(f"{where}: value does not match {pattern}")
        if schema.get("format") == "date-time" and DATETIME.fullmatch(value) is None:
            findings.append(f"{where}: value is not an ISO date-time")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        if minimum is not None and value < minimum:
            findings.append(f"{where}: value is below the minimum {minimum}")
    if isinstance(value, list):
        min_items = schema.get("minItems")
        if min_items is not None and len(value) < min_items:
            findings.append(f"{where}: list holds fewer than {min_items} items")
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                findings.extend(validate_instance(item, items, defs, f"{where}[{index}]"))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                findings.append(f"{where}: no '{key}' member")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                findings.extend(validate_instance(item, properties[key], defs, f"{where}.{key}"))
            elif additional is False:
                findings.append(f"{where}: member '{key}' is not allowed")
            elif isinstance(additional, dict):
                findings.extend(validate_instance(item, additional, defs, f"{where}.{key}"))
    return findings


def load_schema(root: Path, name: str) -> tuple[dict, dict] | None:
    path = root / "schema" / name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data, data.get("$defs", {})


def check_record(path: Path, schema: tuple[dict, dict] | None, messages: list[str]) -> None:
    if schema is None:
        fail(messages, f"{path}: the v2 schema is missing, so the record is uncheckable")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(messages, f"{path}: does not parse: {error}")
        return
    if data.get("format") != "phreak.eval-run/v2":
        fail(messages, f"{path}: format must be 'phreak.eval-run/v2'")
    body, defs = schema
    for finding in validate_instance(data, body, defs, path.name):
        fail(messages, finding)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    messages: list[str] = []
    schema_count = 0
    schemas: dict[str, tuple[dict, dict]] = {}
    for name, expected in sorted(SCHEMA_FORMATS.items()):
        schema = root / "schema" / name
        if schema.exists():
            check_schema(schema, expected, messages)
            data = json.loads(schema.read_text(encoding="utf-8"))
            schemas[name] = (data, data.get("$defs", {}))
            schema_count += 1
        else:
            fail(messages, f"{schema}: missing")
    tasks = sorted((root / "tasks").rglob("*.json"))
    stubs = [path for path in tasks if path.name != LOCK_NAME]
    locks = [path for path in tasks if path.name == LOCK_NAME]
    if not stubs:
        fail(messages, "tasks: no task stub found")
    for path in stubs:
        check_task(path, messages)
    for path in locks:
        check_lock(path, messages)
    v2 = schemas.get("metrics.v2.json")
    records = sorted((root / "records").rglob("record.json"))
    for path in records:
        check_record(path, v2, messages)
    for message in messages:
        print(message)
    if messages:
        print(f"json structure: {len(messages)} finding(s)")
        return 1
    parts = [f"{schema_count} schemas", f"{len(stubs)} task stubs"]
    if locks:
        parts.append(f"{len(locks)} suite lock")
    if records:
        parts.append(f"{len(records)} record")
    print(f"json structure: clean over {', '.join(parts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
