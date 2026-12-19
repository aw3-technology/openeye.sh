"""Polygon zones, directional counting lines, and the events they emit.

All coordinates are normalized to the frame (0-1, origin top-left, y down),
matching the ``bbox`` format the adapters produce.

Events (one dict each, JSON-serialisable)::

    {"type": "enter", "zone": "A", "track_id": 3, "class": "person", "ts": 1734.2}
    {"type": "exit",  "zone": "A", "track_id": 3, "class": "person", "ts": 1736.9}
    {"type": "cross", "line": "door", "direction": "in", "track_id": 3,
     "class": "person", "ts": 1735.0}

An ``exit`` caused by the track disappearing (rather than walking out)
carries ``"lost": true``.

Line direction: ``in`` is the side you reach by turning the line's
direction (p1 -> p2) 90 degrees counter-clockwise *as drawn on screen*.
For ``door:0.5,0,0.5,1`` (top -> bottom) that means left-to-right is ``in``;
for ``0,0.5,1,0.5`` (left -> right) bottom-to-top is ``in``. Swap the two
endpoints to flip it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np

Point = tuple[float, float]

ANCHORS = ("bottom", "center", "top")


# ── geometry ──────────────────────────────────────────────────────────


def points_in_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Even-odd ray-casting test, vectorised over ``points`` (N,2)."""
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    poly = np.asarray(polygon, dtype=float).reshape(-1, 2)
    x, y = pts[:, 0:1], pts[:, 1:2]
    x1, y1 = poly[:, 0][None, :], poly[:, 1][None, :]
    x2, y2 = np.roll(poly[:, 0], -1)[None, :], np.roll(poly[:, 1], -1)[None, :]
    straddles = (y1 > y) != (y2 > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
    hits = straddles & (x < x_cross)
    return (hits.sum(axis=1) % 2) == 1


def point_in_polygon(point: Point, polygon: Iterable[Point]) -> bool:
    return bool(points_in_polygon(np.array([point]), np.array(list(polygon)))[0])


def side_of_line(p: Point, a: Point, b: Point) -> float:
    """Signed area: > 0 left of a->b in math orientation, < 0 right, 0 on it."""
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def segments_intersect(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    """True if segment p1-p2 intersects (or touches) segment q1-q2."""
    d1 = side_of_line(p1, q1, q2)
    d2 = side_of_line(p2, q1, q2)
    d3 = side_of_line(q1, p1, p2)
    d4 = side_of_line(q2, p1, p2)
    if ((d1 > 0) != (d2 > 0) or d1 == 0 or d2 == 0) and (
        (d3 > 0) != (d4 > 0) or d3 == 0 or d4 == 0
    ):
        # Exclude the collinear-but-disjoint case.
        if d1 == d2 == 0:
            return max(min(p1[0], p2[0]), min(q1[0], q2[0])) <= min(
                max(p1[0], p2[0]), max(q1[0], q2[0])
            ) and max(min(p1[1], p2[1]), min(q1[1], q2[1])) <= min(
                max(p1[1], p2[1]), max(q1[1], q2[1])
            )
        return True
    return False


def anchor_point(bbox: dict, anchor: str = "bottom") -> Point:
    """Reference point of a bbox: bottom-centre (feet), centre, or top-centre."""
    x, y = float(bbox.get("x", 0.0)), float(bbox.get("y", 0.0))
    w, h = float(bbox.get("w", 0.0)), float(bbox.get("h", 0.0))
    cx = x + w / 2
    if anchor == "center":
        return (cx, y + h / 2)
    if anchor == "top":
        return (cx, y)
    return (cx, y + h)


# ── zone / line definitions ───────────────────────────────────────────


@dataclass
class Zone:
    name: str
    polygon: list[Point]
    classes: set[str] | None = None

    def __post_init__(self) -> None:
        if len(self.polygon) < 3:
            raise ValueError(f"Zone '{self.name}' needs at least 3 points")
        self._poly = np.asarray(self.polygon, dtype=float)

    def contains(self, point: Point) -> bool:
        return bool(points_in_polygon(np.array([point]), self._poly)[0])


@dataclass
class Line:
    name: str
    start: Point
    end: Point
    classes: set[str] | None = None

    def __post_init__(self) -> None:
        if self.start == self.end:
            raise ValueError(f"Line '{self.name}' has identical endpoints")

    def side(self, p: Point) -> float:
        return side_of_line(p, self.start, self.end)

    def crossing(self, prev: Point, cur: Point) -> str | None:
        """Return ``"in"``/``"out"`` if the move prev -> cur crosses the line."""
        s0, s1 = self.side(prev), self.side(cur)
        if s0 == 0 or (s0 > 0) == (s1 > 0) or s1 == 0:
            # Touching the line is not a crossing; the move that leaves the
            # line to the other side will be counted from the last off-line
            # point (see ZoneMonitor, which keeps that point).
            return None
        if not segments_intersect(prev, cur, self.start, self.end):
            return None
        return "in" if s0 > 0 else "out"


# ── parsing ───────────────────────────────────────────────────────────


def _parse_coords(raw: str, what: str) -> list[Point]:
    try:
        vals = [float(v) for v in raw.replace(" ", "").split(",") if v != ""]
    except ValueError as e:
        raise ValueError(f"Bad {what} coordinates '{raw}': {e}") from None
    if len(vals) % 2:
        raise ValueError(f"{what} needs an even number of coordinates, got {len(vals)}")
    pts = [(vals[i], vals[i + 1]) for i in range(0, len(vals), 2)]
    for px, py in pts:
        if not (-0.001 <= px <= 1.001 and -0.001 <= py <= 1.001):
            raise ValueError(
                f"{what} coordinates must be normalized to 0-1, got ({px}, {py})"
            )
    return pts


def _split_spec(spec: str, what: str) -> tuple[str, str]:
    name, sep, coords = spec.partition(":")
    if not sep or not name.strip():
        raise ValueError(
            f"{what} spec must look like NAME:x1,y1,x2,y2,... (got '{spec}')"
        )
    return name.strip(), coords


def parse_zone_spec(spec: str) -> Zone:
    """Parse ``A:0.1,0.1,0.5,0.1,0.5,0.9,0.1,0.9``."""
    name, coords = _split_spec(spec, "zone")
    return Zone(name=name, polygon=_parse_coords(coords, f"zone '{name}'"))


def parse_line_spec(spec: str) -> Line:
    """Parse ``door:0.5,0,0.5,1``."""
    name, coords = _split_spec(spec, "line")
    pts = _parse_coords(coords, f"line '{name}'")
    if len(pts) != 2:
        raise ValueError(f"line '{name}' needs exactly 2 points, got {len(pts)}")
    return Line(name=name, start=pts[0], end=pts[1])


def _points_from_yaml(raw: Any, what: str) -> list[Point]:
    if isinstance(raw, str):
        return _parse_coords(raw, what)
    pts: list[Point] = []
    for p in raw or []:
        if isinstance(p, dict):
            pts.append((float(p["x"]), float(p["y"])))
        else:
            pts.append((float(p[0]), float(p[1])))
    return _parse_coords(",".join(f"{x},{y}" for x, y in pts), what)


def load_zones_file(path: str | Path) -> dict[str, Any]:
    """Load zones/lines from YAML.

    Format::

        anchor: bottom            # optional: bottom | center | top
        zones:
          - name: A
            points: [[0.1, 0.1], [0.5, 0.1], [0.5, 0.9], [0.1, 0.9]]
            classes: [person]     # optional filter
        lines:
          - name: door
            points: [[0.5, 0.0], [0.5, 1.0]]   # or start: [..] / end: [..]

    Returns ``{"zones": [Zone], "lines": [Line], "anchor": str | None}``.
    """
    import yaml

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping with 'zones' and/or 'lines'")

    zones: list[Zone] = []
    for i, z in enumerate(data.get("zones") or []):
        name = str(z.get("name") or f"zone{i + 1}")
        classes = set(z["classes"]) if z.get("classes") else None
        zones.append(
            Zone(
                name=name,
                polygon=_points_from_yaml(
                    z.get("points") or z.get("polygon"), f"zone '{name}'"
                ),
                classes=classes,
            )
        )

    lines: list[Line] = []
    for i, ln in enumerate(data.get("lines") or []):
        name = str(ln.get("name") or f"line{i + 1}")
        if "points" in ln:
            pts = _points_from_yaml(ln["points"], f"line '{name}'")
        else:
            pts = _points_from_yaml([ln.get("start"), ln.get("end")], f"line '{name}'")
        if len(pts) != 2:
            raise ValueError(f"line '{name}' needs exactly 2 points, got {len(pts)}")
        classes = set(ln["classes"]) if ln.get("classes") else None
        lines.append(Line(name=name, start=pts[0], end=pts[1], classes=classes))

    anchor = data.get("anchor")
    if anchor is not None and anchor not in ANCHORS:
        raise ValueError(f"{path}: anchor must be one of {ANCHORS}, got '{anchor}'")
    return {"zones": zones, "lines": lines, "anchor": anchor}


# ── runtime monitor ───────────────────────────────────────────────────


@dataclass
class _TrackMemory:
    label: str
    last_point: Point
    last_seen: int
    zones: set[str] = field(default_factory=set)


class ZoneMonitor:
    """Turns tracked detections into enter/exit/cross events and counts.

    Feed it the output of :meth:`ByteTracker.update` once per frame.
    """

    def __init__(
        self,
        zones: Iterable[Zone] = (),
        lines: Iterable[Line] = (),
        *,
        anchor: str = "bottom",
        max_missing: int = 30,
    ) -> None:
        if anchor not in ANCHORS:
            raise ValueError(f"anchor must be one of {ANCHORS}")
        self.zones = list(zones)
        self.lines = list(lines)
        names = [z.name for z in self.zones] + [ln.name for ln in self.lines]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"Duplicate zone/line names: {sorted(dupes)}")
        self.anchor = anchor
        self.max_missing = max_missing
        self.frame = 0
        self._tracks: dict[int, _TrackMemory] = {}
        self._zone_counts = {
            z.name: {"current": 0, "entered": 0, "exited": 0, "by_class": {}}
            for z in self.zones
        }
        self._line_counts = {
            ln.name: {"in": 0, "out": 0, "by_class": {}} for ln in self.lines
        }

    @property
    def enabled(self) -> bool:
        return bool(self.zones or self.lines)

    def update(self, tracked: list[dict], ts: float | None = None) -> list[dict]:
        """Process one frame. Returns the events produced by this frame."""
        self.frame += 1
        ts = time.time() if ts is None else ts
        events: list[dict] = []
        seen: set[int] = set()

        for det in tracked:
            tid = det.get("track_id")
            if tid is None:
                continue
            tid = int(tid)
            seen.add(tid)
            label = det.get("label", "unknown")
            pt = anchor_point(det.get("bbox", {}), self.anchor)
            mem = self._tracks.get(tid)
            if mem is None:
                mem = _TrackMemory(label=label, last_point=pt, last_seen=self.frame)
                self._tracks[tid] = mem
                prev = None
            else:
                prev = mem.last_point
            mem.label = label
            mem.last_seen = self.frame

            for z in self.zones:
                if z.classes and label not in z.classes:
                    continue
                inside = z.contains(pt)
                if inside and z.name not in mem.zones:
                    mem.zones.add(z.name)
                    events.append(self._zone_event("enter", z.name, tid, label, ts))
                elif not inside and z.name in mem.zones:
                    mem.zones.discard(z.name)
                    events.append(self._zone_event("exit", z.name, tid, label, ts))

            moved_off_line = True
            if prev is not None:
                for ln in self.lines:
                    if ln.classes and label not in ln.classes:
                        continue
                    direction = ln.crossing(prev, pt)
                    if direction:
                        c = self._line_counts[ln.name]
                        c[direction] += 1
                        bc = c["by_class"].setdefault(label, {"in": 0, "out": 0})
                        bc[direction] += 1
                        events.append(
                            {
                                "type": "cross",
                                "line": ln.name,
                                "direction": direction,
                                "track_id": tid,
                                "class": label,
                                "ts": ts,
                            }
                        )
                    elif ln.side(pt) == 0:
                        moved_off_line = False
            # Keep the last point that is strictly off every line so that a
            # track pausing exactly on a line still counts once it leaves.
            if moved_off_line or prev is None:
                mem.last_point = pt

        # Forget tracks that vanished; close out their zone memberships.
        for tid in list(self._tracks):
            mem = self._tracks[tid]
            if tid in seen or self.frame - mem.last_seen <= self.max_missing:
                continue
            for zname in sorted(mem.zones):
                events.append(
                    self._zone_event("exit", zname, tid, mem.label, ts, lost=True)
                )
            del self._tracks[tid]

        return events

    def flush(self, ts: float | None = None) -> list[dict]:
        """End of stream: emit ``exit`` (lost) for every track still in a zone."""
        ts = time.time() if ts is None else ts
        events = []
        for tid, mem in self._tracks.items():
            for zname in sorted(mem.zones):
                events.append(
                    self._zone_event("exit", zname, tid, mem.label, ts, lost=True)
                )
            mem.zones.clear()
        return events

    def _zone_event(
        self, kind: str, zone: str, tid: int, label: str, ts: float, lost: bool = False
    ) -> dict:
        c = self._zone_counts[zone]
        bc = c["by_class"].setdefault(label, {"current": 0, "entered": 0, "exited": 0})
        if kind == "enter":
            c["current"] += 1
            c["entered"] += 1
            bc["current"] += 1
            bc["entered"] += 1
        else:
            c["current"] -= 1
            c["exited"] += 1
            bc["current"] -= 1
            bc["exited"] += 1
        ev = {"type": kind, "zone": zone, "track_id": tid, "class": label, "ts": ts}
        if lost:
            ev["lost"] = True
        return ev

    def counts(self) -> dict:
        """Running counts: ``{"zones": {...}, "lines": {...}}`` (deep copy)."""
        import copy

        return {
            "zones": copy.deepcopy(self._zone_counts),
            "lines": copy.deepcopy(self._line_counts),
        }
