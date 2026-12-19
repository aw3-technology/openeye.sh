"""`openeye models info <name>` — everything known about one model."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import typer
from rich import print as rprint
from rich.table import Table

from openeye_ai._cli_helpers import _EXTRAS, console

# Extra -> a module whose presence means that extra is installed.
_EXTRA_PROBES = {
    "yolo": "ultralytics",
    "depth": "transformers",
    "grounding": "transformers",
    "sam": "sam2",
    "rfdetr": "rfdetr",
    "smolvla": "lerobot",
    "onnx": "onnxruntime",
    "onnx-gpu": "onnxruntime",
    "tensorrt": "tensorrt",
    "quantize": "onnx",
    "coreml": "coremltools",
}
_SAMPLE_CLASSES = 8


def _resolve_classes(value: Any) -> tuple[list[str] | None, str | None]:
    """Registry ``classes`` may be a list, ``coco80``, or a free-text note."""
    if isinstance(value, list):
        return [str(c) for c in value], None
    if value == "coco80":
        from openeye_ai.adapters.yolov8_onnx import COCO_CLASSES

        return list(COCO_CLASSES), "COCO (80 classes)"
    if isinstance(value, str):
        return None, value
    return None, None


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _required_extra(name: str, info: dict[str, Any]) -> str | None:
    if info.get("extra"):
        return str(info["extra"])
    if name in _EXTRAS:
        return _EXTRAS[name]
    adapter = str(info.get("adapter", ""))
    if "onnx" in adapter:
        return "onnx"
    if "tensorrt" in adapter:
        return "tensorrt"
    return None


def _local_benchmarks(name: str) -> list[dict[str, Any]]:
    """Latest `openeye mlops benchmark-matrix` result for this model, if any."""
    from openeye_ai import config
    from openeye_ai.mlops.persistence import safe_load_yaml_list

    path = config.OPENEYE_HOME / "benchmark_results.yaml"
    try:
        rows = [r for r in safe_load_yaml_list(path) if r.get("model_key") == name]
    except Exception:
        return []
    if not rows:
        return []
    latest = rows[-1]
    return [
        {
            "source": "local (openeye mlops benchmark-matrix)",
            "created_at": latest.get("created_at"),
            "image_size": latest.get("image_size"),
            "hardware": e.get("hardware"),
            "mean_latency_ms": e.get("mean_latency_ms"),
            "p95_latency_ms": e.get("p95_latency_ms"),
            "throughput_fps": e.get("throughput_fps"),
        }
        for e in latest.get("entries", [])
    ]


def build_model_info(name: str) -> dict[str, Any]:
    """Collect model facts as a JSON-ready dict. Raises KeyError if unknown."""
    from openeye_ai import registry
    from openeye_ai.utils.device import coreml_available, select_device
    from openeye_ai.utils.hardware import detect_hardware

    info = registry.get_model_info(name)
    models_dir = registry.MODELS_DIR
    model_dir = models_dir / name
    downloaded = registry.is_downloaded(name)

    classes, classes_note = _resolve_classes(info.get("classes"))
    extra = _required_extra(name, info)
    probe = _EXTRA_PROBES.get(extra or "")
    extra_installed = importlib.util.find_spec(probe) is not None if probe else None

    variants: dict[str, Any] = {}
    for vname, vinfo in (info.get("variants") or {}).items():
        vdir = registry.variant_dir(name, vname)
        variants[vname] = {
            "filename": vinfo.get("filename"),
            "size_mb": vinfo.get("size_mb"),
            "quantization": vinfo.get("quantization"),
            "built_locally": bool(vinfo.get("derive")),
            "downloaded": registry.is_variant_downloaded(name, vname),
            "path": str(vdir) if registry.is_variant_downloaded(name, vname) else None,
        }
    if registry.is_onnx_model(info):
        for vname in registry.DERIVED_VARIANTS:
            if vname in variants:
                continue
            done = registry.is_variant_downloaded(name, vname)
            variants[vname] = {
                "quantization": vname,
                "built_locally": True,
                "downloaded": done,
                "path": str(registry.variant_dir(name, vname)) if done else None,
            }

    hw_supported = info.get("hardware", {"cpu": True})
    detected = detect_hardware()
    try:
        recommended = select_device(allow_mps=bool(hw_supported.get("mps", False)))
    except Exception as e:  # bad OPENEYE_DEVICE
        recommended = f"error: {e}"
    hints: list[str] = []
    if detected["cuda"] and hw_supported.get("cuda"):
        hints.append("CUDA GPU detected: runs on GPU by default.")
    if detected["mps"]:
        if hw_supported.get("mps"):
            hints.append(
                "Apple Silicon: runs on MPS by default (--device cpu to opt out)."
            )
        else:
            hints.append(
                "Apple Silicon: MPS not validated for this model, CPU used by default "
                "(force with --device mps)."
            )
    cm = coreml_available()
    if cm["macos"]:
        adapter = str(info.get("adapter", ""))
        if registry.is_onnx_model(info) or adapter.endswith(":onnx"):
            hints.append(
                "CoreML: `--backend coreml` uses ONNX Runtime's CoreML provider."
            )
        elif adapter in ("yolov8", "yolo26", "ultralytics"):
            hints.append(
                "CoreML: `--backend coreml` exports a .mlpackage on first use."
            )
    if registry.is_onnx_model(info):
        hints.append(
            "Smaller/faster: `openeye pull NAME --variant int8` (CPU) or fp16 (GPU)."
        )

    checksum = info.get("checksum") or {}
    data: dict[str, Any] = {
        "key": name,
        "name": info.get("name", name),
        "description": info.get("description"),
        "task": info.get("task"),
        "license": info.get("license"),
        "catalog": "user" if registry.is_user_model(name) else "builtin",
        "source": info.get("source")
        or ({"type": "hf", "repo": info["hf_repo"]} if info.get("hf_repo") else None),
        "adapter": info.get("adapter"),
        "input_size": info.get("input_size"),
        "classes": {
            "count": len(classes) if classes is not None else None,
            "sample": classes[:_SAMPLE_CLASSES] if classes else [],
            "note": classes_note,
        },
        "weights": {
            "filename": info.get("filename"),
            "size_mb": info.get("size_mb"),
            "sha256": checksum.get("value")
            if checksum.get("algorithm", "sha256") == "sha256"
            else None,
        },
        "required_extra": extra,
        "extra_installed": extra_installed,
        "install": f'pip install "openeye-sh[{extra}]"' if extra else None,
        "hardware": {
            "supported": hw_supported,
            "detected": detected,
            "recommended_device": recommended,
            "coreml": cm,
            "hints": hints,
        },
        "benchmarks": list(info.get("benchmarks") or []) + _local_benchmarks(name),
        "installed": {
            "downloaded": downloaded,
            "path": str(model_dir) if downloaded else None,
            "disk_bytes": _dir_size(model_dir) if downloaded else 0,
        },
        "variants": variants,
    }
    return data


def models_info(
    name: str = typer.Argument(help="Model name (e.g. yolov8)"),
    as_json: bool = typer.Option(False, "--json", help="Print as JSON"),
) -> None:
    """Show license, task, classes, size, hardware hints and install state of a model."""
    try:
        data = build_model_info(name)
    except KeyError as e:
        rprint(f"[red]{str(e).strip(chr(34))}[/red]")
        raise typer.Exit(code=1)
    if as_json:
        typer.echo(json.dumps(data, indent=2, default=str))
        return

    t = Table(
        show_header=False, title=f"{data['name']} ({data['key']})", title_justify="left"
    )
    t.add_column(style="cyan", no_wrap=True)
    t.add_column()
    dash = "[dim]—[/dim]"
    t.add_row("Description", data["description"] or dash)
    t.add_row("Task", data["task"] or dash)
    t.add_row("License", data["license"] or "[dim]unknown[/dim]")
    src = data["source"]
    if isinstance(src, dict):
        src_str = src.get("path") or src.get("repo", "")
        if src.get("file"):
            src_str += f":{src['file']}"
        t.add_row("Source", f"{src.get('type')}: {src_str}")
    t.add_row("Catalog", data["catalog"])
    t.add_row("Adapter", str(data["adapter"]))
    isz = data["input_size"]
    t.add_row("Input size", str(isz) if isz else dash)
    cls = data["classes"]
    if cls["count"] is not None:
        more = "..." if cls["count"] > len(cls["sample"]) else ""
        t.add_row("Classes", f"{cls['count']}: {', '.join(cls['sample'])}{more}")
    elif cls["note"]:
        t.add_row("Classes", cls["note"])
    w = data["weights"]
    t.add_row(
        "Weights",
        f"{w['filename'] or dash}  ({w['size_mb']} MB)"
        if w["size_mb"]
        else (w["filename"] or dash),
    )
    t.add_row("sha256", w["sha256"] or "[dim]not recorded[/dim]")
    if data["required_extra"]:
        ok = data["extra_installed"]
        state = (
            "[green]installed[/green]"
            if ok
            else f"[yellow]missing[/yellow] — {data['install']}"
        )
        t.add_row("Extra", f"{data['required_extra']} ({state})")
    inst = data["installed"]
    if inst["downloaded"]:
        t.add_row(
            "Installed",
            f"[green]yes[/green] — {inst['path']} ({inst['disk_bytes'] / 1048576:.1f} MB)",
        )
    else:
        t.add_row("Installed", f"[dim]no[/dim] — openeye pull {data['key']}")
    if data["variants"]:
        parts = []
        for vname, v in data["variants"].items():
            tag = "[green]✓[/green]" if v["downloaded"] else "[dim]·[/dim]"
            built = " (built locally)" if v.get("built_locally") else ""
            parts.append(f"{tag} {vname}{built}")
        t.add_row("Variants", ", ".join(parts))
    hw = data["hardware"]
    sup = ", ".join(k.upper() for k, v in hw["supported"].items() if v) or dash
    t.add_row("Hardware", f"{sup}; this machine → {hw['recommended_device']}")
    for hint in hw["hints"]:
        t.add_row("", f"[dim]{hint}[/dim]")
    if data["benchmarks"]:
        for b in data["benchmarks"]:
            t.add_row(
                "Benchmark",
                f"{b.get('hardware', '?')}: {b.get('mean_latency_ms', '?')} ms mean, "
                f"{b.get('throughput_fps', '?')} FPS"
                + (f" [dim]({b['source']})[/dim]" if b.get("source") else ""),
            )
    else:
        t.add_row(
            "Benchmark", "[dim]none recorded (openeye bench " + data["key"] + ")[/dim]"
        )
    console.print(t)
