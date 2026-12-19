"""Canary OTA model rollouts with health/metric gating and automatic rollback.

A rollout is a regular deployment (``deployments`` row) whose stages are
generated from ``canary_percent`` / ``step_percent`` and whose policy lives in
``deployments.rollout_policy`` (jsonb). :meth:`RolloutService.evaluate` is the
state machine; it runs from the background sweeper (``fleet.rollout_sweeper``),
``POST /deployments/{id}/rollout/evaluate`` and ``openeye fleet rollout
--watch``:

1. **sync** — deploy-command outcomes are copied to
   ``deployment_device_status`` (completed / failed + error).
2. **gate** — over the devices updated so far: deploy failure rate, share of
   updated devices offline/in error, CPU / memory increase versus devices not
   yet updated, and metric gates on values devices report in their deploy
   command result (``result["metrics"]``).
3. **act** — a failed gate rolls the updated devices back to the previous
   model version (``rollback_model`` commands; pending deploys are
   cancelled) and raises a fleet alert. Otherwise, once the stage's devices
   have reported and ``interval_seconds`` have passed, the next stage starts;
   after the last stage the deployment completes.

Stage percentages are cumulative: ``canary 10, step 25`` -> 10, 25, 50, 75, 100.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..db import Database
from ..models import (
    AlertSeverity,
    AlertType,
    CommandStatus,
    CommandType,
    DeploymentCreateRequest,
    DeploymentStatus,
    DeploymentStrategy,
    RolloutCreateRequest,
    RolloutPolicy,
    RolloutStage,
)
from .deployment_service import DeploymentService

logger = logging.getLogger(__name__)

_HISTORY_LIMIT = 50
_BAD_DEVICE_STATES = {"offline", "error"}


def build_stages(canary: float, step: float, interval: int) -> List[RolloutStage]:
    """``canary`` %, then every multiple of ``step`` above it, then 100%."""
    pcts = [min(canary, 100.0)]
    nxt = (math.floor(canary / step) + 1) * step
    while nxt < 100:
        pcts.append(float(nxt))
        nxt += step
    if pcts[-1] < 100:
        pcts.append(100.0)
    stages = []
    for i, p in enumerate(pcts):
        name = "canary" if i == 0 else ("full" if p >= 100 else f"rollout-{p:g}")
        # Soak time is enforced by the rollout evaluator (which has an
        # injectable clock); min_wait 0 keeps manual `advance` as an override.
        stages.append(RolloutStage(name=name, percentage=p, min_wait_seconds=0))
    return stages


def _parse_ts(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _mean(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


class RolloutService:
    def __init__(self, db: Database):
        self.db = db
        self.deployments = DeploymentService(db)

    # ── create ─────────────────────────────────────────────────────

    def create(
        self, user_id: str, req: RolloutCreateRequest, now: Optional[datetime] = None
    ) -> Dict[str, Any]:
        p = req.policy
        stages = build_stages(p.canary_percent, p.step_percent, p.interval_seconds)
        dep = self.deployments.create(
            user_id,
            DeploymentCreateRequest(
                name=req.name or f"{req.model_id}-{req.model_version}-rollout",
                model_id=req.model_id,
                model_version=req.model_version,
                model_url=req.model_url,
                model_checksum=req.model_checksum,
                strategy=DeploymentStrategy.CANARY,
                rollout_stages=stages,
                target_device_ids=req.target_device_ids,
                target_group_id=req.target_group_id,
                bandwidth_limit_mbps=req.bandwidth_limit_mbps,
            ),
        )
        state = {**p.model_dump(), "history": [], "stage_started_at": None}
        dep = self._save_state(dep, state)
        if req.start:
            self.evaluate(user_id, dep["id"], now=now)
            dep = self.deployments.get_deployment(user_id, dep["id"])
        return dep

    # ── state helpers ──────────────────────────────────────────────

    def _save_state(
        self, dep: Dict[str, Any], state: Dict[str, Any], extra: Optional[dict] = None
    ) -> Dict[str, Any]:
        updates = {"rollout_policy": state, **(extra or {})}
        res = self.db.table("deployments").update(updates).eq("id", dep["id"]).execute()
        return res.data[0] if res.data else {**dep, **updates}

    @staticmethod
    def _record(
        state: Dict[str, Any], now: datetime, action: str, stage: int, reason: str
    ) -> None:
        hist = state.setdefault("history", [])
        hist.append(
            {"at": now.isoformat(), "action": action, "stage": stage, "reason": reason}
        )
        del hist[:-_HISTORY_LIMIT]

    def _deploy_commands(self, dep: Dict[str, Any], device_ids: List[str]) -> dict:
        """Latest deploy command per device for this deployment."""
        if not device_ids:
            return {}
        rows = (
            self.db.table("device_commands")
            .select("*")
            .in_("device_id", device_ids)
            .eq("command_type", CommandType.DEPLOY_MODEL.value)
            .order("issued_at")
            .execute()
            .data
            or []
        )
        latest: dict = {}
        for r in rows:
            if (r.get("payload") or {}).get("deployment_id") == dep["id"]:
                latest[r["device_id"]] = r
        return latest

    @staticmethod
    def _outcome(cmd: Optional[dict]) -> str:
        if cmd is None:
            return "pending"
        status = cmd.get("status")
        result = cmd.get("result") or {}
        if status == CommandStatus.FAILED.value:
            return "failed"
        if status == CommandStatus.COMPLETED.value:
            if (
                result.get("error")
                or result.get("success") is False
                or result.get("status") == "failed"
            ):
                return "failed"
            return "completed"
        return "pending"

    # ── health ─────────────────────────────────────────────────────

    def health(
        self,
        dep: Dict[str, Any],
        policy: RolloutPolicy,
        targets: List[str],
        statuses: List[Dict[str, Any]],
        commands: dict,
    ) -> Dict[str, Any]:
        started = [s["device_id"] for s in statuses if s.get("status") != "pending"]
        outcomes = {d: self._outcome(commands.get(d)) for d in started}
        completed = [d for d, o in outcomes.items() if o == "completed"]
        failed = [d for d, o in outcomes.items() if o == "failed"]
        finished = len(completed) + len(failed)

        devices = {}
        if targets:
            rows = (
                self.db.table("devices")
                .select("id, status")
                .in_("id", targets)
                .execute()
                .data
                or []
            )
            devices = {r["id"]: r for r in rows}
        bad = [
            d
            for d in completed
            if devices.get(d, {}).get("status") in _BAD_DEVICE_STATES
        ]

        control = [d for d in targets if d not in set(started)]
        usage = self._latest_usage(completed + control)
        upd_cpu = _mean([usage[d]["cpu_percent"] for d in completed if d in usage])
        ctl_cpu = _mean([usage[d]["cpu_percent"] for d in control if d in usage])
        upd_mem = _mean([usage[d]["memory_percent"] for d in completed if d in usage])
        ctl_mem = _mean([usage[d]["memory_percent"] for d in control if d in usage])

        metrics: Dict[str, List[float]] = {}
        for d in completed:
            for k, v in (
                (commands[d].get("result") or {}).get("metrics") or {}
            ).items():
                if isinstance(v, (int, float)):
                    metrics.setdefault(k, []).append(float(v))
        metric_means = {k: _mean(v) for k, v in metrics.items()}

        h: Dict[str, Any] = {
            "targets": len(targets),
            "started": len(started),
            "completed": len(completed),
            "failed": len(failed),
            "finished": finished,
            "failure_rate": len(failed) / finished if finished else 0.0,
            "offline_rate": len(bad) / len(completed) if completed else 0.0,
            "cpu_updated": upd_cpu,
            "cpu_control": ctl_cpu,
            "memory_updated": upd_mem,
            "memory_control": ctl_mem,
            "metrics": metric_means,
            "outcomes": outcomes,
        }

        violations: List[str] = []
        if finished and h["failure_rate"] > policy.max_failure_rate:
            violations.append(
                f"deploy failure rate {h['failure_rate']:.0%} > {policy.max_failure_rate:.0%}"
            )
        if completed and h["offline_rate"] > policy.max_offline_rate:
            violations.append(
                f"{len(bad)}/{len(completed)} updated devices offline/error "
                f"(> {policy.max_offline_rate:.0%})"
            )
        if (
            policy.max_cpu_increase is not None
            and upd_cpu is not None
            and ctl_cpu is not None
            and upd_cpu - ctl_cpu > policy.max_cpu_increase
        ):
            violations.append(
                f"CPU {upd_cpu:.0f}% vs {ctl_cpu:.0f}% on old version "
                f"(+{upd_cpu - ctl_cpu:.0f} > {policy.max_cpu_increase:g})"
            )
        if (
            policy.max_memory_increase is not None
            and upd_mem is not None
            and ctl_mem is not None
            and upd_mem - ctl_mem > policy.max_memory_increase
        ):
            violations.append(
                f"memory {upd_mem:.0f}% vs {ctl_mem:.0f}% on old version "
                f"(+{upd_mem - ctl_mem:.0f} > {policy.max_memory_increase:g})"
            )
        for name, gate in policy.metric_gates.items():
            v = metric_means.get(name)
            if v is None:
                continue
            if gate.max is not None and v > gate.max:
                violations.append(f"{name} {v:.4g} > max {gate.max:g}")
            if gate.min is not None and v < gate.min:
                violations.append(f"{name} {v:.4g} < min {gate.min:g}")
            base = policy.baseline_metrics.get(name)
            if gate.max_regression is not None and base:
                worse = (
                    (base - v) / base if gate.higher_is_better else (v - base) / base
                )
                if worse > gate.max_regression:
                    violations.append(
                        f"{name} {v:.4g} regressed {worse:.0%} vs baseline {base:g} "
                        f"(> {gate.max_regression:.0%})"
                    )
        h["violations"] = violations
        return h

    def _latest_usage(self, device_ids: List[str]) -> Dict[str, dict]:
        if not device_ids:
            return {}
        rows = (
            self.db.table("heartbeats")
            .select("device_id, resource_usage, created_at")
            .in_("device_id", device_ids)
            .order("created_at", desc=True)
            .limit(len(device_ids) * 5)
            .execute()
            .data
            or []
        )
        out: Dict[str, dict] = {}
        for r in rows:
            if r["device_id"] not in out:
                ru = r.get("resource_usage") or {}
                out[r["device_id"]] = {
                    "cpu_percent": float(ru.get("cpu_percent", 0) or 0),
                    "memory_percent": float(ru.get("memory_percent", 0) or 0),
                }
        return out

    # ── state machine ──────────────────────────────────────────────

    def evaluate(
        self, user_id: str, deployment_id: str, now: Optional[datetime] = None
    ) -> Dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        dep = self.deployments.get_deployment(user_id, deployment_id)
        state = dict(dep.get("rollout_policy") or {})
        if not state:
            raise ValueError("Deployment is not a gated rollout")
        policy = RolloutPolicy.model_validate(
            {k: v for k, v in state.items() if k in RolloutPolicy.model_fields}
        )
        status = dep["status"]
        stage = int(dep.get("current_stage") or 0)
        stages = dep.get("rollout_stages") or []

        def result(action: str, reason: str = "", health: Optional[dict] = None):
            return {
                "deployment_id": deployment_id,
                "action": action,
                "status": dep["status"],
                "current_stage": int(dep.get("current_stage") or 0),
                "reason": reason,
                "health": {k: v for k, v in (health or {}).items() if k != "outcomes"},
            }

        if status not in (
            DeploymentStatus.PENDING.value,
            DeploymentStatus.IN_PROGRESS.value,
        ):
            return result("noop", f"deployment is {status}")

        if status == DeploymentStatus.PENDING.value:
            dep = self.deployments.advance_stage(user_id, deployment_id)
            state["stage_started_at"] = now.isoformat()
            self._record(
                state, now, "started", 0, f"canary {stages[0]['percentage']:g}%"
            )
            dep = self._save_state(dep, state)
            return result("started", f"canary {stages[0]['percentage']:g}%")

        targets = self.deployments._resolve_target_devices(
            user_id, dep.get("target_device_ids") or [], dep.get("target_group_id")
        )
        statuses = self.deployments.get_device_statuses(user_id, deployment_id)
        started_ids = [s["device_id"] for s in statuses if s.get("status") != "pending"]
        commands = self._deploy_commands(dep, started_ids)
        h = self.health(dep, policy, targets, statuses, commands)
        self._sync_statuses(deployment_id, statuses, h["outcomes"], commands, now)

        if h["violations"]:
            reason = "; ".join(h["violations"])
            if policy.auto_rollback:
                dep = self._rollback(user_id, dep, state, h, reason, now)
                return result("rolled_back", reason, h)
            dep = self.deployments.pause(user_id, deployment_id)
            self._record(state, now, "paused", stage, reason)
            dep = self._save_state(dep, state)
            self._alert(
                user_id, dep, f"Rollout paused: {reason}", AlertSeverity.WARNING
            )
            return result("paused", reason, h)

        # Has the current stage settled?
        stage_devices = [
            s["device_id"]
            for s in statuses
            if s.get("status") != "pending" and int(s.get("stage") or 0) == stage
        ]
        stage_finished = sum(
            1 for d in stage_devices if h["outcomes"].get(d) in ("completed", "failed")
        )
        need = math.ceil(len(stage_devices) * policy.min_finished_fraction)
        if stage_finished < need:
            return result(
                "waiting",
                f"{stage_finished}/{len(stage_devices)} stage devices reported",
                h,
            )
        started_at = _parse_ts(state.get("stage_started_at")) or now
        soaked = (now - started_at).total_seconds()
        if soaked < policy.interval_seconds:
            return result(
                "waiting",
                f"soaking {int(soaked)}s/{policy.interval_seconds}s at "
                f"{stages[stage]['percentage']:g}%",
                h,
            )

        if stage + 1 >= len(stages):
            self._record(state, now, "completed", stage, "all stages healthy")
            dep = self._save_state(
                dep,
                state,
                {
                    "status": DeploymentStatus.COMPLETED.value,
                    "completed_at": now.isoformat(),
                },
            )
            return result("completed", "all stages healthy", h)

        dep = self.deployments.advance_stage(user_id, deployment_id)
        new_stage = int(dep.get("current_stage") or stage + 1)
        state["stage_started_at"] = now.isoformat()
        reason = (
            f"stage {new_stage + 1}/{len(stages)}: {stages[new_stage]['percentage']:g}%"
        )
        self._record(state, now, "advanced", new_stage, reason)
        dep = self._save_state(dep, state)
        return result("advanced", reason, h)

    def _sync_statuses(
        self,
        deployment_id: str,
        statuses: List[Dict[str, Any]],
        outcomes: Dict[str, str],
        commands: dict,
        now: datetime,
    ) -> None:
        for s in statuses:
            d = s["device_id"]
            out = outcomes.get(d)
            if out in ("completed", "failed") and s.get("status") != out:
                res = (commands.get(d) or {}).get("result") or {}
                updates: Dict[str, Any] = {
                    "status": out,
                    "completed_at": now.isoformat(),
                }
                if out == "completed":
                    updates["progress"] = 100
                else:
                    updates["error_message"] = str(res.get("error") or "deploy failed")[
                        :500
                    ]
                self.db.table("deployment_device_status").update(updates).eq(
                    "deployment_id", deployment_id
                ).eq("device_id", d).execute()
                s.update(updates)

    def _rollback(
        self,
        user_id: str,
        dep: Dict[str, Any],
        state: Dict[str, Any],
        h: Dict[str, Any],
        reason: str,
        now: datetime,
    ) -> Dict[str, Any]:
        stage = int(dep.get("current_stage") or 0)
        rollback_version = dep.get("rollback_version")
        touched = list(h["outcomes"].keys())

        # Cancel deploys that haven't run yet.
        for d, cmd in self._deploy_commands(dep, touched).items():
            if cmd.get("status") in (
                CommandStatus.PENDING.value,
                CommandStatus.ACKED.value,
                CommandStatus.IN_PROGRESS.value,
            ):
                self.db.table("device_commands").update(
                    {
                        "status": CommandStatus.FAILED.value,
                        "completed_at": now.isoformat(),
                        "result": {"error": "cancelled: rollout rolled back"},
                    }
                ).eq("id", cmd["id"]).execute()

        if rollback_version:
            for d in touched:
                self.db.table("device_commands").insert(
                    {
                        "device_id": d,
                        "user_id": user_id,
                        "command_type": CommandType.ROLLBACK_MODEL.value,
                        "payload": {
                            "model_version": rollback_version,
                            "model_id": dep.get("model_id"),
                            "deployment_id": dep["id"],
                            "reason": reason,
                        },
                        "status": CommandStatus.PENDING.value,
                    }
                ).execute()
                self.db.table("deployment_device_status").update(
                    {"status": "rolled_back"}
                ).eq("deployment_id", dep["id"]).eq("device_id", d).execute()
            new_status = DeploymentStatus.ROLLING_BACK.value
            msg = f"Rolled back to {rollback_version}: {reason}"
        else:
            new_status = DeploymentStatus.FAILED.value
            msg = f"Rollout failed (no previous version to roll back to): {reason}"

        self._record(state, now, "rolled_back", stage, reason)
        dep = self._save_state(
            dep, state, {"status": new_status, "completed_at": now.isoformat()}
        )
        self._alert(user_id, dep, msg, AlertSeverity.ERROR)
        logger.warning("Rollout %s: %s", dep["id"], msg)
        return dep

    def _alert(self, user_id: str, dep: Dict[str, Any], msg: str, severity) -> None:
        try:
            from .alert_service import AlertService

            AlertService(self.db).create_alert(
                user_id,
                AlertType.DEPLOYMENT_FAILED.value,
                severity.value,
                f"Rollout {dep.get('name', dep['id'])}",
                msg,
                deployment_id=dep["id"],
            )
        except Exception:
            logger.exception("Failed to raise rollout alert")

    # ── sweeper ────────────────────────────────────────────────────

    def sweep(self, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        """Evaluate every active gated rollout (all users)."""
        rows = (
            self.db.table("deployments")
            .select("id, user_id, status, rollout_policy")
            # Pending rollouts were created with start=false: leave them alone.
            .eq("status", DeploymentStatus.IN_PROGRESS.value)
            .execute()
            .data
            or []
        )
        out = []
        for r in rows:
            if not r.get("rollout_policy"):
                continue
            try:
                out.append(self.evaluate(r["user_id"], r["id"], now=now))
            except Exception:
                logger.exception("Rollout evaluation failed for %s", r["id"])
        return out
