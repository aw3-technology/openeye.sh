---
title: openeye list
description: openeye list shows every vision model in the OpenEye registry, its task, size, supported hardware and whether its weights are downloaded.
---

List every model in the registry and whether it's downloaded.

```bash
openeye list
openeye list --json
```

--json prints the registry as a JSON array instead (key, name, task, description, size_mb, hardware, downloaded, variants) for scripts and agents.

The table has one row per model:

| Column | Shows |
|--------|-------|
| Model | Registry key to pass to pull, run, serve, and bench |
| Task | detection, pose, classification, segmentation, depth, ocr, face, embedding, or vla |
| Description | Short description from the registry |
| Size | Download size in MB |
| Hardware | Supported hardware (CPU, CUDA, MPS, ...) |
| Variants | Extra variants (e.g. quantized for yolov8); green when downloaded |
| Status | downloaded, or available to pull |

The built-in registry ships with the CLI (models.yaml in the package): yolov8, yolo26, yolo26-pose, yolo26-cls, rfdetr, grounding-dino, sam2, grounded-sam2, depth-anything, rapidocr, yunet, clip, and smolvla. openeye models info <model> shows one model's license, classes, size and hardware hints. Use openeye update-registry to merge in models added upstream, and openeye pull ./weights.pt --as NAME, add-model or register-adapter to add your own; both are saved to ~/.openeye/custom_models.yaml and listed alongside the built-ins (see Model Management).

For the models on the hosted API, run openeye api models instead.
