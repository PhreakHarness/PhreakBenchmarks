"""Host-local lifecycle and ephemeral preference state for appearance actions.

The door authenticates the local appearance page before it creates a short-lived session. Each
effect requires a one-use proof bound to its exact Presentation action and arguments. `change_theme`
only opens the customization panel; it is intentionally not a style effect. Host commits accepted
actions here, and the served browser page projects that committed state through the pinned
Presentation `AppearanceStore` adapter.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from typing import Any

PRESETS = frozenset({"graphite", "midnight", "daylight", "ocean", "sunset", "forest"})
COLOR_KEYS = frozenset({"bg", "surface", "primary", "secondary", "text", "muted", "accent"})
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
DEFAULT_PROOF_TTL_SECONDS = 30.0
MAX_PROOF_TTL_SECONDS = 30.0
DEFAULT_SESSION_TTL_SECONDS = 15 * 60.0
MAX_SESSION_TTL_SECONDS = 15 * 60.0
MAX_SESSIONS = 1024
MAX_PROOFS = 4096
MAX_COLOR_CHANGES = 128
PRESET_COLORS = {
    "graphite": {
        "bg": "#121214",
        "surface": "#1B1B1F",
        "primary": "#7C3AED",
        "secondary": "#6E6E78",
        "text": "#ECECEF",
        "muted": "#93939B",
        "accent": "#A78BFA",
    },
    "midnight": {
        "bg": "#0F1221",
        "surface": "#1A1E2E",
        "primary": "#6366F1",
        "secondary": "#8B5CF6",
        "text": "#F3F4F6",
        "muted": "#9CA3AF",
        "accent": "#06B6D4",
    },
    "daylight": {
        "bg": "#F8FAFC",
        "surface": "#FFFFFF",
        "primary": "#4F46E5",
        "secondary": "#7C3AED",
        "text": "#1E293B",
        "muted": "#58667B",
        "accent": "#067590",
    },
    "ocean": {
        "bg": "#0C1222",
        "surface": "#132038",
        "primary": "#0EA5E9",
        "secondary": "#06B6D4",
        "text": "#E2E8F0",
        "muted": "#94A3B8",
        "accent": "#2DD4BF",
    },
    "sunset": {
        "bg": "#1C1017",
        "surface": "#2D1B24",
        "primary": "#F97316",
        "secondary": "#EF4444",
        "text": "#FEF2F2",
        "muted": "#A8A29E",
        "accent": "#FBBF24",
    },
    "forest": {
        "bg": "#0F1A14",
        "surface": "#1A2E22",
        "primary": "#22C55E",
        "secondary": "#10B981",
        "text": "#ECFDF5",
        "muted": "#86EFAC",
        "accent": "#A3E635",
    },
}


class AppearanceActionError(Exception):
    """A user action proof is absent, stale, mismatched, or revoked."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class _Action:
    operation: str
    adapter_method: str
    adapter_arguments: tuple[str, ...]


@dataclass(frozen=True)
class _Proof:
    session: str
    action: _Action
    expires: float


def _luminance(hex_value: str) -> float:
    channels = [int(hex_value[index : index + 2], 16) for index in (1, 3, 5)]

    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: str, second: str) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _foreground(background: str) -> str:
    black, white = "#000000", "#FFFFFF"
    return black if _contrast(black, background) >= _contrast(white, background) else white


def _focus_foreground(colors: dict[str, str]) -> str:
    for candidate in ("#000000", "#FFFFFF"):
        if all(_contrast(candidate, colors[key]) >= 3 for key in ("bg", "surface")):
            return candidate
    raise AppearanceActionError("appearance.contrast_refused")


def _validate_colors(colors: dict[str, str]) -> None:
    for color in colors.values():
        if HEX_COLOR.fullmatch(color) is None:
            raise AppearanceActionError("appearance.invalid_color")
    for background in ("bg", "surface"):
        if _contrast(colors["text"], colors[background]) < 4.5:
            raise AppearanceActionError("appearance.contrast_refused")
        if _contrast(colors["muted"], colors[background]) < 4.5:
            raise AppearanceActionError("appearance.contrast_refused")
        if _contrast(colors["secondary"], colors[background]) < 3:
            raise AppearanceActionError("appearance.contrast_refused")
        if _contrast(colors["accent"], colors[background]) < 3:
            raise AppearanceActionError("appearance.contrast_refused")
        if _contrast(colors["primary"], colors[background]) < 3:
            raise AppearanceActionError("appearance.contrast_refused")
    for fill in ("primary", "secondary"):
        if _contrast(_foreground(colors[fill]), colors[fill]) < 4.5:
            raise AppearanceActionError("appearance.contrast_refused")
    focus = _focus_foreground(colors)
    if any(_contrast(focus, colors[key]) < 3 for key in ("bg", "surface")):
        raise AppearanceActionError("appearance.contrast_refused")


class AppearancePreference:
    """Bounded process-local appearance state committed by the Host action proof."""

    def __init__(self):
        self._lock = threading.RLock()
        self._preset = "graphite"
        self._colors = dict(PRESET_COLORS[self._preset])
        self._changes: list[dict[str, str]] = []
        self._revision = 0
        self._last_action: dict[str, Any] | None = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "preset": self._preset,
                "changes": [dict(change) for change in self._changes],
                "revision": self._revision,
                "last_action": None
                if self._last_action is None
                else {
                    "operation": self._last_action["operation"],
                    "arguments": dict(self._last_action["arguments"]),
                },
            }

    def applyPreset(self, preset: str) -> dict[str, Any]:
        if preset not in PRESETS:
            raise AppearanceActionError("appearance.action_invalid")
        with self._lock:
            self._preset = preset
            self._colors = dict(PRESET_COLORS[preset])
            self._changes.clear()
            self._revision += 1
            self._last_action = {"operation": "apply_theme_preset", "arguments": {"preset": preset}}
            return self.snapshot()

    def setColor(self, color_key: str, hex_value: str) -> dict[str, Any]:
        if color_key not in COLOR_KEYS or HEX_COLOR.fullmatch(hex_value) is None:
            raise AppearanceActionError("appearance.action_invalid")
        canonical = hex_value.upper()
        with self._lock:
            if len(self._changes) >= MAX_COLOR_CHANGES:
                raise AppearanceActionError("appearance.capacity_reached")
            candidate = {**self._colors, color_key: canonical}
            _validate_colors(candidate)
            change = {"color_key": color_key, "hex_value": canonical}
            self._colors = candidate
            self._changes.append(change)
            self._revision += 1
            self._last_action = {
                "operation": "set_theme_color",
                "arguments": dict(change),
            }
            return self.snapshot()


def _nfc_keys(arguments: dict[Any, Any]) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for key, value in arguments.items():
        if not isinstance(key, str):
            raise AppearanceActionError("appearance.action_invalid")
        canonical_key = unicodedata.normalize("NFC", key)
        if canonical_key in normalized:
            raise AppearanceActionError("appearance.action_invalid")
        normalized[canonical_key] = value
    return normalized


def _action(operation: str, arguments: dict[str, Any]) -> _Action:
    if not isinstance(arguments, dict):
        raise AppearanceActionError("appearance.action_invalid")
    normalized = _nfc_keys(arguments)
    if operation == "apply_theme_preset":
        if set(normalized) != {"preset"}:
            raise AppearanceActionError("appearance.action_invalid")
        preset = normalized["preset"]
        if not isinstance(preset, str) or preset not in PRESETS:
            raise AppearanceActionError("appearance.action_invalid")
        return _Action(operation, "applyPreset", (preset,))
    if operation == "set_theme_color":
        if set(normalized) != {"color_key", "hex_value"}:
            raise AppearanceActionError("appearance.action_invalid")
        color_key = normalized["color_key"]
        hex_value = normalized["hex_value"]
        if not isinstance(color_key, str) or color_key not in COLOR_KEYS:
            raise AppearanceActionError("appearance.action_invalid")
        if not isinstance(hex_value, str) or HEX_COLOR.fullmatch(hex_value) is None:
            raise AppearanceActionError("appearance.action_invalid")
        return _Action(operation, "setColor", (color_key, hex_value.upper()))
    # `change_theme(preset=None)` is a panel-opening UI entry, never an appearance effect.
    raise AppearanceActionError("appearance.action_invalid")


def normalize_change_theme_request(arguments: dict[str, Any]) -> str | None:
    """Validate the panel-only `change_theme(preset=None)` request without applying a style."""
    if not isinstance(arguments, dict):
        raise AppearanceActionError("appearance.action_invalid")
    normalized = _nfc_keys(arguments)
    if set(normalized) - {"preset"}:
        raise AppearanceActionError("appearance.action_invalid")
    preset = normalized.get("preset")
    if preset is None:
        return None
    if not isinstance(preset, str) or preset not in PRESETS:
        raise AppearanceActionError("appearance.action_invalid")
    return preset


class AppearanceActionAuthority:
    """One-use action proofs scoped to bounded, expiring, revocable Host sessions."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        proof_ttl: float = DEFAULT_PROOF_TTL_SECONDS,
        session_ttl: float = DEFAULT_SESSION_TTL_SECONDS,
        max_sessions: int = MAX_SESSIONS,
        max_proofs: int = MAX_PROOFS,
    ):
        if (
            not isfinite(proof_ttl)
            or not isfinite(session_ttl)
            or proof_ttl <= 0
            or proof_ttl > MAX_PROOF_TTL_SECONDS
            or session_ttl <= 0
            or session_ttl > MAX_SESSION_TTL_SECONDS
            or type(max_sessions) is not int
            or not 0 < max_sessions <= MAX_SESSIONS
            or type(max_proofs) is not int
            or not 0 < max_proofs <= MAX_PROOFS
        ):
            raise ValueError(
                "TTLs must be finite and within their bounds; capacities must be bounded positive integers"
            )
        self._clock = clock
        self._proof_ttl = proof_ttl
        self._session_ttl = session_ttl
        self._max_sessions = max_sessions
        self._max_proofs = max_proofs
        self._lock = threading.RLock()
        self._sessions: dict[str, float] = {}
        self._proofs: dict[str, _Proof] = {}

    def _sweep(self, now: float) -> None:
        expired_sessions = {session for session, expiry in self._sessions.items() if now >= expiry}
        for session in expired_sessions:
            self._sessions.pop(session, None)
        for token, proof in list(self._proofs.items()):
            if proof.session in expired_sessions or now >= proof.expires:
                self._proofs.pop(token, None)

    def open_authenticated_session(self) -> str:
        """Open only after the trusted Host UI has authenticated the local user."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            if len(self._sessions) >= self._max_sessions:
                raise AppearanceActionError("appearance.capacity_reached")
            session = secrets.token_urlsafe(32)
            self._sessions[session] = now + self._session_ttl
            return session

    def revoke_session(self, session: str) -> None:
        with self._lock:
            self._sessions.pop(session, None)
            for token, proof in list(self._proofs.items()):
                if proof.session == session:
                    self._proofs.pop(token, None)

    def session_active(self, session: str) -> bool:
        with self._lock:
            self._sweep(self._clock())
            return session in self._sessions

    def mint_from_user_action(self, session: str, operation: str, arguments: dict[str, Any]) -> str:
        """Mint only from a trusted explicit UI callback; never for model/rendered tool output."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            if session not in self._sessions:
                raise AppearanceActionError("appearance.session_revoked")
            action = _action(operation, arguments)
            if len(self._proofs) >= self._max_proofs:
                raise AppearanceActionError("appearance.capacity_reached")
            token = secrets.token_urlsafe(32)
            self._proofs[token] = _Proof(session, action, now + self._proof_ttl)
            return token

    def apply_at_effect_point(
        self,
        session: str,
        proof: str,
        operation: str,
        arguments: dict[str, Any],
        adapter: Any,
    ) -> Any:
        """Linearize proof consumption with revocation, then apply the Host effect once."""
        action = _action(operation, arguments)
        with self._lock:
            now = self._clock()
            # Expire sessions first, so an expired/revoked session gets the explicit refusal.
            if session not in self._sessions or now >= self._sessions[session]:
                self._sessions.pop(session, None)
                for token, pending in list(self._proofs.items()):
                    if pending.session == session:
                        self._proofs.pop(token, None)
                raise AppearanceActionError("appearance.session_revoked")
            pending = self._proofs.get(proof)
            if pending is None:
                self._sweep(now)
                raise AppearanceActionError("appearance.proof_invalid")
            if now >= pending.expires:
                self._proofs.pop(proof, None)
                self._sweep(now)
                raise AppearanceActionError("appearance.proof_expired")
            if pending.session != session or pending.action != action:
                raise AppearanceActionError("appearance.proof_mismatch")
            self._sweep(now)
            method = getattr(adapter, action.adapter_method, None)
            if not callable(method):
                raise AppearanceActionError("appearance.adapter_unavailable")
            # Keep the lock across consumption and invocation: revoke/apply are linearized.
            self._proofs.pop(proof)
            return method(*action.adapter_arguments)
