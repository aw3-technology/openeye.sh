"""Deployment-related Pydantic models."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .enums import DeploymentStatus, DeploymentStrategy


class RolloutStage(BaseModel):
    name: str = Field(description="Stage name, e.g. 'canary-10%'")
    percentage: float = Field(ge=0, le=100, description="% of target devices")
    min_wait_seconds: int = Field(
        default=300, description="Minimum wait before advancing"
    )


class DeploymentCreateRequest(BaseModel):
    name: str = Field(description="Deployment name")
    model_id: str = Field(description="Model identifier to deploy")
    model_version: str = Field(description="Model version string")
    model_url: Optional[str] = Field(
        default=None, description="Download URL for model artifact"
    )
    model_checksum: Optional[str] = Field(default=None, description="SHA-256 checksum")
    strategy: DeploymentStrategy = Field(default=DeploymentStrategy.CANARY)
    rollout_stages: List[RolloutStage] = Field(
        default_factory=lambda: [
            RolloutStage(name="canary", percentage=10, min_wait_seconds=300),
            RolloutStage(name="rollout-50", percentage=50, min_wait_seconds=600),
            RolloutStage(name="full", percentage=100, min_wait_seconds=0),
        ],
        description="Staged rollout plan",
    )
    target_device_ids: List[str] = Field(
        default_factory=list, description="Specific device UUIDs"
    )
    target_group_id: Optional[str] = Field(
        default=None, description="Target device group"
    )
    bandwidth_limit_mbps: Optional[float] = Field(
        default=None, description="Download bandwidth limit"
    )


class DeploymentResponse(BaseModel):
    id: str
    user_id: str
    name: str
    model_id: str
    model_version: str
    model_url: Optional[str] = None
    model_checksum: Optional[str] = None
    strategy: DeploymentStrategy
    status: DeploymentStatus
    rollout_stages: List[RolloutStage] = Field(default_factory=list)
    current_stage: int = 0
    target_device_ids: List[str] = Field(default_factory=list)
    target_group_id: Optional[str] = None
    bandwidth_limit_mbps: Optional[float] = None
    rollback_version: Optional[str] = None
    rollout_policy: Optional[Dict[str, Any]] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class DeploymentDeviceStatusResponse(BaseModel):
    id: str
    deployment_id: str
    device_id: str
    status: str
    stage: int = 0
    progress: float = 0
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class MetricGate(BaseModel):
    """Gate on a metric devices report in their deploy-command result
    (``result["metrics"][name]``), averaged over updated devices."""

    max: Optional[float] = Field(default=None, description="Fail if mean > max")
    min: Optional[float] = Field(default=None, description="Fail if mean < min")
    max_regression: Optional[float] = Field(
        default=None,
        ge=0,
        description="Fail if worse than baseline_metrics[name] by this fraction",
    )
    higher_is_better: bool = Field(
        default=False, description="Direction for max_regression (fps/accuracy: true)"
    )


class RolloutPolicy(BaseModel):
    """Canary rollout with health/metric gating and automatic rollback."""

    canary_percent: float = Field(default=10, gt=0, le=100)
    step_percent: float = Field(default=25, gt=0, le=100)
    interval_seconds: int = Field(
        default=1800, ge=0, description="Soak time per stage before advancing"
    )
    min_finished_fraction: float = Field(
        default=1.0,
        ge=0,
        le=1,
        description="Share of a stage's devices that must report before advancing",
    )
    max_failure_rate: float = Field(
        default=0.2, ge=0, le=1, description="Failed / finished deploys"
    )
    max_offline_rate: float = Field(
        default=0.25, ge=0, le=1, description="Updated devices offline or in error"
    )
    max_cpu_increase: Optional[float] = Field(
        default=25.0, description="CPU % points above not-yet-updated devices"
    )
    max_memory_increase: Optional[float] = Field(
        default=25.0, description="Memory % points above not-yet-updated devices"
    )
    metric_gates: Dict[str, MetricGate] = Field(default_factory=dict)
    baseline_metrics: Dict[str, float] = Field(default_factory=dict)
    auto_rollback: bool = Field(default=True)


class RolloutCreateRequest(BaseModel):
    model_id: str
    model_version: str
    name: Optional[str] = None
    model_url: Optional[str] = None
    model_checksum: Optional[str] = None
    target_device_ids: List[str] = Field(default_factory=list)
    target_group_id: Optional[str] = None
    bandwidth_limit_mbps: Optional[float] = None
    policy: RolloutPolicy = Field(default_factory=RolloutPolicy)
    start: bool = Field(default=True, description="Start the canary immediately")


class RolloutEvaluation(BaseModel):
    deployment_id: str
    action: (
        str  # started | advanced | waiting | rolled_back | paused | completed | noop
    )
    status: str
    current_stage: int
    reason: str = ""
    health: Dict[str, Any] = Field(default_factory=dict)
