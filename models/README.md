# Bundled models

`rfdetr-nano.onnx` is [RF-DETR Nano](https://github.com/roboflow/rf-detr) by Roboflow,
trained on COCO and licensed under [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0).
It runs `POST /v1/detect` on the hosted API. Changes from the original: exported to ONNX
from `rfdetr` 1.13.2, with weights stored as float16. Rebuild it with
`scripts/export-rfdetr-onnx.py`.

OpenEye's own MIT license doesn't cover this file.
