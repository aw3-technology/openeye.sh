from __future__ import annotations

import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

from openeye_ai.server.inference import (
    ModelLoadError,
    UnknownModelError,
    build_result,
    predict_image,
)
from openeye_ai.server.metrics import ACTIVE_CONNECTIONS
from openeye_ai.server.queue import QueueFullError
from openeye_ai.server.routes.ws_utils import decode_base64_image
from openeye_ai.server.state import get_state

logger = logging.getLogger(__name__)


async def websocket_predict(ws: WebSocket):
    """Send base64 images, get PredictionResult JSON back.

    Query params: ``model`` (served model, default the primary),
    ``subscribe`` (``streams`` or ``<id>,<id>``: also receive stream-ingest
    results, tagged ``"type": "stream_result"``), ``token`` (API key).
    Text messages: ``ping`` -> ``pong``; JSON
    ``{"action": "subscribe"|"unsubscribe", "streams": [...]}``;
    ``{"action": "model", "model": "sam2"}`` switches the model.
    """
    await ws.accept()
    ACTIVE_CONNECTIONS.inc()
    state = get_state(ws)
    model = ws.query_params.get("model") or None
    hub = state.streams.hub if state.streams is not None else None
    subscribe = ws.query_params.get("subscribe")
    if hub is not None and subscribe:
        from openeye_ai.server.routes.serving import parse_subscription

        sub = parse_subscription(subscribe)
        if sub is not False:
            hub.subscribe(ws, sub)
    try:
        while True:
            data = await ws.receive_text()

            if data == "camera":
                await ws.send_json(
                    {
                        "error": "Server-side camera not supported via WebSocket. Send a base64 image."
                    }
                )
                continue
            if data == "ping":
                await ws.send_text("pong")
                continue
            if data.startswith("{"):
                try:
                    msg = json.loads(data)
                except ValueError:
                    msg = None
                if isinstance(msg, dict) and "action" in msg:
                    action = msg.get("action")
                    if action == "subscribe" and hub is not None:
                        streams = msg.get("streams")
                        hub.subscribe(ws, set(streams) if streams else None)
                        await ws.send_json({"subscribed": streams or "all"})
                    elif action == "unsubscribe" and hub is not None:
                        hub.unsubscribe(ws)
                        await ws.send_json({"subscribed": None})
                    elif action == "model":
                        model = msg.get("model") or None
                        await ws.send_json({"model": model or state.models.primary})
                    else:
                        await ws.send_json({"error": f"Unknown action {action!r}"})
                    continue

            # Expect base64-encoded image
            try:
                img, w, h = await decode_base64_image(data)
            except ValueError:
                await ws.send_json(
                    {"error": "Invalid image data. Send base64-encoded image."}
                )
                continue

            try:
                result_data, name, info = await predict_image(state, img, model=model)
            except UnknownModelError as e:
                await ws.send_json({"error": str(e)})
                continue
            except (QueueFullError, ModelLoadError):
                await ws.send_json({"error": "Server busy. Try again later."})
                continue
            except Exception as e:
                logger.error("Inference failed: %s", e)
                await ws.send_json({"error": "Server busy. Try again later."})
                continue

            result = build_result(result_data, name, info, w, h, "websocket")
            await ws.send_json(result.model_dump())

    except WebSocketDisconnect:
        pass
    finally:
        if hub is not None:
            hub.unsubscribe(ws)
        ACTIVE_CONNECTIONS.dec()
