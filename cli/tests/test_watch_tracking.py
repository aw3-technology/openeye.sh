"""Tests for `openeye watch --track / --zone / --line / --events / --json`."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import pytest
from openeye_ai.cli import app
from PIL import Image
from typer.testing import CliRunner

runner = CliRunner()
_W = "openeye_ai.commands.inference.watch"


class WalkingAdapter:
    """One person walking left -> right, 0.04 of the frame per call."""

    def __init__(self):
        self.i = 0

    def predict(self, image: Any) -> dict:
        x = 0.0 + 0.04 * self.i
        self.i += 1
        return {
            "objects": [
                {
                    "label": "person",
                    "confidence": 0.9,
                    "bbox": {"x": x, "y": 0.3, "w": 0.1, "h": 0.2},
                }
            ],
            "inference_ms": 4.0,
        }


class FakeCamera:
    def __init__(self, n_frames: int):
        self._remaining = n_frames

    def read_pil(self):
        if self._remaining <= 0:
            raise KeyboardInterrupt
        self._remaining -= 1
        return Image.new("RGB", (32, 32))

    def release(self) -> None:
        pass


class NoOpLive:
    def __init__(self, **_kw: Any):
        self.renders: list = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc: Any):
        pass

    def update(self, renderable: Any) -> None:
        self.renders.append(renderable)


@pytest.fixture()
def walk_env():
    with (
        patch(f"{_W}.load_adapters", return_value={"yolov8": WalkingAdapter()}),
        patch(f"{_W}.init_safety_guardian", return_value=(None, None, None, None)),
        patch(f"{_W}.open_input_source", return_value=(FakeCamera(20), "camera 0")),
        patch(f"{_W}.time.sleep"),
        patch(f"{_W}.Live", NoOpLive, create=True),
        patch("rich.live.Live", NoOpLive),
    ):
        yield


ZONE = "A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9"
LINE = "door:0.5,0,0.5,1"


def _json_lines(stdout: str) -> list[dict]:
    return [json.loads(s) for s in stdout.splitlines() if s.startswith("{")]


class TestWatchTracking:
    def test_track_flag_runs_and_summarises(self, walk_env):
        result = runner.invoke(app, ["watch", "--track"])
        assert result.exit_code == 0, result.output
        assert "Tracking enabled" in result.output
        assert "Unique tracks" in result.output

    def test_json_frames_carry_track_ids(self, walk_env):
        result = runner.invoke(app, ["watch", "--track", "--json"])
        assert result.exit_code == 0, result.output
        frames = _json_lines(result.stdout)
        assert len(frames) == 20
        assert all(f["objects"][0]["track_id"] == 1 for f in frames)
        assert frames[0]["objects"][0]["model"] == "yolov8"
        # Banners and the summary go to stderr, not into the JSON stream.
        assert "Session Summary" not in result.stdout

    def test_json_without_track_has_no_ids(self, walk_env):
        result = runner.invoke(app, ["watch", "--json"])
        frames = _json_lines(result.stdout)
        assert frames and "track_id" not in frames[0]["objects"][0]
        assert "events" not in frames[0]

    def test_zone_and_line_events_file(self, walk_env, tmp_path):
        events = tmp_path / "events.jsonl"
        result = runner.invoke(
            app,
            [
                "watch",
                "--zone",
                ZONE,
                "--line",
                LINE,
                "--events",
                str(events),
                "--json",
            ],
        )
        assert result.exit_code == 0, result.output
        evs = [json.loads(s) for s in events.read_text().splitlines()]
        assert [(e["type"], e.get("zone") or e.get("line")) for e in evs] == [
            ("enter", "A"),
            ("exit", "A"),
            ("cross", "door"),
        ]
        assert evs[2]["direction"] == "in"
        assert all(e["track_id"] == 1 and e["class"] == "person" for e in evs)
        frames = _json_lines(result.stdout)
        assert frames[-1]["counts"]["lines"]["door"]["in"] == 1
        assert sum(len(f.get("events", [])) for f in frames) == 3

    def test_zone_implies_track_and_shows_summary_counts(self, walk_env):
        result = runner.invoke(app, ["watch", "--zone", ZONE, "--line", LINE])
        assert result.exit_code == 0, result.output
        assert "Tracking enabled" in result.output
        assert "Zone A" in result.output and "1 in / 1 out" in result.output
        assert "Line door" in result.output

    def test_zones_file(self, walk_env, tmp_path):
        f = tmp_path / "zones.yaml"
        f.write_text(
            "zones:\n  - name: lobby\n    points: [[0.1,0.1],[0.5,0.1],[0.5,0.9],[0.1,0.9]]\n"
        )
        result = runner.invoke(app, ["watch", "--zones-file", str(f), "--json"])
        assert result.exit_code == 0, result.output
        evs = [e for fr in _json_lines(result.stdout) for e in fr.get("events", [])]
        assert [e["type"] for e in evs] == ["enter", "exit"]
        assert evs[0]["zone"] == "lobby"

    def test_bad_zone_spec_exits_1(self, walk_env):
        result = runner.invoke(app, ["watch", "--zone", "A:0.1,0.1"])
        assert result.exit_code == 1
        assert "Invalid zone/line configuration" in result.output

    def test_missing_zones_file_exits_1(self, walk_env, tmp_path):
        result = runner.invoke(
            app, ["watch", "--zones-file", str(tmp_path / "nope.yaml")]
        )
        assert result.exit_code == 1


class TestSafetyUsesTrackIds:
    def test_detections_to_3d_prefers_track_id(self):
        from openeye_ai.utils.safety_helpers import detections_to_3d

        class Obj:
            def __init__(self, **kw):
                self.__dict__.update(kw)

        out = detections_to_3d(
            {
                "objects": [
                    {
                        "label": "person",
                        "confidence": 0.9,
                        "track_id": 7,
                        "bbox": {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.2},
                    },
                    {
                        "label": "person",
                        "confidence": 0.9,
                        "bbox": {"x": 0.5, "y": 0.1, "w": 0.1, "h": 0.2},
                    },
                ]
            },
            Obj,
            Obj,
            Obj,
        )
        assert [o.track_id for o in out] == ["track_7", "obj_1"]


class TestZonesPanel:
    def test_renders_counts_and_events(self):
        from openeye_ai.commands.inference.watch_safety import build_zones_panel
        from rich.console import Console, Group

        counts = {
            "zones": {"A": {"current": 1, "entered": 2, "exited": 1, "by_class": {}}},
            "lines": {"door": {"in": 3, "out": 0, "by_class": {}}},
        }
        events = [
            {"type": "enter", "zone": "A", "track_id": 4, "class": "person", "ts": 0},
            {
                "type": "cross",
                "line": "door",
                "direction": "in",
                "track_id": 4,
                "class": "person",
                "ts": 1,
            },
            {
                "type": "exit",
                "zone": "A",
                "track_id": 2,
                "class": "car",
                "ts": 2,
                "lost": True,
            },
        ]
        console = Console(record=True, width=100)
        console.print(build_zones_panel(counts, events, Group))
        text = console.export_text()
        assert "zone A" in text and "line door" in text
        assert "#4 person cross in door" in text
        assert "#2 car exit A (lost)" in text

    def test_renders_empty(self):
        from openeye_ai.commands.inference.watch_safety import build_zones_panel
        from rich.console import Console, Group

        console = Console(record=True, width=80)
        console.print(build_zones_panel({"zones": {}, "lines": {}}, [], Group))
        assert "No events yet" in console.export_text()
