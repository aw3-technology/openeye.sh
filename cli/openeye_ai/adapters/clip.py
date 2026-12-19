"""Image embedding adapter — CLIP ViT-B/32 (LAION-2B) via transformers.

predict() returns an L2-normalized image embedding. With a prompt of
comma-separated labels (`--prompt "cat, dog, car"`) it also returns zero-shot
`classifications`. embed_text() gives text embeddings in the same space.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image

from openeye_ai.adapters._common import hf_snapshot, parse_labels
from openeye_ai.adapters.base import ModelAdapter, ModelNotLoadedError

HF_REPO = "laion/CLIP-ViT-B-32-laion2B-s34B-b79K"
PROMPT_TEMPLATE = "a photo of a {}."


def _features(out):
    # transformers 5 returns a ModelOutput with pooler_output; 4.x returns a tensor.
    return getattr(out, "pooler_output", out)


class Adapter(ModelAdapter):
    def __init__(self) -> None:
        self._processor = None
        self._model_obj = None

    def pull(self, model_dir: Path) -> None:
        # Only the transformers safetensors weights (the repo also has open_clip + .bin copies).
        hf_snapshot(
            HF_REPO,
            model_dir,
            allow_patterns=["*.json", "*.txt", "model.safetensors"],
        )

    def _do_load(self, model_dir: Path) -> None:
        from transformers import CLIPModel, CLIPProcessor

        self._processor = CLIPProcessor.from_pretrained(str(model_dir))
        self._model_obj = CLIPModel.from_pretrained(str(model_dir))
        self._model_obj.eval()

    def _image_embedding(self, image: Image.Image):
        import torch

        inputs = self._processor(images=image, return_tensors="pt")
        with torch.no_grad():
            feats = _features(self._model_obj.get_image_features(**inputs))
        return torch.nn.functional.normalize(feats, dim=-1)

    def embed_text(self, texts: list[str]) -> list[list[float]]:
        """L2-normalized text embeddings, comparable with image embeddings by dot product."""
        if not self._loaded:
            raise ModelNotLoadedError("Model not loaded. Call load() first.")
        return self._text_embedding(texts).tolist()

    def _text_embedding(self, texts: list[str]):
        import torch

        inputs = self._processor(text=texts, return_tensors="pt", padding=True)
        with torch.no_grad():
            feats = _features(self._model_obj.get_text_features(**inputs))
        return torch.nn.functional.normalize(feats, dim=-1)

    def _do_predict(self, image: Image.Image) -> dict[str, Any]:
        start = time.perf_counter()
        emb = self._image_embedding(image)
        elapsed = (time.perf_counter() - start) * 1000
        return {
            "objects": [],
            "embedding": [round(float(v), 6) for v in emb[0].tolist()],
            "inference_ms": round(elapsed, 2),
        }

    def zero_shot(
        self, image: Image.Image, labels: list[str], top_k: int | None = None
    ) -> dict[str, Any]:
        """Embedding plus softmax-ranked labels."""
        import torch

        if not self._loaded:
            raise ModelNotLoadedError("Model not loaded. Call load() first.")
        start = time.perf_counter()
        img = self._image_embedding(image)
        txt = self._text_embedding([PROMPT_TEMPLATE.format(lb) for lb in labels])
        scale = self._model_obj.logit_scale.exp()
        probs = torch.softmax(scale * img @ txt.T, dim=-1)[0].tolist()
        elapsed = (time.perf_counter() - start) * 1000

        ranked = sorted(zip(labels, probs), key=lambda p: p[1], reverse=True)
        if top_k:
            ranked = ranked[:top_k]
        return {
            "objects": [],
            "embedding": [round(float(v), 6) for v in img[0].tolist()],
            "classifications": [
                {"label": lb, "confidence": round(float(p), 4)} for lb, p in ranked
            ],
            "inference_ms": round(elapsed, 2),
        }

    def predict_with_prompt(self, image: Image.Image, prompt: str) -> dict[str, Any]:
        labels = parse_labels(prompt)
        if not labels:
            return self.predict(image)
        return self.zero_shot(image, labels)
