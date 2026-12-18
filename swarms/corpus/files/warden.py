"""The embedded warden adapter: the durable budget holder bound to the host's admission boundary.

The adapter is a discovered component (`phreak.warden.embedded`, implements `warden`) that the
boot constructs from the host's own configuration. The construction follows the Services
recipe: one persistent holder database per trusted host authority, provisioned once with
`create`, the member and grant balances registered before admission, and `BudgetHolder.committer`
bound to a host-owned `BudgetSource`. The paired run drives a real LETS receipt through the
native `admit_receipt` boundary with this adapter's committer and audits the durable record.

The trusted context is a dual-key document per the pinned LETS pq-authority-v2 contract:
the configured case supplies the grant chain and the `BudgetContext` carries the owner
grant key and the distinct budget-spend key. The archived single-key vector document is a
frozen negative under that contract and is refused at construction. The enrolled producer
(Services#56) replaces the document as the trusted source when its composition lands; the
adapter's construction is the part that persists.
"""

from __future__ import annotations

import json
import threading
from base64 import urlsafe_b64decode
from pathlib import Path
from typing import Any

ADAPTER = "phreak.warden.embedded"
REMOTE_ADAPTER = "phreak.warden.remote"
SPEND_LEDGER_FILE = "budget-spend-ledger.sqlite3"


def manifest() -> dict[str, Any]:
    return {
        "format": "phreak.service/v1",
        "id": ADAPTER,
        "version": "0.1.0",
        "layer": 3,
        "implements": ["warden"],
        "provides_controls": [],
        "config_schema": None,
    }


def remote_manifest() -> dict[str, Any]:
    return {**manifest(), "id": REMOTE_ADAPTER}


def remote_available() -> bool:
    """Whether the remote adapter and the LETS carrier it needs are importable."""
    try:
        import lets_warden  # noqa: F401
        import phreak_warden_remote  # noqa: F401
    except ImportError:
        return False
    return True


def available() -> bool:
    """Whether the embedded provider and its LETS verifier are importable."""
    try:
        import lets_verify  # noqa: F401
        import phreak_warden_embedded  # noqa: F401
    except ImportError:
        return False
    return True


class WardenAdapter:
    """The constructed adapter: the durable holder and its native admission committer."""

    def __init__(self, holder: Any, committer: Any) -> None:
        self.holder = holder
        self.committer = committer

    def commit_receipt(self, wire: bytes | str, action: str, request: str) -> Any:
        """Admit exact receipt bytes through the native boundary with the bound committer."""
        import phreak_core

        return phreak_core.admit_receipt(_wire_bytes(wire), action, request, self.committer)

    def receipt_for(self, action_digest: str, request: str) -> str:
        """The fresh receipt the Engine's budget dispatch asks for, bound to the exact action and
        request it dispatched. The adapter holds no issuer: the enrolled producer and the
        spend-key custody that sign a fresh receipt are the owed composition, so the honest
        answer is the source refusal, never a stand-in. The frozen vector document's receipts
        are bound to their own fixture action and request and cannot stand in for a live
        dispatch. The refusal travels in the Host's RuntimeError convention so the Engine's
        budget refusal keeps the code."""
        raise RuntimeError(
            "budget.source_unavailable: the enrolled budget issuer is not composed on this platform"
        )

    def committed(self, commit_id: str) -> Any:
        return self.holder.committed(commit_id)


def _wire_bytes(wire: bytes | str) -> bytes:
    """The receipt bytes. The native receipt authority hands the adapter the canonical text of the receipt,
    a Python caller may hand the bytes."""
    return wire.encode("utf-8") if isinstance(wire, str) else wire


def b64url_decode(value: str) -> bytes:
    return urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _public_key(value: Any) -> Any:
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey

    if not isinstance(value, str) or not value:
        raise ValueError("the trusted context carries a malformed public key")
    return MLDSA65PublicKey.from_public_bytes(urlsafe_b64decode(value + "=" * (-len(value) % 4)))


def build(config: Any, data_dir: Path, base: Path) -> WardenAdapter:
    """Construct the adapter from the `phreak.host.warden` values.

    The trusted context is a dual-key document per the pinned LETS pq-authority-v2
    contract: the owner grant key and the distinct budget-spend key, with the case
    selecting the grant chain. The archived single-key vector document is a frozen
    negative under that contract and is refused at construction - it is not a
    provider. The enrolled producer (Services#56) replaces the document as the
    trusted source when its composition lands; the construction is the part that
    persists.
    """
    import phreak_warden_embedded
    from lets_verify.canonical import canonical_json
    from lets_verify.pq_authority_v2 import BudgetContext

    if not isinstance(config, dict):
        raise ValueError("the warden configuration is a mapping")
    unknown = set(config) - {"ledger", "create", "document", "case"}
    if unknown:
        raise ValueError(f"unknown warden keys: {', '.join(sorted(unknown))}")
    ledger = config.get("ledger")
    if not isinstance(ledger, str) or not ledger:
        raise ValueError("the warden ledger path is required")
    create = config.get("create") is True
    document_path = config.get("document")
    case_name = config.get("case")
    document_ok = isinstance(document_path, str) and document_path
    case_ok = isinstance(case_name, str) and case_name
    if not document_ok or not case_ok:
        raise ValueError("the trusted-context document and case are required")

    document = json.loads((base / document_path).read_text(encoding="utf-8"))
    cases = {case["name"]: case for case in document["cases"]}
    if case_name not in cases:
        raise ValueError(f"the trusted-context document holds no case named {case_name}")
    case = cases[case_name]
    values = dict(document["context"]) | case.get("context", {})
    try:
        grant_key = _public_key(values.pop("owner_grant_key"))
        spend_key = _public_key(values.pop("budget_spend_key"))
    except KeyError as error:
        raise ValueError(
            "the trusted-context document predates key separation: the archived "
            "single-key document is a frozen negative and cannot stand in"
        ) from error
    if "owner_key" in values:
        raise ValueError(
            "the trusted-context document carries the archived single key beside the "
            "dual keys: the archived single-key document is a frozen negative and "
            "cannot stand in"
        )
    values["owner_grant_key"] = grant_key
    values["budget_spend_key"] = spend_key
    values["effects"] = frozenset(values["effects"])
    context = BudgetContext(**values)
    records = document["records"]
    grants = [canonical_json(records[name]) for name in case["grants"]]

    ledger_path = data_dir / ledger
    ledger_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    holder = phreak_warden_embedded.BudgetHolder(ledger_path, create=create)
    holder.register_member(context)
    for grant_digest in context.grant_spent:
        holder.register_grant(context, grant_digest)
    committer = holder.committer(lambda: (grants, context))
    return WardenAdapter(holder, committer)


CLAIM_LIMIT = 256


class RemoteWardenAdapter:
    """The adapter built from `phreak.host.warden.remote`: the outside warden service of PhreakLETS.

    It holds no ledger, no count and no cache of a balance. Every call is one request over the pinned
    ML-DSA-65 carrier, and a service that cannot be reached or authenticated is `warden.unavailable`, so with
    enforcement on every governed effect refuses. The construction connects to nothing: a node with an
    unreachable warden starts and then refuses each governed effect.

    The receipt leg has two sources (contract `budget-remote-holder.md`). `bind_enrolled` binds the
    enrolled budget issuer of the node: `receipt_for` reads the next sequence of the node's own holder
    from the service, signs the receipt with the enrolled budget-spend key and keeps the claim it made
    under (action, request). `commit_receipt` takes that claim out once and spends with it, never with
    values read from the presented receipt. `bind_source` is the older seam of a host-owned trusted
    source, kept for the tests of the carrier. Neither bound: every governed effect refuses with
    `budget.source_unavailable`.
    """

    def __init__(self, warden: Any) -> None:
        self.warden = warden
        self.holder = None
        self._committer: Any = None
        self._issuer: Any = None
        self._state: dict[str, Any] = {}
        self._claims: dict[tuple[str, str], dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.adapter_id = REMOTE_ADAPTER

    def bind_source(self, source: Any) -> None:
        if self._issuer is not None:
            raise ValueError("budget.two_sources: the enrolled issuer is already bound")
        self._committer = self.warden.committer(source)

    def bind_enrolled(self, issuer: Any) -> None:
        """Bind the enrolled budget issuer of this node. Connects to nothing."""
        if self._committer is not None or self._issuer is not None:
            raise ValueError("budget.two_sources: a receipt source is already bound")
        state = json.loads(issuer.state())
        for name in ("scope", "period", "policy", "holder", "audience", "effect", "cost", "grants"):
            if name not in state:
                raise ValueError(f"budget.state_invalid: the enrolled state has no {name}")
        self._issuer, self._state = issuer, state

    def check(self, effect: str, cost: list[int], call_digest: str | None = None) -> str | None:
        if call_digest is None:
            return self.warden.check(effect, cost)
        return self.warden.check(effect, cost, call_digest)

    def record(self, effect: str, cost: list[int], receipt_digest: str, hold: str | None = None) -> None:
        if hold is None:
            self.warden.record(effect, cost, receipt_digest)
        else:
            self.warden.record(effect, cost, receipt_digest, hold=hold)

    def release(self, effect: str, cost: list[int], hold: str) -> None:
        self.warden.release(effect, cost, hold)

    def receipt_for(self, action_digest: str, request: str) -> str:
        """The fresh receipt the Engine's budget dispatch asks for, bound to the exact action and request.

        The claim is made here, from the enrolled state, and kept for the commit. A node with no
        issuer refuses with `budget.source_unavailable`. The warden answer `warden.*` travels in the
        Host's `RuntimeError("<code>: <detail>")` convention so the Engine keeps the code.
        """
        if self._issuer is None:
            raise RuntimeError(
                "budget.source_unavailable: no enrolled budget source is composed for the remote warden"
            )
        state = self._state
        try:
            sequence = self.warden.position(
                scope=state["scope"], period=state["period"], policy=state["policy"], holder=state["holder"]
            )
        except Exception as error:
            code = getattr(error, "code", None)
            if not isinstance(code, str) or not code.startswith("warden."):
                code = "warden.unavailable"
            raise RuntimeError(f"{code}: {getattr(error, 'detail', error)}") from error
        wire = self._issuer.sign(action_digest, request, sequence)
        claim = {
            "scope": state["scope"],
            "period": state["period"],
            "policy": state["policy"],
            "holder": state["holder"],
            "audience": state["audience"],
            "effect": state["effect"],
            "cost": dict(state["cost"]),
            "sequence": sequence,
        }
        with self._lock:
            self._claims[(action_digest, request)] = claim
            while len(self._claims) > CLAIM_LIMIT:
                self._claims.pop(next(iter(self._claims)))
        return wire

    def _claim_source(self, action_digest: str, request: str) -> Any:
        """The trusted source of one call: its kept claim, taken out once. No claim, no commit."""
        with self._lock:
            claim = self._claims.pop((action_digest, request), None)
        if claim is None:
            raise RuntimeError("budget.claim_missing: no receipt was issued for this action and request")
        state = self._state
        context = _claim_context(state, claim, action_digest, request)
        grants = [b64url_decode(grant) for grant in state["grants"]]
        return lambda: (grants, context)

    def commit_receipt(self, wire: bytes | str, action: str, request: str) -> Any:
        """Admit exact receipt bytes through the native boundary. The service commits the spend."""
        import phreak_core

        if self._issuer is not None:
            committer = self.warden.committer(self._claim_source(action, request))
        elif self._committer is not None:
            committer = self._committer
        else:
            raise RuntimeError(
                "budget.source_unavailable: no enrolled budget source is composed for the remote warden"
            )
        refused: list[Exception] = []

        def watching(receipt: bytes, action_digest: str, request_id: str) -> Any:
            try:
                return committer(receipt, action_digest, request_id)
            except Exception as error:
                refused.append(error)
                raise

        try:
            return phreak_core.admit_receipt(_wire_bytes(wire), action, request, watching)
        except ValueError:
            # Core folds a refused commit into `ticket.receipt_invalid`. The warden's own code is the
            # refusal the owner needs: `warden.exhausted`, `warden.replay`, `warden.unavailable`.
            code = getattr(refused[0], "code", "") if refused else ""
            if isinstance(code, str) and code.startswith("warden."):
                raise RuntimeError(f"{code}: {getattr(refused[0], 'detail', refused[0])}") from None
            raise


def _claim_context(state: dict[str, Any], claim: dict[str, Any], action: str, request: str) -> Any:
    """The `BudgetContext` that carries the kept claim to the warden client."""
    from lets_verify.pq_authority_v2 import BudgetContext

    return BudgetContext(
        owner_grant_key=_public_key(state["owner_grant_key"]),
        budget_spend_key=_public_key(state["spend_key"]),
        budget_spend_key_purpose="budget-spend",
        scope=claim["scope"],
        period=claim["period"],
        policy=claim["policy"],
        period_start_ns=state["starts_ns"],
        period_end_ns=state["ends_ns"],
        now_ns=state["starts_ns"],
        fresh_until_ns=state["fresh_until_ns"],
        audience=claim["audience"],
        request=request,
        action=action,
        effect=claim["effect"],
        effects=frozenset(state["effects"]),
        root_holder=state["root_holder"],
        holder=claim["holder"],
        next_sequence=claim["sequence"],
        allowance=state["allowance"],
        solo=state["solo"],
        member_spent=dict.fromkeys(state["allowance"], 0),
        cost=claim["cost"],
        grant_spent={},
    )


def bind_remote_source(adapter: RemoteWardenAdapter, data_dir: Path) -> bool:
    """Bind the enrolled receipt source of the node to the remote adapter, as the boot does.

    A node with no enrolled budget state binds nothing and every governed effect refuses with
    `budget.source_unavailable`: the start itself never fails for it and never connects to the warden.
    A node whose local spend ledger exists is also bound to the local counter. With a remote warden the
    service is the only counter, so that start refuses with `budget.two_counters`.
    """
    from . import _native

    if (data_dir / SPEND_LEDGER_FILE).exists():
        raise ValueError("budget.two_counters: the node holds a local spend ledger and a remote warden")
    try:
        issuer = _native.enrolled_budget_issuer(str(data_dir))
    except Exception as error:
        # The native boundary preserves the Services refusal code but intentionally omits its
        # details. Keep that code at boot for repairable enrollment failures without copying a
        # filesystem or custody diagnostic into the owner-facing error.
        code = str(error).partition(": ")[0]
        if code in {
            "budget.key_changed",
            "budget.state_invalid",
            "budget.source_unavailable",
            "budget.custody_unavailable",
            "budget.key_unavailable",
            "budget.state_unreadable",
        }:
            raise ValueError(f"{code}: the enrolled budget state could not be opened") from None
        raise
    if issuer is None:
        return False
    try:
        adapter.bind_enrolled(issuer)
    except Exception as error:
        code = str(error).partition(": ")[0]
        if code in {"budget.state_invalid", "budget.source_unavailable", "budget.two_sources"}:
            raise ValueError(f"{code}: the enrolled budget state could not be bound") from None
        raise
    return True


def build_remote(config: Any, base: Path) -> RemoteWardenAdapter:
    """Construct the remote adapter from the `remote` object of `phreak.host.warden`.

    Paths resolve against the directory of the config file. Nothing connects here.
    """
    from phreak_warden_remote import RemoteWarden

    if not isinstance(config, dict) or set(config) != {"remote"} or not isinstance(config["remote"], dict):
        raise ValueError("the remote warden configuration is a mapping with one remote object")
    remote = config["remote"]
    unknown = set(remote) - {"endpoint", "identity", "certificate", "server", "kex"}
    if unknown:
        raise ValueError(f"unknown remote warden keys: {', '.join(sorted(unknown))}")
    for name in ("endpoint", "identity", "certificate", "server"):
        if not isinstance(remote.get(name), str) or not remote[name]:
            raise ValueError(f"the remote warden needs {name}")
    try:
        warden = RemoteWarden.open(
            remote["endpoint"],
            identity=base / remote["identity"],
            certificate=base / remote["certificate"],
            server=base / remote["server"],
            kex=remote.get("kex", "mlkem768"),
        )
    except Exception as error:
        code = getattr(error, "code", None)
        if code is None:
            raise
        raise ValueError(f"{code}: {getattr(error, 'detail', error)}") from error
    return RemoteWardenAdapter(warden)
