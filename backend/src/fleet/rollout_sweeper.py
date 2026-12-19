"""Periodic evaluation of gated canary rollouts.

Started from the control plane's FastAPI lifespan next to the offline
sweeper. Interval comes from ``FLEET_ROLLOUT_SWEEP_INTERVAL`` (seconds,
default 60); ``0`` or a negative value disables it (rollouts can then be
driven with ``POST /deployments/{id}/rollout/evaluate`` or
``openeye fleet rollout --watch``).
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

DEFAULT_ROLLOUT_SWEEP_SECONDS = 60.0
ROLLOUT_SWEEP_ENV = "FLEET_ROLLOUT_SWEEP_INTERVAL"


def rollout_interval_from_env() -> float:
    raw = os.environ.get(ROLLOUT_SWEEP_ENV, "").strip()
    if not raw:
        return DEFAULT_ROLLOUT_SWEEP_SECONDS
    try:
        return float(raw)
    except ValueError:
        logger.warning("Invalid %s=%r; using default", ROLLOUT_SWEEP_ENV, raw)
        return DEFAULT_ROLLOUT_SWEEP_SECONDS


def sweep_rollouts_once(db_factory: Callable[[], Any]) -> list[dict]:
    from .services.rollout_service import RolloutService

    return RolloutService(db_factory()).sweep()


async def run_rollout_sweeper(
    interval: float, db_factory: Optional[Callable[[], Any]] = None
) -> None:
    if db_factory is None:
        from .db import get_database

        db_factory = get_database

    logger.info("Rollout sweeper running every %ss", interval)
    while True:
        try:
            results = await asyncio.to_thread(sweep_rollouts_once, db_factory)
            for r in results:
                if r["action"] not in ("waiting", "noop"):
                    logger.info(
                        "Rollout %s: %s %s",
                        r["deployment_id"],
                        r["action"],
                        r["reason"],
                    )
        except asyncio.CancelledError:
            raise
        except RuntimeError as exc:
            if "DATABASE_URL" in str(exc):
                logger.warning("Rollout sweeper disabled: %s", exc)
                return
            logger.exception("Rollout sweep failed")
        except Exception:
            logger.exception("Rollout sweep failed")
        await asyncio.sleep(interval)
