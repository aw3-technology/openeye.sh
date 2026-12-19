"""Glue for frame loops: tracker + zones + JSONL event log in one object.

Any frame loop (``openeye watch`` today, video ``openeye run`` later) can do::

    from openeye_ai.tracking import TrackingPipeline

    pipe = TrackingPipeline.from_options(zone_specs=["A:0.1,0.1,0.5,0.1,0.5,0.9"],
                                         events_path="events.jsonl")
    for frame_idx, frame in enumerate(frames):
        result = adapter.predict(frame)
        step = pipe.step(result["objects"], ts=frame_idx / fps)
        step["objects"]  # detections with "track_id"
        step["events"]   # enter / exit / cross events from this frame
        step["counts"]   # running counts
    pipe.close()
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import IO, Any, Iterable

from openeye_ai.tracking.byte_tracker import ByteTracker
from openeye_ai.tracking.zones import (
    Line,
    Zone,
    ZoneMonitor,
    load_zones_file,
    parse_line_spec,
    parse_zone_spec,
)


class TrackingPipeline:
    def __init__(
        self,
        tracker: ByteTracker | None = None,
        monitor: ZoneMonitor | None = None,
        events_path: str | Path | None = None,
    ) -> None:
        self.tracker = tracker or ByteTracker()
        self.monitor = monitor or ZoneMonitor()
        self.events_path = Path(events_path) if events_path else None
        self._events_fh: IO[str] | None = None
        self.total_events = 0
        if self.events_path:
            self.events_path.parent.mkdir(parents=True, exist_ok=True)
            self._events_fh = self.events_path.open("a", encoding="utf-8")

    @classmethod
    def from_options(
        cls,
        *,
        zone_specs: Iterable[str] = (),
        line_specs: Iterable[str] = (),
        zones_file: str | Path | None = None,
        events_path: str | Path | None = None,
        anchor: str | None = None,
        frame_rate: float = 30.0,
        tracker_kwargs: dict[str, Any] | None = None,
    ) -> "TrackingPipeline":
        """Build from CLI-style options. Raises ``ValueError`` on bad specs."""
        zones: list[Zone] = []
        lines: list[Line] = []
        file_anchor = None
        if zones_file:
            loaded = load_zones_file(zones_file)
            zones += loaded["zones"]
            lines += loaded["lines"]
            file_anchor = loaded["anchor"]
        zones += [parse_zone_spec(s) for s in zone_specs]
        lines += [parse_line_spec(s) for s in line_specs]
        monitor = ZoneMonitor(zones, lines, anchor=anchor or file_anchor or "bottom")
        tracker = ByteTracker(frame_rate=frame_rate, **(tracker_kwargs or {}))
        return cls(tracker=tracker, monitor=monitor, events_path=events_path)

    def step(self, detections: list[dict], ts: float | None = None) -> dict:
        ts = time.time() if ts is None else ts
        tracked = self.tracker.update(detections)
        events = self.monitor.update(tracked, ts=ts) if self.monitor.enabled else []
        self._write(events)
        return {
            "objects": tracked,
            "events": events,
            "counts": self.monitor.counts() if self.monitor.enabled else {},
        }

    def close(self, ts: float | None = None) -> list[dict]:
        """Flush open zone memberships as ``exit`` events and close the log."""
        events = self.monitor.flush(ts) if self.monitor.enabled else []
        self._write(events)
        if self._events_fh:
            self._events_fh.close()
            self._events_fh = None
        return events

    def _write(self, events: list[dict]) -> None:
        self.total_events += len(events)
        if self._events_fh and events:
            for ev in events:
                self._events_fh.write(json.dumps(ev) + "\n")
            self._events_fh.flush()


def track_frames(
    frames_detections: Iterable[list[dict]],
    *,
    fps: float = 30.0,
    pipeline: TrackingPipeline | None = None,
) -> list[dict]:
    """Offline helper: track a sequence of per-frame detection lists.

    Returns one ``{"frame", "ts", "objects", "events", "counts"}`` dict per
    frame, with ``ts`` in seconds from the start (``frame / fps``).
    """
    pipe = pipeline or TrackingPipeline(tracker=ByteTracker(frame_rate=fps))
    out = []
    last_ts = 0.0
    for i, dets in enumerate(frames_detections):
        last_ts = i / fps if fps else float(i)
        step = pipe.step(dets, ts=last_ts)
        out.append({"frame": i, "ts": last_ts, **step})
    final = pipe.close(ts=last_ts)
    if final and out:
        out[-1]["events"] = out[-1]["events"] + final
        out[-1]["counts"] = pipe.monitor.counts()
    return out
