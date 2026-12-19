"""Pluggable text embedders for semantic memory recall.

Three backends, picked by :func:`get_embedder`:

* ``sentence-transformers`` — a small sentence model (default
  ``all-MiniLM-L6-v2``) when the package is installed.
* ``clip`` — the text tower of a CLIP model via ``transformers`` (explicit
  opt-in only, it is a large download).
* ``hash`` — a deterministic hashing-trick embedder over word tokens and
  character trigrams. No extra dependencies, no downloads, works offline.
  Lexical rather than truly semantic, but stable across runs and machines.

Choose with ``OPENEYE_MEMORY_EMBEDDER`` (``auto`` | ``hash`` |
``sentence-transformers`` | ``clip``). ``auto`` uses sentence-transformers when
it is importable and falls back to ``hash`` if it cannot be loaded (offline,
missing weights).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Protocol

import numpy as np

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Words that carry no signal for "what was seen" queries.
STOPWORDS = frozenset(
    """a an the is was were be been are am of in on at to for from by with and or
    when where what which who whom did do does last seen see saw time times
    ago it its this that these those there here any some my our your me i we you
    how many much has have had ever recently latest most first""".split()
)


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray:  # (n, dim) float32, L2-normed
        ...


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _normalize(mat: np.ndarray) -> np.ndarray:
    mat = np.asarray(mat, dtype=np.float32)
    if mat.ndim == 1:
        mat = mat[None, :]
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


class HashingEmbedder:
    """Deterministic feature-hashing embedder (no dependencies)."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim
        self.name = f"hash-{dim}"

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(h, "little")
        return val % self.dim, (1.0 if (val >> 63) & 1 else -1.0)

    def _embed_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = tokenize(text)
        for tok in tokens:
            weight = 0.3 if tok in STOPWORDS else 1.0
            # Crude singularisation so "mugs" ~ "mug".
            stem = tok[:-1] if len(tok) > 3 and tok.endswith("s") else tok
            idx, sign = self._bucket("w:" + stem)
            vec[idx] += sign * weight * 2.0
            padded = f"#{stem}#"
            for i in range(len(padded) - 2):
                idx, sign = self._bucket("c:" + padded[i : i + 3])
                vec[idx] += sign * weight * 0.5
        for a, b in zip(tokens, tokens[1:]):
            idx, sign = self._bucket(f"b:{a}_{b}")
            vec[idx] += sign * 0.5
        return vec

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return _normalize(np.stack([self._embed_one(t) for t in texts]))


class SentenceTransformerEmbedder:
    """sentence-transformers backend (optional dependency)."""

    def __init__(self, model_name: str | None = None) -> None:
        from sentence_transformers import SentenceTransformer  # lazy

        model_name = model_name or os.environ.get(
            "OPENEYE_MEMORY_EMBED_MODEL", "all-MiniLM-L6-v2"
        )
        self._model = SentenceTransformer(model_name)
        self.dim = int(self._model.get_sentence_embedding_dimension())
        self.name = f"st:{model_name}"

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return _normalize(self._model.encode(texts, convert_to_numpy=True))


class ClipTextEmbedder:
    """CLIP text-tower backend via transformers (optional dependency)."""

    def __init__(self, model_name: str | None = None) -> None:
        import torch  # noqa: F401  lazy
        from transformers import CLIPModel, CLIPTokenizer

        model_name = model_name or os.environ.get(
            "OPENEYE_MEMORY_CLIP_MODEL", "openai/clip-vit-base-patch32"
        )
        self._tok = CLIPTokenizer.from_pretrained(model_name)
        self._model = CLIPModel.from_pretrained(model_name).eval()
        self.dim = int(self._model.config.projection_dim)
        self.name = f"clip:{model_name}"

    def embed(self, texts: list[str]) -> np.ndarray:
        import torch

        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        inputs = self._tok(texts, padding=True, truncation=True, return_tensors="pt")
        with torch.no_grad():
            feats = self._model.get_text_features(**inputs)
        return _normalize(feats.cpu().numpy())


def get_embedder(kind: str | None = None) -> Embedder:
    """Return an embedder for ``kind`` (see module docstring)."""
    kind = (kind or os.environ.get("OPENEYE_MEMORY_EMBEDDER", "auto")).lower()
    if kind in ("hash", "hashing", "none"):
        return HashingEmbedder()
    if kind in ("sentence-transformers", "st", "sbert"):
        return SentenceTransformerEmbedder()
    if kind == "clip":
        return ClipTextEmbedder()
    # auto
    try:
        import importlib.util

        if importlib.util.find_spec("sentence_transformers") is not None:
            return SentenceTransformerEmbedder()
    except Exception as e:  # offline, missing weights, broken torch...
        logger.warning("sentence-transformers unavailable (%s); using hash embedder", e)
    return HashingEmbedder()


def cosine_scores(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Cosine similarity of one (normalised) query against normalised rows."""
    if matrix.size == 0:
        return np.zeros(0, dtype=np.float32)
    return matrix @ np.asarray(query, dtype=np.float32).reshape(-1)
