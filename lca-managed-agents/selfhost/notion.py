"""Notion tools for the self-hosted agent.

The course version connects to Notion's hosted MCP server with a *user-owned*
LangSmith connection (each person signs in with their own Notion account).
That needs LangSmith Agent Auth, which self-hosting doesn't have.

Self-hosted, we run Notion's open-source MCP server next to the agent
(the `notion-mcp` service in docker-compose.yml). It uses ONE Notion
integration token (NOTION_TOKEN), so the agent reads exactly the pages you
shared with that integration, no matter who is asking. That's fine for an
agent only you use; for a multi-user agent you'd want per-user sign-in.

If the Notion server is down or not configured, the agent still works,
just without Notion tools.
"""

from __future__ import annotations

import logging
import os
import time

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

logger = logging.getLogger(__name__)

_CACHE_SECONDS = 300
_cache: dict[str, object] = {"tools": [], "loaded_at": None}


async def load_notion_tools() -> list[BaseTool]:
    """Notion's MCP tools, cached for a few minutes. Returns [] if Notion isn't available."""
    url = os.environ.get("NOTION_MCP_URL", "")
    token = os.environ.get("NOTION_MCP_AUTH_TOKEN", "")
    if not url or not token or not os.environ.get("NOTION_TOKEN"):
        return []

    loaded_at = _cache["loaded_at"]
    if loaded_at is not None and time.monotonic() - float(loaded_at) < _CACHE_SECONDS:
        return list(_cache["tools"])  # type: ignore[arg-type]

    try:
        client = MultiServerMCPClient(
            {
                "notion": {
                    "transport": "streamable_http",
                    "url": url,
                    "headers": {"Authorization": f"Bearer {token}"},
                }
            },
            tool_name_prefix=True,  # tools are named notion_<tool>
        )
        tools = await client.get_tools(server_name="notion")
    except Exception as exc:  # noqa: BLE001 - Notion is optional; never break the agent
        logger.warning("Notion MCP unavailable, running without Notion tools: %s", exc)
        _cache["loaded_at"] = time.monotonic() - _CACHE_SECONDS + 30  # retry in 30s
        return list(_cache["tools"])  # type: ignore[arg-type]

    _cache["tools"] = tools
    _cache["loaded_at"] = time.monotonic()
    return list(tools)
