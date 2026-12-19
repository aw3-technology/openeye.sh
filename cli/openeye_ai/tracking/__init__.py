"""Multi-object tracking and zone/line counting (pure numpy).

Public API::

    from openeye_ai.tracking import ByteTracker, TrackingPipeline, track_frames
    tracker = ByteTracker()
    tracked = tracker.update(result["objects"])   # adds "track_id"
"""

from openeye_ai.tracking.byte_tracker import ByteTracker, Track, TrackState
from openeye_ai.tracking.pipeline import TrackingPipeline, track_frames
from openeye_ai.tracking.zones import (
    Line,
    Zone,
    ZoneMonitor,
    anchor_point,
    load_zones_file,
    parse_line_spec,
    parse_zone_spec,
    point_in_polygon,
    points_in_polygon,
)

# Short alias matching the docs: ``Tracker().update(detections)``.
Tracker = ByteTracker

__all__ = [
    "ByteTracker",
    "Line",
    "Track",
    "TrackState",
    "Tracker",
    "TrackingPipeline",
    "Zone",
    "ZoneMonitor",
    "anchor_point",
    "load_zones_file",
    "parse_line_spec",
    "parse_zone_spec",
    "point_in_polygon",
    "points_in_polygon",
    "track_frames",
]
