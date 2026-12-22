"""ROS 2 bridge — publishes OpenEye detections as ``vision_msgs/Detection2DArray``.

Two modes, mirroring :mod:`openeye_ai.connectors.unitree_g1`:

1. ``rclpy`` — a real ROS 2 publisher (needs a sourced ROS 2 install with
   ``rclpy`` and ``vision_msgs``; these are not pip packages, so they are not
   an OpenEye extra).
2. ``dry_run`` — builds the same message as a plain dict and logs it, so the
   conversion can be tested without ROS.

Usage::

    bridge = ROS2DetectionBridge(topic="/openeye/detections", frame_id="camera")
    bridge.process_detections(adapter.predict(frame) | {"image": {...}})
    bridge.shutdown()

Bounding boxes are converted from OpenEye's normalised ``x, y, w, h`` to
pixel centre/size using the result's image size (or the ``image_width`` /
``image_height`` constructor arguments). ``stamp`` may be float seconds or,
to keep a camera timestamp exact, ``(sec, nanosec)``, a ``{"sec", "nanosec"}``
dict or a ``builtin_interfaces/Time`` (e.g. the source ``Image.header.stamp``):
float seconds cannot hold nanoseconds at epoch scale. Works with vision_msgs 3.x (Foxy,
``results[].id``) and 4.x (Humble+, ``results[].hypothesis.class_id``).
"""

from __future__ import annotations

import logging
import time
from enum import Enum
from typing import Any, Optional, Union

from openeye_ai.connectors._common import bbox_pixels, extract_objects

logger = logging.getLogger(__name__)


Stamp = Union[float, int, tuple, dict, Any]
"""Float seconds, ``(sec, nanosec)``, ``{"sec", "nanosec"}`` or a ROS ``Time``."""


def split_stamp(stamp: Stamp) -> tuple[int, int]:
    """Return ``(sec, nanosec)``. Integer forms pass through unchanged."""
    if isinstance(stamp, (tuple, list)):
        sec, nanosec = stamp
    elif isinstance(stamp, dict):
        sec, nanosec = stamp["sec"], stamp["nanosec"]
    elif hasattr(stamp, "sec") and hasattr(stamp, "nanosec"):
        sec, nanosec = stamp.sec, stamp.nanosec
    else:
        total_ns = round(float(stamp) * 1e9)
        return total_ns // 1_000_000_000, total_ns % 1_000_000_000
    sec, nanosec = int(sec), int(nanosec)
    if not 0 <= nanosec < 1_000_000_000:
        raise ValueError(f"nanosec out of range: {nanosec}")
    return sec, nanosec


class ROS2Mode(str, Enum):
    RCLPY = "rclpy"
    DRY_RUN = "dry_run"


class ROS2Unavailable(ImportError):
    """rclpy / vision_msgs could not be imported."""


class ROS2DetectionBridge:
    """Publish detections to a ROS 2 topic.

    Parameters
    ----------
    topic : str
        Topic for ``vision_msgs/Detection2DArray``.
    frame_id : str
        ``header.frame_id`` of published messages.
    mode : ROS2Mode
        ``rclpy`` publishes; ``dry_run`` only builds and logs.
    node_name : str
        Name of the rclpy node created by the bridge.
    qos_depth : int
        Publisher history depth.
    image_width, image_height : int | None
        Fallback image size when results carry none.
    """

    def __init__(
        self,
        topic: str = "/openeye/detections",
        frame_id: str = "camera",
        mode: ROS2Mode = ROS2Mode.RCLPY,
        node_name: str = "openeye_bridge",
        qos_depth: int = 10,
        image_width: Optional[int] = None,
        image_height: Optional[int] = None,
    ) -> None:
        self.topic = topic
        self.frame_id = frame_id
        self.mode = ROS2Mode(mode)
        self.node_name = node_name
        self.qos_depth = qos_depth
        self.image_width = image_width
        self.image_height = image_height

        self._node = None
        self._publisher = None
        self._msgs: dict[str, Any] = {}
        self._owns_rclpy = False
        self._published = 0
        self.last_message: Any = None

        if self.mode == ROS2Mode.RCLPY:
            self._init_rclpy()

    # ── setup ──────────────────────────────────────────────────────

    def _init_rclpy(self) -> None:
        try:
            import rclpy
            from std_msgs.msg import Header
            from vision_msgs.msg import (
                Detection2D,
                Detection2DArray,
                ObjectHypothesisWithPose,
            )
        except ImportError as e:
            raise ROS2Unavailable(
                "ROS 2 bridge needs rclpy and vision_msgs from a ROS 2 install "
                "(e.g. `source /opt/ros/humble/setup.bash` and "
                "`apt install ros-humble-vision-msgs`). "
                "Use mode='dry_run' to test without ROS."
            ) from e
        self._rclpy = rclpy
        self._msgs = {
            "Header": Header,
            "Detection2D": Detection2D,
            "Detection2DArray": Detection2DArray,
            "ObjectHypothesisWithPose": ObjectHypothesisWithPose,
        }
        if not rclpy.ok():
            rclpy.init()
            self._owns_rclpy = True
        self._node = rclpy.create_node(self.node_name)
        self._publisher = self._node.create_publisher(
            Detection2DArray, self.topic, self.qos_depth
        )
        logger.info("ROS 2 bridge publishing on %s", self.topic)

    # ── conversion ─────────────────────────────────────────────────

    def to_dict(
        self, objects: list[dict], width: int | None, height: int | None, stamp: Stamp
    ) -> dict:
        """Detection2DArray as a plain dict (dry-run / logging / tests)."""
        sec, nanosec = split_stamp(stamp)
        dets = []
        for i, o in enumerate(objects):
            cx, cy, sx, sy = bbox_pixels(o, width, height)
            dets.append(
                {
                    "id": str(o.get("track_id", i)),
                    "bbox": {
                        "center": {"x": cx, "y": cy, "theta": 0.0},
                        "size_x": sx,
                        "size_y": sy,
                    },
                    "results": [
                        {
                            "class_id": str(o.get("label", "")),
                            "score": float(o.get("confidence", 0.0)),
                        }
                    ],
                }
            )
        return {
            "header": {
                "frame_id": self.frame_id,
                "stamp": {"sec": sec, "nanosec": nanosec},
            },
            "detections": dets,
        }

    def _to_msg(self, data: dict) -> Any:
        M = self._msgs
        arr = M["Detection2DArray"]()
        header = M["Header"]()
        header.frame_id = data["header"]["frame_id"]
        header.stamp.sec = data["header"]["stamp"]["sec"]
        header.stamp.nanosec = data["header"]["stamp"]["nanosec"]
        arr.header = header
        for d in data["detections"]:
            det = M["Detection2D"]()
            det.header = header
            if hasattr(det, "id"):
                det.id = d["id"]
            center = det.bbox.center
            if hasattr(center, "position"):  # vision_msgs >= 4 (Pose2D w/ Point2D)
                center.position.x = d["bbox"]["center"]["x"]
                center.position.y = d["bbox"]["center"]["y"]
            else:  # vision_msgs 3.x (geometry_msgs/Pose2D)
                center.x = d["bbox"]["center"]["x"]
                center.y = d["bbox"]["center"]["y"]
            center.theta = 0.0
            det.bbox.size_x = d["bbox"]["size_x"]
            det.bbox.size_y = d["bbox"]["size_y"]
            for r in d["results"]:
                hyp = M["ObjectHypothesisWithPose"]()
                if hasattr(hyp, "hypothesis"):  # >= 4
                    hyp.hypothesis.class_id = r["class_id"]
                    hyp.hypothesis.score = r["score"]
                else:  # 3.x
                    hyp.id = r["class_id"]
                    hyp.score = r["score"]
                det.results.append(hyp)
            arr.detections.append(det)
        return arr

    # ── publishing ─────────────────────────────────────────────────

    def process_detections(self, result: Any, stamp: Stamp | None = None) -> dict:
        """Publish one frame of detections. Returns a status dict.

        ``stamp`` defaults to now. Pass the source image's header stamp (or
        ``(sec, nanosec)``) to keep it exact for message synchronisation.
        """
        objects, w, h, _model = extract_objects(result)
        w = w or self.image_width
        h = h or self.image_height
        if stamp is None:
            stamp = divmod(time.time_ns(), 1_000_000_000)
        data = self.to_dict(objects, w, h, stamp)
        if self.mode == ROS2Mode.RCLPY and self._publisher is not None:
            msg = self._to_msg(data)
            self._publisher.publish(msg)
            self.last_message = msg
        else:
            self.last_message = data
            logger.info(
                "[DRY RUN] Would publish %d detections on %s",
                len(objects),
                self.topic,
            )
        self._published += 1
        return {
            "action": "publish",
            "mode": self.mode.value,
            "topic": self.topic,
            "count": len(objects),
            "published": self._published,
            "pixel_coords": bool(w and h),
        }

    def shutdown(self) -> None:
        """Destroy the node (and shut rclpy down if this bridge started it)."""
        if self._node is not None:
            try:
                self._node.destroy_node()
            except Exception as exc:
                logger.debug("Error destroying ROS 2 node: %s", exc)
            self._node = None
        if self._owns_rclpy:
            try:
                self._rclpy.shutdown()
            except Exception as exc:
                logger.debug("Error shutting down rclpy: %s", exc)
            self._owns_rclpy = False
