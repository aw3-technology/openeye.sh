"""MQTT connector — publishes OpenEye detections to an MQTT broker.

Modes, mirroring :mod:`openeye_ai.connectors.unitree_g1`:

1. ``paho`` — a persistent ``paho-mqtt`` client (``pip install paho-mqtt``).
2. ``dry_run`` — builds payloads and logs them without a broker.

Each frame is published as JSON to ``<topic>``::

    {"ts": 1734600000.1, "model": "yolov8", "count": 2,
     "labels": {"person": 1, "mug": 1}, "objects": [...]}

``min_interval`` throttles publishing; ``only_on_change`` skips frames whose
label counts didn't change (handy for low-bandwidth links). Discrete events
can be sent with :meth:`MQTTConnector.publish_event` (``<topic>/events/...``).
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from enum import Enum
from typing import Any, Optional

from openeye_ai.connectors._common import extract_objects

logger = logging.getLogger(__name__)


class MQTTMode(str, Enum):
    PAHO = "paho"
    DRY_RUN = "dry_run"


class MQTTConnector:
    """Publish detections to MQTT.

    Parameters
    ----------
    host, port : broker address.
    topic : base topic for detection frames.
    mode : MQTTMode
    qos, retain : MQTT publish options.
    username, password, tls : broker auth.
    min_interval : float
        Minimum seconds between frame publishes (0 = every frame).
    only_on_change : bool
        Publish only when the per-label counts change.
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 1883,
        topic: str = "openeye/detections",
        mode: MQTTMode = MQTTMode.PAHO,
        client_id: str = "",
        qos: int = 0,
        retain: bool = False,
        username: Optional[str] = None,
        password: Optional[str] = None,
        tls: bool = False,
        min_interval: float = 0.0,
        only_on_change: bool = False,
        keepalive: int = 60,
    ) -> None:
        self.host = host
        self.port = port
        self.topic = topic.rstrip("/")
        self.mode = MQTTMode(mode)
        self.qos = qos
        self.retain = retain
        self.min_interval = min_interval
        self.only_on_change = only_on_change

        self._client = None
        self._last_pub: float | None = None
        self._last_counts: Counter | None = None
        self._published = 0
        self._skipped = 0
        self.last_payload: dict | None = None

        if self.mode == MQTTMode.PAHO:
            self._init_client(client_id, username, password, tls, keepalive)

    def _init_client(self, client_id, username, password, tls, keepalive) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as e:
            raise ImportError(
                "MQTT connector needs paho-mqtt: pip install 'openeye-sh[mqtt]' "
                "(or use mode='dry_run')."
            ) from e
        try:  # paho-mqtt >= 2.0
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        except (AttributeError, TypeError):  # 1.x
            client = mqtt.Client(client_id=client_id)
        if username:
            client.username_pw_set(username, password)
        if tls:
            client.tls_set()
        client.connect_async(self.host, self.port, keepalive)
        client.loop_start()
        self._client = client
        logger.info("MQTT connector -> %s:%d %s", self.host, self.port, self.topic)

    def _send(self, topic: str, payload: dict, retain: bool | None = None) -> None:
        from openeye_ai.utils.redaction import redact_outgoing

        data = json.dumps(redact_outgoing(payload), default=str)
        if self._client is not None:
            self._client.publish(
                topic,
                data,
                qos=self.qos,
                retain=self.retain if retain is None else retain,
            )
        else:
            logger.info("[DRY RUN] MQTT %s %s", topic, data[:200])

    def process_detections(self, result: Any, stamp: float | None = None) -> dict:
        """Publish one frame of detections (subject to throttling)."""
        now = time.time() if stamp is None else stamp
        objects, w, h, model = extract_objects(result)
        counts = Counter(str(o.get("label", "")) for o in objects)

        if self.min_interval and self._last_pub is not None:
            if now - self._last_pub < self.min_interval:
                self._skipped += 1
                return self._status("throttled", len(objects))
        if self.only_on_change and self._last_counts == counts:
            self._skipped += 1
            return self._status("unchanged", len(objects))

        payload = {
            "ts": now,
            "model": model,
            "count": len(objects),
            "labels": dict(counts),
            "objects": objects,
        }
        if w and h:
            payload["image"] = {"width": w, "height": h}
        self._send(self.topic, payload)
        self.last_payload = payload
        self._last_pub = now
        self._last_counts = counts
        self._published += 1
        return self._status("publish", len(objects))

    def publish_event(self, name: str, payload: dict, retain: bool = False) -> None:
        """Publish a discrete event to ``<topic>/events/<name>``."""
        self._send(f"{self.topic}/events/{name}", payload, retain=retain)

    def _status(self, action: str, count: int) -> dict:
        return {
            "action": action,
            "mode": self.mode.value,
            "topic": self.topic,
            "count": count,
            "published": self._published,
            "skipped": self._skipped,
        }

    def shutdown(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception as exc:
                logger.debug("Error closing MQTT client: %s", exc)
            self._client = None
