"""VLM provider resolution: hosted (Nebius, OpenRouter) and local (Ollama,
llama.cpp server, MLX).

Pick a provider with ``--vlm-provider`` on ``openeye serve`` / ``openeye agent
run``, or the ``OPENEYE_VLM_PROVIDER`` env var. Without one, the hosted
auto-detection (OpenRouter vs Nebius by model ID) is unchanged.

Local providers need no API key and no network beyond localhost:

=========  ===================================  ==========================
provider   endpoint                             env overrides
=========  ===================================  ==========================
ollama     http://localhost:11434/v1            OLLAMA_BASE_URL, OLLAMA_HOST
llamacpp   http://localhost:8080/v1             LLAMACPP_BASE_URL
mlx        in-process (``pip install mlx-vlm``)  OPENEYE_MLX_MODEL
=========  ===================================  ==========================

Ollama and llama.cpp speak the OpenAI chat-completions API, so they go
through the ``openai`` client when installed and a small ``httpx`` client
otherwise (httpx is a core dependency, so the agent loop works offline with
no extras).
"""

from __future__ import annotations

import asyncio
import base64
import os
import tempfile
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

HOSTED_PROVIDERS = ("nebius", "openrouter")
LOCAL_PROVIDERS = ("ollama", "llamacpp", "mlx")
PROVIDERS = HOSTED_PROVIDERS + LOCAL_PROVIDERS

_ALIASES = {
    "llama.cpp": "llamacpp",
    "llama-cpp": "llamacpp",
    "llama_cpp": "llamacpp",
    "mlx-vlm": "mlx",
    "mlx_vlm": "mlx",
    "auto": "",
}

DEFAULT_MODELS = {
    "nebius": "Qwen/Qwen2.5-VL-72B-Instruct",
    "ollama": "qwen2.5vl",
    "llamacpp": "local",
    "mlx": "mlx-community/Qwen2.5-VL-3B-Instruct-4bit",
}

MLX_SCHEME = "mlx://"


@dataclass
class VLMProviderConfig:
    provider: str
    api_key: str
    base_url: str
    model: str

    @property
    def local(self) -> bool:
        return self.provider in LOCAL_PROVIDERS

    def as_tuple(self) -> tuple[str, str, str]:
        return self.api_key, self.base_url, self.model


def normalize_provider(name: str | None) -> str:
    name = (name or "").strip().lower()
    name = _ALIASES.get(name, name)
    if name and name not in PROVIDERS:
        raise ValueError(
            f"Unknown VLM provider '{name}'. Choose one of: {', '.join(PROVIDERS)}"
        )
    return name


def _ollama_base() -> str:
    if os.environ.get("OLLAMA_BASE_URL"):
        return os.environ["OLLAMA_BASE_URL"].rstrip("/")
    host = os.environ.get("OLLAMA_HOST", "").strip()
    if host:
        if not host.startswith("http"):
            host = "http://" + host
        if host.startswith("http://0.0.0.0"):
            host = host.replace("0.0.0.0", "localhost", 1)
        return host.rstrip("/") + "/v1"
    return "http://localhost:11434/v1"


def resolve_vlm_provider(
    provider: str | None = None, model: str | None = None
) -> VLMProviderConfig:
    """Resolve provider, endpoint, key and model.

    Priority: explicit ``provider`` arg > ``OPENEYE_VLM_PROVIDER`` > hosted
    auto-detection from the model ID (the previous behaviour).
    """
    name = normalize_provider(provider or os.environ.get("OPENEYE_VLM_PROVIDER"))

    if name == "ollama":
        return VLMProviderConfig(
            "ollama",
            os.environ.get("OLLAMA_API_KEY", "ollama"),
            _ollama_base(),
            model or os.environ.get("OLLAMA_MODEL") or DEFAULT_MODELS["ollama"],
        )
    if name == "llamacpp":
        return VLMProviderConfig(
            "llamacpp",
            os.environ.get("LLAMACPP_API_KEY", "llama.cpp"),
            os.environ.get("LLAMACPP_BASE_URL", "http://localhost:8080/v1").rstrip("/"),
            model or os.environ.get("LLAMACPP_MODEL") or DEFAULT_MODELS["llamacpp"],
        )
    if name == "mlx":
        m = model or os.environ.get("OPENEYE_MLX_MODEL") or DEFAULT_MODELS["mlx"]
        return VLMProviderConfig("mlx", "mlx", MLX_SCHEME + m, m)

    model = model or os.environ.get("NEBIUS_MODEL", DEFAULT_MODELS["nebius"])
    looks_openrouter = "/" in model and (
        model.split("/")[0].islower() or ":free" in model
    )
    if name == "openrouter" or (not name and looks_openrouter):
        return VLMProviderConfig(
            "openrouter",
            os.environ.get("OPENROUTER_API_KEY", ""),
            "https://openrouter.ai/api/v1",
            model,
        )
    return VLMProviderConfig(
        "nebius",
        os.environ.get("NEBIUS_API_KEY", ""),
        os.environ.get("NEBIUS_BASE_URL", "https://api.studio.nebius.com/v1"),
        model,
    )


# ── Minimal OpenAI-compatible clients ─────────────────────────────────


def _to_namespace(data: dict) -> Any:
    choices = [
        SimpleNamespace(
            message=SimpleNamespace(
                content=(c.get("message") or {}).get("content") or "",
                role=(c.get("message") or {}).get("role", "assistant"),
            ),
            finish_reason=c.get("finish_reason"),
        )
        for c in data.get("choices", [])
    ]
    usage = data.get("usage") or {}
    return SimpleNamespace(
        choices=choices,
        usage=SimpleNamespace(
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            total_tokens=usage.get("total_tokens", 0),
        ),
        model=data.get("model", ""),
    )


class _HttpxCompletions:
    def __init__(self, base_url: str, api_key: str, timeout: float) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._timeout = timeout

    async def create(self, *, model: str, messages: list, **kwargs: Any) -> Any:
        import httpx

        payload = {"model": model, "messages": messages, **kwargs}
        payload.pop("timeout", None)
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.post(self._url, json=payload, headers=self._headers)
            r.raise_for_status()
            return _to_namespace(r.json())

    def create_sync(self, *, model: str, messages: list, **kwargs: Any) -> Any:
        import httpx

        payload = {"model": model, "messages": messages, **kwargs}
        payload.pop("timeout", None)
        r = httpx.post(
            self._url, json=payload, headers=self._headers, timeout=self._timeout
        )
        r.raise_for_status()
        return _to_namespace(r.json())


class HttpxChatClient:
    """Drop-in for ``AsyncOpenAI(...).chat.completions.create`` over httpx."""

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 120.0):
        self.chat = SimpleNamespace(
            completions=_HttpxCompletions(base_url, api_key, timeout)
        )


# ── MLX (Apple silicon, in-process) ───────────────────────────────────


def _split_messages(messages: list) -> tuple[str, list[str], list[str]]:
    """Flatten OpenAI messages into (prompt, image_paths, tempfiles)."""
    texts: list[str] = []
    images: list[str] = []
    temps: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            texts.append(content)
            continue
        for part in content or []:
            if part.get("type") == "text":
                texts.append(part.get("text", ""))
            elif part.get("type") == "image_url":
                url = (part.get("image_url") or {}).get("url", "")
                if url.startswith("data:"):
                    header, b64 = url.split(",", 1)
                    ext = ".png" if "png" in header else ".jpg"
                    fd, path = tempfile.mkstemp(suffix=ext)
                    with os.fdopen(fd, "wb") as f:
                        f.write(base64.b64decode(b64))
                    images.append(path)
                    temps.append(path)
                elif url:
                    images.append(url)
    return "\n".join(t for t in texts if t), images, temps


class _MLXCompletions:
    def __init__(self, model_id: str) -> None:
        self.model_id = model_id
        self._loaded: tuple[Any, Any, Any] | None = None

    def _load(self) -> tuple[Any, Any, Any]:
        if self._loaded is None:
            try:
                from mlx_vlm import load
                from mlx_vlm.utils import load_config
            except ImportError as e:
                raise ImportError(
                    "The mlx provider needs mlx-vlm (Apple silicon): pip install mlx-vlm"
                ) from e
            model, processor = load(self.model_id)
            self._loaded = (model, processor, load_config(self.model_id))
        return self._loaded

    def create_sync(self, *, model: str, messages: list, **kwargs: Any) -> Any:
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template

        mlx_model, processor, config = self._load()
        prompt, images, temps = _split_messages(messages)
        try:
            formatted = apply_chat_template(
                processor, config, prompt, num_images=len(images)
            )
            out = generate(
                mlx_model,
                processor,
                formatted,
                images or None,
                max_tokens=int(kwargs.get("max_tokens") or 256),
                verbose=False,
            )
        finally:
            for p in temps:
                try:
                    os.unlink(p)
                except OSError:
                    pass
        text = out if isinstance(out, str) else getattr(out, "text", str(out))
        return _to_namespace(
            {"choices": [{"message": {"content": text}}], "model": self.model_id}
        )

    async def create(self, *, model: str, messages: list, **kwargs: Any) -> Any:
        return await asyncio.to_thread(
            self.create_sync, model=model, messages=messages, **kwargs
        )


class MLXChatClient:
    """OpenAI-shaped client that runs an mlx-vlm model in-process."""

    def __init__(self, model_id: str) -> None:
        self.chat = SimpleNamespace(completions=_MLXCompletions(model_id))


class _RedactingCompletions:
    """Redact images in chat messages (governance ``visual_redaction``)
    before they are sent to the provider."""

    def __init__(self, inner: Any, local: bool) -> None:
        self._inner = inner
        self._local = local

    def _messages(self, messages: list) -> list:
        from openeye_ai.utils.redaction import redact_outgoing

        return redact_outgoing(messages, local=self._local)

    async def create(self, *, messages: list, **kwargs: Any) -> Any:
        return await self._inner.create(messages=self._messages(messages), **kwargs)

    def create_sync(self, *, messages: list, **kwargs: Any) -> Any:
        return self._inner.create_sync(messages=self._messages(messages), **kwargs)


class RedactingChatClient:
    def __init__(self, inner: Any, base_url: str) -> None:
        from openeye_ai.utils.redaction import is_local_url

        self.inner = inner
        self.chat = SimpleNamespace(
            completions=_RedactingCompletions(
                inner.chat.completions, local=is_local_url(base_url)
            )
        )


def create_async_chat_client(api_key: str, base_url: str) -> Any:
    """Async chat client for any provider (openai > httpx; mlx:// in-process).

    Wrapped so frames pass through governance redaction before they leave the
    device (a no-op unless a ``visual_redaction`` policy is active).
    """
    if base_url.startswith(MLX_SCHEME):
        inner: Any = MLXChatClient(base_url[len(MLX_SCHEME) :])
    else:
        try:
            from openai import AsyncOpenAI

            inner = AsyncOpenAI(base_url=base_url, api_key=api_key or "none")
        except ImportError:
            inner = HttpxChatClient(base_url, api_key)
    return RedactingChatClient(inner, base_url)


def chat_sync(
    cfg: VLMProviderConfig, messages: list, max_tokens: int = 400, client: Any = None
) -> str:
    """One blocking chat completion against ``cfg``."""
    if client is None:
        client = RedactingChatClient(
            MLXChatClient(cfg.model)
            if cfg.provider == "mlx"
            else HttpxChatClient(cfg.base_url, cfg.api_key),
            cfg.base_url,
        )
    resp = client.chat.completions.create_sync(
        model=cfg.model, messages=messages, max_tokens=max_tokens
    )
    return resp.choices[0].message.content or ""
