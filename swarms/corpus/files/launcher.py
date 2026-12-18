"""Launches pinned Python modules from a private snapshot of their custodied files."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import stat
import sys
import tempfile
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import Any
from uuid import uuid4
from weakref import finalize

from phreak_spec import SpecError, pq_signers
from phreak_spec.canon import b64url_decode, digest, strict_loads
from phreak_spec.manifests import module as module_doc
from phreak_spec.manifests import package_digest

ADAPTER = "phreak.launcher.inline"
_PQ_FORMAT = "phreak.module-pq/v1"


_PQ_FIELDS = {
    "format",
    "v",
    "suite",
    "signer",
    "module",
    "version",
    "manifest_sha256",
    "package_sha256",
    "sig",
}


def manifest() -> dict[str, Any]:
    return {
        "format": "phreak.service/v1",
        "id": ADAPTER,
        "version": "0.1.0",
        "layer": 3,
        "implements": ["launcher"],
        "provides_controls": [],
        "config_schema": None,
    }


@dataclass(frozen=True)
class AdmittedPackage:
    manifest: dict[str, Any]
    directory: Path
    snapshot: Path
    route: str
    digests: dict[str, str]


@dataclass
class LoadedModule:
    manifest: dict[str, Any]
    directory: Path
    instance: Any
    route: str


def _owned(info: os.stat_result, name: str) -> None:
    """The POSIX custody hardening of the copied snapshot: the file's owner is the process
    owner or root, and no group or other write bit is set. The load-bearing guarantee is the
    digest-at-import verification; this is the platform's defense in depth."""
    if os.name != "posix":
        return
    if info.st_uid not in {0, os.geteuid()} or stat.S_IMODE(info.st_mode) & 0o022:
        raise SpecError("launcher.custody", f"unsafe owner or write permissions for {name}")


def _no_link(entry: os.DirEntry[str], label: str) -> None:
    if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
        raise SpecError("launcher.custody", f"{label} is a symlink or junction")


def _copy_tree(source: Path, target: Path, relative: PurePosixPath) -> None:
    """The portable snapshot walk: refuses links, keeps the POSIX ownership hardening, and
    copies the admitted bytes. The digest-at-import verification is what binds execution to
    the pinned bytes; this walk only produces the private snapshot."""
    with os.scandir(source) as entries:
        for entry in entries:
            member = relative / entry.name
            label = member.as_posix()
            _no_link(entry, label)
            if package_digest.excluded(label) and label != module_doc.SIGNATURE_FILE:
                continue
            destination = target / entry.name
            if entry.is_dir(follow_symlinks=False):
                destination.mkdir()
                _copy_tree(Path(entry.path), destination, member)
            else:
                info = entry.stat(follow_symlinks=False)
                _owned(info, label)
                if not stat.S_ISREG(info.st_mode):
                    raise SpecError("launcher.custody", f"{label} is not a regular file")
                destination.write_bytes(Path(entry.path).read_bytes())


def _snapshot_digests(snapshot: Path) -> dict[str, str]:
    """The per-file digests of the executable snapshot files, keyed by posix-relative path."""
    digests: dict[str, str] = {}
    for path in sorted(snapshot.rglob("*.py")):
        relative = path.relative_to(snapshot).as_posix()
        if package_digest.excluded(relative) and relative != module_doc.SIGNATURE_FILE:
            continue
        digests[relative] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return digests


class _VerifiedLoader:
    """Serves one snapshot file's bytes to the import machinery after verifying its digest."""

    def __init__(self, finder: _VerifiedFinder, relative: str) -> None:
        self._finder = finder
        self._relative = relative

    def create_module(self, spec: Any) -> None:
        return None

    def exec_module(self, module: ModuleType) -> None:
        path = self._finder.snapshot / self._relative
        data = path.read_bytes()
        expected = self._finder.digests.get(self._relative)
        if expected is None or digest(data) != expected:
            raise SpecError("launcher.custody", f"{self._relative} does not match its admitted digest")
        code = compile(data, str(path), "exec")
        exec(code, module.__dict__)


class _VerifiedFinder:
    """The namespace-scoped finder: every file the private prefix imports is digest-verified
    against the admitted per-file map before it executes, on every platform."""

    def __init__(self, prefix: str, snapshot: Path, digests: dict[str, str]) -> None:
        self.prefix = prefix
        self.snapshot = snapshot
        self.digests = digests

    def _relative(self, fullname: str) -> str | None:
        if fullname == self.prefix:
            return "__init__.py" if "__init__.py" in self.digests else None
        if not fullname.startswith(self.prefix + "."):
            return None
        return fullname[len(self.prefix) + 1 :].replace(".", "/") + ".py"

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
        from importlib.util import spec_from_loader

        relative = self._relative(fullname)
        if relative is None or relative not in self.digests:
            return None
        origin = str(self.snapshot / relative)
        loader = _VerifiedLoader(self, relative)
        return spec_from_loader(fullname, loader, origin=origin, is_package=relative.endswith("__init__.py"))


def _install_finder(finder: _VerifiedFinder) -> None:
    sys.meta_path.insert(0, finder)


def _uninstall_finder(prefix: str) -> None:
    for item in list(sys.meta_path):
        if isinstance(item, _VerifiedFinder) and item.prefix == prefix:
            sys.meta_path.remove(item)


def _forget(prefix: str) -> None:
    _uninstall_finder(prefix)
    for name in tuple(sys.modules):
        if name == prefix or name.startswith(prefix + "."):
            sys.modules.pop(name, None)


def _production_proof(snapshot: Path) -> Mapping[str, Any] | None:
    try:
        text = (snapshot / module_doc.SIGNATURE_FILE).read_text(encoding="utf-8")
        proof = strict_loads(text)
    except (OSError, UnicodeDecodeError, SpecError):
        return None
    return proof if isinstance(proof, Mapping) and proof.get("format") == _PQ_FORMAT else None


def _has_matching_pin(snapshot: Path, pins: list[dict[str, Any]]) -> bool:
    manifest = module_doc.load(snapshot)
    return any(
        isinstance(pin, Mapping)
        and pin.get("id") == manifest["id"]
        and pin.get("version") == manifest["version"]
        for pin in pins
    )


def _prepare_production(snapshot: Path, proof: Mapping[str, Any]) -> str:
    if set(proof) != _PQ_FIELDS:
        raise SpecError("module.signature_invalid", "PQ proof fields")
    if type(proof.get("v")) is not int or proof["v"] != 1:
        raise SpecError("module.signature_invalid", "PQ proof version")
    if proof.get("suite") != pq_signers.production_suite():
        raise SpecError("module.signature_invalid", "PQ suite")
    if not isinstance(proof.get("signer"), str) or not pq_signers.NAME_RE.fullmatch(proof["signer"]):
        raise SpecError("module.signature_invalid", "PQ signer")
    try:
        signature = b64url_decode(proof.get("sig"))
    except (SpecError, TypeError) as error:
        raise SpecError("module.signature_invalid", "signature encoding") from error
    if len(signature) != 3309:
        raise SpecError("module.signature_invalid", "signature length")
    try:
        manifest_bytes = (snapshot / module_doc.MANIFEST_FILE).read_bytes()
        manifest = module_doc.loads_manifest(manifest_bytes, snapshot)
    except (OSError, SpecError) as error:
        raise SpecError("module.package_manifest", "exact raw manifest is invalid") from error
    if proof.get("module") != manifest["id"] or proof.get("version") != manifest["version"]:
        raise SpecError("module.package_manifest", "module identity differs")
    if proof.get("manifest_sha256") != digest(manifest_bytes):
        raise SpecError("module.package_manifest", "raw manifest digest differs")
    try:
        measured = package_digest.package_digest(snapshot)
    except SpecError as error:
        raise SpecError("module.package_digest", error.detail) from error
    if proof.get("package_sha256") != measured:
        raise SpecError("module.package_digest", "package digest differs")
    return manifest["id"]


def _stop(running_modules: dict[str, tuple[LoadedModule, str]], handle: LoadedModule) -> None:
    module_id = handle.manifest["id"]
    running = running_modules.get(module_id)
    if running is None or running[0] is not handle:
        return
    del running_modules[module_id]
    try:
        stop = getattr(handle.instance, "stop", None)
        if callable(stop):
            stop()
    finally:
        _forget(running[1])


class InlineLauncher:
    def __init__(self) -> None:
        self._resources = ExitStack()
        self._root = Path(self._resources.enter_context(tempfile.TemporaryDirectory(prefix="phreak-launch-")))
        self._admitted: dict[str, AdmittedPackage] = {}
        self._running: dict[str, tuple[LoadedModule, str]] = {}
        self._cleanup = finalize(self, self._resources.close)

    def __enter__(self) -> InlineLauncher:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def admit(
        self,
        directory: Path,
        pins: list[dict[str, Any]],
        signers: dict[str, str],
        activate: list[str],
    ) -> AdmittedPackage:
        snapshot = self._root / uuid4().hex
        snapshot.mkdir()
        try:
            _copy_tree(Path(directory), snapshot, PurePosixPath())
        except FileNotFoundError as error:
            raise SpecError("module.missing", str(directory)) from error
        except OSError as error:
            raise SpecError("launcher.custody", str(directory)) from error
        digests = _snapshot_digests(snapshot)
        if not _has_matching_pin(snapshot, pins):
            proof = _production_proof(snapshot)
            if proof is not None:
                module_id = _prepare_production(snapshot, proof)
                raise SpecError(
                    "module.not_admitted",
                    f"{module_id} has no authenticated current module-package signer projection "
                    "or owner lifecycle feed/head",
                )
        result = module_doc.admit(
            snapshot, pins, signers, activate, admitted=list(self._admitted), activation_events=[]
        )
        module_id = result["id"]
        if result["route"] != "pinned":
            raise SpecError("module.not_admitted", f"{module_id} needs a verified pin")
        if module_id in self._admitted:
            raise module_doc.load_failed(f"two directories hold module {module_id}")
        package = AdmittedPackage(result["manifest"], directory, snapshot, result["route"], digests)
        self._admitted[module_id] = package
        return package

    def start(self, package: AdmittedPackage, values: dict[str, Any]) -> LoadedModule:
        module_id = package.manifest["id"]
        if self._admitted.get(module_id) is not package or module_id in self._running:
            raise SpecError("launcher.start_failed", f"{module_id} has no launchable admission")
        runtime = package.manifest["runtime"]
        if runtime["kind"] != "python":
            raise module_doc.load_failed(f"{module_id} is builtin and this host has none")
        module_name, _, factory_name = runtime["entry"].partition(":")
        prefix = "_phreak_module_" + uuid4().hex
        namespace = ModuleType(prefix)
        namespace.__path__ = [str(package.snapshot)]
        sys.modules[prefix] = namespace
        finder = _VerifiedFinder(prefix, package.snapshot, package.digests)
        _install_finder(finder)
        try:
            imported = importlib.import_module(f"{prefix}.{module_name}")
            origin = Path(getattr(imported, "__file__", None) or "/").resolve()
            if not origin.is_relative_to(package.snapshot.resolve()):
                raise module_doc.load_failed(f"{module_id} did not load from its admitted snapshot")
            instance = getattr(imported, factory_name)(json.loads(json.dumps(values)))
            for method in ("rules", "controls"):
                if not callable(getattr(instance, method, None)):
                    raise module_doc.load_failed(f"{module_id} has no {method} method")
        except SpecError as error:
            _forget(prefix)
            _uninstall_finder(prefix)
            if error.code in ("config.invalid", "module.load_failed"):
                raise
            raise module_doc.load_failed(f"{module_id}: {error}") from error
        except (Exception, SystemExit) as error:
            _forget(prefix)
            _uninstall_finder(prefix)
            raise module_doc.load_failed(f"{module_id}: {type(error).__name__}: {error}") from error
        loaded = LoadedModule(package.manifest, package.directory, instance, package.route)
        self._running[module_id] = (loaded, prefix)
        self._resources.callback(_stop, self._running, loaded)
        return loaded

    def stop(self, handle: LoadedModule) -> None:
        _stop(self._running, handle)

    def close(self) -> None:
        try:
            self._cleanup()
        finally:
            self._admitted.clear()
