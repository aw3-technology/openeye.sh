"""Rules engine: conditions, zones, time, debounce/cooldown, actions, CLI."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from openeye_ai.rules.actions import render, run_action
from openeye_ai.rules.engine import (
    RulesEngine,
    RulesError,
    load_events,
    parse_count,
    parse_duration,
    point_in_polygon,
)
from openeye_ai.rules.hook import make_rules_hook
from typer.testing import CliRunner


def P(label="person", x=0.1, y=0.4, conf=0.9, **extra):
    return {
        "label": label,
        "confidence": conf,
        "bbox": {"x": x, "y": y, "w": 0.1, "h": 0.2},
        **extra,
    }


DOOR = {"door": [[0, 0], [0.3, 0], [0.3, 1], [0, 1]]}
LOG = [{"log": {}}]


def eng(when, **rule):
    return RulesEngine(
        {"zones": DOOR, "rules": [{"name": "r", "when": when, "actions": LOG, **rule}]}
    )


def test_parsers():
    assert parse_duration("10s") == 10 and parse_duration("5m") == 300
    assert parse_duration("500ms") == 0.5 and parse_duration(3) == 3
    assert parse_count("> 5") == (">", 5) and parse_count(2) == (">=", 2)
    assert parse_count("=0") == ("==", 0)
    with pytest.raises(RulesError):
        parse_duration("soon")
    assert point_in_polygon(0.1, 0.5, DOOR["door"])
    assert not point_in_polygon(0.5, 0.5, DOOR["door"])


def test_person_in_zone_for_10s_fires_once_per_episode():
    e = eng({"class": "person", "zone": "door", "for": "10s"})
    fired = [t for t in range(0, 30) if e.evaluate([P()], float(t))]
    assert fired == [10]
    # leaves, comes back: new episode fires again after 10s
    assert e.evaluate([], 30.0) == []
    fired = [t for t in range(31, 50) if e.evaluate([P()], float(t))]
    assert fired == [41]


def test_outside_zone_and_class_and_confidence_filters():
    e = eng({"class": ["person", "dog"], "zone": "door", "min_confidence": 0.5})
    assert e.evaluate([P(x=0.8)], 0) == []  # outside zone
    assert e.evaluate([P(label="cat")], 1) == []
    assert e.evaluate([P(conf=0.2)], 2) == []
    f = e.evaluate([P(label="dog")], 3)
    assert f and f[0].labels == ["dog"] and f[0].zone == "door"


def test_tracker_zone_tags_are_honoured():
    e = eng({"zone": "loading-bay"})
    assert e.evaluate([P(x=0.9, zones=["loading-bay"])], 0)


def test_count_threshold_and_repeat_with_cooldown():
    e = eng({"class": "person", "count": "> 2"}, cooldown="10s", repeat=True)
    assert e.evaluate([P(), P()], 0) == []
    fires = [t for t in range(0, 25) if e.evaluate([P(), P(), P()], float(t))]
    assert fires == [0, 10, 20]


def test_debounce_ignores_flicker():
    e = eng({"class": "person", "for": "5s"}, debounce="2s")
    for t in range(0, 4):
        assert e.evaluate([P()], float(t)) == []
    assert e.evaluate([], 4.0) == []  # 1s flicker, within debounce
    assert e.evaluate([P()], 5.0)  # held since t=0 -> fires
    # without debounce the flicker resets the timer
    e2 = eng({"class": "person", "for": "5s"})
    for t in range(0, 4):
        e2.evaluate([P()], float(t))
    e2.evaluate([], 4.0)
    assert e2.evaluate([P()], 5.0) == []


def test_time_window_overnight():
    e = eng({"class": "person", "time": {"after": "22:00", "before": "06:00"}})
    night = datetime(2026, 1, 5, 23, 30).timestamp()
    day = datetime(2026, 1, 5, 12, 0).timestamp()
    assert e.evaluate([P()], day) == []
    assert e.evaluate([P()], night)


def test_days_filter():
    e = eng({"class": "person", "time": {"days": ["sat", "sun"]}})
    monday = datetime(2026, 1, 5, 12, 0).timestamp()
    saturday = datetime(2026, 1, 10, 12, 0).timestamp()
    assert e.evaluate([P()], monday) == []
    assert e.evaluate([P()], saturday)


def test_invalid_rules():
    with pytest.raises(RulesError):
        RulesEngine({"rules": []})
    with pytest.raises(RulesError, match="unknown action"):
        RulesEngine({"rules": [{"when": {}, "actions": [{"email": {}}]}]})
    with pytest.raises(RulesError, match="url"):
        RulesEngine({"rules": [{"when": {}, "actions": [{"webhook": {}}]}]})


def _firing():
    e = eng({"class": "person", "zone": "door"})
    return e.evaluate([P()], 1000.0)[0]


def test_render_template():
    assert (
        render("{count} x {labels} in {zone} {missing}", _firing().context())
        == "1 x person in door {missing}"
    )


def test_webhook_and_slack_actions():
    resp = MagicMock(status_code=200)
    with patch("httpx.request", return_value=resp) as req:
        r = run_action({"type": "webhook", "url": "http://h/x"}, _firing())
    assert r["ok"] and req.call_args.kwargs["json"]["rule"] == "r"
    with patch("httpx.post", return_value=resp) as post:
        r = run_action(
            {"type": "slack", "webhook_url": "http://s", "text": "{labels}!"}, _firing()
        )
    assert r["ok"] and post.call_args.kwargs["json"] == {"text": "person!"}


def test_action_failure_is_reported_not_raised():
    with patch("httpx.request", side_effect=RuntimeError("down")):
        r = run_action({"type": "webhook", "url": "http://h"}, _firing())
    assert not r["ok"] and "down" in r["detail"]


def test_mqtt_action_uses_paho():
    fake_publish = MagicMock()
    paho = MagicMock()
    paho.mqtt.publish = fake_publish
    with patch.dict(
        sys.modules,
        {"paho": paho, "paho.mqtt": paho.mqtt, "paho.mqtt.publish": fake_publish},
    ):
        r = run_action(
            {"type": "mqtt", "topic": "oe/{rule}", "host": "broker"}, _firing()
        )
    assert r["ok"]
    args, kw = fake_publish.single.call_args
    assert args[0] == "oe/r" and kw["hostname"] == "broker"
    assert json.loads(kw["payload"])["count"] == 1


def test_mqtt_without_paho():
    with patch.dict(
        sys.modules, {"paho": None, "paho.mqtt": None, "paho.mqtt.publish": None}
    ):
        r = run_action({"type": "mqtt", "topic": "t"}, _firing())
    assert not r["ok"] and "paho-mqtt" in r["detail"]


def test_shell_action_opt_in(tmp_path):
    out = tmp_path / "out.txt"
    action = {
        "type": "shell",
        "command": [
            sys.executable,
            "-c",
            "import os,sys; open(sys.argv[1],'w').write(os.environ['OPENEYE_LABELS'])",
            str(out),
        ],
    }
    assert not run_action(action, _firing())["ok"]
    assert not out.exists()
    assert run_action(action, _firing(), allow_shell=True)["ok"]
    assert out.read_text() == "person"


def test_hook_runs_actions(tmp_path):
    rules = tmp_path / "r.yaml"
    rules.write_text(
        "rules:\n  - name: any-person\n    when: {class: person}\n    actions: [{webhook: {url: 'http://h'}}]\n"
    )
    with patch("httpx.request", return_value=MagicMock(status_code=204)) as req:
        hook = make_rules_hook(str(rules), on_fire=lambda f: None)
        assert hook([P()], ts=1.0)
        hook.close()
    assert req.called and hook.fired[0].results[0]["ok"]
    assert make_rules_hook(None)([P()]) == []


def test_load_events_formats(tmp_path):
    ev = tmp_path / "e.jsonl"
    ev.write_text(
        '{"ts": 5, "objects": []}\n\n{"timestamp": "2026-01-01T00:00:00Z", "objects": [{"label": "x"}]}\n{"objects": []}\n'
    )
    frames = load_events(ev)
    assert frames[0][0] == 5 and frames[1][1][0]["label"] == "x"
    assert frames[2][0] == frames[1][0] + 1


def test_rules_cli_test_and_validate(tmp_path):
    from openeye_ai.commands.rules_cli import rules_app

    rules = tmp_path / "rules.yaml"
    rules.write_text(
        "zones:\n  door: {x: 0, y: 0, w: 0.3, h: 1}\n"
        "rules:\n  - name: door-person\n    when: {class: person, zone: door, for: 2s}\n"
        "    actions: [{slack: {webhook_url: 'http://s'}}]\n"
    )
    ev = tmp_path / "events.jsonl"
    ev.write_text("\n".join(json.dumps({"ts": t, "objects": [P()]}) for t in range(5)))
    runner = CliRunner()
    r = runner.invoke(rules_app, ["test", str(rules), "--events", str(ev), "--json"])
    assert r.exit_code == 0, r.output
    lines = [json.loads(x) for x in r.output.strip().splitlines()]
    assert len(lines) == 1 and lines[0]["rule"] == "door-person"
    r = runner.invoke(rules_app, ["validate", str(rules)])
    assert r.exit_code == 0 and "door-person" in r.output
    bad = tmp_path / "bad.yaml"
    bad.write_text("rules: nope")
    assert runner.invoke(rules_app, ["validate", str(bad)]).exit_code == 1


def test_split_command_posix_and_windows():
    from openeye_ai.utils.cmdline import split_command

    assert split_command("say 'hi there'", windows=False) == ["say", "hi there"]
    assert split_command(r'C:\tools\notify.exe "a b" c:\x', windows=True) == [
        r"C:\tools\notify.exe",
        "a b",
        r"c:\x",
    ]
    assert split_command(["a", 1]) == ["a", "1"]


def test_shell_action_string_command_runs_without_shell(tmp_path):
    import shlex

    out = tmp_path / "o.txt"
    script = tmp_path / "w.py"
    script.write_text("import sys; open(sys.argv[1], 'w').write(sys.argv[2])")
    if sys.platform == "win32":
        cmd = f'"{sys.executable}" "{script}" "{out}" "{{labels}}"'
    else:
        cmd = (
            " ".join(shlex.quote(str(a)) for a in (sys.executable, script, out))
            + " {labels}"
        )
    assert run_action({"type": "shell", "command": cmd}, _firing(), allow_shell=True)[
        "ok"
    ]
    assert out.read_text() == "person"
