"""API-key auth for the self-hosted server.

Every request must send the header `x-api-key: <AGENT_API_KEY>`.
Without this, anyone who finds your server's URL could run the agent and
spend your Anthropic credits.
"""

from __future__ import annotations

import hmac
import os

from langgraph_sdk import Auth

auth = Auth()


@auth.authenticate
async def authenticate(headers: dict) -> Auth.types.MinimalUserDict:
    expected = os.environ.get("AGENT_API_KEY", "")
    if not expected:
        raise Auth.exceptions.HTTPException(status_code=500, detail="AGENT_API_KEY is not set on the server")
    given = headers.get("x-api-key", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise Auth.exceptions.HTTPException(status_code=401, detail="Missing or wrong x-api-key header")
    return {"identity": "owner", "display_name": "Owner", "is_authenticated": True}
