"""Model bundles for air-gapped installs: ``openeye pack`` / ``openeye unpack``.

A bundle is a tar (optionally .tar.gz) with ``manifest.json`` first, then
``models/<name>/...`` — the model directory as pulled, variants included.
The manifest records every file's sha256 and size, and the registry entry
of each model, so ``unpack`` can verify everything before installing and
register imported models on the target machine. ``unpack`` never touches
the network.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

BUNDLE_FORMAT = "openeye-bundle"
BUNDLE_VERSION = 1
MANIFEST_NAME = "manifest.json"


class BundleError(ValueError):
    """The bundle is invalid, tampered with, or can't be installed."""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tar_mode(path: Path, write: bool) -> str:
    gz = path.name.endswith((".tar.gz", ".tgz"))
    if write:
        return "w:gz" if gz else "w"
    return "r:*"


def pack(
    models: list[str],
    output: Path,
    *,
    models_dir: Path,
    include_variants: bool = True,
) -> dict[str, Any]:
    """Write a bundle of downloaded models. Returns the manifest."""
    from openeye_ai import __version__
    from openeye_ai.registry import get_model_info, is_user_model

    if not models:
        raise BundleError("Name at least one model to pack.")
    manifest: dict[str, Any] = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "openeye_version": __version__,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "models": {},
    }
    plan: list[tuple[Path, str]] = []
    for name in dict.fromkeys(models):
        try:
            entry = get_model_info(name)
        except KeyError as e:
            raise BundleError(str(e).strip("'\"")) from e
        model_dir = models_dir / name
        if not (model_dir / ".pulled").exists():
            raise BundleError(
                f"'{name}' is not downloaded; run `openeye pull {name}` before packing."
            )
        files = []
        for f in sorted(model_dir.rglob("*")):
            if f.is_symlink():
                raise BundleError(f"Refusing to pack symlink {f}")
            if not f.is_file():
                continue
            rel = f.relative_to(model_dir)
            if not include_variants and rel.parts[0].startswith(".variant-"):
                continue
            arc = str(PurePosixPath("models", name, *rel.parts))
            files.append({"path": arc, "sha256": _sha256(f), "size": f.stat().st_size})
            plan.append((f, arc))
        manifest["models"][name] = {
            "catalog": "user" if is_user_model(name) else "builtin",
            "entry": entry,
            "files": files,
        }

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output.with_name(output.name + ".partial")
    with tarfile.open(tmp_out, _tar_mode(output, write=True)) as tar:
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo(MANIFEST_NAME)
        info.size = len(data)
        info.mtime = int(datetime.now(timezone.utc).timestamp())
        tar.addfile(info, io.BytesIO(data))
        for path, arc in plan:
            tar.add(str(path), arcname=arc, recursive=False)
    tmp_out.replace(output)
    return manifest


def read_manifest(bundle: Path) -> dict[str, Any]:
    with tarfile.open(bundle, _tar_mode(bundle, write=False)) as tar:
        return _read_manifest(tar)


def _read_manifest(tar: tarfile.TarFile) -> dict[str, Any]:
    try:
        member = tar.getmember(MANIFEST_NAME)
        raw = tar.extractfile(member)
        manifest = json.loads(raw.read()) if raw else None
    except (KeyError, ValueError) as e:
        raise BundleError(f"Not an OpenEye bundle (no valid {MANIFEST_NAME})") from e
    if not isinstance(manifest, dict) or manifest.get("format") != BUNDLE_FORMAT:
        raise BundleError("Not an OpenEye bundle (wrong manifest format)")
    if manifest.get("version", 0) > BUNDLE_VERSION:
        raise BundleError(
            f"Bundle version {manifest['version']} is newer than this openeye "
            "supports; upgrade openeye-sh on this machine."
        )
    return manifest


def _safe_rel(arc: str, name: str) -> PurePosixPath:
    p = PurePosixPath(arc)
    # Reject absolute, parent-relative and Windows-style (drive, backslash) paths
    # so a bundle can't write outside the model dir on any OS.
    if (
        p.is_absolute()
        or ".." in p.parts
        or len(p.parts) < 3
        or any("\\" in part or ":" in part for part in p.parts)
    ):
        raise BundleError(f"Unsafe path in bundle: {arc}")
    if p.parts[0] != "models" or p.parts[1] != name:
        raise BundleError(f"File {arc} is outside models/{name}/")
    return PurePosixPath(*p.parts[2:])


def unpack(bundle: Path, *, models_dir: Path, force: bool = False) -> list[str]:
    """Verify and install every model in the bundle. Returns installed names.

    Nothing is installed unless every file matches its recorded sha256.
    """
    from openeye_ai.registry import (
        is_builtin_model,
        load_registry,
        upsert_user_model,
    )
    from openeye_ai.utils.byo import NAME_RE

    if not bundle.is_file():
        raise BundleError(f"Bundle not found: {bundle}")
    models_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(bundle, _tar_mode(bundle, write=False)) as tar:
        manifest = _read_manifest(tar)
        models: dict[str, Any] = manifest.get("models") or {}
        expected: dict[str, tuple[str, str, int]] = {}
        for name, spec in models.items():
            if not NAME_RE.match(name):
                raise BundleError(f"Invalid model name in bundle: {name!r}")
            for f in spec.get("files", []):
                _safe_rel(f["path"], name)
                expected[f["path"]] = (name, f["sha256"], int(f["size"]))

        existing = [n for n in models if (models_dir / n / ".pulled").exists()]
        if existing and not force:
            raise BundleError(
                f"Already installed: {', '.join(existing)}. Re-run with --force to "
                "replace them."
            )

        with tempfile.TemporaryDirectory(dir=models_dir, prefix=".unpack-") as tmp:
            staging = Path(tmp)
            seen: set[str] = set()
            for member in tar.getmembers():
                if member.name == MANIFEST_NAME:
                    continue
                if member.name not in expected:
                    raise BundleError(f"Unexpected file in bundle: {member.name}")
                if not member.isfile():
                    raise BundleError(f"Not a regular file in bundle: {member.name}")
                name, sha, size = expected[member.name]
                dest = staging / name / _safe_rel(member.name, name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(member)
                h = hashlib.sha256()
                written = 0
                with open(dest, "wb") as out:
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        h.update(chunk)
                        written += len(chunk)
                        out.write(chunk)
                if h.hexdigest() != sha or written != size:
                    raise BundleError(
                        f"Integrity check failed for {member.name}: sha256 "
                        f"{h.hexdigest()[:12]}... does not match the manifest "
                        f"({sha[:12]}...). The bundle is corrupt or was modified; "
                        "nothing was installed."
                    )
                seen.add(member.name)
            missing = set(expected) - seen
            if missing:
                raise BundleError(
                    f"Bundle is missing {len(missing)} file(s), e.g. "
                    f"{sorted(missing)[0]}; nothing was installed."
                )

            # Everything verified — install.
            registry = load_registry()
            for name, spec in models.items():
                src_dir = staging / name
                src_dir.mkdir(parents=True, exist_ok=True)
                (src_dir / ".pulled").touch()
                target = models_dir / name
                if target.exists():
                    shutil.rmtree(target)
                shutil.move(str(src_dir), str(target))
                entry = spec.get("entry")
                needs_entry = spec.get("catalog") == "user" or name not in registry
                if entry and needs_entry and not is_builtin_model(name):
                    upsert_user_model(name, entry)
    return list(models)
