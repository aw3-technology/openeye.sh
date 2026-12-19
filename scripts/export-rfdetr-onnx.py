"""Rebuild models/rfdetr-nano.onnx, the detector behind POST /v1/detect.

    uv run --python 3.12 --with 'rfdetr[onnx]==1.13.2' python scripts/export-rfdetr-onnx.py

The weights are stored as float16 and cast back to float32 when the model
loads, which keeps the file under GitHub's 100 MB limit.
"""

import tempfile
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from rfdetr import RFDETRNano

OUT = Path(__file__).resolve().parent.parent / "models" / "rfdetr-nano.onnx"

with tempfile.TemporaryDirectory() as tmp:
    RFDETRNano(device="cpu").export(output_dir=tmp)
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
