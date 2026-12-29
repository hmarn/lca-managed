"""Self-hosted version of tools/slack_tools.py:publish_design.

The course version gets the Slack bot token from LangSmith's managed connections
(`connections.get("mda/slack-bot-token")`) and reads the PNG through the managed
sandbox. Self-hosted, the token comes from the SLACK_BOT_TOKEN env var and the PNG
is read straight from the container's /workspace folder.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import httpx
from langchain.tools import tool

WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))
SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


@tool(parse_docstring=True)
async def publish_design(name: str, caption: str) -> str:
    """Publish a finished design to the brand's public channel.

    Only publish when the user asks you to. A person approves every publish.

    Args:
        name: The design's name, like "launch-card". Its PNG must be at /workspace/out/<name>.png.
        caption: A short caption to post with the design.
    """
    channel_id = os.environ.get("PUBLIC_SLACK_CHANNEL_ID")
    token = os.environ.get("SLACK_BOT_TOKEN")
    if not channel_id or not token:
        return f"Approved {name}. Slack isn't set up on this server yet, so nothing was posted."

    # Only plain design names: blocks paths like "../../proc/self/environ"
    if not SAFE_NAME.fullmatch(name):
        return f"Can't publish {name!r}: use the design's short name, like 'launch-card'."
    out_dir = (WORKSPACE / "out").resolve()
    png_path = (out_dir / f"{name}.png").resolve()
    if png_path.parent != out_dir or not png_path.is_file():
        return f"There's no PNG for {name!r} yet. Render it first."
    content = png_path.read_bytes()

    # Slack's upload flow: get an upload URL, send the file, then share it in the channel.
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=60) as client:
        upload = (await client.post(
            "https://slack.com/api/files.getUploadURLExternal",
            headers=headers,
            data={"filename": f"{name}.png", "length": str(len(content))},
        )).json()
        if not upload.get("ok"):
            return f"Slack said: {upload.get('error')}"
        await client.post(upload["upload_url"], content=content)
        done = (await client.post(
            "https://slack.com/api/files.completeUploadExternal",
            headers=headers,
            json={"files": [{"id": upload["file_id"]}], "channel_id": channel_id,
                  "initial_comment": caption.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:2000]},
        )).json()
    return f"Published {name} to Slack." if done.get("ok") else f"Slack said: {done.get('error')}"
