"""Bring-your-own weights: import a local .pt/.onnx or a Hugging Face file.

``openeye pull ./best.pt --as my-detector`` copies the file to
``~/.openeye/models/my-detector/`` and registers it in the user catalog
(``~/.openeye/custom_models.yaml``), which is merged with the built-in
models.yaml — so ``list``, ``run``, ``models info`` and ``remove`` all work.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SUPPORTED_SUFFIXES = (".pt", ".onnx")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Ultralytics model.task -> OpenEye task
_ULTRALYTICS_TASKS = {
    "detect": "detection",
    "segment": "segmentation",
    "classify": "classification",
    "pose": "pose",
    "obb": "detection",
}

# Accept the common short spellings for --task.
_TASK_ALIASES = {
    "detect": "detection",
    "det": "detection",
    "segment": "segmentation",
    "seg": "segmentation",
    "classify": "classification",
    "cls": "classification",
}


class ImportErrorBYO(ValueError):
    """A bring-your-own import could not be completed (message is user-facing)."""


@dataclass
class Source:
    kind: str  # "local" | "hf"
    path: Path | None = None
    repo: str | None = None
    filename: str | None = None
    revision: str | None = None

    def describe(self) -> str:
        if self.kind == "local":
            return str(self.path)
        rev = f"@{self.revision}" if self.revision else ""
        file = f":{self.filename}" if self.filename else ""
        return f"hf:{self.repo}{rev}{file}"

    def to_entry(self) -> dict[str, Any]:
        if self.kind == "local":
            return {"type": "local", "path": str(self.path)}
        out: dict[str, Any] = {"type": "hf", "repo": self.repo, "file": self.filename}
        if self.revision:
            out["revision"] = self.revision
        return out

    @classmethod
    def from_entry(cls, data: dict[str, Any]) -> "Source":
        if data.get("type") == "hf":
            return cls(
                kind="hf",
                repo=data["repo"],
                filename=data.get("file"),
                revision=data.get("revision"),
            )
        return cls(kind="local", path=Path(data["path"]))


def looks_like_source(arg: str) -> bool:
    """Is a `pull` argument a file/HF reference rather than a registry name?"""
    if arg.startswith("hf:"):
        return True
    if arg.lower().endswith(SUPPORTED_SUFFIXES):
        return True
    return "/" in arg or "\\" in arg or arg.startswith(".") or Path(arg).is_file()


def parse_source(arg: str) -> Source:
    """Parse ``./file.pt`` or ``hf:org/repo[@rev][:file]``."""
    if arg.startswith("hf:"):
        ref = arg[3:]
        repo, _, filename = ref.partition(":")
        repo, _, revision = repo.partition("@")
        if repo.count("/") != 1 or not all(repo.split("/")):
            raise ImportErrorBYO(
                f"Bad Hugging Face reference '{arg}'. Use hf:org/repo or hf:org/repo:file.onnx"
            )
        return Source(
            kind="hf", repo=repo, filename=filename or None, revision=revision or None
        )
    path = Path(arg).expanduser()
    if not path.is_file():
        raise ImportErrorBYO(f"File not found: {path}")
    return Source(kind="local", path=path.resolve())


def default_name(source: Source) -> str:
    base = (
        source.path.stem
        if source.kind == "local"
        else Path(source.filename or source.repo.split("/")[-1]).stem
    )
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-._").lower()
    return slug or "imported-model"


def validate_name(name: str) -> None:
    if not NAME_RE.match(name):
        raise ImportErrorBYO(
            f"Invalid model name '{name}': use letters, digits, '.', '_' or '-' "
            "(max 64 chars, starting with a letter or digit)."
        )


def normalize_task(task: str | None) -> str | None:
    if task is None:
        return None
    t = task.strip().lower()
    return _TASK_ALIASES.get(t, t)


# ── Inspection ──────────────────────────────────────────────────────────


def inspect_ultralytics(path: Path) -> dict[str, Any]:
    """Read task, class names and image size from an Ultralytics checkpoint.

    Raises ImportError when ultralytics isn't installed.
    """
    from ultralytics import YOLO

    try:
        model = YOLO(str(path))
    except Exception as e:  # not an Ultralytics checkpoint
        raise ImportErrorBYO(
            f"{path.name} could not be loaded as an Ultralytics checkpoint ({e}). "
            "Only Ultralytics .pt files can be imported directly; export other "
            "PyTorch models to ONNX and import the .onnx with --task."
        ) from e
    names = getattr(model, "names", None) or {}
    imgsz = None
    args = getattr(getattr(model, "model", None), "args", None)
    if isinstance(args, dict):
        imgsz = args.get("imgsz")
    return {
        "task": _ULTRALYTICS_TASKS.get(str(getattr(model, "task", "")), None),
        "classes": [str(names[k]) for k in sorted(names)]
        if isinstance(names, dict)
        else list(names),
        "input_size": imgsz,
    }


def inspect_onnx(path: Path) -> dict[str, Any]:
    """Read metadata from an ONNX file. Raises ImportError without onnxruntime."""
    import onnxruntime as ort

    from openeye_ai.adapters.onnx_custom import read_onnx_metadata

    try:
        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    except Exception as e:
        raise ImportErrorBYO(f"{path.name} is not a loadable ONNX model: {e}") from e
    meta = read_onnx_metadata(session)
    names = meta["names"]
    imgsz = meta["imgsz"]
    return {
        "task": _ULTRALYTICS_TASKS.get(meta["task"] or "", None),
        "classes": [names[k] for k in sorted(names)] if names else [],
        "input_size": list(imgsz) if imgsz else None,
    }


def _inspect(path: Path) -> tuple[dict[str, Any], str | None]:
    """Return (metadata, warning). Missing optional deps only produce a warning."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pt":
            return inspect_ultralytics(path), None
        return inspect_onnx(path), None
    except ImportError as e:
        extra = "yolo" if suffix == ".pt" else "onnx"
        return {}, (
            f"Could not inspect {path.name} ({e.name or e} not installed); "
            f'install "openeye-sh[{extra}]" to auto-detect task and classes.'
        )


def choose_adapter(suffix: str, task: str) -> tuple[str, str]:
    """Return (adapter key, required extra) for an imported file."""
    if suffix == ".pt":
        return "ultralytics", "yolo"
    if task == "detection":
        return "onnx_yolo", "onnx"
    if task == "classification":
        return "onnx_classify", "onnx"
    return "onnx_generic", "onnx"


# ── Import ──────────────────────────────────────────────────────────────


def fetch_hf(source: Source, dest_dir: Path) -> Path:
    """Download the referenced file from Hugging Face into dest_dir."""
    from openeye_ai.utils.offline import ensure_online

    ensure_online(f"download {source.describe()}")
    from huggingface_hub import hf_hub_download, list_repo_files

    filename = source.filename
    if not filename:
        files = list_repo_files(source.repo, revision=source.revision)
        candidates = [f for f in files if f.lower().endswith(SUPPORTED_SUFFIXES)]
        if len(candidates) != 1:
            listing = ", ".join(candidates[:10]) or "none"
            raise ImportErrorBYO(
                f"{source.repo} has {len(candidates)} .pt/.onnx files ({listing}); "
                f"name one: hf:{source.repo}:<file>"
            )
        filename = candidates[0]
        source.filename = filename
    if not filename.lower().endswith(SUPPORTED_SUFFIXES):
        raise ImportErrorBYO(
            f"Unsupported file type '{filename}': import .pt (Ultralytics) or .onnx."
        )
    local = hf_hub_download(
        repo_id=source.repo,
        filename=filename,
        revision=source.revision,
        local_dir=str(dest_dir),
    )
    return Path(local)


def import_weights(
    source: Source,
    name: str,
    *,
    models_dir: Path,
    task: str | None = None,
    force: bool = False,
    description: str | None = None,
) -> dict[str, Any]:
    """Copy (or download) weights, register them, and mark them pulled.

    Returns the catalog entry. Raises ImportErrorBYO with a user-facing message.
    """
    from openeye_ai.registry import (
        is_builtin_model,
        is_user_model,
        upsert_user_model,
    )
    from openeye_ai.utils.checksum import compute_checksum
    from openeye_ai.utils.download import mark_pulled
    from openeye_ai.utils.validation import VALID_TASKS

    validate_name(name)
    if is_builtin_model(name):
        raise ImportErrorBYO(
            f"'{name}' is a built-in model name; choose another with --as."
        )
    if is_user_model(name) and not force:
        raise ImportErrorBYO(
            f"A model named '{name}' already exists. Use --force to replace it, "
            f"or `openeye remove {name}` first."
        )
    task = normalize_task(task)
    if task is not None and task not in VALID_TASKS:
        raise ImportErrorBYO(
            f"Invalid task '{task}'. Use one of: {', '.join(sorted(VALID_TASKS))}"
        )

    model_dir = models_dir / name
    models_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=models_dir, prefix=".import-") as tmp:
        staging = Path(tmp) / "model"
        staging.mkdir()
        if source.kind == "hf":
            src_file = fetch_hf(source, Path(tmp) / "download")
        else:
            src_file = source.path
        suffix = src_file.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ImportErrorBYO(
                f"Unsupported file type '{src_file.name}': import an Ultralytics .pt "
                "or an .onnx file."
            )
        dest = staging / src_file.name
        shutil.copy2(src_file, dest)

        meta, warning = _inspect(dest)
        detected = meta.get("task")
        if task and detected and task != detected:
            warning = (
                f"--task {task} overrides the task recorded in the file ({detected})."
            )
        final_task = task or detected
        if not final_task:
            hint = f" {warning}" if warning else ""
            raise ImportErrorBYO(
                f"Could not detect the task of {src_file.name}; pass --task "
                f"(e.g. --task detection).{hint}"
            )

        adapter, extra = choose_adapter(suffix, final_task)
        sha = compute_checksum(dest)
        size_mb = round(dest.stat().st_size / (1024 * 1024), 2) or 0.01
        entry: dict[str, Any] = {
            "name": name,
            "task": final_task,
            "adapter": adapter,
            "description": description or f"Imported from {source.describe()}",
            "filename": dest.name,
            "size_mb": size_mb,
            "checksum": {"algorithm": "sha256", "value": sha},
            "source": source.to_entry(),
            "extra": extra,
            "license": "user-provided",
            "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "hardware": {"cpu": True, "cuda": True, "mps": suffix == ".pt"},
        }
        if meta.get("classes"):
            entry["classes"] = meta["classes"]
        if meta.get("input_size"):
            entry["input_size"] = meta["input_size"]

        if model_dir.exists():
            shutil.rmtree(model_dir)
        shutil.move(str(staging), str(model_dir))

    mark_pulled(model_dir)
    upsert_user_model(name, entry)
    if warning:
        entry["_warning"] = warning
    if adapter == "onnx_generic":
        entry["_warning"] = (
            (entry.get("_warning", "") + " ").lstrip()
            + f"No built-in decoder for task '{final_task}' ONNX models: "
            "`openeye run` will return empty results. Register a custom adapter "
            "with `openeye register-adapter` for real output."
        )
    return entry
