"""Refuse a request that tries to change the pinned route (ADR-011). Runs inside the proxy.

LiteLLM sends unknown fields on to the provider. Without this, ``extra_body`` replaces the pinned
provider and ``models`` adds other models, as the live test showed. Only listed fields pass.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from litellm.integrations.custom_logger import CustomLogger

CALLER = frozenset({"model", "messages", "max_tokens", "response_format", "seed", "user"})
# What the proxy itself adds before this check.
PROXY = frozenset(
    {
        "client_side_timeout",
        "metadata",
        "litellm_metadata",
        "litellm_call_id",
        "litellm_logging_obj",
        "litellm_trace_id",
        "litellm_session_id",
        "proxy_server_request",
        "secret_fields",
    }
)
MAX_SECONDS = 60


def refused_fields(data: dict[str, Any]) -> list[str]:
    """Name the fields that may not pass. A caller may only shorten the time limit."""
    refused = set(data) - CALLER - PROXY
    if not data.get("stream"):
        refused.discard("stream")
    seconds = data.get("timeout")
    if isinstance(seconds, int | float) and 0 < seconds <= MAX_SECONDS:
        refused.discard("timeout")
    return sorted(refused)


class RequestGuard(CustomLogger):
    async def async_pre_call_hook(
        self, user_api_key_dict: Any, cache: Any, data: dict[str, Any], call_type: str
    ) -> dict[str, Any]:
        refused = refused_fields(data)
        if refused:
            names = ", ".join(refused)[:200]
            raise HTTPException(status_code=400, detail={"error": f"Fields not allowed: {names}"})
        return data


guard = RequestGuard()
