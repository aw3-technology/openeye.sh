"""Gated canary rollouts: stage plan, gating, auto-rollback, routes."""

from __future__ import annotations

import copy
import itertools
from datetime import datetime, timedelta, timezone

import pytest

from fleet.models import MetricGate, RolloutCreateRequest, RolloutPolicy
from fleet.services.rollout_service import RolloutService, build_stages

# ── in-memory Database double ─────────────────────────────────────────

_ids = itertools.count(1)
_clock = itertools.count(1)


class _Q:
    def __init__(self, db, table):
        self.db, self.table = db, table
        self.op, self.values, self.filters = "select", None, []
        self._order, self._limit = None, None

    def select(self, cols="*", count=None):
        self.op = "select"
        return self

    def insert(self, row):
        self.op, self.values = "insert", row
        return self

    def update(self, values):
        self.op, self.values = "update", values
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, c, v):
        self.filters.append(lambda r: r.get(c) == v)
        return self

    def neq(self, c, v):
        self.filters.append(lambda r: r.get(c) != v)
        return self

    def in_(self, c, vs):
        vs = list(vs)
        self.filters.append(lambda r: r.get(c) in vs)
        return self

    def lt(self, c, v):
        self.filters.append(lambda r: r.get(c) is not None and r.get(c) < v)
        return self

    def order(self, c, desc=False):
        self._order = (c, desc)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])
        if self.op == "insert":
            ts = (T0 + timedelta(milliseconds=next(_clock))).isoformat()
            row = {
                "id": f"{self.table}-{next(_ids)}",
                "created_at": ts,
                "updated_at": ts,
                "issued_at": ts,
                **copy.deepcopy(self.values),
            }
            rows.append(row)
            return _R([copy.deepcopy(row)])
        match = [r for r in rows if all(f(r) for f in self.filters)]
        if self.op == "update":
            for r in match:
                r.update(copy.deepcopy(self.values))
            return _R(copy.deepcopy(match))
        if self.op == "delete":
            for r in match:
                rows.remove(r)
            return _R(match)
        if self._order:
            c, desc = self._order
            match = sorted(match, key=lambda r: str(r.get(c) or ""), reverse=desc)
        if self._limit is not None:
            match = match[: self._limit]
        return _R(copy.deepcopy(match))


class _R:
    def __init__(self, data):
        self.data, self.count = data, len(data)


class MemDB:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}

    def table(self, name):
        return _Q(self, name)

    def rows(self, name, **where):
        return [
            r
            for r in self.tables.get(name, [])
            if all(r.get(k) == v for k, v in where.items())
        ]


USER = "user-1"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _fleet(n=10, version="1.0"):
    db = MemDB()
    ids = []
    for i in range(n):
        db.tables.setdefault("devices", []).append(
            {
                "id": f"dev-{i}",
                "user_id": USER,
                "status": "online",
                "current_model_version": version,
            }
        )
        ids.append(f"dev-{i}")
    return db, ids


def _create(db, ids, **policy):
    req = RolloutCreateRequest(
        model_id="yolov8",
        model_version="2.0",
        target_device_ids=ids,
        policy=RolloutPolicy(**{"interval_seconds": 600, **policy}),
    )
    return RolloutService(db).create(USER, req, now=T0)


def _deploys(db, dep_id):
    return [
        c
        for c in db.rows("device_commands", command_type="deploy_model")
        if c["payload"]["deployment_id"] == dep_id
    ]


def _complete(db, dep_id, *, fail=(), metrics=None):
    for c in _deploys(db, dep_id):
        if c["status"] != "pending":
            continue
        if c["device_id"] in fail:
            c["status"], c["result"] = "failed", {"error": "load error"}
        else:
            c["status"], c["result"] = "completed", {"metrics": metrics or {}}


# ── tests ─────────────────────────────────────────────────────────────


def test_build_stages():
    pct = [s.percentage for s in build_stages(10, 25, 60)]
    assert pct == [10, 25, 50, 75, 100]
    assert [s.percentage for s in build_stages(30, 50, 0)] == [30, 50, 100]
    assert [s.percentage for s in build_stages(100, 25, 0)] == [100]
    assert build_stages(10, 25, 60)[0].name == "canary"


def test_create_starts_canary():
    db, ids = _fleet(10)
    dep = _create(db, ids)
    assert dep["status"] == "in_progress" and dep["current_stage"] == 0
    assert len(_deploys(db, dep["id"])) == 1  # 10% of 10
    assert dep["rollout_policy"]["history"][0]["action"] == "started"
    assert dep["rollback_version"] == "1.0"


def test_waits_for_reports_then_soak_then_advances_to_completion():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=25, step_percent=50)  # 25, 50, 100
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=10))
    assert r["action"] == "waiting" and "reported" in r["reason"]
    _complete(db, dep["id"])
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=20))
    assert r["action"] == "waiting" and "soaking" in r["reason"]
    status = db.rows(
        "deployment_device_status", deployment_id=dep["id"], device_id="dev-0"
    )[0]
    assert status["status"] == "completed"

    t = T0 + timedelta(seconds=700)
    r = svc.evaluate(USER, dep["id"], now=t)
    assert r["action"] == "advanced" and r["current_stage"] == 1
    assert len(_deploys(db, dep["id"])) == 2
    _complete(db, dep["id"])
    r = svc.evaluate(USER, dep["id"], now=t + timedelta(seconds=700))
    assert r["action"] == "advanced" and len(_deploys(db, dep["id"])) == 4
    _complete(db, dep["id"])
    r = svc.evaluate(USER, dep["id"], now=t + timedelta(seconds=1400))
    assert r["action"] == "completed" and r["status"] == "completed"
    assert svc.evaluate(USER, dep["id"])["action"] == "noop"


def test_failed_canary_rolls_back():
    db, ids = _fleet(10)
    svc = RolloutService(db)
    dep = _create(db, ids)
    _complete(db, dep["id"], fail={"dev-0"})
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "rolled_back" and "failure rate" in r["reason"]
    assert r["status"] == "rolling_back"
    rb = db.rows("device_commands", command_type="rollback_model")
    assert [c["device_id"] for c in rb] == ["dev-0"]
    assert rb[0]["payload"]["model_version"] == "1.0"
    assert db.rows("fleet_alerts")[0]["alert_type"] == "deployment_failed"
    # no more stages after rollback
    assert svc.evaluate(USER, dep["id"])["action"] == "noop"


def test_offline_updated_devices_trigger_rollback():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=50)
    _complete(db, dep["id"])
    for d in db.tables["devices"][:2]:
        d["status"] = "offline"
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "rolled_back" and "offline" in r["reason"]


def test_cpu_regression_vs_control_group():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=25, max_cpu_increase=20)
    _complete(db, dep["id"])
    for i, d in enumerate(ids):
        db.tables.setdefault("heartbeats", []).append(
            {
                "device_id": d,
                "created_at": "2026-01-01T00:10:00+00:00",
                "resource_usage": {
                    "cpu_percent": 90 if i == 0 else 30,
                    "memory_percent": 40,
                },
            }
        )
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "rolled_back" and "CPU" in r["reason"]


def test_metric_gates_and_baseline_regression():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(
        db, ids, canary_percent=25,
        metric_gates={"latency_ms": MetricGate(max=100), "fps": MetricGate(max_regression=0.2, higher_is_better=True)},
        baseline_metrics={"fps": 30},
    )  # fmt: skip
    _complete(db, dep["id"], metrics={"latency_ms": 50, "fps": 20})
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert (
        r["action"] == "rolled_back"
        and "fps" in r["reason"]
        and "latency" not in r["reason"]
    )
    assert r["health"]["metrics"] == {"latency_ms": 50.0, "fps": 20.0}


def test_no_auto_rollback_pauses():
    db, ids = _fleet(10)
    svc = RolloutService(db)
    dep = _create(db, ids, auto_rollback=False)
    _complete(db, dep["id"], fail={"dev-0"})
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "paused" and r["status"] == "paused"
    assert db.rows("device_commands", command_type="rollback_model") == []


def test_rollback_without_previous_version_fails_deployment():
    db, ids = _fleet(2, version=None)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=50)
    _complete(db, dep["id"], fail={"dev-0"})
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "rolled_back" and r["status"] == "failed"


def test_rollback_cancels_pending_deploys():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=50)  # 2 devices
    cmds = _deploys(db, dep["id"])
    cmds[0]["status"], cmds[0]["result"] = "failed", {"error": "boom"}
    r = svc.evaluate(USER, dep["id"], now=T0 + timedelta(seconds=5))
    assert r["action"] == "rolled_back"
    assert cmds[1]["status"] == "failed" and "cancelled" in cmds[1]["result"]["error"]


def test_sweep_evaluates_in_progress_rollouts_only():
    db, ids = _fleet(4)
    svc = RolloutService(db)
    dep = _create(db, ids, canary_percent=25)
    plain = {
        "id": "dep-plain",
        "user_id": USER,
        "status": "in_progress",
        "rollout_policy": None,
    }
    db.tables["deployments"].append(plain)
    results = svc.sweep(now=T0 + timedelta(seconds=1))
    assert [r["deployment_id"] for r in results] == [dep["id"]]


def test_evaluate_rejects_plain_deployment():
    db, _ = _fleet(1)
    db.tables["deployments"] = [{"id": "d", "user_id": USER, "status": "in_progress"}]
    with pytest.raises(ValueError):
        RolloutService(db).evaluate(USER, "d")


def test_rollout_routes():
    from fastapi.testclient import TestClient

    from fleet.app import create_fleet_app
    from fleet.deps import get_current_user_id, get_db

    db, ids = _fleet(4)
    app = create_fleet_app(offline_sweep_interval=0, rollout_sweep_interval=0)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: USER
    client = TestClient(app)
    r = client.post(
        "/deployments/rollout",
        json={
            "model_id": "yolov8",
            "model_version": "2.0",
            "target_device_ids": ids,
            "policy": {"canary_percent": 25, "step_percent": 25, "interval_seconds": 0},
        },
    )
    assert r.status_code == 201, r.text
    dep = r.json()
    assert [s["percentage"] for s in dep["rollout_stages"]] == [25, 50, 75, 100]
    assert dep["rollout_policy"]["canary_percent"] == 25
    _complete(db, dep["id"])
    r = client.post(f"/deployments/{dep['id']}/rollout/evaluate")
    assert r.status_code == 200 and r.json()["action"] == "advanced"
    assert client.post("/deployments/nope/rollout/evaluate").status_code == 404
