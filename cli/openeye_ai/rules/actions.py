"""Rule actions: webhook POST, Slack incoming webhook, MQTT publish, shell, log.

Text options are templates: ``{rule}``, ``{count}``, ``{labels}``, ``{zone}``,
``{ts}``, ``{message}``. Shell commands only run when the engine was started
with ``allow_shell=True`` (``--allow-shell``); each argument is templated
separately and run without a shell, so detection labels cannot inject
commands. The firing is also passed in ``OPENEYE_*`` environment variables.
"""

from __future__ import annotations

import json
import logging
import os
import string
import subprocess
from typing import Any

from openeye_ai.rules.engine import Firing, RulesError
from openeye_ai.utils.cmdline import split_command
from openeye_ai.utils.redaction import redact_outgoing

logger = logging.getLogger(__name__)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render(template: str, ctx: dict) -> str:
    try:
        return string.Formatter().vformat(str(template), (), _SafeDict(ctx))
    except (ValueError, IndexError):
        return str(template)


def validate_action(action: dict) -> None:
    t = action["type"]
    if t == "webhook" and not action.get("url"):
        raise RulesError("webhook action needs 'url'")
    if t == "slack" and not (
        action.get("webhook_url")
        or action.get("url")
        or os.environ.get("SLACK_WEBHOOK_URL")
    ):
        raise RulesError("slack action needs 'webhook_url' (or SLACK_WEBHOOK_URL)")
    if t == "mqtt" and not action.get("topic"):
        raise RulesError("mqtt action needs 'topic'")
    if t == "shell" and not action.get("command"):
        raise RulesError("shell action needs 'command'")


def mqtt_publish(
    topic: str,
    payload: str | bytes,
    *,
    host: str = "localhost",
    port: int = 1883,
    qos: int = 0,
    retain: bool = False,
    username: str | None = None,
    password: str | None = None,
    client_id: str = "",
    tls: bool = False,
) -> None:
    """Publish one MQTT message (needs ``paho-mqtt``)."""
    try:
        import paho.mqtt.publish as publish
    except ImportError as e:
        raise ImportError(
            "MQTT needs paho-mqtt: pip install 'openeye-sh[mqtt]' or pip install paho-mqtt"
        ) from e
    auth = {"username": username, "password": password} if username else None
    publish.single(
        topic,
        payload=payload,
        qos=qos,
        retain=retain,
        hostname=host,
        port=port,
        client_id=client_id,
        auth=auth,
        tls={} if tls else None,
    )


def run_action(action: dict, firing: Firing, *, allow_shell: bool = False) -> dict:
    """Execute one action. Returns ``{"type", "ok", "detail"}``; never raises."""
    import httpx

    t = action["type"]
    ctx = firing.context()
    timeout = float(action.get("timeout", 10))
    try:
        if t == "log":
            text = render(action.get("text", "{message}"), ctx)
            logger.warning("[rule] %s", text)
            return {"type": t, "ok": True, "detail": text}

        if t == "webhook":
            body = redact_outgoing(firing.to_dict())
            if action.get("body"):
                body = json.loads(render(json.dumps(action["body"]), ctx))
            r = httpx.request(
                action.get("method", "POST").upper(),
                render(action["url"], ctx),
                json=body,
                headers=action.get("headers") or {},
                timeout=timeout,
            )
            r.raise_for_status()
            return {"type": t, "ok": True, "detail": f"HTTP {r.status_code}"}

        if t == "slack":
            url = (
                action.get("webhook_url")
                or action.get("url")
                or os.environ["SLACK_WEBHOOK_URL"]
            )
            text = render(action.get("text", ":eye: {message}"), ctx)
            payload: dict[str, Any] = {"text": text}
            if action.get("channel"):
                payload["channel"] = action["channel"]
            r = httpx.post(url, json=payload, timeout=timeout)
            r.raise_for_status()
            return {"type": t, "ok": True, "detail": f"HTTP {r.status_code}"}

        if t == "mqtt":
            payload_s = (
                render(action["payload"], ctx)
                if action.get("payload")
                else json.dumps(redact_outgoing(firing.to_dict()))
            )
            mqtt_publish(
                render(action["topic"], ctx),
                payload_s,
                host=action.get("host", "localhost"),
                port=int(action.get("port", 1883)),
                qos=int(action.get("qos", 0)),
                retain=bool(action.get("retain", False)),
                username=action.get("username"),
                password=action.get("password") or os.environ.get("MQTT_PASSWORD"),
                tls=bool(action.get("tls", False)),
            )
            return {"type": t, "ok": True, "detail": f"published {action['topic']}"}

        if t == "shell":
            if not allow_shell:
                return {
                    "type": t,
                    "ok": False,
                    "detail": "shell actions are disabled (pass --allow-shell)",
                }
            cmd = action["command"]
            argv = split_command(cmd if isinstance(cmd, list) else str(cmd))
            argv = [render(a, ctx) for a in argv]
            env = {
                **os.environ,
                "OPENEYE_RULE": firing.rule,
                "OPENEYE_COUNT": str(firing.count),
                "OPENEYE_LABELS": ctx["labels"],
                "OPENEYE_ZONE": ctx["zone"],
                "OPENEYE_TS": ctx["ts"],
                "OPENEYE_EVENT": json.dumps(firing.to_dict()),
            }
            proc = subprocess.run(
                argv, env=env, capture_output=True, text=True, timeout=timeout
            )
            return {
                "type": t,
                "ok": proc.returncode == 0,
                "detail": f"exit {proc.returncode}",
            }

        return {"type": t, "ok": False, "detail": "unknown action"}
    except Exception as e:
        logger.warning("Rule action %s failed: %s", t, e)
        return {"type": t, "ok": False, "detail": str(e)}
