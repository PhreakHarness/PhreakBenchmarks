"""The owner recovery of a failed peer session at the local door (PhreakSpec #401).

`POST /peers/{pair}/recover` is a thin call to the owner command `peer recover`, which is the native
`peer_recover` step of Services. The checks that come before it are the ones the contract orders ahead of the
prompt and that the native step cannot make: a request that carries any device proof is refused by name, the
body is strict, the pair is a current member of the roster and the head the owner read is the current head.
Each refusal changes nothing and shows no prompt. The prompt itself (Touch ID) is shown by the native step,
on this node, so no approval travels in the request.

The native step looks for an open session before it opens the owner presence custody, so a pair with
nothing to recover answers `peer_recover.no_failed_session` and no prompt can appear for it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from phreak_spec import SpecError
from phreak_spec.canon import strict_loads
from phreak_spec.manifests import schema_validator

from . import _native
from .boot import DEFAULT_ACCESS_GROUP

PROOF_HEADER = b"phreak-operation-proof"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
NATIVE = re.compile(r"([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+): (.*)", re.DOTALL)

# The codes of the native step and the code and status the contract gives each.
NATIVE_CODES: Mapping[str, tuple[int, str]] = {
    "peer.pair_not_enrolled": (404, "peer_recover.not_member"),
    "presence.user_cancelled": (403, "peer_recover.presence_refused"),
    "presence.authentication_failed": (403, "peer_recover.presence_refused"),
    "peer.presence_unavailable": (503, "peer_recover.presence_unavailable"),
    "presence.unavailable": (503, "peer_recover.presence_unavailable"),
    # The store recovery refuses with this code while the pair has a live owner. A failure of the store keeps
    # its own code, `peer.recovery_failed` or the code of the store, and is never reported as a live session.
    "peer.session_live": (409, "peer_recover.session_live"),
}


class PeerRecoverRefusal(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message


def _refuse(status: int, code: str, message: str) -> PeerRecoverRefusal:
    return PeerRecoverRefusal(status, code, message)


def carries_device_proof(headers: list[tuple[bytes, bytes]]) -> bool:
    return any(name.lower() == PROOF_HEADER for name, _ in headers)


def recover(
    data_dir: Path,
    mesh_door: Any,
    pair: str,
    headers: list[tuple[bytes, bytes]],
    raw: bytes,
) -> dict[str, Any]:
    """The 200 answer of the route, or a `PeerRecoverRefusal`. Call it off the event loop."""
    if carries_device_proof(headers):
        raise _refuse(403, "peer_recover.owner_here_only", "only the owner on this node can start a recovery")
    try:
        body = strict_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, SpecError, RecursionError) as error:
        raise _refuse(400, "door.bad_request", "the body is not strict JSON") from error
    if (
        DIGEST.fullmatch(pair) is None
        or not isinstance(body, dict)
        or next(iter(schema_validator("door-local-v2", "PeerRecoverRequest").iter_errors(body)), None)
    ):
        raise _refuse(400, "door.bad_request", "the body does not match PeerRecoverRequest")
    if mesh_door is None:
        raise _refuse(503, "mesh.not_enrolled", "this node has no roster to read")
    try:
        view = mesh_door.recover_view(pair)
    except RuntimeError as error:
        raise _native_refusal(error) from error
    if not view["member"]:
        raise _refuse(404, "peer_recover.not_member", "the device is not a member of the roster")
    if body["roster_head"] != view["head"]:
        raise _refuse(409, "peer_recover.stale_roster_head", "the roster changed since the owner read it")
    try:
        answer = _native.peer_recover(str(data_dir), pair, DEFAULT_ACCESS_GROUP)
    except RuntimeError as error:
        raise _native_refusal(error) from error
    state = answer.get("state")
    if state == "nothing_to_recover":
        raise _refuse(409, "peer_recover.no_failed_session", "the pair holds no open session")
    if state != "recovered" or next(
        iter(schema_validator("door-local-v2", "PeerRecoverResponse").iter_errors(dict(answer))), None
    ):
        raise _refuse(409, "peer.recovery_unknown", "the native step answered an unknown shape")
    return dict(answer)


def _native_refusal(error: RuntimeError) -> PeerRecoverRefusal:
    found = NATIVE.fullmatch(str(error))
    if found is None:
        return _refuse(409, "peer.recovery_failed", "the recovery failed")
    code, message = found.groups()
    if code in NATIVE_CODES:
        status, named = NATIVE_CODES[code]
        return _refuse(status, named, message)
    # Any other code of Services passes by its own name, never as a success.
    return _refuse(409 if code != "peer.platform_unqualified" else 503, code, message)
