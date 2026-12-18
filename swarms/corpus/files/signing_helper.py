"""The signing helper (credential-items.md section 6.2, PhreakHarness/PhreakSpec#398).

A key that signs is held here, in the process of the device, outside the sandbox. A confined process holds
one end of a connected channel and nothing else: it sends a request that names the key, the tool, the
target, the digest context and the digest of the bytes, and it reads one answer. The helper checks the
request in the order of the contract, opens the key only after every check has passed, signs a statement
it builds itself and returns the signature alone.

Every refusal is a code and a fixed text. No answer, error, log line or exception holds key bytes, a seed
or any part of a statement. The algorithm is ML-DSA-65. A key of another algorithm is refused, and this
version offers no classical lane.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from phreak_spec import canon
from phreak_spec import signing_helper as spec

LOG = logging.getLogger("phreak_host.signing_helper")

MAX_LINE = 8192
TEXTS = {
    "signing.malformed": "the request is not a well formed signing request",
    "signing.not_admitted": "the call is not admitted for this channel",
    "signing.grant_missing": "no grant covers the tool and the target",
    "signing.key_unknown": "no such key",
    "signing.alg_refused": "the key is not an ML-DSA-65 key",
    "signing.failed": "the helper could not sign",
}


class KeyStore(Protocol):
    """Where the private keys live. The helper reaches key material only through `sign`."""

    def algorithm(self, key: str) -> str | None:
        """The algorithm of the key of that name, or None. Does not open the key."""

    def sign(self, key: str, message: bytes) -> bytes:
        """Opens the key, signs the message and drops the key."""


class SeedKeyStore:
    """ML-DSA-65 keys held as seeds in the memory of the helper process. For tests and fixture worlds.

    A Keychain backed store implements the same two methods. `opens` counts how often a key was opened.
    """

    def __init__(self, seeds: dict[str, bytes]) -> None:
        self._seeds = dict(seeds)
        self.opens = 0

    def algorithm(self, key: str) -> str | None:
        return spec.ALG if key in self._seeds else None

    def sign(self, key: str, message: bytes) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

        self.opens += 1
        return MLDSA65PrivateKey.from_seed_bytes(self._seeds[key]).sign(message)

    def public_key(self, key: str) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

        return MLDSA65PrivateKey.from_seed_bytes(self._seeds[key]).public_key().public_bytes_raw()


def _refused(code: str) -> bytes:
    return canon.canonical({"v": 1, "error": code, "message": TEXTS[code]}) + b"\n"


class SigningSession:
    """The checks and the signing for one channel. The channel fixes the agent, the scope and the grants."""

    def __init__(
        self,
        store: KeyStore,
        *,
        agent: str,
        scope: str,
        grants: Sequence[Any],
        admitted: Sequence[tuple[str, str]] | None = None,
        definition_hash: str | None = None,
        clock: Callable[[], int] = lambda: time.time_ns() // 1_000_000,
    ) -> None:
        self._store = store
        self._agent = agent
        self._scope = scope
        self._grants = [dict(row) if isinstance(row, dict) else row for row in grants]
        self._admitted = None if admitted is None else [list(pair) for pair in admitted]
        self._definition_hash = definition_hash
        self._clock = clock

    def answer(self, line: bytes) -> bytes:
        """One request line in, one answer line out. Never raises, and never carries key bytes."""
        failed = False
        reply = b""
        try:
            reply = self._answer(line)
        except Exception:
            failed = True
        if failed:
            # Decided outside the handler so no exception text, which could name a key, is kept.
            return _refused("signing.failed")
        return reply

    def _answer(self, line: bytes) -> bytes:
        try:
            request = canon.strict_loads(line)
        except Exception:
            return _refused("signing.malformed")
        if spec.malformed(request):
            return _refused("signing.malformed")
        key = request["key"]
        # The key store is not asked anything until the request and the grant have passed. The held
        # table here only stands in for the key, and the store is asked after.
        code = spec.refusal(
            request,
            agent=self._agent,
            scope=self._scope,
            grants=self._grants,
            admitted=self._admitted,
            held={key: spec.ALG},
            definition_hash=self._definition_hash,
            now_ms=self._clock(),
        )
        if code is not None:
            return _refused(code)
        algorithm = self._store.algorithm(key)
        if algorithm is None:
            return _refused("signing.key_unknown")
        if algorithm != spec.ALG:
            return _refused("signing.alg_refused")
        signature = self._sign(key, spec.statement(request))
        if signature is None:
            return _refused("signing.failed")
        answer = {"v": 1, "alg": spec.ALG, "key": key, "signature": canon.b64url_encode(signature)}
        return canon.canonical(answer) + b"\n"

    def _sign(self, key: str, message: bytes) -> bytes | None:
        failed = False
        signature = None
        try:
            signature = self._store.sign(key, message)
        except Exception:
            failed = True
        if failed or not isinstance(signature, bytes) or not signature:
            # Decided outside the handler so the store's exception, which may name a key, is not kept.
            LOG.debug("a signing request failed")
            return None
        return signature


class SigningChannel:
    """One connected channel to the helper. `child` is inherited by the confined process."""

    def __init__(self, session: SigningSession) -> None:
        self._session = session
        parent, self.child = socket.socketpair()
        self._parent = parent
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        buffer = b""
        try:
            while True:
                chunk = self._parent.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    self._parent.sendall(self._session.answer(line))
                if len(buffer) > MAX_LINE:
                    self._parent.sendall(_refused("signing.malformed"))
                    return
        except OSError:
            return

    def close(self) -> None:
        for end in (self.child, self._parent):
            try:
                end.close()
            except OSError:
                pass
        self._thread.join(2)


SIGNING_SERVICE = "phreak.signing-key"
SIGNING_ENTROPY = b"phreak.signing-key"
SEED_PREFIX = "ml-dsa-65:"


class PlatformKeyStore:
    """The signing keys on the custody of this platform, through the resolvers of `remote_keys`.

    An item is the text `ml-dsa-65:` and the base64url of the 32 byte seed, held under the handle that the
    grant names. macOS reads a Keychain item (service `phreak.signing-key`), Linux a file of a closed folder
    and Windows a file sealed with the account's DPAPI key. The resolver is only asked after the request and
    the grant have passed (SigningSession), and the seed lives in a local variable for one signature.
    """

    def __init__(self, resolver: Callable[[str], Any] | None = None) -> None:
        if resolver is None:
            resolver = platform_signing_resolver()
        self._resolver = resolver

    def _seed(self, key: str) -> tuple[str, bytes | None]:
        """The algorithm the item names and its seed, or `("", None)` when there is none."""
        failed = False
        text = ""
        try:
            answer = self._resolver(key)
            text = answer["key"]
        except Exception:
            failed = True
        if failed or not isinstance(text, str):
            return "", None
        text = text.strip()
        if not text.startswith(SEED_PREFIX):
            return "other", None
        try:
            seed = canon.b64url_decode(text[len(SEED_PREFIX) :])
        except Exception:
            return "other", None
        return (spec.ALG, seed) if len(seed) == 32 else ("other", None)

    def algorithm(self, key: str) -> str | None:
        algorithm, _seed = self._seed(key)
        return algorithm or None

    def sign(self, key: str, message: bytes) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

        _algorithm, seed = self._seed(key)
        if seed is None:
            raise LookupError("no key")
        return MLDSA65PrivateKey.from_seed_bytes(seed).sign(message)


def platform_signing_resolver() -> Callable[[str], Any]:
    """The resolver of this platform for signing keys. Another service name, folder and entropy keep them
    apart from the remote keys."""
    import sys

    from . import remote_keys

    if sys.platform == "darwin":
        return lambda handle: remote_keys.keychain_key(handle, None, SIGNING_SERVICE)
    folder = remote_keys.default_folder("signing-keys")
    if sys.platform == "win32":
        return lambda handle: remote_keys.dpapi_key(handle, folder, entropy=SIGNING_ENTROPY)
    return lambda handle: remote_keys.file_key(handle, folder)
