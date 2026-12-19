"""Fixtures for the bring-your-own / variants / bundle / device tests."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

from tests.model_ops.helpers import MODELS_DIR_MODULES


@pytest.fixture()
def oe_home(tmp_openeye_home, monkeypatch) -> Path:
    """tmp_openeye_home with every module's MODELS_DIR pointed into it."""
    models = tmp_openeye_home / "models"
    models.mkdir(parents=True, exist_ok=True)
    for name in MODELS_DIR_MODULES:
        monkeypatch.setattr(importlib.import_module(name), "MODELS_DIR", models)
    return tmp_openeye_home


@pytest.fixture()
def clean_env():
    """Restore os.environ afterwards (code under test sets offline/device vars)."""
    saved = dict(os.environ)
    for key in (
        "OPENEYE_OFFLINE",
        "OPENEYE_DEVICE",
        "OPENEYE_BACKEND",
        "HF_HUB_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "YOLO_OFFLINE",
    ):
        os.environ.pop(key, None)
    yield os.environ
    os.environ.clear()
    os.environ.update(saved)
