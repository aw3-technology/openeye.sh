"""MCP screenshot/camera tools and observation-memory tools (no real devices)."""

from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("mcp")

from mcp.types import ImageContent, TextContent
from openeye_ai.mcp import capture, server
from openeye_ai.schema import BBox, DetectedObject, Observation
from PIL import Image

DETECTION = {
    "model": "yolov8",
    "task": "detection",
    "image": {"width": 80, "height": 60, "source": "x"},
    "objects": [
        {
            "label": "laptop",
            "confidence": 0.8,
            "bbox": {"x": 0.2, "y": 0.2, "w": 0.4, "h": 0.4},
        }
    ],
    "inference_ms": 5.0,
}


@pytest.fixture()
def fake_screen(monkeypatch):
    calls = []

    def grab_screen(region=None, display=0):
        calls.append((region, display))
        return Image.new("RGB", (80, 60), (40, 40, 40)), "fake"

    monkeypatch.setattr(capture, "grab_screen", grab_screen)
    return calls


@pytest.fixture()
def fake_cli(monkeypatch):
    calls = []

    async def run_cli(*args, **kwargs):
        calls.append(args)
        return {"returncode": 0, "stdout": json.dumps(DETECTION), "stderr": ""}

    monkeypatch.setattr(server, "run_cli", run_cli)
    return calls


# ── Screenshot ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_screenshot_detect_runs_model_and_annotates(fake_screen, fake_cli):
    out = await server.openeye_screenshot_detect(region=[0, 0, 80, 60], display=1)
    assert fake_screen == [([0, 0, 80, 60], 1)]
    assert fake_cli[0][:2] == ("run", "yolov8")
    result = json.loads(out[0].text)
    assert result["objects"][0]["label"] == "laptop"
    assert result["capture"] == {
        "type": "screen",
        "backend": "fake",
        "display": 1,
        "region": [0, 0, 80, 60],
    }
    assert isinstance(out[1], ImageContent)


@pytest.mark.asyncio
async def test_screenshot_without_model_returns_image(fake_screen, fake_cli):
    out = await server.openeye_screenshot_detect(model=None)
    meta = json.loads(out[0].text)
    assert (meta["width"], meta["height"]) == (80, 60)
    img = Image.open(io.BytesIO(base64.b64decode(out[1].data)))
    assert img.size == (80, 60)
    assert fake_cli == []


@pytest.mark.asyncio
async def test_screenshot_hosted_model(fake_screen, monkeypatch):
    seen = {}

    async def api_call(method, path, *, image=None, data=None, **kw):
        seen.update(path=path, suffix=image[-4:], data=data)
        return json.dumps(DETECTION)

    monkeypatch.setattr(server, "_api_call", api_call)
    out = await server.openeye_screenshot_detect(model="api", annotate=False)
    assert seen == {
        "path": "/v1/detect",
        "suffix": ".jpg",
        "data": {"confidence": "0.25"},
    }
    assert isinstance(out, str) and json.loads(out)["capture"]["type"] == "screen"


@pytest.mark.asyncio
async def test_screenshot_error_and_model_error(monkeypatch, fake_screen):
    async def failing(*args, **kwargs):
        return {"returncode": 1, "stdout": "", "stderr": "Model 'x' not downloaded"}

    monkeypatch.setattr(server, "run_cli", failing)
    assert "not downloaded" in await server.openeye_screenshot_detect(model="x")

    def boom(region=None, display=0):
        raise capture.CaptureError("no permission")

    monkeypatch.setattr(capture, "grab_screen", boom)
    assert await server.openeye_screenshot_detect() == "Error: no permission"


def test_region_validation():
    assert capture._region_box(None) is None
    assert capture._region_box([1, 2, 3, 4]) == (1, 2, 3, 4)
    for bad in ([1, 2, 3], [0, 0, 0, 10], [-1, 0, 5, 5], [0, 0, 1.5, 2]):
        with pytest.raises(capture.CaptureError):
            capture._region_box(bad)


# ── Camera ──────────────────────────────────────────────────────────────


def test_parse_camera_source():
    assert capture.parse_camera_source("0") == 0
    assert capture.parse_camera_source(2) == 2
    assert capture.parse_camera_source("rtsp://cam/stream") == "rtsp://cam/stream"
    for bad in ("/dev/video0", "file:///x.mp4", "videotestsrc ! appsink", "-1"):
        with pytest.raises(capture.CaptureError):
            capture.parse_camera_source(bad)


def test_redacts_stream_credentials():
    assert capture._redact("rtsp://admin:secret@10.0.0.2:554/live") == (
        "rtsp://***@10.0.0.2:554/live"
    )
    assert capture._redact(1) == "1"


@pytest.mark.asyncio
async def test_camera_snapshot(monkeypatch, fake_cli):
    def grab(src, **kw):
        assert src == 1
        return Image.new("RGB", (80, 60)), {"source": "1", "width": 80, "height": 60}

    monkeypatch.setattr(capture, "grab_camera_frame", grab)
    out = await server.openeye_camera_snapshot(source="1")
    assert json.loads(out[0].text)["source"] == "1"
    assert isinstance(out[1], ImageContent)
    assert fake_cli == []

    out = await server.openeye_camera_snapshot(source="1", model="yolov8")
    assert json.loads(out[0].text)["capture"]["type"] == "camera"
    assert fake_cli[0][:2] == ("run", "yolov8")


@pytest.mark.asyncio
async def test_camera_snapshot_bad_source():
    out = await server.openeye_camera_snapshot(source="file:///etc/passwd")
    assert out.startswith("Error: source must be")


# ── Memory ──────────────────────────────────────────────────────────────


def _obs(tick, summary, *, minutes_ago=0, sig=0.0, tags=(), labels=()):
    ts = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return Observation(
        tick=tick,
        timestamp=ts.isoformat(),
        scene_summary=summary,
        significance=sig,
        tags=list(tags),
        detections=[
            DetectedObject(label=lb, confidence=0.9, bbox=BBox(x=0, y=0, w=1, h=1))
            for lb in labels
        ],
    )


@pytest.fixture()
def memory_file(tmp_path, monkeypatch):
    path = tmp_path / "observations.jsonl"
    rows = [
        _obs(
            1,
            "A person walks in",
            minutes_ago=300,
            sig=0.9,
            tags=["person"],
            labels=["person"],
        ),
        _obs(2, "Empty desk", minutes_ago=30, sig=0.1, labels=["chair"]),
        _obs(
            3,
            "Person picks up a cup",
            minutes_ago=2,
            sig=0.6,
            tags=["person", "cup"],
            labels=["person", "cup"],
        ),
    ]
    path.write_text("".join(o.model_dump_json() + "\n" for o in rows))
    monkeypatch.setenv("OPENEYE_MEMORY_PATH", str(path))
    return path


@pytest.mark.asyncio
async def test_recall_filters(memory_file):
    out = json.loads(await server.openeye_recall(query="person"))
    assert out["total_matches"] == 2
    assert [o["tick"] for o in out["observations"]] == [3, 1]

    out = json.loads(await server.openeye_recall(query="person", time_range="last_1h"))
    assert [o["tick"] for o in out["observations"]] == [3]

    out = json.loads(await server.openeye_recall(significance_min=0.5, limit=1))
    assert out["total_matches"] == 2 and len(out["observations"]) == 1


@pytest.mark.asyncio
async def test_recall_summary_and_validation(memory_file):
    text = await server.openeye_recall(query="cup", summarize=True)
    assert text.startswith("1 match(es)")
    assert "[tick 3]" in text
    assert "time_range must be" in await server.openeye_recall(time_range="yesterday")
    assert "significance_min" in await server.openeye_recall(significance_min=2)


@pytest.mark.asyncio
async def test_recall_without_memory_file(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENEYE_MEMORY_PATH", str(tmp_path / "none.jsonl"))
    out = json.loads(await server.openeye_recall())
    assert out["total_matches"] == 0 and "No memory at" in out["note"]
    stats = json.loads(await server.openeye_memory_stats())
    assert stats == {
        "path": str(tmp_path / "none.jsonl"),
        "exists": False,
        "observations": 0,
    }


@pytest.mark.asyncio
async def test_memory_stats(memory_file):
    stats = json.loads(await server.openeye_memory_stats())
    assert stats["observations"] == 3
    assert stats["path"].endswith(".db")  # the legacy JSONL was migrated
    assert stats["recent"] == {"last_1h": 2, "last_24h": 3, "last_7d": 3}
    assert stats["top_labels"]["person"] == 2
    assert stats["top_tags"] == {"person": 2, "cup": 1}
    assert stats["significance"]["at_least_0.5"] == 2


def test_new_tools_registered():
    names = {t.name for t in server.mcp._tool_manager.list_tools()}
    assert {
        "openeye_screenshot_detect",
        "openeye_camera_snapshot",
        "openeye_recall",
        "openeye_memory_stats",
        "openeye_stop",
        "openeye_servers",
    } <= names
    # Context params are injected, not part of the schema.
    tools = {t.name: t for t in server.mcp._tool_manager.list_tools()}
    assert "ctx" not in tools["openeye_pull"].parameters["properties"]
    assert isinstance(TextContent(type="text", text="x"), TextContent)


@pytest.mark.asyncio
async def test_recall_reads_sqlite_under_openeye_home(tmp_path, monkeypatch):
    """Default path follows OPENEYE_HOME at call time and reads the SQLite store."""
    from openeye_ai import config
    from openeye_ai.memory.store import ObservationMemoryStore

    monkeypatch.delenv("OPENEYE_MEMORY_PATH", raising=False)
    monkeypatch.delenv("OPENEYE_MEMORY_DB", raising=False)
    monkeypatch.setattr(config, "OPENEYE_HOME", tmp_path)
    store = ObservationMemoryStore()
    store.store(_obs(7, "Red mug on the desk", minutes_ago=5, sig=0.7, labels=["cup"]))
    store.close()
    assert (tmp_path / "memory" / "observations.db").exists()

    stats = json.loads(await server.openeye_memory_stats())
    assert stats["observations"] == 1
    out = json.loads(await server.openeye_recall(query="mug"))
    assert [o["tick"] for o in out["observations"]] == [7]


@pytest.mark.asyncio
async def test_recall_question_uses_semantic_answer(memory_file):
    out = json.loads(
        await server.openeye_recall(question="when was the cup last seen?")
    )
    assert {"answer", "hits", "intent"} <= out.keys()
    assert out["hits"] and out["hits"][0]["tick"] == 3
