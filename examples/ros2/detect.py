"""Publish OpenEye detections for a ROS 2 image topic over local REST."""

from __future__ import annotations

from contextlib import ExitStack
from io import BytesIO
from typing import TYPE_CHECKING

import httpx
from openeye_ai.connectors.ros2_bridge import ROS2DetectionBridge
from openeye_ai.schema import DetectedObject
from PIL import Image

if TYPE_CHECKING:
    from sensor_msgs.msg import Image as CameraImage


def publish_frame(
    frame: CameraImage, client: httpx.Client, bridge: ROS2DetectionBridge
) -> None:
    """Send one raw camera frame and publish the result in its coordinate system."""
    modes = {"bgr8": "BGR", "rgb8": "RGB"}
    if frame.encoding not in modes:
        raise ValueError(f"Unsupported image encoding: {frame.encoding}")
    if not frame.width or not frame.height or frame.step < 3 * frame.width:
        raise ValueError("Invalid image dimensions or row stride")
    if len(frame.data) != frame.step * frame.height:
        raise ValueError("Image data length does not match step * height")

    # step includes any padding at the end of each row.
    image = Image.frombytes(
        "RGB",
        (frame.width, frame.height),
        bytes(frame.data),
        "raw",
        modes[frame.encoding],
        frame.step,
        1,
    )
    jpeg = BytesIO()
    image.save(jpeg, "JPEG", quality=90)
    response = client.post(
        "http://127.0.0.1:8000/predict",
        files={"file": ("frame.jpg", jpeg.getvalue(), "image/jpeg")},
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict) or not isinstance(result.get("objects"), list):
        raise ValueError("Expected an objects list from /predict")

    objects = [DetectedObject.model_validate(o).model_dump() for o in result["objects"]]
    bridge.frame_id = frame.header.frame_id
    bridge.image_width, bridge.image_height = frame.width, frame.height
    bridge.process_detections(objects, stamp=frame.header.stamp)


def main() -> None:
    import rclpy
    from rclpy.executors import ExternalShutdownException
    from rclpy.qos import QoSPolicyKind, QoSProfile, ReliabilityPolicy
    from rclpy.qos_overriding_options import QoSOverridingOptions
    from sensor_msgs.msg import Image as CameraImage

    with ExitStack() as stack:
        rclpy.init()
        stack.callback(rclpy.try_shutdown)
        node = rclpy.create_node("openeye_camera")
        stack.callback(node.destroy_node)
        bridge = ROS2DetectionBridge()
        stack.callback(bridge.shutdown)
        client = stack.enter_context(httpx.Client(timeout=5.0, trust_env=False))

        def receive(frame: CameraImage) -> None:
            try:
                publish_frame(frame, client, bridge)
            except (httpx.HTTPError, ValueError, OSError) as exc:
                node.get_logger().warning(
                    f"Dropping frame: {exc}", throttle_duration_sec=5.0
                )

        # While a request is in flight, keep only the latest incoming frame.
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        node.create_subscription(
            CameraImage,
            "/camera/image_raw",
            receive,
            qos,
            qos_overriding_options=QoSOverridingOptions([QoSPolicyKind.RELIABILITY]),
        )
        try:
            rclpy.spin(node)
        except (KeyboardInterrupt, ExternalShutdownException):
            pass


if __name__ == "__main__":
    main()
