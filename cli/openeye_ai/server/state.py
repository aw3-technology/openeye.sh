"""Shared server state for the OpenEye inference server."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

from openeye_ai._backend_path import ensure_importable
from openeye_ai.server.queue import InferenceQueue

# perception and governance are optional for the server: get_pipeline() and
# app.py fall back cleanly when they can't be imported.
ensure_importable("perception")
ensure_importable("governance")

logger = logging.getLogger(__name__)

# Nebius VLM usage tracking (shared across connections, imported by reference)
nebius_stats: dict[str, Any] = {
    "total_calls": 0,
    "total_tokens_estimated": 0,
    "total_latency_ms": 0.0,
    "avg_latency_ms": 0.0,
    "errors": 0,
    "last_call_at": None,
    "model": "",
    "provider": "Nebius Token Factory",
    "configured": False,
}


@dataclass
class ServerState:
    """Shared mutable state for all server routes."""

    adapter: Any
    model_name: str
    model_info: dict[str, Any]
    inference_queue: InferenceQueue
    runtime_config: dict[str, Any] = field(default_factory=dict)
    start_time: float = 0.0
    pipeline: Any = None
    governance_engine: Any = None
    _set_governance_engine: Any = None  # callable from governance.router
    # Multi-model serving, jobs, streams, auth, gRPC, hot reload
    models: Any = None  # ModelManager
    jobs: Any = None  # JobManager
    streams: Any = None  # StreamManager
    api_key: str | None = None
    config_path: str | None = None
    model_info_fn: Any = None  # name -> registry info (raises KeyError)
    grpc_port: int | None = None
    grpc_server: Any = None
    loop: Any = None  # the server's event loop, set at startup

    # ── Hot reload ─────────────────────────────────────────────────

    def apply_config(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Apply a config dict live; returns what changed.

        Flat keys are the runtime config (what ``PUT /config`` always took:
        vlm_model, cortex_llm, governance_config...). An optional ``server``
        section changes serving tunables without a restart::

            server:
              models: [yolov8, sam2]     # served set; the primary can't go
              max_loaded: 2
              max_batch: 8
              batch_window_ms: 10

        A file may also nest the runtime keys under ``runtime:``.
        """
        if not isinstance(cfg, dict):
            raise ValueError("config must be a JSON/YAML object")
        cfg = dict(cfg)
        server_cfg = cfg.pop("server", None)
        runtime = cfg
        if set(cfg) == {"runtime"} and isinstance(cfg["runtime"], dict):
            runtime = dict(cfg["runtime"])
        applied: dict[str, Any] = {}

        old_gov = self.runtime_config.get("governance_config")
        self.runtime_config.clear()
        self.runtime_config.update(runtime)
        applied["runtime"] = sorted(runtime)
        if self.runtime_config.get("governance_config") != old_gov:
            # Re-create lazily with the new policy file.
            self.governance_engine = None
            self.pipeline = None
            applied["governance_reset"] = True

        if server_cfg:
            if not isinstance(server_cfg, dict):
                raise ValueError("'server' must be an object")
            applied["server"] = self._apply_server_config(server_cfg)
        return applied

    def _apply_server_config(self, sc: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        q = self.inference_queue
        if "max_batch" in sc or "batch_window_ms" in sc:
            q.configure(
                max_batch=sc.get("max_batch"), batch_window_ms=sc.get("batch_window_ms")
            )
            out["max_batch"] = q.max_batch
            out["batch_window_ms"] = q.batch_window_ms
        if self.models is not None:
            if "models" in sc:
                wanted = sc["models"]
                if isinstance(wanted, str):
                    wanted = [n.strip() for n in wanted.split(",") if n.strip()]
                added, removed = [], []
                for name in wanted:
                    info = None
                    if self.model_info_fn is not None:
                        info = self.model_info_fn(name)  # KeyError: unknown model
                    if self.models.add_model(name, info):
                        added.append(name)
                for name in list(self.models.names):
                    if name not in wanted and self.models.remove_model(name):
                        removed.append(name)
                out["models_added"] = added
                out["models_removed"] = removed
            if "max_loaded" in sc:
                ml = sc["max_loaded"]
                self.models.max_loaded = int(ml) if ml else None
                self.models._evict()
                out["max_loaded"] = self.models.max_loaded
        return out

    def reload_config_file(self) -> dict[str, Any]:
        """Re-read ``config_path`` (YAML or JSON) and apply it (SIGHUP)."""
        if not self.config_path:
            return {}
        import yaml

        with open(self.config_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        applied = self.apply_config(data)
        logger.info("Reloaded config from %s: %s", self.config_path, applied)
        return applied

    def resolve_vlm_model(self) -> tuple[str, str, str]:
        """Resolve VLM provider config: (api_key, base_url, model).

        Priority: runtime config vlm_model > CLI flag > NEBIUS_MODEL env > default.
        Auto-detects provider (OpenRouter vs Nebius) from the model ID format.
        """
        cfg_model = self.runtime_config.get("vlm_model", "")

        # Local providers (ollama / llamacpp / mlx) or an explicit hosted one,
        # chosen with `openeye serve --vlm-provider` or OPENEYE_VLM_PROVIDER.
        provider = self.runtime_config.get("vlm_provider") or os.environ.get(
            "OPENEYE_VLM_PROVIDER", ""
        )
        if provider:
            from openeye_ai.vlm.providers import resolve_vlm_provider

            return resolve_vlm_provider(provider, cfg_model or None).as_tuple()

        env_model = os.environ.get("NEBIUS_MODEL", "Qwen/Qwen2.5-VL-72B-Instruct")
        model = cfg_model or env_model

        # Explicit provider detection: check for provider-specific API keys first
        openrouter_key = os.environ.get("OPENROUTER_API_KEY", "")
        nebius_key = os.environ.get("NEBIUS_API_KEY", "")

        # If user explicitly set an OpenRouter key and the model looks like an OpenRouter ID
        is_openrouter = (
            bool(openrouter_key)
            and "/" in model
            and (model.split("/")[0].islower() or ":free" in model)
        )

        if is_openrouter:
            api_key = openrouter_key
            base_url = "https://openrouter.ai/api/v1"
        else:
            api_key = nebius_key
            base_url = os.environ.get(
                "NEBIUS_BASE_URL", "https://api.studio.nebius.com/v1"
            )

        return api_key, base_url, model

    def init_governance(self) -> Any:
        """Lazily initialize the governance engine."""
        if self.governance_engine is not None:
            return self.governance_engine
        gov_config = self.runtime_config.get("governance_config")
        if gov_config:
            try:
                from governance.engine import GovernanceEngine

                self.governance_engine = GovernanceEngine(config_path=gov_config)
                if self._set_governance_engine is not None:
                    self._set_governance_engine(self.governance_engine)
                # visual_redaction policies apply to frames leaving the device
                from openeye_ai.utils.redaction import set_active_engine

                set_active_engine(self.governance_engine)
                logger.info("Governance engine loaded: %s", gov_config)
            except Exception as e:
                logger.warning("Failed to init governance engine: %s", e)
        return self.governance_engine

    def get_pipeline(self) -> Any:
        """Lazily initialize the perception pipeline."""
        if self.pipeline is None:
            try:
                from perception.pipeline import PerceptionPipeline

                state = self

                def detector_fn(frame_np):
                    from PIL import Image

                    img = Image.fromarray(frame_np)
                    # Read state.adapter each call so a hot reload of the
                    # primary model is picked up.
                    return state.adapter.predict(img).get("objects", [])

                gov = self.init_governance()
                self.pipeline = PerceptionPipeline(
                    detector=detector_fn, governance_engine=gov
                )
            except ImportError as e:
                logger.warning(f"PerceptionPipeline not available: {e}")
                return None
        return self.pipeline


def get_state(request_or_ws) -> ServerState:
    """Get ServerState from a Request or WebSocket."""
    return request_or_ws.app.state.server


def bbox2d_to_norm(bbox_dict: dict, img_w: int, img_h: int) -> dict:
    """Convert BBox2D (x1,y1,x2,y2 pixels) -> BBox (x,y,w,h normalized)."""
    x1, y1 = bbox_dict.get("x1", 0), bbox_dict.get("y1", 0)
    x2, y2 = bbox_dict.get("x2", 0), bbox_dict.get("y2", 0)
    return {
        "x": x1 / img_w if img_w else 0,
        "y": y1 / img_h if img_h else 0,
        "w": (x2 - x1) / img_w if img_w else 0,
        "h": (y2 - y1) / img_h if img_h else 0,
    }


def normalize_frame_bboxes(frame_dict: dict, img_w: int, img_h: int) -> dict:
    """Normalize all BBox2D in a PerceptionFrame dict to BBox format."""
    for obj in frame_dict.get("objects", []):
        if "bbox" in obj and "x1" in obj["bbox"]:
            obj["bbox"] = bbox2d_to_norm(obj["bbox"], img_w, img_h)
    return frame_dict
