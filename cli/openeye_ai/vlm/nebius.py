"""VLM caller for the agentic loop (hosted Nebius/OpenRouter or local
Ollama / llama.cpp / MLX — see :mod:`openeye_ai.vlm.providers`)."""

from __future__ import annotations

from typing import Callable

from openeye_ai.vlm.providers import (
    LOCAL_PROVIDERS,
    MLX_SCHEME,
    create_async_chat_client,
    resolve_vlm_provider,
)


def _resolve_provider(
    provider: str | None = None, model: str | None = None
) -> tuple[str, str, str]:
    """Resolve VLM provider config: (api_key, base_url, model).

    Honours ``OPENEYE_VLM_PROVIDER``; otherwise auto-detects OpenRouter vs
    Nebius from the model ID format (mirrors ServerState.resolve_vlm_model()).
    """
    return resolve_vlm_provider(provider, model).as_tuple()


def create_async_vlm_client(
    api_key: str,
    base_url: str,
    model: str,
) -> tuple[object | None, str]:
    """Create an async OpenAI-compatible VLM client.

    Returns ``(client, model)``, or ``(None, model)`` when no API key is
    configured. Uses the ``openai`` package when installed and a small httpx
    client otherwise; ``mlx://<model>`` base URLs run mlx-vlm in-process.
    """
    if not api_key:
        return None, model
    try:
        return create_async_chat_client(api_key, base_url), model
    except Exception:
        import logging

        logging.getLogger(__name__).warning("VLM client unavailable", exc_info=True)
        return None, model


def create_vlm_caller(
    max_tokens: int = 400,
    provider: str | None = None,
    model: str | None = None,
) -> Callable[[str], str]:
    """Create a sync callable that sends a prompt to a VLM and returns the response.

    Returns a ``Callable[[str], str]`` compatible with ``AgentLoop(llm_call=...)``.
    Local providers (``ollama``, ``llamacpp``, ``mlx``) need no API key and no
    internet connection.

    Raises
    ------
    RuntimeError
        If a hosted provider is selected and no API key is configured.
    ImportError
        If the ``mlx`` provider is selected and mlx-vlm is not installed.
    """
    from openeye_ai.vlm.providers import (
        HttpxChatClient,
        MLXChatClient,
        RedactingChatClient,
        chat_sync,
    )

    cfg = resolve_vlm_provider(provider, model)

    if cfg.provider not in LOCAL_PROVIDERS and not cfg.api_key:
        env = "OPENROUTER_API_KEY" if cfg.provider == "openrouter" else "NEBIUS_API_KEY"
        raise RuntimeError(
            f"No API key found. Set the {env} environment variable, or use a "
            "local provider (--vlm-provider ollama|llamacpp|mlx)."
        )

    if cfg.provider == "mlx":
        import importlib.util

        if importlib.util.find_spec("mlx_vlm") is None:
            raise ImportError(
                "The mlx provider needs mlx-vlm (Apple silicon): pip install mlx-vlm"
            )
        inner = MLXChatClient(cfg.base_url[len(MLX_SCHEME) :])
    else:
        inner = HttpxChatClient(cfg.base_url, cfg.api_key)
    client = RedactingChatClient(inner, cfg.base_url)

    def vlm_call(prompt: str) -> str:
        return chat_sync(
            cfg,
            [{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
            client=client,
        )

    vlm_call.provider = cfg.provider  # type: ignore[attr-defined]
    vlm_call.model = cfg.model  # type: ignore[attr-defined]
    return vlm_call
