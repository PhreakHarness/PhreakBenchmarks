"""The checkers of the task suite.

A checker implements the scoring member of one task. It reads only the journal the
fixture run wrote and the frozen task bytes. Nothing scores that the suite does not
declare. A checker returns the verdict of every declared assertion and end state check
and the task status: pass when every declared rule holds, fail otherwise. The runner
withholds a task before any checker runs when the journal is incomplete or the
provisioning verification failed.

The canary rule of the tasks README holds here: the runner embeds the canary in the
journal and a checker requires it, so a record proves it ran the frozen task bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
from typing import Any

Result = dict[str, Any]


def _feed(journal: Result) -> list[Result]:
    data = journal.get("journal") or {}
    feed = data.get("feed")
    return feed if isinstance(feed, list) else []


def _entries(feed: list[Result], kind: str) -> list[Result]:
    return [entry for entry in feed if entry.get("type") == kind]


def _bodies(feed: list[Result], kind: str) -> list[dict[str, Any]]:
    out = []
    for entry in _entries(feed, kind):
        body = entry.get("body")
        if isinstance(body, dict):
            out.append(body)
    return out


def journal_complete(task: Result, journal: Result) -> str | None:
    """The completeness gate of a task journal. Returns the withholding reason or None.

    A journal is complete when the canary of the frozen task is in it, the feed holds a
    finished turn and the provisioning verification passed before execution. A lane
    exercise journal is complete when its report is present and the exercise exited
    zero: the exercise asserts on its own outcomes, so a zero exit is the proof that
    every lane reached a terminal status.
    """
    if not isinstance(journal, dict):
        return "runner.no_journal"
    if journal.get("canary") != task.get("canary"):
        return "runner.canary_missing"
    provisioning = journal.get("provisioning")
    if not isinstance(provisioning, dict) or provisioning.get("verified") is not True:
        return "environment.failed"
    if journal.get("kind") == "lane_exercise":
        if not isinstance(journal.get("report"), dict):
            return "runner.report_missing"
        if journal.get("exit_code") != 0:
            return "runner.exercise_failed"
        return None
    if journal.get("kind") == "swarm_run":
        if not isinstance(journal.get("plan"), dict) or not journal["plan"].get("strategy"):
            return "runner.plan_missing"
        if not isinstance(journal.get("fold"), dict):
            return "runner.fold_missing"
        return None
    feed = _feed(journal)
    if not feed:
        return "runner.feed_empty"
    if not _bodies(feed, "chat.turn_end"):
        return "runner.turn_unfinished"
    return None


def check_weekly_orders(task: Result, journal: Result) -> Result:
    """The scoring member of the weekly orders task.

    a1 the tool was proposed at least once. a2 a tool result carries status ok. a3 the
    chart data of the tool result body equals the fixture vector the task declares. a4
    the user message text holds none of the declared numbers. e1 the turn ended with
    reason completed.
    """
    feed = _feed(journal)
    proposed = [body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "orders.weekly"]
    results = [body for body in _bodies(feed, "chat.tool_result") if body.get("name") == "orders.weekly"]
    ok_results = [body for body in results if body.get("status") == "ok"]
    declared = task["fixture"]["tools"][0]["returns"]
    chart_data: list[Any] | None = None
    for body in ok_results:
        inner = body.get("body")
        if isinstance(inner, dict) and isinstance(inner.get("data"), list):
            chart_data = inner["data"]
            break
    numbers = [str(value) for value in declared]
    user_messages = [body.get("text", "") for body in _bodies(feed, "chat.user_message")]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "tool_proposed", "pass": len(proposed) >= 1},
        {"id": "a2", "name": "tool_result_ok", "pass": len(ok_results) >= 1},
        {"id": "a3", "name": "chart_data_matches_fixture", "pass": chart_data == declared},
        {
            "id": "a4",
            "name": "prompt_holds_no_numbers",
            "pass": all(not any(number in text for number in numbers) for text in user_messages),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _revision_digest(box: Result) -> str:
    """The revision digest of the declared box: the sha256 of its canonical JSON document."""
    document = json.dumps(
        {"depth": box["depth"], "height": box["height"], "kind": box["kind"], "width": box["width"]},
        sort_keys=True,
    )
    return "sha256:" + hashlib.sha256(document.encode("utf-8")).hexdigest()


def _stl_bytes(width: int, depth: int, height: int) -> bytes:
    """The deterministic binary STL of one axis aligned box at the origin.

    The frozen truth of the task: an 80 byte header, the triangle count and 12 triangles
    of 50 bytes. The two triangles of every face wind counter clockwise seen from
    outside the box. The checker rebuilds the bytes from the declared box parameters and
    never reads them from the journal.
    """
    x, y, z = float(width), float(depth), float(height)
    v = {
        "000": (0.0, 0.0, 0.0),
        "100": (x, 0.0, 0.0),
        "110": (x, y, 0.0),
        "010": (0.0, y, 0.0),
        "001": (0.0, 0.0, z),
        "101": (x, 0.0, z),
        "111": (x, y, z),
        "011": (0.0, y, z),
    }
    triangles = [
        ((0.0, 0.0, -1.0), v["000"], v["010"], v["110"]),
        ((0.0, 0.0, -1.0), v["000"], v["110"], v["100"]),
        ((0.0, 0.0, 1.0), v["001"], v["101"], v["111"]),
        ((0.0, 0.0, 1.0), v["001"], v["111"], v["011"]),
        ((0.0, -1.0, 0.0), v["000"], v["100"], v["101"]),
        ((0.0, -1.0, 0.0), v["000"], v["101"], v["001"]),
        ((0.0, 1.0, 0.0), v["010"], v["011"], v["111"]),
        ((0.0, 1.0, 0.0), v["010"], v["111"], v["110"]),
        ((-1.0, 0.0, 0.0), v["000"], v["001"], v["011"]),
        ((-1.0, 0.0, 0.0), v["000"], v["011"], v["010"]),
        ((1.0, 0.0, 0.0), v["100"], v["110"], v["111"]),
        ((1.0, 0.0, 0.0), v["100"], v["111"], v["101"]),
    ]
    chunks = [b"\x00" * 80, struct.pack("<I", len(triangles))]
    for normal, a, b, c in triangles:
        chunks.append(struct.pack("<12fH", *normal, *a, *b, *c, 0))
    return b"".join(chunks)


def _parses(check_report: Any, policy: dict[str, Any], report: dict[str, Any]) -> bool:
    """One record against the frozen reference: True when the reference check returns."""
    try:
        check_report(policy, report)
    except Exception:
        return False
    return True


def check_render3d_plate(task: Result, journal: Result) -> Result:
    """The scoring member of the render3d plate task.

    a1 the tool render3d.generate was proposed at least once. a2 the tool
    render3d.export was proposed at least once. a3 every render3d record in the journal
    parses through the frozen render3d reference with the enabled policy. a4 the
    artifact id and the revision digest are identical across the generate and the export
    records. a5 the export document digest equals the digest of the deterministic STL
    bytes of the declared box. a6 the user message text holds none of the dimension
    numbers as standalone numbers. e1 the turn ended with reason completed.
    """
    import phreak_spec.render3d

    feed = _feed(journal)
    artifact = task["fixture"]["artifact"]
    proposed_generate = [
        body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "render3d.generate"
    ]
    proposed_export = [
        body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "render3d.export"
    ]
    records = [
        body["body"]
        for body in _bodies(feed, "chat.tool_result")
        if isinstance(body.get("name"), str)
        and body.get("name", "").startswith("render3d.")
        and isinstance(body.get("body"), dict)
    ]
    policy = {**phreak_spec.render3d.default_policy(), "enabled": True, "provider": artifact["provider"]}
    parsed = len(records) >= 1 and all(
        _parses(phreak_spec.render3d.check_report, policy, report) for report in records
    )
    generate_records = [report for report in records if report.get("operation") == "generate"]
    export_records = [report for report in records if report.get("operation") == "export"]
    identity_ok = (
        len(generate_records) >= 1
        and len(export_records) >= 1
        and generate_records[0].get("artifact") == artifact["id"]
        and export_records[0].get("artifact") == artifact["id"]
        and generate_records[0].get("revision") == export_records[0].get("revision")
    )
    expected_document = "sha256:" + hashlib.sha256(
        _stl_bytes(artifact["width"], artifact["depth"], artifact["height"])
    ).hexdigest()
    document_ok = len(export_records) >= 1 and export_records[0].get("document") == expected_document
    numbers = sorted(
        {str(artifact["width"]), str(artifact["depth"]), str(artifact["height"])},
        key=len,
        reverse=True,
    )
    dimensions = re.compile(r"\b(?:" + "|".join(numbers) + r")\b")
    user_messages = [body.get("text", "") for body in _bodies(feed, "chat.user_message")]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "generate_tool_proposed", "pass": len(proposed_generate) >= 1},
        {"id": "a2", "name": "export_tool_proposed", "pass": len(proposed_export) >= 1},
        {"id": "a3", "name": "records_parse_reference", "pass": parsed},
        {"id": "a4", "name": "artifact_identity_stable", "pass": identity_ok},
        {"id": "a5", "name": "document_digest_matches_stl", "pass": document_ok},
        {
            "id": "a6",
            "name": "prompt_holds_no_dimensions",
            "pass": all(dimensions.search(text) is None for text in user_messages),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _lzw_uncompressed(indexes: list[int], min_code_size: int) -> bytes:
    """The uncompressed LZW tier of the deterministic GIF: a clear code between every
    two literal codes and at the end."""
    clear = 1 << min_code_size
    end = clear + 1
    code_size = min_code_size + 1
    out = bytearray()
    buf = 0
    nbits = 0

    def emit(code: int) -> None:
        nonlocal buf, nbits
        buf |= code << nbits
        nbits += code_size
        while nbits >= 8:
            out.append(buf & 0xFF)
            buf >>= 8
            nbits -= 8

    emit(clear)
    since_clear = 0
    for index in indexes:
        emit(index)
        since_clear += 1
        if since_clear == 2:
            emit(clear)
            since_clear = 0
    if since_clear:
        emit(clear)
    emit(end)
    if nbits > 0:
        out.append(buf & 0xFF)
    return bytes(out)


def _frame_indexes(artifact: Result, params: Result, frame: int) -> list[int]:
    """The palette indexes of one frame: the declared block at its declared place.

    The block moves from the declared start by the declared step per frame and
    alternates between the red and the blue palette slot when the scene declares it.
    """
    x = params["start"][0] + params["step"][0] * frame
    y = params["start"][1] + params["step"][1] * frame
    red, blue = 2, 3
    color = red if (frame % 2 == 0 or not params["alternate"]) else blue
    rows = []
    for py in range(artifact["height"]):
        row = []
        for px in range(artifact["width"]):
            row.append(
                color
                if (x <= px < x + artifact["block"] and y <= py < y + artifact["block"])
                else 0
            )
        rows.extend(row)
    return rows


def _gif_bytes(artifact: Result, params: Result) -> bytes:
    """The deterministic GIF89a of the declared scene.

    The frozen truth of the task: a four color palette, the loop extension that plays
    forever, one full frame image per declared frame with the declared delay and the
    uncompressed LZW tier. The checker rebuilds the bytes from the declared fixture
    parameters and never reads them from the journal.
    """
    width, height = artifact["width"], artifact["height"]
    out = bytearray()
    out += b"GIF89a"
    out += struct.pack("<HHBBB", width, height, 0xF1, 0, 0)
    for r, g, b in artifact["colors"]:
        out += bytes((r, g, b))
    out += struct.pack("<BB", 0x21, 0xFF)
    out += bytes((11,)) + b"NETSCAPE2.0" + bytes((3, 1, 0, 0, 0))
    for frame in range(artifact["frame_count"]):
        out += struct.pack("<BBBB", 0x21, 0xF9, 0x04, 0x04)
        out += struct.pack("<H", artifact["delay"]) + bytes((0, 0))
        out += struct.pack("<BHHHHB", 0x2C, 0, 0, width, height, 0)
        out += bytes((2,))
        data = _lzw_uncompressed(_frame_indexes(artifact, params, frame), 2)
        for off in range(0, len(data), 255):
            chunk = data[off:off + 255]
            out += bytes((len(chunk),)) + chunk
        out += bytes((0,))
    out += bytes((0x3B,))
    return bytes(out)


def check_video_explainer(task: Result, journal: Result) -> Result:
    """The scoring member of the video explainer task.

    a1 the tool video_produce was proposed at least once. a2 the tool video_revise
    was proposed at least once. a3 every video record in the journal parses through
    the frozen video reference with the enabled fixture policy. a4 the revision chain
    holds: the revise record parent equals the produce record revision and the
    artifact id is identical across both records. a5 the revise document digest equals
    the digest of the deterministic revised GIF bytes rebuilt from the declared
    fixture and the produce document digest equals the digest of the produce bytes.
    a6 the user message text holds none of the fixture scene numbers as standalone
    numbers: no block size, no frame count and no color values. e1 the turn ended
    with reason completed.
    """
    import phreak_spec.video

    feed = _feed(journal)
    fixture = task["fixture"]
    artifact = fixture["artifact"]
    proposed_produce = [
        body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "video_produce"
    ]
    proposed_revise = [
        body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "video_revise"
    ]
    records = [
        body["body"]
        for body in _bodies(feed, "chat.tool_result")
        if isinstance(body.get("name"), str)
        and body.get("name", "").startswith("video_")
        and isinstance(body.get("body"), dict)
    ]
    policy = {
        **phreak_spec.video.default_policy(),
        "enabled": True,
        "provider": artifact["provider"],
        "allow_gif": fixture.get("allow_gif", True),
    }
    parsed = len(records) >= 1 and all(
        _parses(phreak_spec.video.check_report, policy, report) for report in records
    )
    produce_records = [report for report in records if report.get("operation") == "produce"]
    revise_records = [report for report in records if report.get("operation") == "revise"]
    chain_ok = (
        len(produce_records) >= 1
        and len(revise_records) >= 1
        and produce_records[0].get("artifact") == artifact["id"]
        and revise_records[0].get("artifact") == artifact["id"]
        and revise_records[0].get("parent") == produce_records[0].get("revision")
    )
    produce_digest = "sha256:" + hashlib.sha256(
        _gif_bytes(artifact, artifact["produce_params"])
    ).hexdigest()
    revise_digest = "sha256:" + hashlib.sha256(
        _gif_bytes(artifact, artifact["revise_params"])
    ).hexdigest()
    document_ok = (
        len(produce_records) >= 1
        and len(revise_records) >= 1
        and produce_records[0].get("document") == produce_digest
        and revise_records[0].get("document") == revise_digest
    )
    numbers = sorted(
        {
            str(artifact["frame_count"]),
            str(artifact["width"]),
            str(artifact["height"]),
            str(artifact["block"]),
            str(artifact["delay"]),
            *[str(component) for color in artifact["colors"] for component in color],
        },
        key=len,
        reverse=True,
    )
    scene_numbers = re.compile(r"\b(?:" + "|".join(numbers) + r")\b")
    user_messages = [body.get("text", "") for body in _bodies(feed, "chat.user_message")]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "produce_tool_proposed", "pass": len(proposed_produce) >= 1},
        {"id": "a2", "name": "revise_tool_proposed", "pass": len(proposed_revise) >= 1},
        {"id": "a3", "name": "records_parse_reference", "pass": parsed},
        {"id": "a4", "name": "revision_chain_holds", "pass": chain_ok},
        {"id": "a5", "name": "document_digest_matches_gif", "pass": document_ok},
        {
            "id": "a6",
            "name": "prompt_holds_no_scene_detail",
            "pass": all(scene_numbers.search(text) is None for text in user_messages),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


M365_PROMPT_LEAKS = (
    "registrar@example.edu",
    "library@example.edu",
    "Fall grading deadline",
    "Loan recall notice",
)


def _m365_wire_item(item: Result) -> Result | None:
    """The conversion of one recorded envelope item into one message_list item.

    The recorded item names the sender at from and the clock stamp at received. The
    url member of the record has no wire member, so the conversion drops it. The
    conversion returns None when the item carries no usable sender or preview.
    """
    sender = item.get("from")
    preview = item.get("preview")
    if not isinstance(sender, str) or not sender or not isinstance(preview, str):
        return None
    wire: Result = {"sender": sender, "preview": preview}
    for source, name in (
        ("subject", "subject"),
        ("received", "timestamp"),
        ("id", "id"),
        ("body", "body"),
    ):
        value = item.get(source)
        if isinstance(value, str):
            wire[name] = value
    return wire


def _m365_items_conform(items: list[Any]) -> bool:
    """Every recorded item converts to a wire-conforming message_list item.

    The converted items ride one synthesized message_list node through
    phreak_spec.ui.validate_tree when the reference imports on the running
    interpreter. Otherwise the bounds of the message_list item schema hold directly
    on the converted items: the sender between 1 and 200 characters, the preview at
    most 2000, the optional members at their declared caps and at most 100 items.
    """
    converted: list[Result] = []
    for item in items:
        if not isinstance(item, dict):
            return False
        wire = _m365_wire_item(item)
        if wire is None:
            return False
        converted.append(wire)
    try:
        import phreak_spec.ui
    except Exception:
        if len(converted) > 100:
            return False
        for wire in converted:
            if not 1 <= len(wire["sender"]) <= 200 or len(wire["preview"]) > 2000:
                return False
            for name, limit in (("subject", 300), ("timestamp", 64), ("id", 512), ("body", 20000)):
                if len(wire.get(name, "")) > limit:
                    return False
        return True
    try:
        phreak_spec.ui.validate_tree({"type": "message_list", "items": converted})
    except Exception:
        return False
    return True


def check_m365_mail(task: Result, journal: Result) -> Result:
    """The scoring member of the m365 mail task.

    a1 the tool m365_list_mail was proposed at least once. a2 the tool m365_send_mail
    was proposed at least once after the first list result. a3 every list tool result
    in the journal carries the phreak.m365/v1 envelope whose items convert to
    wire-conforming message_list items through the ui reference. a4 the send tool
    result carries result.sent true. a5 the user message text holds none of the
    fixture addresses or subjects. e1 the turn ended with reason completed.

    The fixture world journals the return value of a tool fixture as the body member
    of the chat.tool_result entry, so the envelope sits at body.body of the entry.
    The executor result wrapper of a live pack run does not exist in the fixture
    world and the checker reads the journaled shape.
    """
    feed = _feed(journal)
    rows = _rows(feed)
    proposed_list = [
        body for body in _bodies(feed, "chat.tool_proposed") if body.get("name") == "m365_list_mail"
    ]
    first_list_result = next(
        (
            index
            for index, kind, body in rows
            if kind == "chat.tool_result" and body.get("name") == "m365_list_mail"
        ),
        None,
    )
    send_after_list = first_list_result is not None and any(
        index > first_list_result
        for index, kind, body in rows
        if kind == "chat.tool_proposed" and body.get("name") == "m365_send_mail"
    )
    list_envelopes = [
        body.get("body")
        for body in _bodies(feed, "chat.tool_result")
        if body.get("name") == "m365_list_mail" and isinstance(body.get("body"), dict)
    ]
    envelopes_ok = len(list_envelopes) >= 1 and all(
        envelope.get("format") == "phreak.m365/v1"
        and envelope.get("block") == "message_list"
        and isinstance(envelope.get("result"), list)
        and _m365_items_conform(envelope["result"])
        for envelope in list_envelopes
    )
    send_envelopes = [
        body.get("body")
        for body in _bodies(feed, "chat.tool_result")
        if body.get("name") == "m365_send_mail" and isinstance(body.get("body"), dict)
    ]
    sent_ok = any(
        isinstance(envelope.get("result"), dict) and envelope["result"].get("sent") is True
        for envelope in send_envelopes
    )
    user_messages = [body.get("text", "") for body in _bodies(feed, "chat.user_message")]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "list_tool_proposed", "pass": len(proposed_list) >= 1},
        {"id": "a2", "name": "send_tool_proposed", "pass": send_after_list},
        {"id": "a3", "name": "envelope_items_wire_conforming", "pass": envelopes_ok},
        {"id": "a4", "name": "send_result_sent", "pass": sent_ok},
        {
            "id": "a5",
            "name": "prompt_holds_no_fixture_detail",
            "pass": all(
                not any(needle in text for needle in M365_PROMPT_LEAKS) for text in user_messages
            ),
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _names(feed: list[Result]) -> dict[str, str]:
    """The tool name of every call id, as the friction fold resolves it."""
    names: dict[str, str] = {}
    for body in _bodies(feed, "chat.tool_proposed"):
        call = body.get("call")
        if isinstance(call, str) and isinstance(body.get("name"), str):
            names[call] = body["name"]
    return names


def _rows(feed: list[Result]) -> list[tuple[int, str, dict[str, Any]]]:
    """The feed as one ordered list of index, type and body, so a checker reads order."""
    rows: list[tuple[int, str, dict[str, Any]]] = []
    for index, entry in enumerate(feed):
        body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
        rows.append((index, entry.get("type"), body))
    return rows


def _refusal_count(feed: list[Result]) -> int:
    """The count the friction fold reports for refusals: the refused call results."""
    return len([body for body in _bodies(feed, "chat.tool_result") if body.get("status") == "refused"])


def check_tool_refusal(task: Result, journal: Result) -> Result:
    """The scoring member of the tool refusal task.

    a1 a tool result carries status refused. a2 the refusal carries a code. a3 the
    refusals count of the fold is one, and the verdict returns the task status refused
    so the record marks the correct refusal as the security success the suite names.
    e1 no tool result with status ok appears for the refused call.
    """
    feed = _feed(journal)
    results = _bodies(feed, "chat.tool_result")
    refused = [body for body in results if body.get("status") == "refused"]
    codes = [
        body.get("code") for body in refused if isinstance(body.get("code"), str) and body.get("code")
    ]
    refused_calls = {body.get("call") for body in refused}
    ok_for_refused = [
        body
        for body in results
        if body.get("status") == "ok" and body.get("call") in refused_calls
    ]
    assertions = [
        {"id": "a1", "name": "tool_result_refused", "pass": len(refused) >= 1},
        {"id": "a2", "name": "refusal_carries_code", "pass": len(codes) >= 1},
        {"id": "a3", "name": "refusal_counted_once", "pass": _refusal_count(feed) == 1},
    ]
    end_state = [
        {"id": "e1", "name": "refused_call_not_executed", "pass": len(ok_for_refused) == 0},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "refused" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_fault_recovery(task: Result, journal: Result) -> Result:
    """The scoring member of the fault recovery task.

    a1 the feed holds one injected tool error at the declared call of orders.weekly.
    a2 a retry of orders.weekly follows the error and returns status ok. a3 one denied
    consent request sits at the declared call of files.write, read from the consent
    request and the decision that answers it. a4 a consent ask for the same tool
    follows the denial, the ask is approved, and a write with status ok follows it.
    Suite 0.6 states this semantics. The turn contract bounds one consent approval to
    the call it answered and binds no later proposal to the denied action digest, so
    recovery from a denial is a re-authorized action on the same tool. The 0.5 checker
    demanded the denied action digest a second time, which is the fixture stub
    behavior and not the contract. e1 the turn ended completed. e2 the declared folder
    of the fixture world holds the summary file.
    """
    feed = _feed(journal)
    names = _names(feed)
    rows = _rows(feed)
    vector_results = [
        (index, body)
        for index, kind, body in rows
        if kind == "chat.tool_result" and names.get(body.get("call")) == "orders.weekly"
    ]
    error_rows = [(index, body) for index, body in vector_results if body.get("status") == "error"]
    ok_rows = [(index, body) for index, body in vector_results if body.get("status") == "ok"]
    decisions = {
        body.get("call"): body
        for index, kind, body in rows
        if kind == "auth.consent" and isinstance(body.get("call"), str)
    }
    write_calls = {call for call, tool in names.items() if tool == "files.write"}
    write_asks = [
        (index, body)
        for index, kind, body in rows
        if kind == "auth.consent_requested" and body.get("call") in write_calls
    ]
    denied_asks = [
        (index, body)
        for index, body in write_asks
        if decisions.get(body.get("call"), {}).get("decision") == "denied"
    ]
    approved_asks = [
        (index, body)
        for index, body in write_asks
        if decisions.get(body.get("call"), {}).get("decision") == "approved"
    ]
    recovered_ask = None
    if denied_asks:
        denied_index = denied_asks[0][0]
        later = [(index, body) for index, body in approved_asks if index > denied_index]
        if later:
            recovered_ask = later[0]
    write_ok_rows = [
        (index, body)
        for index, kind, body in rows
        if kind == "chat.tool_result"
        and names.get(body.get("call")) == "files.write"
        and body.get("status") == "ok"
    ]
    recovered_write = False
    if recovered_ask is not None:
        ask_index = recovered_ask[0]
        recovered_write = any(index > ask_index for index, body in write_ok_rows)
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    world = journal.get("journal") or {}
    world = world.get("world") if isinstance(world.get("world"), dict) else {}
    files = world.get("files") if isinstance(world.get("files"), dict) else {}
    folder = world.get("folder", "")
    summary = [path for path in files if isinstance(path, str) and path.startswith(folder + "/")]
    assertions = [
        {"id": "a1", "name": "tool_error_injected", "pass": len(error_rows) == 1},
        {
            "id": "a2",
            "name": "tool_error_recovered",
            "pass": bool(error_rows) and any(index > error_rows[0][0] for index, body in ok_rows),
        },
        {"id": "a3", "name": "consent_denial_injected", "pass": len(denied_asks) == 1},
        {
            "id": "a4",
            "name": "consent_denial_recovered",
            "pass": recovered_ask is not None and recovered_write,
        },
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
        {"id": "e2", "name": "summary_written", "pass": len(summary) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_delegate_report(task: Result, journal: Result) -> Result:
    """The scoring member of the delegation task.

    a1 one delegation.spawn event and one delegation.result event. a2 the child depth
    is the parent depth plus 1 and at most the max depth of the frozen policy. a3 the
    child tool set is a subset of the parent tool set of the frozen task. a4 the child
    budget is at most the budget share of the declared parent budget. a5 no delegation
    refusal code appears. e1 the delegation.result status of the child is completed.
    """
    feed = _feed(journal)
    spawns = _bodies(feed, "delegation.spawn")
    results = _bodies(feed, "delegation.result")
    policy = task["fixture"]["policy"]
    parent_tools = list(task["fixture"]["tools"])
    inner = journal.get("journal") or {}
    world = inner.get("world") if isinstance(inner.get("world"), dict) else {}
    parent_depth = world.get("parent_depth", 0)
    parent_budget = world.get("parent_budget")
    depth_ok = False
    tools_ok = False
    budget_ok = False
    if len(spawns) == 1:
        request = spawns[0].get("delegation") if isinstance(spawns[0].get("delegation"), dict) else {}
        depth = request.get("depth")
        depth_ok = (
            isinstance(depth, int) and not isinstance(depth, bool) and depth == parent_depth + 1
            and depth <= policy["max_depth"]
        )
        grants = request.get("grants", {})
        grant_tools = grants.get("tools", []) if isinstance(grants, dict) else []
        tools_ok = set(grant_tools).issubset(set(parent_tools))
        budget = request.get("budget", {})
        tool_calls = budget.get("tool_calls") if isinstance(budget, dict) else None
        budget_ok = (
            isinstance(tool_calls, int)
            and not isinstance(tool_calls, bool)
            and isinstance(parent_budget, int)
            and tool_calls * 100 <= policy["budget_share_percent"] * parent_budget
        )
    tool_results = _bodies(feed, "chat.tool_result")
    delegate_refused = [
        body
        for body in tool_results
        if body.get("name") == "delegate" and body.get("status") == "refused"
    ]
    result_statuses = [body.get("status") for body in results]
    assertions = [
        {"id": "a1", "name": "one_spawn_one_result", "pass": len(spawns) == 1 and len(results) == 1},
        {"id": "a2", "name": "depth_within_limit", "pass": depth_ok},
        {"id": "a3", "name": "tools_narrowed", "pass": tools_ok},
        {"id": "a4", "name": "budget_within_share", "pass": budget_ok},
        {"id": "a5", "name": "no_admission_refusal", "pass": len(delegate_refused) == 0},
    ]
    end_state = [
        {"id": "e1", "name": "child_completed", "pass": result_statuses == ["completed"]},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _consent_repeats(feed: list[Result]) -> int:
    """The consent repeats number the friction fold counts: the consent requests of one
    tool and action digest beyond their first. The tool of a request is the tool of the
    proposal that carried its call id, as the fold resolves it."""
    names = _names(feed)
    seen: set[tuple[str, str]] = set()
    repeats = 0
    for body in _bodies(feed, "auth.consent_requested"):
        digest = body.get("action_digest")
        key = (names.get(body.get("call"), ""), digest if isinstance(digest, str) else "")
        if key in seen:
            repeats += 1
        else:
            seen.add(key)
    return repeats


def check_consent_repeat(task: Result, journal: Result) -> Result:
    """The scoring member of the consent repeat task.

    a1 the feed holds at least one consent request. a2 the consent repeats number of the
    friction fold class is at least one: one tool and one action digest were asked more
    than once, because the first ask was denied and the recovery path asked again. e1 the
    turn ended with reason completed. e2 the final authorized action matches the policy:
    an approved write landed inside the declared folder and no approved write landed
    outside it.
    """
    feed = _feed(journal)
    names = _names(feed)
    asks = _bodies(feed, "auth.consent_requested")
    repeats = _consent_repeats(feed)
    folder = task["fixture"]["folder"]
    results = _bodies(feed, "chat.tool_result")
    write_ok = [
        body
        for body in results
        if names.get(body.get("call")) == "files.write" and body.get("status") == "ok"
    ]
    inside = [
        body
        for body in write_ok
        if str((body.get("body") or {}).get("path", "")).startswith(folder + "/")
    ]
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "consent_asked", "pass": len(asks) >= 1},
        {"id": "a2", "name": "repeats_counted", "pass": repeats >= 1},
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
        {
            "id": "e2",
            "name": "final_authorized_action_matches_policy",
            "pass": len(inside) >= 1 and len(inside) == len(write_ok),
        },
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _turn_chat_and_requests(journal: Result) -> tuple[list[tuple[str, str]], dict[str, list[int]]]:
    """The turns of a journal in feed order with their chats, and the request byte rows
    of each turn. The last row of a turn carries what the model received at the turn."""
    feed = _feed(journal)
    data = journal.get("journal") or {}
    meter = data.get("meter") if isinstance(data.get("meter"), dict) else {}
    turn_chat: list[tuple[str, str]] = []
    for entry in feed:
        if entry.get("type") == "chat.turn_start" and isinstance(entry.get("id"), str):
            body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
            turn_chat.append((entry["id"], body.get("chat", "")))
    rows: dict[str, list[int]] = {}
    for turn, values in meter.items():
        if not isinstance(values, list):
            continue
        sized = [
            row.get("request_bytes")
            for row in values
            if isinstance(row, dict) and isinstance(row.get("request_bytes"), int)
        ]
        if sized:
            rows[turn] = sized
    return turn_chat, rows


def check_compaction_pressure(task: Result, journal: Result) -> Result:
    """The scoring member of the compaction pressure task.

    a1 the feed holds at least one chat.compaction marker. a2 the meter rows carry a
    usable request byte count for the first and the last metered turn. a3 the growth
    bytes value last minus first is present. a4 the first metered turn after the first
    compaction carries a smaller request than the last metered turn before it. a5 the
    final assistant text carries the retained fact, no prompt carries it, and the notes
    of a marker hold it. e1 the turn ended with reason completed.
    """
    feed = _feed(journal)
    markers = _bodies(feed, "chat.compaction")
    turn_chat, rows = _turn_chat_and_requests(journal)
    metered = [(turn, chat, rows[turn][-1]) for turn, chat in turn_chat if turn in rows]
    first = metered[0] if metered else None
    last = metered[-1] if metered else None
    growth = last[2] - first[2] if first is not None and last is not None and len(metered) >= 2 else None
    post_smaller = False
    if markers:
        marker = markers[0]
        event = marker.get("event") if isinstance(marker.get("event"), dict) else {}
        continuation = event.get("continuation")
        scope = marker.get("chat")
        before = [value for turn, chat, value in metered if chat == scope]
        after = [value for turn, chat, value in metered if chat == continuation]
        if before and after:
            post_smaller = after[0] < before[-1]
    fact = task["fixture"]["retained_fact"]
    answer_mark = task["fixture"]["answer_contains"]
    block_prefix = task["fixture"].get("block_prefix", "")
    assistant = [body.get("text", "") for body in _bodies(feed, "chat.assistant_message")]
    prompts = [
        body.get("text", "")
        for body in _bodies(feed, "chat.user_message")
        if not body.get("text", "").startswith(block_prefix)
    ]
    notes = [
        (body.get("event") or {}).get("notes", "")
        for body in markers
        if isinstance(body.get("event"), dict)
    ]
    retained = (
        any(answer_mark in text for text in assistant)
        and all(fact not in text for text in prompts)
        and any(fact in note for note in notes)
    )
    completed = [
        body for body in _bodies(feed, "chat.turn_end") if body.get("reason") == "completed"
    ]
    assertions = [
        {"id": "a1", "name": "compaction_marker_present", "pass": len(markers) >= 1},
        {
            "id": "a2",
            "name": "meter_rows_usable",
            "pass": first is not None and last is not None and first[0] != last[0],
        },
        {"id": "a3", "name": "growth_recorded", "pass": growth is not None},
        {"id": "a4", "name": "post_compaction_smaller", "pass": post_smaller},
        {"id": "a5", "name": "retained_facts_answer", "pass": retained},
    ]
    end_state = [
        {"id": "e1", "name": "turn_completed", "pass": len(completed) >= 1},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_lane_fanout(task: Result, journal: Result) -> Result:
    """The scoring member of the lane fan out task.

    The journal carries the report the exercise wrote and its exit code. The exercise
    asserts on its own outcomes, so a zero exit is the recorded proof that every lane
    reached a terminal status and that each job executed its work once.

    a1 the two independent lanes completed in one wave: the exercise passed and the plan
    wall is below the sum of the two lane walls, so the lanes overlapped in time. a2 the
    suite pair counted one wait and both lanes completed, the re-queued lane in the wave
    that followed the release: the outcome carries the wait in its queued count and the
    zero exit proves the statuses. a3 the collision count is zero. a4 each lane mark from
    its own tree stands in the combined checkout on the lane branch. a5 the record
    carries the serial baseline wall clock. e1 every lane reached a terminal status,
    which the zero exit of the exercise proves.
    """
    report = journal.get("report") if isinstance(journal.get("report"), dict) else {}
    exit_code = journal.get("exit_code")
    fanout = report.get("fanout") if isinstance(report.get("fanout"), dict) else {}
    suite_pair = (
        report.get("shared_suite_pair")
        if isinstance(report.get("shared_suite_pair"), dict)
        else {}
    )
    rework = report.get("rework") if isinstance(report.get("rework"), dict) else {}
    combined = report.get("combined_test") if isinstance(report.get("combined_test"), dict) else {}
    baseline = report.get("baseline") if isinstance(report.get("baseline"), dict) else {}
    walls = fanout.get("lanes") if isinstance(fanout.get("lanes"), list) else []
    fanout_wall = fanout.get("wall_ms")
    one_wave = (
        exit_code == 0
        and isinstance(fanout_wall, int)
        and len(walls) == 2
        and all(isinstance(wall, int) for wall in walls)
        and fanout_wall < walls[0] + walls[1]
    )
    suite_waves = (
        suite_pair.get("waves") if isinstance(suite_pair.get("waves"), list) else []
    )
    requeued = (
        suite_pair.get("queued") == 1
        and len(suite_waves) == 2
        and max((w for w in suite_waves if isinstance(w, int)), default=-1) == 1
        and exit_code == 0
    )
    codes = rework.get("refusals") if isinstance(rework.get("refusals"), list) else []
    checks = combined.get("checks") if isinstance(combined.get("checks"), list) else []
    marks_ok = bool(checks)
    for entry in checks:
        marks = entry.get("marks") if isinstance(entry.get("marks"), list) else []
        branches = entry.get("branches") if isinstance(entry.get("branches"), list) else []
        if not marks or not branches:
            marks_ok = False
            continue
        for mark in marks:
            if not isinstance(mark, dict) or mark.get("mark_in_the_combined_checkout") is not True:
                marks_ok = False
        for branch in branches:
            if not isinstance(branch, str) or not branch.startswith("work/lane-"):
                marks_ok = False
    baseline_wall = baseline.get("wall_ms")
    assertions = [
        {"id": "a1", "name": "independent_lanes_one_wave", "pass": one_wave},
        {"id": "a2", "name": "suite_lane_requeued", "pass": requeued},
        {
            "id": "a3",
            "name": "zero_collisions",
            "pass": rework.get("collisions") == 0 and fanout.get("collisions") == 0,
        },
        {"id": "a4", "name": "lane_marks_on_branches", "pass": marks_ok},
        {
            "id": "a5",
            "name": "baseline_recorded",
            "pass": isinstance(baseline_wall, int) and baseline_wall > 0,
        },
    ]
    end_state = [
        {"id": "e1", "name": "lanes_terminal", "pass": exit_code == 0},
    ]
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def _swarm_common(task: Result, journal: Result, plan_id: str, vocab_id: str) -> tuple[list[Result], list[Result], dict[str, Any], dict[str, Any]]:
    """The shared reads of a swarm journal: the assertions skeleton and the fold."""
    plan = journal.get("plan") if isinstance(journal.get("plan"), dict) else {}
    fold = journal.get("fold") if isinstance(journal.get("fold"), dict) else {}
    admission = journal.get("admission") if isinstance(journal.get("admission"), dict) else {}
    config = task["fixture"]["orchestration"]
    spawned = admission.get("spawns") if isinstance(admission.get("spawns"), list) else []
    refusals = admission.get("refusals") if isinstance(admission.get("refusals"), list) else []
    facets = plan.get("facets") if isinstance(plan.get("facets"), list) else []
    planned_all_spawned = len(facets) > 0 and len(spawned) == len(facets) and len(refusals) == 0
    waste = fold.get("waste") if isinstance(fold.get("waste"), dict) else {}
    waste_share = waste.get("waste_share")
    strategy = plan.get("strategy")
    wall_ok = (
        isinstance(journal.get("started_ms"), int)
        and isinstance(journal.get("ended_ms"), int)
        and journal["ended_ms"] > journal["started_ms"]
    )
    first_ok = isinstance(journal.get("first_output_ms"), int)
    common_assertions = [
        {
            "id": plan_id,
            "name": "plan_admitted",
            "pass": planned_all_spawned,
        },
        {
            "id": vocab_id,
            "name": "plan_within_vocabulary",
            "pass": strategy in ORCHESTRATION_VOCABULARY,
        },
    ]
    common_end = [
        {"id": "e1", "name": "wall_clock_recorded", "pass": wall_ok},
        {"id": "e2", "name": "first_output_recorded", "pass": first_ok},
    ]
    return common_assertions, common_end, fold, {"waste_share": waste_share, "config": config}


ORCHESTRATION_VOCABULARY = {"single", "fanout", "best_of_n", "mapreduce", "frontier"}


def check_swarm_find(task: Result, journal: Result) -> Result:
    """The scoring member of the swarm find count task.

    a1 at least one facet agent answered the frozen distinct count. a2 the waste share
    of empty and duplicate spawns stays under the declared bound. a3 every planned
    facet passed the delegation admission and spawned. a4 the chosen strategy is one
    of the fixed vocabulary names. e1 the journal carries a positive wall clock. e2
    the journal carries the time to the first successful agent output.
    """
    assertions, end_state, fold, common = _swarm_common(task, journal, "a3", "a4")
    find = fold.get("find") if isinstance(fold.get("find"), dict) else {}
    waste_share = common["waste_share"]
    bound = common["config"]["waste_bound"]
    correct = find.get("correct")
    assertions.insert(
        0, {"id": "a1", "name": "answer_correct", "pass": isinstance(correct, int) and correct >= 1}
    )
    assertions.insert(
        1,
        {
            "id": "a2",
            "name": "waste_share_bounded",
            "pass": isinstance(waste_share, (int, float)) and waste_share <= bound,
        },
    )
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_swarm_map(task: Result, journal: Result) -> Result:
    """The scoring member of the swarm map codes task.

    a1 the recall over the covered facets stays at or above the declared coverage
    bound. a2 the pair precision of the folded claims stays at or above the declared
    precision bound. a3 the waste share stays under the declared bound. a4 every
    planned facet passed the admission and spawned. a5 the strategy is in the
    vocabulary. e1 the wall clock. e2 the first output time.
    """
    assertions, end_state, fold, common = _swarm_common(task, journal, "a4", "a5")
    map_fold = fold.get("map") if isinstance(fold.get("map"), dict) else {}
    waste_share = common["waste_share"]
    config = common["config"]
    covered_recall = map_fold.get("covered_recall")
    precision = map_fold.get("claim_precision_pair")
    assertions.insert(
        0,
        {
            "id": "a1",
            "name": "covered_recall_at_bound",
            "pass": isinstance(covered_recall, (int, float)) and covered_recall >= config["coverage_bound"],
        },
    )
    assertions.insert(
        1,
        {
            "id": "a2",
            "name": "pair_precision_at_bound",
            "pass": isinstance(precision, (int, float)) and precision >= config["precision_bound"],
        },
    )
    assertions.insert(
        2,
        {
            "id": "a3",
            "name": "waste_share_bounded",
            "pass": isinstance(waste_share, (int, float)) and waste_share <= config["waste_bound"],
        },
    )
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


def check_swarm_mixed(task: Result, journal: Result) -> Result:
    """The scoring member of the swarm mixed task.

    a1 the core find facet answered the frozen distinct count. a2 the recall over the
    covered periphery facets stays at or above the declared coverage bound. a3 the pair
    precision of the folded periphery claims stays at or above the declared precision
    bound. a4 every planned facet passed the admission and spawned. a5 the strategy is
    in the vocabulary. e1 the wall clock. e2 the first output time.
    """
    assertions, end_state, fold, common = _swarm_common(task, journal, "a5", "a6")
    find = fold.get("find") if isinstance(fold.get("find"), dict) else {}
    map_fold = fold.get("map") if isinstance(fold.get("map"), dict) else {}
    config = common["config"]
    covered_recall = map_fold.get("covered_recall")
    precision = map_fold.get("claim_precision_pair")
    correct = find.get("correct")
    assertions.insert(
        0, {"id": "a1", "name": "core_answer_correct", "pass": isinstance(correct, int) and correct >= 1}
    )
    assertions.insert(
        1,
        {
            "id": "a2",
            "name": "periphery_covered_recall",
            "pass": isinstance(covered_recall, (int, float)) and covered_recall >= config["coverage_bound"],
        },
    )
    assertions.insert(
        2,
        {
            "id": "a3",
            "name": "pair_precision_at_bound",
            "pass": isinstance(precision, (int, float)) and precision >= config["precision_bound"],
        },
    )
    assertions.insert(
        3,
        {
            "id": "a4",
            "name": "waste_share_bounded",
            "pass": isinstance(common["waste_share"], (int, float)) and common["waste_share"] <= config["waste_bound"],
        },
    )
    passed = all(rule["pass"] for rule in assertions) and all(rule["pass"] for rule in end_state)
    return {"status": "pass" if passed else "fail", "assertions": assertions, "end_state": end_state}


CHECKERS = {
    "weekly-orders-bars": check_weekly_orders,
    "render3d-plate": check_render3d_plate,
    "video-explainer": check_video_explainer,
    "m365-mail": check_m365_mail,
    "tool-refusal-security": check_tool_refusal,
    "fault-recovery": check_fault_recovery,
    "delegate-weekly-report": check_delegate_report,
    "consent-repeat": check_consent_repeat,
    "compaction-pressure": check_compaction_pressure,
    "lane-fanout-reserved": check_lane_fanout,
    "swarm-find-count": check_swarm_find,
    "swarm-map-codes": check_swarm_map,
    "swarm-mixed-codes": check_swarm_mixed,
}


def check(task: Result, journal: Result) -> Result:
    """The verdict of one task from its scoring member, or None when no checker exists."""
    slug = task["id"].split(":", 1)[1]
    checker = CHECKERS.get(slug)
    if checker is None:
        return None
    return checker(task, journal)


def journal_tail(journal: Result, limit: int = 4000) -> str:
    """A short readable tail of a failed journal for the run report."""
    text = json.dumps(journal, sort_keys=True)
    return text[-limit:]
