"""Rules engine: conditions over detections, zones and time -> actions.

A rules file (YAML)::

    zones:
      door: [[0.0, 0.0], [0.3, 0.0], [0.3, 1.0], [0.0, 1.0]]   # polygon, 0-1 coords
      desk: {x: 0.5, y: 0.5, w: 0.5, h: 0.5}                   # or a rectangle

    rules:
      - name: person-at-door
        when:
          class: person            # or a list: [person, dog]
          zone: door               # object centre inside the zone
          min_confidence: 0.5
          count: ">= 1"            # >, >=, <, <=, ==, != N   (default ">= 1")
          for: 10s                 # condition held this long (default 0)
          time: {after: "18:00", before: "06:00", days: [mon, tue, wed, thu, fri]}
        debounce: 2s               # ignore flickers shorter than this
        cooldown: 5m               # min time between firings
        repeat: false              # true: fire every cooldown while active
        actions:
          - webhook: {url: "https://example.com/hook"}
          - slack: {webhook_url: "https://hooks.slack.com/...", text: "{count} x {labels} at {zone}"}
          - mqtt: {host: localhost, topic: openeye/alerts}
          - shell: {command: "say person at door"}   # needs --allow-shell
          - log: {}

Objects are the usual detection dicts (``label``, ``confidence``, ``bbox``
with normalised ``x, y, w, h``). Objects that already carry a ``zone`` or
``zones`` field (from a tracker) match those zone names too.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

_DUR_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|m|min|h|hr|d)?\s*$", re.I)
_DUR_UNITS = {
    None: 1.0, "ms": 0.001, "s": 1.0, "sec": 1.0, "m": 60.0, "min": 60.0,
    "h": 3600.0, "hr": 3600.0, "d": 86400.0,
}  # fmt: skip
_CMP_RE = re.compile(r"^\s*(>=|<=|==|!=|>|<|=)?\s*(\d+)\s*$")
_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ACTION_TYPES = ("webhook", "slack", "mqtt", "shell", "log")


class RulesError(ValueError):
    """Invalid rules file."""


def parse_duration(value: Any) -> float:
    """``"10s"``, ``"5m"``, ``"500ms"``, ``"1h"`` or a number of seconds."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    m = _DUR_RE.match(str(value))
    if not m:
        raise RulesError(f"Bad duration: {value!r} (use e.g. 10s, 5m, 1h)")
    unit = m.group(2).lower() if m.group(2) else None
    return float(m.group(1)) * _DUR_UNITS[unit]


def parse_count(value: Any) -> tuple[str, int]:
    if value is None:
        return ">=", 1
    if isinstance(value, bool):
        raise RulesError(f"Bad count: {value!r}")
    if isinstance(value, int):
        return ">=", value
    m = _CMP_RE.match(str(value))
    if not m:
        raise RulesError(f"Bad count: {value!r} (use e.g. '>= 2', '> 5', '== 0')")
    op = m.group(1) or ">="
    return ("==" if op == "=" else op), int(m.group(2))


def _compare(n: int, op: str, k: int) -> bool:
    return {
        ">": n > k, ">=": n >= k, "<": n < k, "<=": n <= k, "==": n == k, "!=": n != k
    }[op]  # fmt: skip


def _hhmm(s: str) -> int:
    h, _, m = str(s).partition(":")
    return int(h) * 60 + int(m or 0)


# ── zones ─────────────────────────────────────────────────────────────


def _parse_zone(name: str, spec: Any) -> list[tuple[float, float]]:
    if isinstance(spec, dict):
        try:
            x, y, w, h = (float(spec[k]) for k in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError) as e:
            raise RulesError(f"Zone {name!r}: rectangle needs x, y, w, h") from e
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if isinstance(spec, list) and len(spec) >= 3:
        try:
            return [(float(p[0]), float(p[1])) for p in spec]
        except (TypeError, ValueError, IndexError) as e:
            raise RulesError(f"Zone {name!r}: polygon points must be [x, y]") from e
    raise RulesError(f"Zone {name!r}: give a polygon (>=3 points) or {{x,y,w,h}}")


def point_in_polygon(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (
            (yj - yi) or 1e-12
        ) + xi:
            inside = not inside
        j = i
    return inside


def _center(obj: dict) -> tuple[float, float]:
    b = obj.get("bbox") or {}
    if "x1" in b:  # tolerate x1/y1/x2/y2 boxes
        return (b["x1"] + b["x2"]) / 2, (b["y1"] + b["y2"]) / 2
    return b.get("x", 0.0) + b.get("w", 0.0) / 2, b.get("y", 0.0) + b.get("h", 0.0) / 2


# ── rules ─────────────────────────────────────────────────────────────


@dataclass
class Rule:
    name: str
    classes: set[str] | None
    zone: str | None
    min_confidence: float
    count_op: str
    count_n: int
    hold_s: float
    debounce_s: float
    cooldown_s: float
    repeat: bool
    time_after: int | None
    time_before: int | None
    days: set[int] | None
    actions: list[dict]
    # runtime state
    active_since: float | None = None
    last_true: float | None = None
    last_fired: float | None = None
    fired_this_episode: bool = False

    def reset(self) -> None:
        self.active_since = self.last_true = self.last_fired = None
        self.fired_this_episode = False


@dataclass
class Firing:
    rule: str
    ts: float
    count: int
    labels: list[str]
    zone: str | None
    objects: list[dict]
    message: str
    actions: list[dict] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)

    def context(self) -> dict:
        iso = datetime.fromtimestamp(self.ts, tz=timezone.utc).isoformat()
        return {
            "rule": self.rule,
            "ts": iso,
            "timestamp": self.ts,
            "count": self.count,
            "labels": ", ".join(self.labels) or "nothing",
            "zone": self.zone or "frame",
            "message": self.message,
        }

    def to_dict(self) -> dict:
        d = self.context()
        d["objects"] = self.objects
        if self.results:
            d["results"] = self.results
        return d


def _build_rule(i: int, spec: dict, zones: dict) -> Rule:
    if not isinstance(spec, dict):
        raise RulesError(f"Rule #{i + 1} must be a mapping")
    name = str(spec.get("name") or f"rule-{i + 1}")
    when = spec.get("when") or {}
    if not isinstance(when, dict):
        raise RulesError(f"Rule {name!r}: 'when' must be a mapping")
    cls = when.get("class", when.get("label"))
    classes = None
    if cls not in (None, "*", "any"):
        classes = {str(c).lower() for c in (cls if isinstance(cls, list) else [cls])}
    zone = when.get("zone")
    if zone is not None:
        zone = str(zone)
    op, n = parse_count(when.get("count"))
    t = when.get("time") or {}
    days = None
    if t.get("days"):
        try:
            days = {_DAYS.index(str(d).lower()[:3]) for d in t["days"]}
        except ValueError as e:
            raise RulesError(f"Rule {name!r}: days are mon..sun") from e
    actions = spec.get("actions") or []
    if not isinstance(actions, list) or not actions:
        raise RulesError(f"Rule {name!r}: needs a non-empty 'actions' list")
    norm_actions = []
    for a in actions:
        if isinstance(a, str):
            a = {a: {}}
        if not isinstance(a, dict) or len(a) != 1:
            raise RulesError(f"Rule {name!r}: each action is {{type: {{...}}}}")
        ((atype, cfg),) = a.items()
        if atype not in ACTION_TYPES:
            raise RulesError(
                f"Rule {name!r}: unknown action {atype!r} ({', '.join(ACTION_TYPES)})"
            )
        if isinstance(cfg, str):  # shorthand: `- webhook: https://...`
            key = {"webhook": "url", "shell": "command", "mqtt": "topic"}.get(
                atype, "text"
            )
            cfg = {key: cfg}
        elif cfg is not None and not isinstance(cfg, dict):
            raise RulesError(f"Rule {name!r}: {atype} options must be a mapping")
        action = {"type": atype, **(cfg or {})}
        from openeye_ai.rules.actions import validate_action

        try:
            validate_action(action)
        except RulesError as e:
            raise RulesError(f"Rule {name!r}: {e}") from e
        norm_actions.append(action)
    return Rule(
        name=name,
        classes=classes,
        zone=zone,
        min_confidence=float(when.get("min_confidence", 0.0)),
        count_op=op,
        count_n=n,
        hold_s=parse_duration(when.get("for")),
        debounce_s=parse_duration(spec.get("debounce")),
        cooldown_s=parse_duration(spec.get("cooldown", 0)),
        repeat=bool(spec.get("repeat", False)),
        time_after=_hhmm(t["after"]) if t.get("after") else None,
        time_before=_hhmm(t["before"]) if t.get("before") else None,
        days=days,
        actions=norm_actions,
    )


class RulesEngine:
    """Stateful evaluator: feed it frames, it returns rule firings."""

    def __init__(self, config: dict, *, local_time: bool = True) -> None:
        if not isinstance(config, dict):
            raise RulesError("Rules file must be a mapping with a 'rules' list")
        raw_zones = config.get("zones") or {}
        self.zones = {str(k): _parse_zone(str(k), v) for k, v in raw_zones.items()}
        specs = config.get("rules")
        if not isinstance(specs, list) or not specs:
            raise RulesError("Rules file needs a non-empty 'rules' list")
        self.rules = [_build_rule(i, s, self.zones) for i, s in enumerate(specs)]
        self.local_time = local_time

    @classmethod
    def from_file(cls, path: str | Path, **kw: Any) -> "RulesEngine":
        try:
            data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise RulesError(f"{path}: invalid YAML: {e}") from e
        return cls(data, **kw)

    @property
    def has_shell_actions(self) -> bool:
        return any(a["type"] == "shell" for r in self.rules for a in r.actions)

    def reset(self) -> None:
        for r in self.rules:
            r.reset()

    def _in_zone(self, obj: dict, zone: str) -> bool:
        tagged = obj.get("zones") or ([obj["zone"]] if obj.get("zone") else [])
        if zone in tagged:
            return True
        poly = self.zones.get(zone)
        if poly is None:
            return False
        return point_in_polygon(*_center(obj), poly)

    def _time_ok(self, rule: Rule, ts: float) -> bool:
        if rule.time_after is None and rule.time_before is None and rule.days is None:
            return True
        dt = (
            datetime.fromtimestamp(ts)
            if self.local_time
            else datetime.fromtimestamp(ts, tz=timezone.utc)
        )
        if rule.days is not None and dt.weekday() not in rule.days:
            return False
        minute = dt.hour * 60 + dt.minute
        a, b = rule.time_after, rule.time_before
        if a is not None and b is not None:
            return a <= minute < b if a <= b else (minute >= a or minute < b)
        if a is not None:
            return minute >= a
        if b is not None:
            return minute < b
        return True

    def matching(self, rule: Rule, objects: list[dict]) -> list[dict]:
        out = []
        for o in objects:
            label = str(o.get("label", "")).lower()
            if rule.classes is not None and label not in rule.classes:
                continue
            if float(o.get("confidence", 1.0)) < rule.min_confidence:
                continue
            if rule.zone is not None and not self._in_zone(o, rule.zone):
                continue
            out.append(o)
        return out

    def evaluate(self, objects: list[dict], ts: float) -> list[Firing]:
        """Evaluate all rules on one frame at time ``ts`` (epoch seconds)."""
        firings: list[Firing] = []
        for rule in self.rules:
            matched = self.matching(rule, objects)
            cond = self._time_ok(rule, ts) and _compare(
                len(matched), rule.count_op, rule.count_n
            )
            if cond:
                if rule.active_since is None:
                    rule.active_since = ts
                rule.last_true = ts
            else:
                # Debounce: a brief false spell doesn't end the episode.
                if rule.last_true is None or ts - rule.last_true >= rule.debounce_s:
                    rule.active_since = None
                    rule.fired_this_episode = False
                continue

            if ts - rule.active_since < rule.hold_s:
                continue
            if rule.fired_this_episode and not rule.repeat:
                continue
            if rule.last_fired is not None and ts - rule.last_fired < rule.cooldown_s:
                continue

            rule.last_fired = ts
            rule.fired_this_episode = True
            labels = sorted({str(o.get("label", "")) for o in matched})
            held = ts - rule.active_since
            msg = (
                f"{rule.name}: {len(matched)} x {', '.join(labels) or 'objects'}"
                + (f" in {rule.zone}" if rule.zone else "")
                + (f" for {held:.0f}s" if rule.hold_s else "")
            )
            firings.append(
                Firing(
                    rule=rule.name,
                    ts=ts,
                    count=len(matched),
                    labels=labels,
                    zone=rule.zone,
                    objects=matched,
                    message=msg,
                    actions=rule.actions,
                )
            )
        return firings


# ── event files ───────────────────────────────────────────────────────


def _event_ts(ev: dict, fallback: float) -> float:
    for key in ("ts", "timestamp", "time", "t"):
        v = ev.get(key)
        if v is None:
            continue
        if isinstance(v, (int, float)):
            return float(v)
        try:
            dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    return fallback


def load_events(path: str | Path) -> list[tuple[float, list[dict]]]:
    """Read a JSONL file of frames: ``{"ts": ..., "objects": [...]}`` per line.

    ``ts`` may be epoch seconds or ISO-8601 (``timestamp`` works too, so
    ``openeye run --json`` / watch output can be replayed). Lines without a
    time are spaced 1s apart.
    """
    events = []
    last = 0.0
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as e:
            raise RulesError(f"{path}:{n}: invalid JSON: {e}") from e
        ts = _event_ts(ev, last + 1.0)
        last = ts
        events.append((ts, ev.get("objects") or ev.get("detections") or []))
    return events
