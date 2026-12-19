"""Tests for openeye_ai.tracking (ByteTrack tracker, zones, lines)."""

from __future__ import annotations

import itertools
import json

import numpy as np
import pytest
from openeye_ai.tracking import (
    ByteTracker,
    Line,
    Tracker,
    TrackingPipeline,
    Zone,
    ZoneMonitor,
    load_zones_file,
    parse_line_spec,
    parse_zone_spec,
    point_in_polygon,
    track_frames,
)
from openeye_ai.tracking.kalman import KalmanFilterXYAH
from openeye_ai.tracking.matching import _hungarian, iou_matrix, linear_assignment
from openeye_ai.tracking.zones import segments_intersect


def det(x, y, conf=0.9, label="person", w=0.1, h=0.2):
    return {
        "label": label,
        "confidence": conf,
        "bbox": {"x": x, "y": y, "w": w, "h": h},
    }


# ── matching ──────────────────────────────────────────────────────────


class TestMatching:
    def test_iou_identical_and_disjoint(self):
        a = np.array([[0, 0, 1, 1], [2, 2, 3, 3]])
        m = iou_matrix(a, np.array([[0, 0, 1, 1]]))
        assert m[0, 0] == pytest.approx(1.0)
        assert m[1, 0] == 0.0

    def test_iou_half_overlap(self):
        m = iou_matrix(np.array([[0, 0, 2, 1]]), np.array([[1, 0, 3, 1]]))
        assert m[0, 0] == pytest.approx(1 / 3)

    def test_iou_empty(self):
        assert iou_matrix(np.zeros((0, 4)), np.zeros((3, 4))).shape == (0, 3)

    @pytest.mark.parametrize("seed", range(5))
    def test_hungarian_matches_bruteforce(self, seed):
        rng = np.random.default_rng(seed)
        for _ in range(40):
            n, m = sorted(int(v) for v in rng.integers(1, 6, 2))
            c = rng.random((n, m))
            cols = _hungarian(c)
            got = sum(c[i, cols[i]] for i in range(n))
            best = min(
                sum(c[i, p[i]] for i in range(n))
                for p in itertools.permutations(range(m), n)
            )
            assert got == pytest.approx(best)

    def test_linear_assignment_threshold_and_transpose(self):
        cost = np.array([[0.1, 0.9], [0.9, 0.95], [0.2, 0.05]])
        matches, ur, uc = linear_assignment(cost, thresh=0.5)
        assert matches == [(0, 0), (2, 1)]
        assert ur == [1] and uc == []

    def test_linear_assignment_empty(self):
        assert linear_assignment(np.zeros((0, 2)), 0.5) == ([], [], [0, 1])


# ── kalman ────────────────────────────────────────────────────────────


class TestKalman:
    def test_learns_constant_velocity(self):
        kf = KalmanFilterXYAH()
        mean, cov = kf.initiate(np.array([0.1, 0.5, 0.5, 0.2]))
        for i in range(1, 15):
            mean, cov = kf.predict(mean, cov)
            mean, cov = kf.update(mean, cov, np.array([0.1 + 0.01 * i, 0.5, 0.5, 0.2]))
        pred, _ = kf.predict(mean, cov)
        assert pred[0] == pytest.approx(0.1 + 0.01 * 15, abs=2e-3)
        assert pred[4] == pytest.approx(0.01, abs=1e-3)


# ── tracker ───────────────────────────────────────────────────────────


class TestByteTracker:
    def test_alias(self):
        assert Tracker is ByteTracker

    def test_stable_ids_for_two_moving_objects(self):
        t = ByteTracker()
        history = []
        for i in range(30):
            out = t.update([det(0.05 + 0.02 * i, 0.1), det(0.8 - 0.02 * i, 0.6)])
            history.append({o["track_id"]: o["bbox"]["y"] for o in out})
        assert all(len(h) == 2 for h in history)
        # Track 1 always the top object, track 2 always the bottom one.
        assert all(h[1] == 0.1 and h[2] == 0.6 for h in history)

    def test_output_keeps_detection_fields(self):
        out = ByteTracker().update([{**det(0.1, 0.1), "model": "yolov8"}])
        assert out[0]["model"] == "yolov8" and out[0]["label"] == "person"
        assert out[0]["track_id"] == 1

    def test_input_not_mutated(self):
        d = det(0.1, 0.1)
        ByteTracker().update([d])
        assert "track_id" not in d

    def test_low_score_detection_keeps_track_alive(self):
        """Second-stage (BYTE) association recovers a low-score detection."""
        t = ByteTracker()
        for i in range(5):
            t.update([det(0.1 + 0.01 * i, 0.1)])
        out = t.update([det(0.15, 0.1, conf=0.2)])
        assert [o["track_id"] for o in out] == [1]

    def test_low_score_alone_does_not_start_track(self):
        t = ByteTracker()
        assert t.update([det(0.1, 0.1, conf=0.3)]) == []
        assert t.update([det(0.1, 0.1, conf=0.3)]) == []

    def test_new_tracks_after_first_frame_need_confirmation(self):
        t = ByteTracker()
        t.update([det(0.1, 0.1)])
        out = t.update([det(0.1, 0.1), det(0.7, 0.7)])
        assert [o["track_id"] for o in out] == [1]
        out = t.update([det(0.1, 0.1), det(0.7, 0.7)])
        assert sorted(o["track_id"] for o in out) == [1, 2]

    def test_unconfirmed_one_frame_blip_does_not_consume_id(self):
        t = ByteTracker()
        t.update([det(0.1, 0.1)])
        t.update([det(0.1, 0.1), det(0.7, 0.7)])  # blip
        t.update([det(0.1, 0.1)])
        t.update([det(0.1, 0.1), det(0.4, 0.7)])
        out = t.update([det(0.1, 0.1), det(0.4, 0.7)])
        assert sorted(o["track_id"] for o in out) == [1, 2]

    def test_reidentifies_after_short_occlusion(self):
        t = ByteTracker()
        for i in range(10):
            t.update([det(0.1 + 0.01 * i, 0.3)])
        for _ in range(5):
            assert t.update([]) == []
        out = t.update([det(0.25, 0.3)])
        assert [o["track_id"] for o in out] == [1]

    def test_lost_track_expires(self):
        t = ByteTracker(track_buffer=3)
        t.update([det(0.1, 0.1)])
        for _ in range(5):
            t.update([])
        assert t.lost == []
        t.update([det(0.1, 0.1)])
        out = t.update([det(0.1, 0.1)])
        assert [o["track_id"] for o in out] == [2]

    def test_class_aware(self):
        t = ByteTracker()
        t.update([det(0.1, 0.1, label="person")])
        out = t.update([det(0.1, 0.1, label="car")])
        assert out == []  # car is a new, unconfirmed track
        t2 = ByteTracker(class_aware=False)
        t2.update([det(0.1, 0.1, label="person")])
        assert [o["track_id"] for o in t2.update([det(0.1, 0.1, label="car")])] == [1]

    def test_pixel_coordinates_work(self):
        t = ByteTracker()
        for i in range(10):
            out = t.update([det(100 + 5 * i, 200, w=50, h=120)])
        assert [o["track_id"] for o in out] == [1]

    def test_crossing_paths_keep_identity(self):
        t = ByteTracker()
        last = None
        for i in range(40):
            a = det(0.05 + 0.02 * i, 0.4, w=0.08, h=0.2)
            b = det(0.85 - 0.02 * i, 0.45, w=0.08, h=0.2)
            if 18 <= i <= 21:  # b is occluded by a: detector sees only a
                dets = [a]
            else:
                dets = [a, b]
            last = t.update(dets)
        by_x = sorted(last, key=lambda o: o["bbox"]["x"])
        # a moved right, b moved left: they keep their IDs through the cross.
        assert [o["track_id"] for o in by_x] == [2, 1]


# ── geometry & parsing ────────────────────────────────────────────────


class TestGeometry:
    SQUARE = [(0.1, 0.1), (0.5, 0.1), (0.5, 0.9), (0.1, 0.9)]

    def test_point_in_polygon(self):
        assert point_in_polygon((0.3, 0.5), self.SQUARE)
        assert not point_in_polygon((0.6, 0.5), self.SQUARE)

    def test_concave_polygon(self):
        u = [(0, 0), (1, 0), (1, 1), (0.6, 1), (0.6, 0.3), (0.4, 0.3), (0.4, 1), (0, 1)]
        assert point_in_polygon((0.2, 0.8), u)
        assert not point_in_polygon((0.5, 0.8), u)

    def test_segments_intersect(self):
        assert segments_intersect((0, 0), (1, 1), (0, 1), (1, 0))
        assert not segments_intersect((0, 0), (0.4, 0.4), (0.6, 0), (1, 0))
        assert not segments_intersect((0, 0), (1, 0), (2, 0), (3, 0))

    def test_parse_zone_spec(self):
        z = parse_zone_spec("A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9")
        assert z.name == "A" and z.polygon == self.SQUARE

    def test_parse_line_spec(self):
        ln = parse_line_spec("door:0.5,0,0.5,1")
        assert ln.name == "door" and ln.start == (0.5, 0) and ln.end == (0.5, 1)

    @pytest.mark.parametrize(
        "spec",
        [
            "A",
            "A:0.1,0.1,0.5",
            "A:0.1,0.1,0.5,0.1",
            ":0,0,1,0,1,1",
            "A:0,0,2,0,1,1",
            "A:x,0,1,0,1,1",
        ],
    )
    def test_bad_zone_specs(self, spec):
        with pytest.raises(ValueError):
            parse_zone_spec(spec)

    @pytest.mark.parametrize("spec", ["door:0,0,1,1,1,0", "door:0.5,0.5,0.5,0.5"])
    def test_bad_line_specs(self, spec):
        with pytest.raises(ValueError):
            parse_line_spec(spec)

    def test_load_zones_file(self, tmp_path):
        f = tmp_path / "zones.yaml"
        f.write_text(
            "anchor: center\n"
            "zones:\n"
            "  - name: A\n"
            "    points: [[0.1,0.1],[0.5,0.1],[0.5,0.9],[0.1,0.9]]\n"
            "    classes: [person]\n"
            "  - name: B\n"
            "    points: '0.6,0.1,0.9,0.1,0.9,0.9'\n"
            "lines:\n"
            "  - name: door\n"
            "    start: [0.5, 0]\n"
            "    end: {x: 0.5, y: 1}\n"
        )
        cfg = load_zones_file(f)
        assert [z.name for z in cfg["zones"]] == ["A", "B"]
        assert cfg["zones"][0].classes == {"person"}
        assert cfg["lines"][0].end == (0.5, 1.0)
        assert cfg["anchor"] == "center"

    def test_load_zones_file_bad_anchor(self, tmp_path):
        f = tmp_path / "z.yaml"
        f.write_text("anchor: feet\n")
        with pytest.raises(ValueError):
            load_zones_file(f)


# ── zone monitor ──────────────────────────────────────────────────────


def tracked(tid, x, y, label="person"):
    # w=0.1, h=0.2: bottom-centre anchor is (x + 0.05, y + 0.2)
    return {**det(x, y, label=label), "track_id": tid}


class TestZoneMonitor:
    def test_enter_exit_events_and_counts(self):
        mon = ZoneMonitor([parse_zone_spec("A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9")])
        evs = mon.update([tracked(3, 0.6, 0.3)], ts=1.0)
        assert evs == []
        evs = mon.update([tracked(3, 0.2, 0.3)], ts=2.0)
        assert evs == [
            {"type": "enter", "zone": "A", "track_id": 3, "class": "person", "ts": 2.0}
        ]
        assert mon.counts()["zones"]["A"]["current"] == 1
        evs = mon.update([tracked(3, 0.2, 0.3)], ts=3.0)
        assert evs == []
        evs = mon.update([tracked(3, 0.7, 0.3)], ts=4.0)
        assert evs[0]["type"] == "exit"
        c = mon.counts()["zones"]["A"]
        assert (c["current"], c["entered"], c["exited"]) == (0, 1, 1)
        assert c["by_class"]["person"]["entered"] == 1

    def test_line_crossing_directions(self):
        mon = ZoneMonitor(lines=[parse_line_spec("door:0.5,0,0.5,1")])
        mon.update([tracked(1, 0.3, 0.3)], ts=0)
        evs = mon.update([tracked(1, 0.6, 0.3)], ts=1)  # left -> right
        assert evs == [
            {
                "type": "cross",
                "line": "door",
                "direction": "in",
                "track_id": 1,
                "class": "person",
                "ts": 1,
            }
        ]
        evs = mon.update([tracked(1, 0.2, 0.3)], ts=2)  # right -> left
        assert evs[0]["direction"] == "out"
        assert mon.counts()["lines"]["door"] == {
            "in": 1,
            "out": 1,
            "by_class": {"person": {"in": 1, "out": 1}},
        }

    def test_swapping_endpoints_flips_direction(self):
        mon = ZoneMonitor(lines=[parse_line_spec("door:0.5,1,0.5,0")])
        mon.update([tracked(1, 0.3, 0.3)])
        assert mon.update([tracked(1, 0.6, 0.3)])[0]["direction"] == "out"

    def test_pause_on_line_counts_once(self):
        mon = ZoneMonitor(lines=[parse_line_spec("door:0.5,0,0.5,1")])
        mon.update([tracked(1, 0.30, 0.3)])
        assert mon.update([tracked(1, 0.45, 0.3)]) == []  # anchor exactly on line
        assert mon.update([tracked(1, 0.45, 0.3)]) == []
        evs = mon.update([tracked(1, 0.60, 0.3)])
        assert [e["direction"] for e in evs] == ["in"]

    def test_finite_line_ignores_crossing_outside_segment(self):
        mon = ZoneMonitor(lines=[Line("short", (0.5, 0.0), (0.5, 0.2))])
        mon.update([tracked(1, 0.3, 0.5)])
        assert mon.update([tracked(1, 0.6, 0.5)]) == []

    def test_class_filter(self):
        z = Zone("A", [(0, 0), (1, 0), (1, 1), (0, 1)], classes={"car"})
        mon = ZoneMonitor([z])
        assert mon.update([tracked(1, 0.2, 0.2, label="person")]) == []
        assert mon.update([tracked(2, 0.2, 0.2, label="car")])[0]["track_id"] == 2

    def test_lost_track_emits_exit(self):
        mon = ZoneMonitor([Zone("A", [(0, 0), (1, 0), (1, 1), (0, 1)])], max_missing=2)
        mon.update([tracked(1, 0.2, 0.2)])
        assert mon.update([]) == []
        assert mon.update([]) == []
        evs = mon.update([])
        assert evs[0]["type"] == "exit" and evs[0]["lost"] is True
        assert mon.counts()["zones"]["A"]["current"] == 0

    def test_flush(self):
        mon = ZoneMonitor([Zone("A", [(0, 0), (1, 0), (1, 1), (0, 1)])])
        mon.update([tracked(1, 0.2, 0.2)])
        evs = mon.flush(ts=9)
        assert evs[0]["type"] == "exit" and evs[0]["ts"] == 9

    def test_anchor_center_vs_bottom(self):
        # Zone covers the top half only. Box spans y 0.3-0.5 (h=0.2).
        top = Zone("top", [(0, 0), (1, 0), (1, 0.45), (0, 0.45)])
        assert ZoneMonitor([top], anchor="center").update([tracked(1, 0.2, 0.3)])
        assert not ZoneMonitor([top], anchor="bottom").update([tracked(1, 0.2, 0.3)])

    def test_duplicate_names_rejected(self):
        with pytest.raises(ValueError):
            ZoneMonitor(
                [parse_zone_spec("A:0,0,1,0,1,1")], [parse_line_spec("A:0,0,1,1")]
            )


# ── pipeline ──────────────────────────────────────────────────────────


class TestPipeline:
    def _frames(self):
        # Person walks left -> right across zone A (x 0.1-0.5) and door (x=0.5).
        return [[det(0.0 + 0.02 * i, 0.3)] for i in range(40)]

    def test_track_frames_end_to_end(self, tmp_path):
        events_path = tmp_path / "out" / "events.jsonl"
        pipe = TrackingPipeline.from_options(
            zone_specs=["A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9"],
            line_specs=["door:0.5,0,0.5,1"],
            events_path=events_path,
        )
        out = track_frames(self._frames(), fps=10, pipeline=pipe)
        assert len(out) == 40
        assert {o["track_id"] for f in out for o in f["objects"]} == {1}
        evs = [e for f in out for e in f["events"]]
        assert [e["type"] for e in evs] == ["enter", "exit", "cross"]
        assert evs[2]["direction"] == "in"
        lines = [json.loads(s) for s in events_path.read_text().splitlines()]
        assert lines == evs
        c = out[-1]["counts"]
        assert c["zones"]["A"]["entered"] == 1 and c["lines"]["door"]["in"] == 1

    def test_zones_file_and_cli_specs_merge(self, tmp_path):
        f = tmp_path / "z.yaml"
        f.write_text("anchor: center\nzones:\n  - name: B\n    points: '0,0,1,0,1,1'\n")
        pipe = TrackingPipeline.from_options(zones_file=f, zone_specs=["A:0,0,1,0,0,1"])
        assert [z.name for z in pipe.monitor.zones] == ["B", "A"]
        assert pipe.monitor.anchor == "center"

    def test_without_zones_only_tracks(self):
        pipe = TrackingPipeline()
        step = pipe.step([det(0.1, 0.1)])
        assert step["objects"][0]["track_id"] == 1
        assert step["events"] == [] and step["counts"] == {}
