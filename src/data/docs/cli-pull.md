---
title: openeye pull
---

Download model weights from Hugging Face Hub to ~/.openeye/models/<model>/ (or $OPENEYE_HOME/models), or import your own weights.

```bash
openeye pull yolov8
openeye pull depth-anything
openeye pull grounding-dino
openeye pull yolov8 --quantized
openeye pull my-onnx-model --variant int8     # build an int8/fp16 variant locally from ONNX weights
openeye pull --all
openeye pull ./best.pt --as helmets           # bring your own weights (.pt or .onnx)
openeye pull hf:org/repo:model.onnx --as mymodel --task detection
```

### Arguments

| Argument | Description |
|----------|-------------|
| MODEL | Registry key to pull (see openeye list), a local .pt/.onnx file, or hf:org/repo[:file]. Optional when --all is given |

### Options

| Flag | Description |
|------|-------------|
| --all | Pull every model in the registry |
| --variant <name> | Pull a specific variant (yolov8 has a quantized variant, yolov8n_int8.onnx) |
| --quantized | Shortcut for --variant quantized |
| --force | Re-download even if already present |
| --as <name> | Name to register imported weights under (file and hf: sources only) |
| --task <task> | Task of imported weights (detection, segmentation, classification, pose, ...). Auto-detected for Ultralytics .pt files |
| --offline | Never touch the network (same as the global --offline or OPENEYE_OFFLINE=1) |

int8 and fp16 variants of ONNX models are built locally from the base weights (needs the quantize extra), so they need no download.

### Bring your own weights

openeye pull with a file path or hf: source imports the weights, records a sha256, and adds the model to ~/.openeye/custom_models.yaml. Ultralytics .pt files get their task and class names read from the checkpoint. Then use it like any other model: openeye run helmets photo.jpg.

### Registry

| Key | Task | Weights |
|-----|------|---------|
| yolov8 | detection | ultralytics/yolov8 (yolov8n.pt) |
| yolo26 | detection | Ultralytics/YOLO26 (yolo26n.pt) |
| depth-anything | depth | depth-anything/Depth-Anything-V2-Small-hf |
| grounding-dino | detection (open-vocabulary) | IDEA-Research/grounding-dino-tiny |
| sam2 | segmentation | facebook/sam2-hiera-small |
| rfdetr | detection | rfdetr/rfdetr-base |
| smolvla | vla (vision-language-action) | lerobot/smolvla_base |
| yolo26-pose | pose | Ultralytics/YOLO26 (yolo26n-pose.pt) |
| yolo26-cls | classification | Ultralytics/YOLO26 (yolo26n-cls.pt) |
| rapidocr | ocr | bundled with the rapidocr package (PP-OCR ONNX) |
| yunet | face | opencv/face_detection_yunet |
| clip | embedding | laion/CLIP-ViT-B-32-laion2B-s34B-b79K |
| grounded-sam2 | segmentation (open-vocabulary) | IDEA-Research/grounding-dino-tiny + facebook/sam2.1-hiera-tiny |

Running a model also needs its Python extra, for example pipx install "openeye-sh[depth]" --force; the CLI tells you which one if it's missing. To delete downloaded weights, run openeye remove <model> (see Model Management).
