"""FastAPI app factory — mounts routers + middleware."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from fastapi import FastAPI

from openeye_ai import __version__
from openeye_ai.server.metrics import MODEL_INFO
from openeye_ai.server.middleware import setup_middleware
from openeye_ai.server.queue import InferenceQueue
from openeye_ai.server.routes.rest import router as rest_router
from openeye_ai.server.routes.serving import router as serving_router
from openeye_ai.server.routes.v1 import router as v1_router
from openeye_ai.server.routes.websockets import router as ws_router
from openeye_ai.server.routes.ws_vlm import router as ws_vlm_router
from openeye_ai.server.state import ServerState

logger = logging.getLogger(__name__)


def create_app(
    adapter,
    model_name: str,
    model_info: dict[str, Any],
    vlm_model: str | None = None,
    cortex_llm: str | None = None,
    *,
    models: list[str] | None = None,
    loader: Callable[[str], tuple[Any, dict[str, Any]]] | None = None,
    model_infos: dict[str, dict[str, Any]] | None = None,
    model_info_fn: Callable[[str], dict[str, Any]] | None = None,
    max_loaded: int | None = None,
    max_concurrent: int = 1,
    max_queue_size: int = 16,
    max_batch: int = 1,
    batch_window_ms: float = 5.0,
    api_key: str | None = None,
    job_workers: int = 2,
    max_pending_jobs: int = 64,
    webhook_secret: str | None = None,
    webhook_allow_private: bool = False,
    sources: list[str] | None = None,
    source_fps: float | None = None,
    capture_factory: Callable[[Any], Any] | None = None,
    grpc_port: int | None = None,
    grpc_host: str = "0.0.0.0",
    config_path: str | None = None,
) -> FastAPI:
    """Build the server app.

    ``adapter``/``model_name``/``model_info`` are the primary (default)
    model, already loaded. ``models`` lists every served model (primary
    first); the others are loaded on first use through ``loader(name) ->
    (adapter, info)``. Everything after ``cortex_llm`` is optional, so the
    single-model call ``create_app(adapter, name, info)`` behaves as before.
    """
    from openeye_ai.server.jobs import JobManager
    from openeye_ai.server.models import ModelManager
    from openeye_ai.server.streams import StreamManager

    app = FastAPI(
        title=f"OpenEye — {model_info['name']}",
        version=__version__,
        description=(
            "Local OpenEye inference server (`openeye serve`). Pass `model` to "
            "pick one of the served models (GET /models). When the server has "
            "an API key, use the Authorize button (Bearer or X-API-Key)."
        ),
    )

    # Build runtime config from CLI flags
    runtime_config: dict[str, Any] = {}
    if vlm_model:
        runtime_config["vlm_model"] = vlm_model
    if cortex_llm:
        runtime_config["cortex_llm"] = cortex_llm

    # Shared server state
    state = ServerState(
        adapter=adapter,
        model_name=model_name,
        model_info=model_info,
        inference_queue=InferenceQueue(
            max_concurrent=max_concurrent,
            max_queue_size=max_queue_size,
            max_batch=max_batch,
            batch_window_ms=batch_window_ms,
        ),
        runtime_config=runtime_config,
        start_time=time.time(),
    )
    served = [model_name] + [m for m in (models or []) if m != model_name]
    infos = dict(model_infos or {})
    infos[model_name] = model_info

    def _on_primary_swap(new_adapter):
        state.adapter = new_adapter

    state.models = ModelManager(
        served,
        loader=loader,
        max_loaded=max_loaded,
        infos=infos,
        on_primary_swap=_on_primary_swap,
    )
    state.models.register_loaded(model_name, adapter, model_info)
    state.model_info_fn = model_info_fn
    state.api_key = api_key or None
    state.config_path = config_path
    state.grpc_port = grpc_port
    state.jobs = JobManager(
        state,
        max_concurrent=job_workers,
        max_pending=max_pending_jobs,
        webhook_secret=webhook_secret,
        allow_private_webhooks=webhook_allow_private,
    )
    state.streams = StreamManager(
        state,
        capture_factory=capture_factory,
        default_fps=source_fps or 5.0,
    )

    # Try to mount governance router and wire up set_engine
    try:
        from governance.router import router as governance_router
        from governance.router import set_engine as set_governance_engine

        app.include_router(governance_router)
        state._set_governance_engine = set_governance_engine
    except ImportError:
        logger.info("Governance router not available")

    app.state.server = state

    # Middleware (auth, CORS, rate-limiting, metrics)
    setup_middleware(app)

    # Mount routers
    app.include_router(rest_router)
    app.include_router(serving_router)
    app.include_router(v1_router)
    app.include_router(ws_router)
    app.include_router(ws_vlm_router)

    # Mount MLOps router
    from openeye_ai.mlops.api import router as mlops_router

    app.include_router(mlops_router)

    # Mount Agent router
    from openeye_ai.server.agent_router import router as agent_router

    app.include_router(agent_router)

    # Set model info metric
    MODEL_INFO.info({"model": model_name, "task": model_info["task"]})

    async def _startup() -> None:
        state.loop = asyncio.get_running_loop()
        for src in sources or []:
            try:
                stream = await state.streams.add(src, max_fps=source_fps)
                logger.info(
                    "Ingesting stream %s from %s", stream.id, stream.to_dict()["source"]
                )
            except Exception as exc:
                logger.error("Could not start stream %s: %s", src, exc)
        if grpc_port is not None:
            from openeye_ai.server.grpc_server import start_grpc_server

            state.grpc_server, _ = await start_grpc_server(
                state, f"{grpc_host}:{grpc_port}"
            )

    async def _shutdown() -> None:
        await state.streams.shutdown()
        await state.jobs.shutdown()
        if state.grpc_server is not None:
            await state.grpc_server.stop(grace=2)
            state.grpc_server = None

    app.router.on_startup.append(_startup)
    app.router.on_shutdown.append(_shutdown)

    _install_openapi_security(app)
    return app


def _install_openapi_security(app: FastAPI) -> None:
    """Declare Bearer / X-API-Key schemes so Swagger's Authorize button works."""
    from fastapi.openapi.utils import get_openapi

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        comps = schema.setdefault("components", {}).setdefault("securitySchemes", {})
        comps["BearerAuth"] = {"type": "http", "scheme": "bearer"}
        comps["ApiKeyHeader"] = {"type": "apiKey", "in": "header", "name": "X-API-Key"}
        schema["security"] = [{"BearerAuth": []}, {"ApiKeyHeader": []}, {}]
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi
