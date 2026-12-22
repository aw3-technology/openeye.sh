"""ROS 2 bridge and MQTT connector (no ROS / broker needed: fakes injected)."""

from __future__ import annotations

import json
import sys
import types
from unittest.mock import MagicMock, patch

import pytest
from openeye_ai.connectors.mqtt import MQTTConnector, MQTTMode
from openeye_ai.connectors.ros2_bridge import (
    ROS2DetectionBridge,
    ROS2Mode,
    ROS2Unavailable,
)

RESULT = {
    "model": "yolov8",
    "image": {"width": 640, "height": 480},
    "objects": [
        {
            "label": "person",
            "confidence": 0.9,
            "bbox": {"x": 0.25, "y": 0.5, "w": 0.5, "h": 0.25},
        },
        {
            "label": "mug",
            "confidence": 0.6,
            "bbox": {"x": 0.0, "y": 0.0, "w": 0.1, "h": 0.1},
        },
    ],
}


# ── ROS 2 ─────────────────────────────────────────────────────────────


class _NS(types.SimpleNamespace):
    pass


def _fake_ros(humble: bool):
    class Header:
        def __init__(self):
            self.frame_id = ""
            self.stamp = _NS(sec=0, nanosec=0)

    class Hyp:
        def __init__(self):
            if humble:
                self.hypothesis = _NS(class_id="", score=0.0)
            else:
                self.id, self.score = "", 0.0

    class Det:
        def __init__(self):
            center = (
                _NS(position=_NS(x=0.0, y=0.0), theta=0.0)
                if humble
                else _NS(x=0.0, y=0.0, theta=0.0)
            )
            self.header = None
            self.bbox = _NS(center=center, size_x=0.0, size_y=0.0)
            self.results = []
            if humble:
                self.id = ""

    class DetArray:
        def __init__(self):
            self.header = None
            self.detections = []

    publisher = MagicMock()
    node = MagicMock()
    node.create_publisher.return_value = publisher
    rclpy = types.ModuleType("rclpy")
    rclpy.ok = MagicMock(return_value=False)
    rclpy.init = MagicMock()
    rclpy.shutdown = MagicMock()
    rclpy.create_node = MagicMock(return_value=node)
    std = types.ModuleType("std_msgs.msg")
    std.Header = Header
    vm = types.ModuleType("vision_msgs.msg")
    vm.Detection2D, vm.Detection2DArray, vm.ObjectHypothesisWithPose = (
        Det,
        DetArray,
        Hyp,
    )
    mods = {
        "rclpy": rclpy,
        "std_msgs": types.ModuleType("std_msgs"),
        "std_msgs.msg": std,
        "vision_msgs": types.ModuleType("vision_msgs"),
        "vision_msgs.msg": vm,
    }
    return mods, rclpy, node, publisher


def test_ros2_unavailable_is_graceful():
    with patch.dict(sys.modules, {"rclpy": None}):
        with pytest.raises(ROS2Unavailable, match="dry_run"):
            ROS2DetectionBridge()


def test_ros2_dry_run_converts_to_pixels():
    b = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN, frame_id="cam0")
    status = b.process_detections(RESULT, stamp=10.5)
    assert status["count"] == 2 and status["pixel_coords"]
    msg = b.last_message
    assert msg["header"] == {
        "frame_id": "cam0",
        "stamp": {"sec": 10, "nanosec": 500000000},
    }
    d0 = msg["detections"][0]
    assert d0["bbox"]["center"]["x"] == pytest.approx(320) and d0["bbox"]["center"][
        "y"
    ] == pytest.approx(300)
    assert (
        d0["bbox"]["size_x"] == pytest.approx(320)
        and d0["results"][0]["class_id"] == "person"
    )


@pytest.mark.parametrize(
    "stamp",
    [
        (1700000000, 123456789),
        {"sec": 1700000000, "nanosec": 123456789},
        types.SimpleNamespace(sec=1700000000, nanosec=123456789),  # ROS Time
    ],
)
def test_ros2_keeps_exact_camera_stamp(stamp):
    # Through float seconds this nanosec came back as 123456716.
    b = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    b.process_detections(RESULT, stamp=stamp)
    assert b.last_message["header"]["stamp"] == {
        "sec": 1700000000,
        "nanosec": 123456789,
    }


def test_ros2_float_stamp_and_empty_frame():
    b = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    b.process_detections({"objects": []}, stamp=0.0)
    assert b.last_message["header"]["stamp"] == {"sec": 0, "nanosec": 0}
    assert b.last_message["detections"] == []
    # Rounds rather than truncates, and never yields nanosec == 1e9.
    b.process_detections(RESULT, stamp=1.9999999999)
    assert b.last_message["header"]["stamp"] == {"sec": 2, "nanosec": 0}


def test_ros2_rejects_bad_nanosec():
    b = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    with pytest.raises(ValueError):
        b.process_detections(RESULT, stamp=(1, 1_000_000_000))


def test_ros2_default_stamp_is_now():
    b = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    b.process_detections(RESULT)
    assert b.last_message["header"]["stamp"]["sec"] > 1_600_000_000


@pytest.mark.parametrize("humble", [True, False])
def test_ros2_publishes_detection2darray(humble):
    mods, rclpy, node, publisher = _fake_ros(humble)
    with patch.dict(sys.modules, mods):
        b = ROS2DetectionBridge(topic="/dets")
        b.process_detections(RESULT, stamp=1.0)
        b.shutdown()
    rclpy.init.assert_called_once()
    rclpy.shutdown.assert_called_once()
    node.create_publisher.assert_called_once()
    msg = publisher.publish.call_args.args[0]
    assert len(msg.detections) == 2
    d = msg.detections[0]
    if humble:
        assert d.bbox.center.position.x == pytest.approx(320)
        assert d.results[0].hypothesis.class_id == "person"
    else:
        assert d.bbox.center.x == pytest.approx(320)
        assert d.results[0].id == "person"
    assert msg.header.frame_id == "camera"


# ── MQTT ──────────────────────────────────────────────────────────────


def test_mqtt_dry_run_throttle_and_change():
    c = MQTTConnector(mode=MQTTMode.DRY_RUN, min_interval=1.0, only_on_change=True)
    assert c.process_detections(RESULT, stamp=0)["action"] == "publish"
    assert c.last_payload["labels"] == {"person": 1, "mug": 1}
    assert c.process_detections(RESULT, stamp=0.5)["action"] == "throttled"
    assert c.process_detections(RESULT, stamp=2)["action"] == "unchanged"
    assert c.process_detections([], stamp=3)["action"] == "publish"


def test_mqtt_paho_client():
    client = MagicMock()
    mqtt_mod = types.ModuleType("paho.mqtt.client")
    mqtt_mod.CallbackAPIVersion = types.SimpleNamespace(VERSION2=2)
    mqtt_mod.Client = MagicMock(return_value=client)
    paho = types.ModuleType("paho")
    paho_mqtt = types.ModuleType("paho.mqtt")
    paho_mqtt.client = mqtt_mod
    paho.mqtt = paho_mqtt
    with patch.dict(
        sys.modules,
        {"paho": paho, "paho.mqtt": paho_mqtt, "paho.mqtt.client": mqtt_mod},
    ):
        c = MQTTConnector(host="broker", topic="oe/dets/", username="u", password="p")
        c.process_detections(RESULT, stamp=1)
        c.publish_event("alert", {"x": 1})
        c.shutdown()
    client.connect_async.assert_called_once_with("broker", 1883, 60)
    client.username_pw_set.assert_called_once_with("u", "p")
    topic, data = client.publish.call_args_list[0].args
    assert topic == "oe/dets" and json.loads(data)["count"] == 2
    assert client.publish.call_args_list[1].args[0] == "oe/dets/events/alert"
    client.loop_stop.assert_called_once()


def test_mqtt_without_paho():
    with patch.dict(
        sys.modules, {"paho": None, "paho.mqtt": None, "paho.mqtt.client": None}
    ):
        with pytest.raises(ImportError, match="paho-mqtt"):
            MQTTConnector()
