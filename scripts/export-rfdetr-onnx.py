"""Rebuild models/rfdetr-nano.onnx, the detector behind POST /v1/detect.

    uv run --python 3.12 --with 'rfdetr[onnx]==1.13.2' python scripts/export-rfdetr-onnx.py [size]

size is nano (default), small, medium or base, all Apache 2.0. Only nano is
committed; host the others in the folder OPENEYE_MODEL_BASE_URL points at
(as rfdetr-<size>.onnx) to offer them on /v1/detect. Input sizes are listed in
api/_lib/detector.ts (RFDETR_INPUT_SIZES).

The weights are stored as float16 and cast back to float32 when the model
loads, which keeps the nano file under GitHub's 100 MB limit.
"""

import sys
import tempfile
from pathlib import Path

import numpy as np
import onnx
import rfdetr
from onnx import TensorProto, helper, numpy_helper

SIZES = {"nano": "RFDETRNano", "small": "RFDETRSmall", "medium": "RFDETRMedium", "base": "RFDETRBase"}
size = sys.argv[1] if len(sys.argv) > 1 else "nano"
if size not in SIZES:
    sys.exit(f"size must be one of: {', '.join(SIZES)}")

OUT = Path(__file__).resolve().parent.parent / "models" / f"rfdetr-{size}.onnx"

with tempfile.TemporaryDirectory() as tmp:
    getattr(rfdetr, SIZES[size])(device="cpu").export(output_dir=tmp)
    model = onnx.load(str(next(Path(tmp).glob("*.onnx"))))

graph = model.graph
casts = []
for tensor in list(graph.initializer):
    if tensor.data_type != TensorProto.FLOAT or np.prod(tensor.dims) <= 1024:
        continue
    half = numpy_helper.from_array(numpy_helper.to_array(tensor).astype(np.float16), f"{tensor.name}_f16")
    graph.initializer.remove(tensor)
    graph.initializer.append(half)
    casts.append(helper.make_node("Cast", [half.name], [tensor.name], to=TensorProto.FLOAT))

nodes = list(graph.node)
del graph.node[:]
graph.node.extend(casts + nodes)
onnx.checker.check_model(model)
onnx.save(model, str(OUT))
print(f"{OUT} ({OUT.stat().st_size / 1e6:.0f} MB)")
