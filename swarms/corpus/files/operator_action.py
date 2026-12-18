"""Trusted Host startup retains a native issuer and its already bound confined executor.

The local page authenticates the operator before this object issues an exact one-use action.
Request data cannot install or replace either the issuer or the executor's verifier.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import phreak_core
from phreak_executor import ExecutorError
from phreak_spec import SpecError
from phreak_spec.manifests.package_digest import package_digest

OPERATIONS = frozenset({"change_theme", "apply_theme_preset", "set_theme_color"})


class OperatorActions:
    def __init__(
        self,
        issuer: Any,
        executor: Any = None,
        *,
        secret_path: Path | None = None,
        secret: bytes = b"",
        packages: dict[str, str] | None = None,
    ):
        self._issuer = issuer
        self._executor = executor
        self._packages = dict(packages or {})
        self._secret_path = secret_path
        self._secret_digest = hashlib.sha256(secret).digest()
        self._sessions: dict[str, tuple[Any, float]] = {}
        self._lock = threading.Lock()

    def _current_secret(self) -> None:
        if self._secret_path is None:
            return
        try:
            raw = self._secret_path.read_bytes().strip()
            current = hashlib.sha256(raw).digest() == self._secret_digest
            current = current and not self._secret_path.stat().st_mode & 0o077
        except OSError:
            current = False
        if not current:
            self._issuer.shutdown()
            self._sessions.clear()
            raise ValueError("host_user_action.unavailable")

    def login(self, cookie: str, presented: bytes) -> None:
        with self._lock:
            self._current_secret()
            now = time.monotonic()
            for identity, (previous, expiry) in list(self._sessions.items()):
                if now >= expiry:
                    self._issuer.revoke(previous)
                    self._sessions.pop(identity)
            session = self._issuer.login(presented, cookie)
            # Sample before native login: the Host deadline must never outlive Core's
            # independently measured session TTL. Revocation holds this same lock.
            self._sessions[cookie] = (session, now + 900)

    def revoke(self, cookie: str) -> None:
        with self._lock:
            previous = self._sessions.pop(cookie, None)
            if previous is not None:
                self._issuer.revoke(previous[0])

    def active(self, cookie: str) -> bool:
        with self._lock:
            self._current_secret()
            entry = self._sessions.get(cookie)
            return entry is not None and time.monotonic() < entry[1]

    def perform(
        self,
        cookie: str,
        operation: str,
        arguments: dict,
        *,
        effect: Callable[[dict], dict] | None = None,
    ) -> dict:
        if operation not in OPERATIONS or type(arguments) is not dict or self._executor is None:
            raise ValueError("host_user_action.unavailable")
        with self._lock:
            self._current_secret()
            entry = self._sessions.get(cookie)
            if entry is None or time.monotonic() >= entry[1]:
                raise ValueError("host_user_action.session_unavailable")
            session = entry[0]
            # This registry belongs to the already admitted executor selected by trusted startup.
            # Services independently stages and rechecks its complete package before consuming.
            try:
                tool = self._executor._tools().get(operation)
                if tool is None or tool.capability_id != "phreak.general":
                    raise ValueError("host_user_action.unavailable")
                admitted = self._packages.get(tool.capability_id)
                if admitted is None or package_digest(tool.package) != admitted:
                    raise ValueError("host_user_action.unavailable")
            except (ExecutorError, SpecError, OSError) as error:
                raise ValueError("host_user_action.unavailable") from error
            canonical = phreak_core.canonical_json(json.dumps(arguments))
            frozen = json.loads(canonical)
            proof = self._issuer.issue(session, tool.capability_id, admitted, operation, canonical)
            outcome = self._executor.user_action(operation, frozen, proof)
            if effect is None:
                return outcome
            # The confined worker may have run long enough to expire or revoke approval.
            # Keep revocation serialized until the exact requested effect commits.
            self._current_secret()
            if self._sessions.get(cookie) != entry or time.monotonic() >= entry[1]:
                raise ValueError("host_user_action.session_unavailable")
            return effect(outcome)

    def close(self) -> None:
        with self._lock:
            self._issuer.shutdown()
            self._sessions.clear()
