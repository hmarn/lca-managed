"""Self-hosted versions of the Slack-only tools the course agent uses.

Course (Managed Agents)            Self-hosted
-------------------------------    ------------------------------------------------
upload_files (built in, Slack)  -> upload_files: records the files; slack_bot.py attaches them
choose_concept (tools/slack_tools) -> choose_concept: pauses the run; slack_bot.py shows buttons

slack_bot.py runs the agent with config {"configurable": {"channel": "slack"}},
and web_app.py with "web": both show attachments and concept buttons.
Elsewhere (test_client.py, plain schedules) these tools behave like the course
versions do outside Slack.
"""

from __future__ import annotations

import os
from pathlib import Path

from langchain.tools import tool
from langgraph.config import get_config
from langgraph.types import interrupt

WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))


def _in_slack() -> bool:
    """True in Slack or the web app: both can show files and buttons."""
    try:
        return get_config().get("configurable", {}).get("channel") in ("slack", "web")
    except RuntimeError:
        return False


@tool(parse_docstring=True)
def upload_files(paths: list[str]) -> str:
    """Attach files from /workspace to your Slack reply, like finished PNGs.

    Args:
        paths: Absolute file paths, like ["/workspace/out/launch-card.png"].
    """
    missing = [p for p in paths if not (Path(p).is_file() and Path(p).resolve().is_relative_to(WORKSPACE))]
    if missing:
        return f"Can't attach {missing}: only existing files under {WORKSPACE} can be attached."
    if not _in_slack():
        return "Not in Slack, so nothing was attached. The files are saved at: " + ", ".join(paths)
    return f"Attached {len(paths)} file(s) to your reply."


@tool(parse_docstring=True)
def choose_concept(question: str, options: list[str]) -> str:
    """Ask the user to pick one concept, with a button for each option.

    Attach the concept images with upload_files before calling this.

    Args:
        question: The question to show, like "Which direction should I take?".
        options: Two to four short concept labels, like ["A: Bold type", "B: Big number"].
    """
    if not _in_slack():
        return "Concept buttons only work in Slack. Ask the user in chat which concept they prefer."
    choice = interrupt({"type": "choose_concept", "question": question, "options": options[:4]})
    return f"The user chose: {choice}"
