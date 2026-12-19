"""Feedback -> training loop: export -> dataset -> train -> evaluate -> promote.

``openeye mlops loop <model>`` strings the existing MLOps building blocks
together:

1. **export** — unfed feedback annotations become a correction batch
   (:func:`openeye_ai.mlops.feedback.create_feedback_batch`).
2. **dataset** — corrections with boxes (plus an optional base YOLO dataset)
   are written as a YOLO dataset with ``data.yaml`` and a held-out JSONL
   evaluation split.
3. **train** — ``--train-cmd`` (a template run without a shell) or, when
   ``ultralytics`` is installed and the model has ``.pt`` weights, a YOLO
   fine-tune.
4. **evaluate** — baseline and candidate on the same eval set
   (:func:`openeye_ai.mlops.evaluation.evaluate_model`).
5. **promote** — only if the candidate beats the baseline by
   ``min_improvement`` on ``metric`` and clears ``min_score``: registers a new
   version in the enterprise registry and requests promotion, or stages the
   weights under ``models/<model>/candidates/`` (``--install`` swaps them in,
   keeping a backup).

Every step is recorded in ``<work_dir>/loop_report.json``. ``dry_run`` plans
the run without writing anything or marking feedback as used.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import yaml

METRICS = ("mAP", "f1", "precision", "recall")
_WEIGHT_SUFFIXES = (".pt", ".onnx", ".engine", ".safetensors", ".bin")


@dataclass
class LoopConfig:
    model: str
    work_dir: Path
    base_dataset: Optional[Path] = None  # YOLO dir with data.yaml
    eval_dataset: Optional[Path] = None  # COCO .json / .jsonl
    train_cmd: Optional[str] = None
    epochs: int = 10
    metric: str = "mAP"
    min_improvement: float = 0.0
    min_score: float = 0.0
    min_feedback: int = 1
    val_fraction: float = 0.2
    promote_to: str = "staging"
    install: bool = False
    version: Optional[str] = None
    iou_threshold: float = 0.5
    confidence: float = 0.25
    dry_run: bool = False


@dataclass
class StepResult:
    name: str
    status: str  # ok | skipped | failed | planned
    detail: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class LoopReport:
    model: str
    started_at: str
    dry_run: bool
    steps: list[StepResult] = field(default_factory=list)
    decision: str = "pending"  # promoted | rejected | stopped | planned
    baseline: dict = field(default_factory=dict)
    candidate: dict = field(default_factory=dict)
    candidate_weights: str = ""
    new_version: str = ""

    def add(self, step: StepResult) -> StepResult:
        self.steps.append(step)
        return step

    def to_dict(self) -> dict:
        return asdict(self)


# ── helpers ───────────────────────────────────────────────────────────


def _split_for(key: str, val_fraction: float) -> str:
    h = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "val" if h < val_fraction else "train"


def _balanced_splits(keys: list[str], val_fraction: float) -> list[str]:
    """Stable hash split, but never all-val or all-train once there are two
    or more images: a small feedback batch must still train and evaluate."""
    splits = [_split_for(k, val_fraction) for k in keys]
    if len(keys) >= 2 and val_fraction > 0:
        hashes = [hashlib.sha1(k.encode()).hexdigest() for k in keys]
        if "train" not in splits:
            splits[max(range(len(keys)), key=hashes.__getitem__)] = "train"
        if "val" not in splits:
            splits[min(range(len(keys)), key=hashes.__getitem__)] = "val"
    return splits


def _yolo_line(cls_id: int, bbox: dict) -> str:
    x, y, w, h = (float(bbox[k]) for k in ("x", "y", "w", "h"))
    return f"{cls_id} {x + w / 2:.6f} {y + h / 2:.6f} {w:.6f} {h:.6f}"


def _read_names(data_yaml: Path) -> list[str]:
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8")) or {}
    names = data.get("names", [])
    if isinstance(names, dict):
        return [names[k] for k in sorted(names)]
    return list(names)


def build_yolo_dataset(
    corrections: list[dict],
    out_dir: Path,
    *,
    base_dataset: Optional[Path] = None,
    val_fraction: float = 0.2,
) -> dict:
    """Write a YOLO dataset from correction records.

    Corrections are ``{"image_source", "label", "bbox"?}``; several records
    for one image become several label lines. Records without a box can't
    train a detector and are counted as ``skipped_no_bbox``. With a base
    dataset, its images/labels are linked in and its class list is kept
    (new labels are appended).
    """
    names: list[str] = []
    if base_dataset is not None:
        names = _read_names(base_dataset / "data.yaml")
    by_image: dict[str, list[tuple[str, dict]]] = {}
    skipped = missing = 0
    for c in corrections:
        if not c.get("bbox"):
            skipped += 1
            continue
        src = Path(c["image_source"])
        if not src.exists():
            missing += 1
            continue
        by_image.setdefault(str(src), []).append((c["label"], c["bbox"]))
        if c["label"] not in names:
            names.append(c["label"])

    for split in ("train", "val"):
        (out_dir / "images" / split).mkdir(parents=True, exist_ok=True)
        (out_dir / "labels" / split).mkdir(parents=True, exist_ok=True)

    counts = {"train": 0, "val": 0}
    eval_rows: list[dict] = []
    items = sorted(by_image.items())
    splits = _balanced_splits([k for k, _ in items], val_fraction)
    for i, ((src_s, boxes), split) in enumerate(zip(items, splits)):
        src = Path(src_s)
        stem = f"fb_{i:05d}_{src.stem}"
        dest = out_dir / "images" / split / f"{stem}{src.suffix}"
        shutil.copy2(src, dest)
        (out_dir / "labels" / split / f"{stem}.txt").write_text(
            "\n".join(_yolo_line(names.index(lb), bb) for lb, bb in boxes) + "\n",
            encoding="utf-8",
        )
        counts[split] += 1
        if split == "val":
            eval_rows.append(
                {
                    "image": f"images/val/{dest.name}",
                    "labels": [{"label": lb, "bbox": bb} for lb, bb in boxes],
                }
            )

    if base_dataset is not None:
        for split in ("train", "val"):
            img_dir = base_dataset / "images" / split
            lbl_dir = base_dataset / "labels" / split
            if not img_dir.is_dir():
                continue
            for img in sorted(img_dir.iterdir()):
                dest = out_dir / "images" / split / f"base_{img.name}"
                if not dest.exists():
                    shutil.copy2(img, dest)
                lbl = lbl_dir / f"{img.stem}.txt"
                if lbl.exists():
                    shutil.copy2(
                        lbl, out_dir / "labels" / split / f"base_{img.stem}.txt"
                    )
                counts[split] += 1

    # Ultralytics needs a non-empty val split; fall back to train.
    val_rel = "images/val" if counts["val"] else "images/train"
    data_yaml = out_dir / "data.yaml"
    data_yaml.write_text(
        yaml.safe_dump(
            {
                "path": str(out_dir.resolve()),
                "train": "images/train",
                "val": val_rel,
                "names": {i: n for i, n in enumerate(names)},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    eval_path = out_dir / "eval.jsonl"
    eval_path.write_text(
        "".join(json.dumps(r) + "\n" for r in eval_rows), encoding="utf-8"
    )
    return {
        "data_yaml": str(data_yaml),
        "eval_jsonl": str(eval_path) if eval_rows else "",
        "names": names,
        "train_images": counts["train"],
        "val_images": counts["val"],
        "skipped_no_bbox": skipped,
        "missing_images": missing,
    }


def find_weights(model_dir: Path) -> Optional[Path]:
    """Largest weights file in a model directory (ties: last by name, so the
    answer doesn't depend on the filesystem's listing order)."""
    if not model_dir.is_dir():
        return None
    files = [p for p in model_dir.iterdir() if p.suffix in _WEIGHT_SUFFIXES]
    return max(files, key=lambda p: (p.stat().st_size, p.name)) if files else None


def stage_candidate_dir(model_dir: Path, candidate: Path, dest: Path) -> Path:
    """A copy of ``model_dir`` with the main weights file replaced by
    ``candidate`` (same filename), so the model's adapter loads it as is."""
    dest.mkdir(parents=True, exist_ok=True)
    target_name = candidate.name
    current = find_weights(model_dir)
    if current is not None and current.suffix == candidate.suffix:
        target_name = current.name
    if model_dir.is_dir():
        for f in model_dir.iterdir():
            if f.is_file() and f.name != target_name:
                shutil.copy2(f, dest / f.name)
    shutil.copy2(candidate, dest / target_name)
    return dest


def default_train(
    cfg: LoopConfig, data_yaml: Path, base_weights: Optional[Path], out_dir: Path
) -> Path:
    """Run ``cfg.train_cmd`` or an ultralytics fine-tune; return new weights."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if cfg.train_cmd:
        ctx = {
            "data": str(data_yaml),
            "weights": str(base_weights or ""),
            "out": str(out_dir),
            "epochs": str(cfg.epochs),
            "model": cfg.model,
        }
        from openeye_ai.utils.cmdline import split_command

        argv = [a.format(**ctx) for a in split_command(cfg.train_cmd)]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=3600 * 12)
        (out_dir / "train.log").write_text(
            proc.stdout + "\n" + proc.stderr, encoding="utf-8"
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"train command exited {proc.returncode}: {proc.stderr[-500:]}"
            )
        weights = find_weights(out_dir)
        if weights is None:
            raise RuntimeError(f"train command wrote no weights into {out_dir}")
        return weights

    if base_weights is None or base_weights.suffix != ".pt":
        raise RuntimeError(
            "No --train-cmd and no .pt weights to fine-tune; pass --train-cmd "
            "'python train.py --data {data} --weights {weights} --out {out}'"
        )
    try:
        from ultralytics import YOLO
    except ImportError as e:
        raise RuntimeError(
            "Fine-tuning needs ultralytics (pip install 'openeye-sh[yolo]') "
            "or a --train-cmd"
        ) from e
    model = YOLO(str(base_weights))
    model.train(
        data=str(data_yaml),
        epochs=cfg.epochs,
        project=str(out_dir),
        name="train",
        exist_ok=True,
    )
    best = out_dir / "train" / "weights" / "best.pt"
    if not best.exists():
        raise RuntimeError(f"Training finished but {best} is missing")
    return best


def default_evaluate(
    cfg: LoopConfig, model_dir: Path, eval_dataset: Path
) -> dict[str, float]:
    from openeye_ai.mlops.evaluation import evaluate_model
    from openeye_ai.registry import get_adapter

    adapter = get_adapter(cfg.model)
    adapter.load(model_dir)
    m = evaluate_model(
        adapter,
        eval_dataset,
        iou_threshold=cfg.iou_threshold,
        confidence_threshold=cfg.confidence,
    )
    return {k: float(getattr(m, k)) for k in METRICS}


# ── the loop ──────────────────────────────────────────────────────────


TrainFn = Callable[[LoopConfig, Path, Optional[Path], Path], Path]
EvalFn = Callable[[LoopConfig, Path, Path], dict]


def run_feedback_loop(
    cfg: LoopConfig,
    *,
    train_fn: TrainFn = default_train,
    eval_fn: EvalFn = default_evaluate,
    log: Callable[[str], None] = lambda s: None,
) -> LoopReport:
    from openeye_ai.config import MODELS_DIR
    from openeye_ai.mlops import feedback as fb

    if cfg.metric not in METRICS:
        raise ValueError(f"metric must be one of {METRICS}")
    report = LoopReport(
        model=cfg.model,
        started_at=datetime.now(timezone.utc).isoformat(),
        dry_run=cfg.dry_run,
    )
    work = Path(cfg.work_dir)
    model_dir = MODELS_DIR / cfg.model
    base_weights = find_weights(model_dir)

    def finish(decision: str) -> LoopReport:
        report.decision = decision
        if not cfg.dry_run:
            work.mkdir(parents=True, exist_ok=True)
            (work / "loop_report.json").write_text(
                json.dumps(report.to_dict(), indent=2, default=str), encoding="utf-8"
            )
        return report

    # 1. export feedback
    unfed = fb.list_annotations(model_key=cfg.model, unfed_only=True)
    with_box = sum(1 for a in unfed if a.correct_bbox)
    if len(unfed) < cfg.min_feedback:
        report.add(
            StepResult(
                "export",
                "skipped",
                f"{len(unfed)} unfed annotation(s) < --min-feedback {cfg.min_feedback}",
            )
        )
        return finish("stopped")
    if cfg.dry_run:
        report.add(
            StepResult(
                "export",
                "planned",
                f"{len(unfed)} annotation(s), {with_box} with boxes",
                {"annotations": len(unfed), "with_bbox": with_box},
            )
        )
        report.add(
            StepResult(
                "dataset",
                "planned",
                f"YOLO dataset -> {work / 'dataset'}"
                + (f" (+ base {cfg.base_dataset})" if cfg.base_dataset else ""),
            )
        )
        report.add(
            StepResult(
                "train",
                "planned",
                cfg.train_cmd
                or f"ultralytics fine-tune of {base_weights} for {cfg.epochs} epochs",
            )
        )
        report.add(
            StepResult(
                "evaluate",
                "planned",
                f"baseline vs candidate on {cfg.eval_dataset or 'held-out split'} "
                f"({cfg.metric})",
            )
        )
        report.add(
            StepResult(
                "promote",
                "planned",
                f"if {cfg.metric} improves by >= {cfg.min_improvement} and "
                f">= {cfg.min_score}: "
                + ("install" if cfg.install else f"promote to {cfg.promote_to}"),
            )
        )
        return finish("planned")

    corrections_path = work / "corrections.jsonl"
    batch = fb.create_feedback_batch(cfg.model, str(corrections_path))
    batch = fb.execute_feedback_batch(batch.id)
    if batch.status.value != "completed":
        report.add(
            StepResult("export", "failed", batch.error or "feedback batch failed")
        )
        return finish("stopped")
    corrections = [
        json.loads(line)
        for line in corrections_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report.add(
        StepResult(
            "export",
            "ok",
            f"batch {batch.id}: {len(corrections)} correction(s)",
            {"batch_id": batch.id, "path": str(corrections_path)},
        )
    )
    log(report.steps[-1].detail)

    # 2. dataset
    ds = build_yolo_dataset(
        corrections,
        work / "dataset",
        base_dataset=cfg.base_dataset,
        val_fraction=cfg.val_fraction,
    )
    if ds["train_images"] == 0:
        report.add(
            StepResult(
                "dataset",
                "failed",
                "no trainable images (corrections need a bbox and an existing image)",
                ds,
            )
        )
        return finish("stopped")
    report.add(
        StepResult(
            "dataset",
            "ok",
            f"{ds['train_images']} train / {ds['val_images']} val images, "
            f"{len(ds['names'])} classes",
            ds,
        )
    )
    log(report.steps[-1].detail)

    eval_dataset = cfg.eval_dataset or (
        Path(ds["eval_jsonl"]) if ds["eval_jsonl"] else None
    )
    if eval_dataset is None:
        report.add(
            StepResult(
                "dataset",
                "failed",
                "no evaluation data: pass --eval-dataset or add more feedback",
            )
        )
        return finish("stopped")

    # 3. train
    try:
        weights = train_fn(cfg, Path(ds["data_yaml"]), base_weights, work / "train")
    except Exception as e:
        report.add(StepResult("train", "failed", str(e)))
        return finish("stopped")
    report.candidate_weights = str(weights)
    report.add(StepResult("train", "ok", f"candidate weights {weights}"))
    log(report.steps[-1].detail)

    # 4. evaluate
    try:
        report.baseline = eval_fn(cfg, model_dir, eval_dataset)
        cand_dir = stage_candidate_dir(
            model_dir, Path(weights), work / "candidate_model"
        )
        report.candidate = eval_fn(cfg, cand_dir, eval_dataset)
    except Exception as e:
        report.add(StepResult("evaluate", "failed", str(e)))
        return finish("stopped")
    b, c = report.baseline.get(cfg.metric, 0.0), report.candidate.get(cfg.metric, 0.0)
    report.add(
        StepResult(
            "evaluate",
            "ok",
            f"{cfg.metric}: baseline {b:.4f} -> candidate {c:.4f} ({c - b:+.4f})",
        )
    )
    log(report.steps[-1].detail)

    # 5. promote if better
    better = c > b and (c - b) >= cfg.min_improvement and c >= cfg.min_score
    if not better:
        report.add(
            StepResult(
                "promote",
                "skipped",
                f"candidate not better (needs > baseline, +{cfg.min_improvement} "
                f"and >= {cfg.min_score})",
            )
        )
        return finish("rejected")
    try:
        report.add(_promote(cfg, report, Path(weights), model_dir))
    except Exception as e:
        report.add(StepResult("promote", "failed", str(e)))
        return finish("rejected")
    log(report.steps[-1].detail)
    return finish("promoted")


def _promote(
    cfg: LoopConfig, report: LoopReport, weights: Path, model_dir: Path
) -> StepResult:
    from openeye_ai.mlops import model_registry as reg

    version = cfg.version or datetime.now(timezone.utc).strftime("%Y.%m.%d-%H%M%S")
    report.new_version = version
    metrics = {k: report.candidate.get(k) for k in ("precision", "recall", "f1", "mAP")}

    try:
        reg.get_registered_model(cfg.model)
        in_registry = True
    except KeyError:
        in_registry = False

    if in_registry:
        from openeye_ai.mlops.lifecycle import request_promotion
        from openeye_ai.mlops.schemas import (
            ModelFormat,
            ModelStage,
            PromotionRequest,
        )

        fmt = {".pt": "pytorch", ".onnx": "onnx"}.get(weights.suffix, "pytorch")
        reg.add_version(
            cfg.model,
            file_path=str(weights),
            version=version,
            format=ModelFormat(fmt),
            author="openeye mlops loop",
            changelog=f"feedback loop: {report.steps[0].detail}",
            training_dataset=str(report.steps[1].data.get("data_yaml", "")),
            training_metrics=metrics,
        )
        record = request_promotion(
            PromotionRequest(
                model_key=cfg.model,
                version=version,
                target_stage=ModelStage(cfg.promote_to),
                requester="openeye mlops loop",
                reason=f"{cfg.metric} {report.baseline.get(cfg.metric, 0):.4f} -> "
                f"{report.candidate.get(cfg.metric, 0):.4f}",
            )
        )
        detail = f"registered v{version}; promotion to {cfg.promote_to}: {record.status.value}"
        data = {"version": version, "promotion": record.status.value}
    else:
        cand = model_dir / "candidates" / version
        cand.mkdir(parents=True, exist_ok=True)
        shutil.copy2(weights, cand / weights.name)
        (cand / "metrics.json").write_text(
            json.dumps(report.candidate, indent=2), encoding="utf-8"
        )
        detail = f"staged {cand}"
        data = {"version": version, "path": str(cand)}

    if cfg.install:
        current = find_weights(model_dir)
        target = model_dir / (current.name if current is not None else weights.name)
        if target.exists():
            backup = model_dir / "backups" / version
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.name)
            data["backup"] = str(backup / target.name)
        shutil.copy2(weights, target)
        detail += f"; installed as {target}"
        data["installed"] = str(target)
    return StepResult("promote", "ok", detail, data)
