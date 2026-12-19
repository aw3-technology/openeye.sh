"""VLM (Vision Language Model) integration for agentic reasoning."""

from openeye_ai.vlm.nebius import create_async_vlm_client, create_vlm_caller
from openeye_ai.vlm.providers import PROVIDERS, resolve_vlm_provider

__all__ = [
    "PROVIDERS",
    "create_async_vlm_client",
    "create_vlm_caller",
    "resolve_vlm_provider",
]
