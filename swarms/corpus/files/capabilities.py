"""The host-side capability installer of `capability.md`: an owner approves a capability,
the host fetches the release asset the index entry names, and the verified cache admits it.
The verification order, the codes and the resolution rule are the reference's own, called
through `phreak_spec.capability` and the executor's verified cache; this module adds the
fetch boundary and the owner-admission handoff and no rule of its own.

The release fetch is injectable. Production fetches the immutable GitHub release asset the
entry's `release` field names (Registry#9 owns the actual publication); the fixture store
serves the same interface for the fixture acceptance. The owner approval is the
`approval.capability_install` journal event the host carries; the reference verifies its
binding to the capability, the version and the package digest, and a missing approval
refuses with `capability.not_approved`.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from phreak_executor.capabilities import (
    Cached,
    CapabilityCache,
    InstallApprovalSource,
    KeychainPresenceCustody,
    NativeRegistrySelectionFactory,
)
from phreak_executor.errors import ExecutorError
from phreak_spec import SpecError, capability, capability_index_v2
from phreak_spec.canon import digest, strict_loads


class ReleaseFetcher(Protocol):
    """The fetch boundary: one index entry in, one materialized package directory out."""

    def fetch(self, entry: dict) -> Path: ...


@dataclass(frozen=True)
class FixtureReleaseStore:
    """The fixture lane of the fetch boundary: a mapping from the release identity an index
    entry names (repository, tag, asset) to the package directory that release holds. An
    unknown release refuses with `capability.missing`, so a store cannot serve an entry the
    index does not describe."""

    releases: dict[tuple[str, str, str], Path]

    def fetch(self, entry: dict) -> Path:
        release = entry["release"]
        key = (release["repository"], release["tag"], release["asset"])
        package = self.releases.get(key)
        if package is None:
            raise ExecutorError(
                "capability.missing", f"{entry['id']}@{entry['version']} has no release at {key}"
            )
        return package


class CapabilityInstaller:
    """The installed-client path for one registry index and one set of allowed signers.

    `install` refreshes the index first and selects from the current document, retaining a
    deep copy of the selected release as the admission snapshot and handing the fetcher its
    own deep copy, so a fetch boundary that inspects or mutates the record cannot reach the
    snapshot, the cache's index document, or the admission comparison. The fetched release's
    manifest identity is validated against the requested id and version, and the cache's
    admission verifies the package against that exact selected release: the entry and the
    manifest agree, the digests match, the signature verifies against the allow-signers
    list, the host serves it, the entry is not revoked, and the owner's
    `approval.capability_install` event binds this package.
    `resolve` answers the assembly's `uses` list against the current index, so a revocation
    published beside the index takes effect at the next call. `installed` re-verifies a
    cached package against the current entry before serving it.
    """

    def __init__(
        self,
        index_path: Path,
        cache_root: Path,
        allow_signers: dict[str, str],
        fetcher: ReleaseFetcher,
        *,
        host_python: str | None = None,
        phi_excluded: bool = False,
        install_approval: InstallApprovalSource | None = None,
    ) -> None:
        self._cache = CapabilityCache(
            Path(index_path), Path(cache_root), dict(allow_signers), install_approval=install_approval
        )
        self._install_approval = install_approval
        self._fetcher = fetcher
        self._host_python = host_python
        self._phi_excluded = phi_excluded

    def refresh(self) -> dict:
        return self._cache.refresh()

    def install(self, capability_id: str, version: str, approval: dict | None = None) -> Cached:
        self._cache.refresh()
        selected = copy.deepcopy(self._cache.entry_for(capability_id, version))
        package = self._fetcher.fetch(copy.deepcopy(selected))
        try:
            fetched = capability.validate_manifest((Path(package) / "capability.toml").read_bytes())
        except OSError as exc:
            raise ExecutorError(
                "capability.malformed", "the fetched release holds no readable manifest"
            ) from exc
        except SpecError as error:
            raise ExecutorError(error.code, str(error)) from error
        if fetched["id"] != capability_id or fetched["version"] != version:
            raise ExecutorError(
                "capability.malformed",
                f"the fetched release describes {fetched['id']}@{fetched['version']}, "
                f"not the requested {capability_id}@{version}",
            )
        return self._cache.install(
            package,
            host_python=self._host_python or _host_python(),
            phi_excluded=self._phi_excluded,
            approval=approval,
            expected=selected,
        )

    def resolve(self, uses: list[str]) -> dict:
        """`capability.resolve` over the current index with the allow-signers check, so a
        revocation published beside the index takes effect at the next call. Serving an
        installed version is `installed`, which re-verifies the cached package."""
        return self._cache.resolve(uses)

    def installed(self, capability_id: str, version: str) -> Cached:
        return self._cache.cached(
            capability_id,
            version,
            host_python=self._host_python or _host_python(),
            phi_excluded=self._phi_excluded,
        )

    def install_release(self, capability_id: str, version: str) -> Cached:
        """Admits one Registry release through the native current owner-presence approval.

        The composition's install approval source issues the selection from the native Registry
        factory it retains, and the cache admits only that selection after the owner confirms the
        request, gives fresh presence and the approval is consumed once. Without a source this
        refuses `capability.not_approved` before any fetch or cache publication. RegistryV2Fetcher
        data and caller approval maps are never its authority.
        """
        source = self._install_approval
        if source is None:
            raise ExecutorError(
                "capability.not_approved",
                "native current owner-presence capability-install approval is unavailable",
            )
        selection = source.select(capability_id, version)
        return self._cache.admit_release(
            selection,
            host_python=self._host_python or _host_python(),
            phi_excluded=self._phi_excluded,
        )


def native_registry_selections(
    data_dir: Path,
    deployment: str,
    assembly: str,
    registry_keychain: Path,
    authority_address: str,
    authority_service_public: bytes,
    repository_id: int,
    stage_parent: Path,
    *,
    native: object = None,
) -> NativeRegistrySelectionFactory:
    """The native Registry release selection factory of the confirmed enrollment under `data_dir`,
    adapted for the install approval. It reads the protected Registry head of `repository_id`
    through the Registry-head continuity authority with the configuration that
    `phreak-registry-bootstrap advance` takes, the Registry read credential from the Keychain file
    `registry_keychain`, and it stages in the private directory `stage_parent`. `native` defaults
    to `phreak_host._native`. Every refusal, missing, regressed, forked or foreign Registry state
    and every platform but macOS among them, refuses `capability.not_approved`."""
    if isinstance(repository_id, bool) or not isinstance(repository_id, int) or repository_id <= 0:
        raise ExecutorError("capability.not_approved", "the Registry repository id is not a positive integer")
    binding = native if native is not None else _native_module()
    try:
        opened = binding.open_registry_selections(
            str(data_dir),
            deployment,
            assembly,
            str(registry_keychain),
            authority_address,
            bytes(authority_service_public),
            repository_id,
            str(stage_parent),
        )
    except RuntimeError as error:
        raise ExecutorError(
            "capability.not_approved", f"the native Registry selection factory refused: {error}"
        ) from error
    return NativeRegistrySelectionFactory(opened)


def native_install_custody(
    data_dir: Path, access_group: str, *, native: object = None
) -> KeychainPresenceCustody:
    """The Keychain owner presence custody of the confirmed enrollment under `data_dir`, for the
    Keychain access group of the signed app, adapted for the install approval. Opening shows no
    prompt. `native` defaults to `phreak_host._native`, and every refusal, every platform but
    macOS among them, refuses `capability.not_approved`."""
    binding = native if native is not None else _native_module()
    try:
        opened = binding.open_capability_install_custody(str(data_dir), access_group)
    except RuntimeError as error:
        raise ExecutorError(
            "capability.not_approved", f"the owner presence custody refused: {error}"
        ) from error
    return KeychainPresenceCustody(opened, opened.owner_device)


def _native_module():
    from phreak_host import _native

    return _native


@dataclass(frozen=True)
class FetchedRelease:
    """One verified production fetch: the materialized package directory, the signed index
    entry it was admitted against, the extracted manifest bytes, and the package digest."""

    package: Path
    entry: dict
    manifest_raw: bytes
    package_sha256: str


GENESIS_HEAD = {"generation": 0, "index_sha256": None, "entries": []}
APPROVED_RECOVERY_ANCHOR_COMMIT = "db008d03fc53ec7387c622be04489442472a865a"
APPROVED_RECOVERY_ANCHOR_SHA256 = "sha256:6f1a3db338f24fb16b63b599bd249e9b61ae182a1b609f3a0c1d4ac43720b1b3"


class RegistryV2Fetcher:
    """The production fetch boundary over the signed v2 registry: the capability index, the
    immutable release asset, and the live release metadata, verified through the Spec's own
    v2 order (`capability_index_v2.verify_index_v2` and `verify_release_v2`).

    The release evidence is the observed metadata, never a fabricated flag: the `immutable`
    value is exactly what the release API reports, and a release that is not immutable
    carries the repository's rulesets as tag-protection records. When neither the observed
    immutability nor a protecting ruleset holds, the reference refuses
    `capability.release_unprotected` and this boundary refuses the install.

    The caller pins `index_ref`; each operation also reads GitHub's authenticated `main`
    commit ref and requires the pinned and current index bytes to match. The explicit main
    commit SHA binds the current index bytes to a separately authenticated Registry head.
    `trusted_head_path` must already contain an explicitly provisioned genesis anchor for
    first enrollment or a previously verified head. Missing or unreadable state never resets
    to genesis. The owner-approved checkpoint method below is a pure verifier: it returns a
    candidate head without writing local state or authorizing install. It is evidence for a
    review and it is not the recovery. The one supported recovery of a lost Registry history
    is `phreak-registry-bootstrap recover` in PhreakServices, which verifies the same chain
    from the approved G1 digest, binds it to the continuity authority's recorded head, and
    commits only after a per-device owner-presence signature. This file based head is a test
    and verifier surface. No production module constructs this class, and a missing,
    unreadable, malformed or mismatched head file refuses every fetch. `transport` is the
    authenticated HTTP boundary: production must
    provide credential-bearing access for this private Registry and preserve TLS certificate
    validation. The default urllib transport validates TLS but has no GitHub credentials and
    cannot read this private repository. Injected mapping transports are for hermetic tests
    only and provide no live-authentication evidence.
    `transport` fetches one URL's bytes; the default uses urllib. The signer registries are
    the host's installed copies, split by purpose: `index_signers_path` verifies the index
    signature and `package_signers_path` verifies the package proof."""

    def __init__(
        self,
        *,
        registry: str = "PhreakHarness/PhreakRegistry",
        index_ref: str,
        index_signers_path: Path,
        package_signers_path: Path,
        trusted_head_path: Path,
        transport: Callable[..., bytes] | None = None,
    ) -> None:
        self._registry = registry
        self._index_ref = index_ref
        self._index_signers_path = Path(index_signers_path)
        self._package_signers_path = Path(package_signers_path)
        self._trusted_head_path = Path(trusted_head_path)
        self._transport = transport or _urllib_get

    def fetch(self, capability_id: str, version: str) -> FetchedRelease:
        trusted_head = self._trusted_head()
        main_commit = self._read_github_main_commit()
        pinned_bytes = self._fetch_index_bytes(self._index_ref)
        index_bytes = self._fetch_index_bytes(main_commit)
        if digest(pinned_bytes) != digest(index_bytes):
            raise ExecutorError(
                "capability.index_stale", "pinned Registry index differs from authenticated main"
            )
        verified = self._verify_index(index_bytes, trusted_head, trusted_current_sha256=digest(index_bytes))
        entry = next(
            (item for item in verified.entries if item["id"] == capability_id and item["version"] == version),
            None,
        )
        if entry is None:
            raise ExecutorError(
                "capability.missing", f"{capability_id}@{version} is absent from the verified index"
            )
        if entry["revoked"]:
            raise ExecutorError("capability.revoked", entry["revoked_reason"])
        release = entry["release"]
        metadata_url = f"https://api.github.com/repos/{release['repository']}/releases/tags/{release['tag']}"
        metadata = json.loads(self._transport(metadata_url))
        asset = next(
            (item for item in metadata.get("assets", []) if item["name"] == release["asset"]),
            None,
        )
        if asset is None:
            raise ExecutorError(
                "capability.asset_mismatch",
                f"the release {release['tag']} holds no asset named {release['asset']}",
            )
        immutable = metadata.get("immutable") is True
        evidence = {
            "repository": release["repository"],
            "tag": release["tag"],
            "asset": release["asset"],
            "asset_id": asset["id"],
            "immutable": immutable,
        }
        if not immutable:
            protection = self._tag_protection(release["repository"], release["tag"])
            if protection is not None:
                evidence["tag_protection"] = protection
        download_url = (
            f"https://api.github.com/repos/{release['repository']}/releases/assets/{release['asset_id']}"
        )
        archive_bytes = self._transport(download_url, accept="application/octet-stream")
        staging = _extract(archive_bytes)
        try:
            manifest_raw = (staging / "capability.toml").read_bytes()
            package_sha256 = _package_digest(staging)
            capability_index_v2.verify_release_v2(
                verified,
                capability_id=capability_id,
                version=version,
                current_index_sha256=digest(index_bytes),
                release_asset=evidence,
                archive_sha256=digest(archive_bytes),
                manifest_raw=manifest_raw,
                package_sha256=package_sha256,
            )
        except SpecError as error:
            raise ExecutorError(error.code, str(error)) from error
        if self._read_github_main_commit() != main_commit:
            raise ExecutorError("capability.index_stale", "Registry main changed during release verification")
        self._save_trusted_head(verified)
        return FetchedRelease(
            package=staging,
            entry=entry,
            manifest_raw=manifest_raw,
            package_sha256=package_sha256,
        )

    def _read_github_main_commit(self) -> str:
        """Read main through the configured GitHub API transport and validate its commit SHA.

        The caller-supplied production transport must provide credentials for this private
        Registry and verify TLS. This class cannot establish those transport properties; the
        default urllib transport has TLS validation but no GitHub credentials. Test doubles
        exercise binding behavior only and provide no live-authentication evidence.
        """
        url = f"https://api.github.com/repos/{self._registry}/commits/main"
        try:
            response = json.loads(self._transport(url))
        except (OSError, ValueError, TypeError):
            raise ExecutorError(
                "capability.index_stale", "authenticated Registry main ref is unavailable"
            ) from None
        commit = response.get("sha") if isinstance(response, dict) else None
        if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
            raise ExecutorError("capability.index_stale", "authenticated Registry main ref is malformed")
        return commit

    def _fetch_index_bytes(self, ref: str) -> bytes:
        """Fetch index bytes at one immutable commit; the raw CDN may lag, so a miss falls
        back to GitHub's contents API for that same commit."""
        raw_url = f"https://raw.githubusercontent.com/{self._registry}/{ref}/capabilities/index-v2.json"
        api_url = (
            f"https://api.github.com/repos/{self._registry}/contents/capabilities/index-v2.json?ref={ref}"
        )
        try:
            return self._transport(raw_url)
        except OSError:
            document = json.loads(self._transport(api_url))
            if document.get("encoding") != "base64":
                raise ExecutorError(
                    "capability.malformed", "the registry index response is not base64 content"
                ) from None
            return base64.b64decode(document["content"])

    def _verify_index(
        self, raw: bytes, trusted_head: dict, *, trusted_current_sha256: str | None
    ) -> capability_index_v2.VerifiedIndexV2:
        from phreak_spec import pq_signers

        try:
            return capability_index_v2.verify_index_v2(
                raw,
                index_signers=pq_signers.load_registry(self._index_signers_path),
                revoked_index_signers=set(),
                package_signers=pq_signers.load_registry(self._package_signers_path),
                revoked_package_signers=set(),
                trusted_head=trusted_head,
                trusted_current_sha256=trusted_current_sha256,
            )
        except SpecError as error:
            raise ExecutorError(error.code, str(error)) from error

    def verify_approved_checkpoint_catchup(self) -> dict:
        """Verify the owner-approved G1 checkpoint and current G2 successor without mutation.

        The returned plain snapshot is evidence for review only: it is not a verified-index
        token, does not authorize a release, and is not saved. Committing it requires a future
        per-device owner-presence transaction; ordinary fetch never invokes this method.
        """
        main_commit = self._read_github_main_commit()
        pinned_bytes = self._fetch_index_bytes(self._index_ref)
        current_bytes = self._fetch_index_bytes(main_commit)
        if digest(pinned_bytes) != digest(current_bytes):
            raise ExecutorError(
                "capability.index_stale", "pinned Registry index differs from authenticated main"
            )

        anchor_bytes = self._fetch_index_bytes(APPROVED_RECOVERY_ANCHOR_COMMIT)
        if digest(anchor_bytes) != APPROVED_RECOVERY_ANCHOR_SHA256:
            raise ExecutorError(
                "capability.index_rollback", "approved generation-one checkpoint digest differs"
            )
        generation_one = self._verify_index(anchor_bytes, GENESIS_HEAD, trusted_current_sha256=None)
        generation_one_head = {
            "generation": generation_one.generation,
            "index_sha256": generation_one.index_sha256,
            "entries": list(generation_one.entries),
        }
        generation_two = self._verify_index(
            current_bytes, generation_one_head, trusted_current_sha256=digest(current_bytes)
        )
        if self._read_github_main_commit() != main_commit:
            raise ExecutorError(
                "capability.index_stale", "Registry main changed during catch-up verification"
            )
        return {
            "generation": generation_two.generation,
            "index_sha256": generation_two.index_sha256,
            "entries": list(generation_two.entries),
        }

    def _tag_protection(self, repository: str, tag: str) -> list[dict] | None:
        """Gathers the repository's rulesets as the machine-checkable protection evidence.
        The list endpoint returns summary objects without conditions or rules, so each
        active tag-targeting candidate is fetched from its single-ruleset detail response
        and the record is built from the detail. Every record is carried verbatim in the
        compact shape the reference validates, so the decision stays with the reference, and
        no bypass claim is made: GitHub exposes bypass actors only to write-access callers.
        A list or detail read that cannot be parsed returns None and the install fails
        closed to the reference's unprotected refusal."""
        url = f"https://api.github.com/repos/{repository}/rulesets?per_page=100"
        try:
            rulesets = json.loads(self._transport(url))
            if not isinstance(rulesets, list):
                return None
            records = []
            for item in rulesets:
                if not isinstance(item, dict):
                    return None
                if item.get("enforcement") != "active" or item.get("target") != "tag":
                    continue
                if type(item.get("id")) is not int or item["id"] < 1:
                    return None
                detail = json.loads(
                    self._transport(f"https://api.github.com/repos/{repository}/rulesets/{item['id']}")
                )
                if (
                    not isinstance(detail, dict)
                    or type(detail.get("id")) is not int
                    or detail["id"] != item["id"]
                ):
                    return None
                conditions = detail.get("conditions")
                if not isinstance(conditions, dict):
                    return None
                ref_name = conditions.get("ref_name")
                if not isinstance(ref_name, dict):
                    return None
                # Missing or malformed exclusions cannot establish that the selected tag
                # is covered. In particular, list("refs/tags/v1") would erase that rule.
                for key in ("include", "exclude"):
                    patterns = ref_name.get(key)
                    if not isinstance(patterns, list) or not all(
                        isinstance(pattern, str) for pattern in patterns
                    ):
                        return None
                rules = detail.get("rules")
                if not isinstance(rules, list) or not all(
                    isinstance(rule, dict) and isinstance(rule.get("type"), str) for rule in rules
                ):
                    return None
                records.append(
                    {
                        "ruleset_id": detail["id"],
                        "name": detail["name"],
                        "enforcement": detail["enforcement"],
                        "target": detail["target"],
                        "include": ref_name["include"],
                        "exclude": ref_name["exclude"],
                        "rules": [rule["type"] for rule in rules],
                    }
                )
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return records

    def _trusted_head(self) -> dict:
        try:
            return json.loads(self._trusted_head_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ExecutorError(
                "capability.index_rollback", "trusted local head is missing or unreadable"
            ) from None

    def _save_trusted_head(self, verified: capability_index_v2.VerifiedIndexV2) -> None:
        self._trusted_head_path.parent.mkdir(parents=True, exist_ok=True)
        self._trusted_head_path.write_bytes(self._trusted_head_bytes(verified))

    @staticmethod
    def _trusted_head_bytes(verified: capability_index_v2.VerifiedIndexV2) -> bytes:
        return (
            json.dumps(
                {
                    "generation": verified.generation,
                    "index_sha256": verified.index_sha256,
                    "entries": [json.loads(raw) for raw in verified._entry_bytes],
                },
                indent=2,
            )
            + "\n"
        ).encode("utf-8")


def _urllib_get(url: str, accept: str | None = None) -> bytes:
    import urllib.request

    headers = {"User-Agent": "phreak-host"}
    if accept is not None:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as resp:
        return resp.read()


def _extract(archive_bytes: bytes) -> Path:
    import io
    import tempfile

    staging = Path(tempfile.mkdtemp(prefix="phreak-release-"))
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                raise ExecutorError(
                    "capability.malformed", f"the release archive holds non-file member {member.name}"
                )
            destination = (staging / member.name).resolve()
            if not destination.is_relative_to(staging.resolve()):
                raise ExecutorError(
                    "capability.malformed", f"the release archive escapes its root: {member.name}"
                )
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(archive.extractfile(member).read())
    return staging


def _package_digest(directory: Path) -> str:
    from phreak_spec.manifests.package_digest import package_digest as package_digest_of

    return package_digest_of(directory)


def _host_python() -> str:
    import platform

    return platform.python_version()


def load_allow_signers(path: Path) -> dict[str, str]:
    """Reads the host's allow-signers document: strict JSON, `format` and `signers`, one
    `name` and `public_key` per signer, names distinct. The registry publishes the list and
    grants nothing by itself; the host's copy is the trust decision."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ExecutorError("capability.malformed", f"{path} cannot be read") from exc
    try:
        document = strict_loads(raw)
    except (ValueError, SpecError) as exc:
        raise ExecutorError("capability.malformed", "the allow-signers document is no strict JSON") from exc
    if not isinstance(document, dict) or set(document) != {"format", "signers"}:
        raise ExecutorError("capability.malformed", "the allow-signers document has foreign members")
    if document["format"] != "phreak.signers/v1":
        raise ExecutorError("capability.malformed", f"the allow-signers format is {document['format']!r}")
    if not isinstance(document["signers"], list):
        raise ExecutorError("capability.malformed", "the signers member is not a list")
    signers: dict[str, str] = {}
    for record in document["signers"]:
        if not isinstance(record, dict) or set(record) != {"name", "public_key"}:
            raise ExecutorError("capability.malformed", "a signer record has foreign members")
        name, key = record["name"], record["public_key"]
        if not isinstance(name, str) or not isinstance(key, str):
            raise ExecutorError("capability.malformed", "a signer record holds non-text members")
        if name in signers:
            raise ExecutorError("capability.malformed", f"the signer name {name!r} appears twice")
        signers[name] = key
    return signers
