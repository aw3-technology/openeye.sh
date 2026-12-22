# OpenEye detections in ROS 2

`detect.py` sends raw `sensor_msgs/msg/Image` frames from `/camera/image_raw` to
`http://127.0.0.1:8000/predict`. The existing [ROS2DetectionBridge](../../cli/openeye_ai/connectors/ros2_bridge.py)
publishes `vision_msgs/msg/Detection2DArray` on `/openeye/detections`.

## Run with ROS 2 Jazzy

Tested on ROS 2 Jazzy (RoboStack, Python 3.12, `vision_msgs` 4.1.1) under WSL 2
with a local YOLOv8 server. Humble has not been tested.

Use a Python interpreter that can import `rclpy`. For a system installation of
Jazzy on Ubuntu 24.04, start in the repository root and use the following setup.

```bash
sudo apt install python3-venv ros-jazzy-sensor-msgs ros-jazzy-vision-msgs \
  ros-jazzy-ros2topic ros-jazzy-ros2bag ros-jazzy-rosbag2-storage-default-plugins
source /opt/ros/jazzy/setup.bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -e './cli[yolo]'
openeye pull yolov8
openeye serve yolov8
```

In a second terminal, start the subscriber. To use another image topic, append
`--ros-args -r /camera/image_raw:=/your/image_topic`.

```bash
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
python examples/ros2/detect.py
```

Source ROS in each remaining terminal. Run each command separately, starting
both observers before replaying a bag containing `bgr8` or `rgb8` frames.

```bash
ros2 topic echo /openeye/detections vision_msgs/msg/Detection2DArray
ros2 topic hz /openeye/detections --window 10
ros2 bag play /path/to/camera_bag --delay 2 --rate 0.09
```

The example accepts best-effort camera streams by default. For a **reliable**
bag publisher, start the subscriber with the following command if large images
are being dropped. This requires the publisher to offer reliable delivery.

```bash
python examples/ros2/detect.py --ros-args \
  -p qos_overrides./camera/image_raw.subscription.reliability:=reliable
```

## Check the output

- Compare `header.frame_id`, `stamp.sec` and `stamp.nanosec` with the input image.
  Box centers and sizes are in pixels of that image.
- A successful prediction with no objects publishes `detections: []`. Bad input,
  timeouts and HTTP errors skip that frame and log a warning.
- The best-effort subscriber keeps one pending frame while a request is in
  flight. Output rate depends on inference time and the server's
  [30 requests per minute limit](../../cli/openeye_ai/server/rate_limit.py).
  The example rate above turns a 5 Hz recording into 0.45 Hz. Adjust `--rate`
  to suit the recording and slow it down if you see HTTP 429.

To run the offline checks, install `pytest` in the environment and run
`python -m pytest examples/ros2`. They use a mock HTTP transport and the
bridge's dry-run mode.
