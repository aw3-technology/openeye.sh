---
title: openeye run
---

Run inference and print JSON results. The input can be an image, a directory, a quoted glob, a video file, an http(s) URL, a data:/base64: payload, or - for stdin. The model must be pulled first.

```bash
openeye run yolov8 photo.jpg
openeye run yolov8 photo.jpg --pretty
openeye run yolov8 photo.jpg --confidence 0.5 --classes person,car --max-det 20
openeye run depth-anything scene.png
openeye run grounding-dino image.jpg --prompt "red cup"
openeye run grounding-dino+sam2 image.jpg --prompt "red cup"   # chain: boxes, then masks
openeye run yolov8 photo.jpg --visualize
openeye run yolov8 photo.jpg --variant quantized
openeye run yolov8 ./images/ -o results.json
openeye run yolov8 "frames/*.jpg" --format jsonl -o results.jsonl --resume
openeye run yolov8 ./images/ --format coco -o coco.json
openeye run yolov8 https://example.com/street.jpg
openeye run yolov8 aerial.jpg --tile 640 --overlap 0.2          # sliced inference for small objects
openeye run yolov8 clip.mp4 --stride 5 --visualize              # video, annotated MP4
openeye run yolov8 clip.mp4 --track --line door:0.5,0,0.5,1 --events events.jsonl
openeye run yolov8 photo.jpg --device cuda
openeye run yolov8 photo.jpg --backend coreml                  # macOS, Ultralytics models
```

### Arguments

| Argument | Description |
|----------|-------------|
| MODEL | Model name (e.g. yolov8), or a chain such as grounding-dino+sam2 |
| IMAGE | Image, video, directory, quoted glob, http(s) URL, data:/base64: payload, or - for stdin. Omit it when piping into the command |

### Options

| Flag | Description |
|------|-------------|
| --prompt, -p <text> | Text prompt for open-vocabulary models (grounding-dino, grounded-sam2) |
| --confidence, -c <float> | Minimum confidence threshold (0.0–1.0) |
| --classes <labels> | Keep only these labels, comma-separated (e.g. person,car) |
| --iou <float> | Apply class-aware NMS at this IoU threshold |
| --max-det <n> | Keep at most N detections (highest confidence) |
| --min-area <n> | Drop boxes/masks smaller than this many pixels (values below 1 are a fraction of the image area) |
| --tile <px> | Sliced inference: run on tiles of this size and merge |
| --overlap <float> | Tile overlap ratio with --tile (default 0.2) |
| --output, -o <path> | Write results to this file (a directory for --format yolo/voc) |
| --format, -f <fmt> | json (default), jsonl, coco, yolo, voc, csv, geojson |
| --resume | Skip inputs already in the --output JSONL file and append the rest |
| --pretty | Print a human-readable, colored summary to stderr; JSON still goes to stdout |
| --visualize | Save annotated image(s); for video input, an annotated MP4 |
| --backend, -b <name> | onnx, tensorrt, or coreml (coreml exports Ultralytics models to Core ML on macOS; needs the coreml extra) |
| --variant <name> | Use a specific model variant (e.g. quantized, int8, fp16) |
| --device <name> | auto (cuda > mps > cpu), cpu, cuda, cuda:N, or mps. Env: OPENEYE_DEVICE |

Video-only options:

| Flag | Description |
|------|-------------|
| --stride <n> | Run on every Nth frame (default 1) |
| --start / --end <sec> | Time range to process |
| --track | Assign track IDs across frames (ByteTrack) |
| --zone NAME:x1,y1,x2,y2,... | Polygon zone in normalized 0-1 coordinates (repeatable) |
| --line NAME:x1,y1,x2,y2 | Counting line in normalized coordinates (repeatable) |
| --zones-file <yaml> | YAML file of zones and lines |
| --events <file> | Append zone/line enter, exit and cross events to this JSONL file |

A directory or glob runs every image and prints a JSON array (or one line per image with --format jsonl). Images that fail are skipped with a warning.

### Chains

MODEL can join a detector with later stages using +. The first model must be a detector; sam2 turns each box into a mask, and depth-anything adds a relative depth_median to each detection:

```bash
openeye run grounding-dino+sam2 kitchen.jpg -p "mug, laptop"
openeye run yolov8+depth-anything street.jpg
```

### Unix Pipeline

Output is a single line of JSON on stdout, so it composes with standard tools:

```bash
openeye run yolov8 photo.jpg | jq '.objects[] | {label, confidence}'
openeye run yolov8 photo.jpg | jq '.objects | length'
cat photo.jpg | openeye run yolov8 -
```

Piping one run into another merges their results, for example detections plus a depth map:

```bash
openeye run yolov8 photo.jpg | openeye run depth-anything -
```
