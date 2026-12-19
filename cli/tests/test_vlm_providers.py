"""Local VLM providers: Ollama / llama.cpp / MLX resolution and offline agent loop."""

from __future__ import annotations

import asyncio
import base64
import sys
from unittest.mock import MagicMock, patch

import pytest
from openeye_ai.vlm import providers
from openeye_ai.vlm.nebius import create_async_vlm_client, create_vlm_caller
from openeye_ai.vlm.providers import (
    HttpxChatClient,
    normalize_provider,
    resolve_vlm_provider,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in (
        "OPENEYE_VLM_PROVIDER", "OLLAMA_HOST", "OLLAMA_BASE_URL", "OLLAMA_MODEL",
        "LLAMACPP_BASE_URL", "NEBIUS_API_KEY", "OPENROUTER_API_KEY", "NEBIUS_MODEL",
    ):  # fmt: skip
        monkeypatch.delenv(k, raising=False)


def _resp(text):
    r = MagicMock()
    r.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"total_tokens": 5},
    }
    r.raise_for_status = MagicMock()
    return r


def test_resolve_ollama_defaults():
    cfg = resolve_vlm_provider("ollama")
    assert cfg.base_url == "http://localhost:11434/v1"
    assert cfg.model == "qwen2.5vl" and cfg.api_key and cfg.local


def test_resolve_ollama_host_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11500")
    assert (
        resolve_vlm_provider("ollama", "llava").base_url == "http://localhost:11500/v1"
    )


def test_resolve_llamacpp_and_mlx_and_aliases():
    assert resolve_vlm_provider("llama.cpp").base_url == "http://localhost:8080/v1"
    mlx = resolve_vlm_provider("mlx", "mlx-community/foo")
    assert mlx.base_url == "mlx://mlx-community/foo"
    with pytest.raises(ValueError):
        normalize_provider("bogus")


def test_hosted_autodetect_unchanged(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "k")
    cfg = resolve_vlm_provider()
    assert cfg.provider == "nebius" and cfg.api_key == "k"
    assert resolve_vlm_provider(model="meta-llama/x:free").provider == "openrouter"


def test_env_provider(monkeypatch):
    monkeypatch.setenv("OPENEYE_VLM_PROVIDER", "ollama")
    assert resolve_vlm_provider().provider == "ollama"


def test_server_state_resolves_local_provider(monkeypatch):
    from openeye_ai.server.queue import InferenceQueue
    from openeye_ai.server.state import ServerState

    state = ServerState(
        adapter=None,
        model_name="t",
        model_info={},
        inference_queue=InferenceQueue(),
        runtime_config={"vlm_provider": "ollama", "vlm_model": "qwen2.5vl"},
    )
    key, base, model = state.resolve_vlm_model()
    assert key and base.startswith("http://localhost:11434") and model == "qwen2.5vl"


def test_hosted_caller_requires_key():
    with pytest.raises(RuntimeError, match="local provider"):
        create_vlm_caller()


def test_ollama_caller_posts_to_localhost():
    with patch("httpx.post", return_value=_resp("THOUGHT: ok")) as post:
        call = create_vlm_caller(provider="ollama", model="qwen2.5vl")
        assert call("hello") == "THOUGHT: ok"
    url = post.call_args.args[0]
    payload = post.call_args.kwargs["json"]
    assert url == "http://localhost:11434/v1/chat/completions"
    assert payload["model"] == "qwen2.5vl"
    assert payload["messages"][0]["content"] == "hello"


def test_mlx_caller_without_package():
    with patch("importlib.util.find_spec", return_value=None):
        with pytest.raises(ImportError, match="mlx-vlm"):
            create_vlm_caller(provider="mlx")


def test_async_client_httpx_fallback_without_openai():
    with patch.dict(sys.modules, {"openai": None}):
        client, model = create_async_vlm_client(
            "ollama", "http://localhost:11434/v1", "m"
        )
    assert isinstance(client.inner, HttpxChatClient) and model == "m"

    class _AC:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json, headers):
            assert url.endswith("/chat/completions")
            return _resp("async ok")

    with patch("httpx.AsyncClient", _AC):
        out = asyncio.run(
            client.chat.completions.create(
                model="m", messages=[], max_tokens=5, timeout=3
            )
        )
    assert out.choices[0].message.content == "async ok"


def test_mlx_async_client_shape():
    client, _ = create_async_vlm_client("mlx", "mlx://some/model", "some/model")
    assert isinstance(client.inner, providers.MLXChatClient)


def test_split_messages_decodes_data_urls():
    png = base64.b64encode(b"\x89PNG fake").decode()
    prompt, images, temps = providers._split_messages(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "describe"},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{png}"},
                    },
                ],
            }
        ]
    )
    import os

    assert prompt == "describe" and len(images) == 1 and images[0].endswith(".png")
    for t in temps:
        os.unlink(t)


def test_agent_loop_offline_with_ollama(tmp_path, fake_camera):
    """Full perceive→recall→reason→act tick with a local VLM and no network."""
    from openeye_ai.agent.loop import AgentLoop
    from openeye_ai.memory.embeddings import HashingEmbedder
    from openeye_ai.memory.store import ObservationMemoryStore

    adapter = MagicMock()
    adapter.predict.return_value = {
        "objects": [
            {
                "label": "mug",
                "confidence": 0.9,
                "bbox": {"x": 0, "y": 0, "w": 0.1, "h": 0.1},
            }
        ]
    }
    reply = "THOUGHT: a mug\nACTION: continue monitoring\nPLAN:\n1. watch mug\nPLAN_CHANGED: yes"
    with patch("httpx.post", return_value=_resp(reply)):
        call = create_vlm_caller(provider="ollama", model="qwen2.5vl")
        loop = AgentLoop(
            adapters={"yolo": adapter},
            camera=fake_camera,
            hz=50,
            llm_call=call,
            memory_store=ObservationMemoryStore(
                tmp_path / "m.db", embedder=HashingEmbedder()
            ),
        )
        events = []

        def on_tick(e):
            events.append(e)
            if e.phase == "act":
                loop.stop()

        loop.on_tick(on_tick)
        loop.run()
    acts = [e for e in events if e.phase == "act"]
    assert acts and acts[0].reasoning.chain_of_thought == "a mug"
    assert loop.current_plan == ["watch mug"]
