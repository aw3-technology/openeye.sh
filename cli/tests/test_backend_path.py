"""openeye serve/watch must find perception + governance in an installed wheel,
where there is no backend/src checkout (0.3.1 exited with "Cannot find
backend/src/perception" on every pip install)."""

from __future__ import annotations

import sys

import pytest
import typer
from openeye_ai import _backend_path
from openeye_ai._cli_helpers import ensure_backend_path


@pytest.fixture()
def wheel_layout(tmp_path, monkeypatch):
    vendor = tmp_path / "_vendor"
    for pkg in ("perception", "governance"):
        (vendor / pkg).mkdir(parents=True)
    monkeypatch.setattr(_backend_path, "_CHECKOUT_SRC", tmp_path / "no-checkout")
    monkeypatch.setattr(_backend_path, "_VENDOR", vendor)
    monkeypatch.setattr(sys, "path", list(sys.path))
    return vendor


def test_checkout_is_preferred():
    assert _backend_path.backend_src("perception") == _backend_path._CHECKOUT_SRC


def test_falls_back_to_bundled_copy(wheel_layout):
    assert _backend_path.backend_src("perception") == wheel_layout
    assert _backend_path.ensure_importable("governance")
    assert str(wheel_layout) in sys.path
    assert ensure_backend_path() == wheel_layout


def test_unbundled_package_exits_with_message(wheel_layout):
    assert not _backend_path.ensure_importable("fleet")
    with pytest.raises(typer.Exit):
        ensure_backend_path("fleet")
