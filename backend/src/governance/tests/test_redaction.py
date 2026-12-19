"""Tests for the visual_redaction policy and the apply_redaction helper.

No model downloads: YuNet is never present here, so face detection runs on
the person-box heuristic, the fail-closed path, or a fake detector.
"""

from __future__ import annotations

import base64
import io

import numpy as np
import pytest
from PIL import Image

from governance.context import GovernanceContext
from governance.engine import GovernanceEngine
from governance.models import GovernanceConfig, PolicyConfig, PolicyDecision
from governance.redaction import (
    RedactionConfig,
    Redactor,
    apply_redaction,
    redaction_config_from_engine,
)


def _noisy(w=200, h=200, seed=0) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8))


def _var(img: Image.Image, box) -> float:
    return float(np.asarray(img.crop(box)).astype(float).var())


PERSON = {
    "label": "person",
    "confidence": 0.9,
    "bbox": {"x": 0.25, "y": 0.1, "w": 0.5, "h": 0.8},
}
CAR = {
    "label": "car",
    "confidence": 0.9,
    "bbox": {"x": 0.0, "y": 0.5, "w": 0.5, "h": 0.5},
}


def _cfg(**kw) -> RedactionConfig:
    base = {"face_detector": "heuristic", "padding": 0.0}
    base.update(kw)
    return RedactionConfig.from_dict(base)


def test_config_validation():
    with pytest.raises(ValueError):
        RedactionConfig.from_dict({"method": "smudge"})
    cfg = RedactionConfig.from_dict({"targets": ["Faces", "license-plates"]})
    assert cfg.faces and cfg.plates


def test_heuristic_face_blurs_head_only():
    img = _noisy()
    out = apply_redaction(img, _cfg(targets=["faces"]), detections=[PERSON])
    # head region (top of the person box) is blurred ...
    head = (int(0.35 * 200), int(0.1 * 200) + 2, int(0.65 * 200), int(0.25 * 200))
    assert _var(out, head) < _var(img, head) * 0.3
    # ... the legs are untouched
    legs = (60, 150, 140, 180)
    assert np.array_equal(np.asarray(out.crop(legs)), np.asarray(img.crop(legs)))


def test_fail_closed_blurs_whole_frame_without_detector_or_people():
    img = _noisy()
    report: list = []
    out = apply_redaction(img, _cfg(targets=["faces"]), detections=[], report=report)
    assert report[0].full_frame
    assert _var(out, (0, 0, 200, 200)) < _var(img, (0, 0, 200, 200)) * 0.3


def test_fail_open_leaves_frame_when_nothing_found():
    img = _noisy()
    out = apply_redaction(
        img, _cfg(targets=["faces"], fail_closed=False), detections=[]
    )
    assert np.array_equal(np.asarray(out), np.asarray(img))


def test_plate_vehicle_band_and_hook(monkeypatch):
    import types
    import sys

    mod = types.ModuleType("fake_plates")
    mod.detect = lambda img: [(150, 20, 40, 20)]  # pixels
    monkeypatch.setitem(sys.modules, "fake_plates", mod)
    img = _noisy()
    cfg = _cfg(targets=["license_plates"], plate_detector="fake_plates:detect")
    report: list = []
    out = apply_redaction(img, cfg, detections=[CAR], report=report)
    kinds = [r["kind"] for r in report[0].regions]
    assert kinds.count("license_plate") == 2
    assert _var(out, (150, 20, 190, 40)) < _var(img, (150, 20, 190, 40)) * 0.3
    assert _var(out, (25, 165, 75, 195)) < _var(img, (25, 165, 75, 195)) * 0.3


def test_extra_labels_and_box_method():
    img = _noisy()
    cfg = _cfg(targets=[], labels=["screen"], method="box")
    det = {"label": "screen", "bbox": {"x1": 10, "y1": 10, "x2": 50, "y2": 50}}
    out = apply_redaction(img, cfg, detections=[det])
    assert np.asarray(out.crop((10, 10, 50, 50))).max() == 0


def test_pixelate_and_numpy_roundtrip():
    arr = np.asarray(_noisy())
    out = apply_redaction(
        arr, _cfg(method="pixelate", targets=["faces"]), detections=[PERSON]
    )
    assert isinstance(out, np.ndarray) and out.shape == arr.shape
    assert not np.array_equal(out, arr)


def test_encoded_forms_and_result_dict():
    img = _noisy()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()
    cfg = _cfg(targets=["faces"])

    out_bytes = apply_redaction(raw, cfg, detections=[PERSON])
    assert Image.open(io.BytesIO(out_bytes)).format == "PNG"
    assert out_bytes != raw

    b64 = base64.b64encode(raw).decode()
    url = "data:image/png;base64," + b64
    result = {
        "objects": [PERSON],
        "image_b64": b64,
        "label": "not an image",
        "messages": [{"content": [{"type": "image_url", "image_url": {"url": url}}]}],
    }
    red = apply_redaction(result, cfg)
    assert red["label"] == "not an image"
    assert red["image_b64"] != b64
    new_url = red["messages"][0]["content"][0]["image_url"]["url"]
    assert new_url.startswith("data:image/png;base64,") and new_url != url
    assert result["image_b64"] == b64  # original untouched


def test_non_image_strings_pass_through():
    assert apply_redaction("hello", _cfg()) == "hello"
    assert apply_redaction({"a": 1}, None) == {"a": 1}


def test_fake_face_detector_used(monkeypatch):
    red = Redactor(_cfg(targets=["faces"], face_detector="heuristic"))
    red.faces.kind = "haar"
    monkeypatch.setattr(red.faces, "detect", lambda img: [(0.1, 0.1, 0.2, 0.2)])
    regions, full = red.regions(_noisy(), [])
    assert not full and regions[0]["kind"] == "face"


def test_policy_registered_and_engine_config():
    engine = GovernanceEngine(
        config=GovernanceConfig(
            name="t",
            policies=[
                PolicyConfig(
                    name="blur",
                    type="visual_redaction",
                    config={"targets": ["faces"], "method": "pixelate"},
                )
            ],
        )
    )
    verdict = engine.evaluate(GovernanceContext(frame_id=1))
    assert verdict.overall_decision == PolicyDecision.MODIFY
    assert verdict.modifications["redact_visual"]["method"] == "pixelate"
    cfg = redaction_config_from_engine(engine)
    assert cfg is not None and cfg.method == "pixelate" and cfg.faces
    engine.disable_policy("blur")
    assert redaction_config_from_engine(engine) is None


def test_bad_policy_config_is_rejected_at_load():
    engine = GovernanceEngine(
        config=GovernanceConfig(
            name="t",
            policies=[
                PolicyConfig(name="b", type="visual_redaction", config={"method": "x"})
            ],
        )
    )
    assert redaction_config_from_engine(engine) is None


def test_preset_loads():
    engine = GovernanceEngine()
    engine.load_preset("privacy_redaction")
    cfg = redaction_config_from_engine(engine)
    assert cfg is not None and cfg.faces and cfg.plates and cfg.fail_closed
