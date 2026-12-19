"""Tests for `openeye fleet rollout` / `rollout-status`."""

from __future__ import annotations

from openeye_ai.cli import app

from .conftest import make_deployment


def _dep(**kw):
    return make_deployment(
        rollout_stages=[{"percentage": p} for p in (10, 25, 50, 75, 100)],
        rollback_version="1.0",
        **kw,
    )


def test_rollout_builds_policy(fleet_runner, mock_request):
    mock = mock_request(_dep())
    r = fleet_runner.invoke(
        app,
        [
            "fleet", "rollout", "yolov8", "--version", "2.0", "--canary", "10",
            "--step", "25", "--interval", "30m", "--group", "grp-1",
            "--gate", "latency_ms<=80", "--gate", "fps>=10",
            "--max-regression", "fps=20%", "--baseline", "fps=30",
            "--no-auto-rollback",
        ],
    )  # fmt: skip
    assert r.exit_code == 0, r.output
    method, path, payload = mock.call_args[0]
    assert (method, path) == ("POST", "/deployments/rollout")
    p = payload["policy"]
    assert p["canary_percent"] == 10 and p["step_percent"] == 25
    assert p["interval_seconds"] == 1800 and p["auto_rollback"] is False
    assert p["metric_gates"] == {
        "latency_ms": {"max": 80.0},
        "fps": {"min": 10.0, "max_regression": 0.2, "higher_is_better": True},
    }
    assert p["baseline_metrics"] == {"fps": 30.0}
    assert payload["target_group_id"] == "grp-1"
    assert "10% -> 25% -> 50% -> 75% -> 100%" in r.output


def test_rollout_requires_targets(fleet_runner, mock_request):
    mock_request(_dep())
    r = fleet_runner.invoke(app, ["fleet", "rollout", "yolov8", "--version", "2"])
    assert r.exit_code == 1 and "--group" in r.output


def test_rollout_bad_gate(fleet_runner, mock_request):
    mock_request(_dep())
    r = fleet_runner.invoke(
        app, ["fleet", "rollout", "m", "-v", "2", "-d", "a,b", "--gate", "latency 80"]
    )
    assert r.exit_code == 1


def test_rollout_watch_exits_2_on_rollback(fleet_runner, mock_request, monkeypatch):
    mock = mock_request(_dep())
    responses = iter(
        [
            _dep(),
            {
                "action": "waiting",
                "current_stage": 0,
                "reason": "soaking",
                "health": {},
            },
            {
                "action": "rolled_back",
                "current_stage": 0,
                "reason": "CPU",
                "health": {},
            },
        ]
    )
    mock.side_effect = lambda *a, **k: next(responses)
    monkeypatch.setattr("time.sleep", lambda s: None)
    r = fleet_runner.invoke(
        app, ["fleet", "rollout", "m", "-v", "2", "-d", "a", "--watch", "--poll", "1s"]
    )
    assert r.exit_code == 2 and "rolled_back" in r.output


def test_rollout_status(fleet_runner, mock_request):
    mock = mock_request()
    responses = iter(
        [
            {
                "action": "advanced",
                "current_stage": 1,
                "reason": "stage 2/5",
                "health": {},
            },
            _dep(
                rollout_policy={
                    "history": [
                        {
                            "at": "2026-01-01T00:00:00",
                            "action": "started",
                            "stage": 0,
                            "reason": "canary 10%",
                        }
                    ]
                }
            ),
        ]
    )
    mock.side_effect = lambda *a, **k: next(responses)
    r = fleet_runner.invoke(app, ["fleet", "rollout-status", "dep-001"])
    assert r.exit_code == 0 and "advanced" in r.output and "canary 10%" in r.output
