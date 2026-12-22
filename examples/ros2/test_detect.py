"""Exercise the image and REST boundary without ROS or model weights."""

from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from detect import publish_frame
from openeye_ai.connectors.ros2_bridge import ROS2DetectionBridge, ROS2Mode
from PIL import Image


@pytest.fixture
def frame():
    # Solid red in BGR, with two padding bytes per row.
    stamp = SimpleNamespace(sec=1_700_000_000, nanosec=123_456_789)
    return SimpleNamespace(
        header=SimpleNamespace(stamp=stamp, frame_id="camera_optical"),
        width=16,
        height=8,
        encoding="bgr8",
        step=50,
        data=(b"\x00\x00\xff" * 16 + b"\x00\x00") * 8,
    )


def test_padded_image_and_camera_coordinates(frame):
    def predict(request):
        assert request.url.path == "/predict"
        assert b'name="file"' in request.content
        jpeg = request.content.split(b"\r\n\r\n", 1)[1]
        with Image.open(BytesIO(jpeg)) as image:
            assert image.size == (16, 8)
            r, g, b = image.getpixel((0, 7))
            assert r > 230 and max(g, b) < 20
        obj = {
            "label": "person",
            "confidence": 0.95,
            "bbox": {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.25},
        }
        return httpx.Response(200, json={"objects": [obj]})

    bridge = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    with httpx.Client(transport=httpx.MockTransport(predict)) as client:
        publish_frame(frame, client, bridge)

    assert bridge.last_message["header"] == {
        "frame_id": "camera_optical",
        "stamp": {"sec": 1_700_000_000, "nanosec": 123_456_789},
    }
    assert bridge.last_message["detections"][0]["bbox"] == {
        "center": {"x": 8, "y": 3, "theta": 0.0},
        "size_x": 8,
        "size_y": 2,
    }


def test_only_successful_empty_predictions_publish_an_empty_array(frame):
    responses = iter(
        [
            httpx.Response(503),
            httpx.Response(200, json={"error": "no prediction"}),
            httpx.Response(200, json={"objects": []}),
        ]
    )
    bridge = ROS2DetectionBridge(mode=ROS2Mode.DRY_RUN)
    transport = httpx.MockTransport(lambda request: next(responses))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(httpx.HTTPStatusError):
            publish_frame(frame, client, bridge)
        with pytest.raises(ValueError):
            publish_frame(frame, client, bridge)
        assert bridge.last_message is None
        frame.header.stamp.nanosec = 0
        publish_frame(frame, client, bridge)
    assert bridge.last_message["detections"] == []
    assert bridge.last_message["header"]["stamp"]["nanosec"] == 0
