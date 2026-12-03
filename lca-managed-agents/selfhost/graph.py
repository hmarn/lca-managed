"""Self-hosted entry point for the design-studio agent.

The course version (../agent.py) uses `define_deep_agent` from managed-deepagents,
which only runs on LangSmith Deployment: the platform supplies the sandbox, the
skills mount, the checkpointer and Slack connections. This file builds the same
agent with the open-source `deepagents` library instead, so any LangGraph-compatible
server (here: Aegra) can serve it on your own machine or VM.

What maps to what:
  define_deep_agent(...)        -> create_deep_agent(...)
  instructions.md               -> system_prompt
  skills/ (managed mount)       -> CompositeBackend route "/skills/" -> ../skills on disk
  sandbox/ (LangSmith sandbox)  -> LocalShellBackend: shell + files inside this container
  connections "mda/slack-bot-token" -> SLACK_BOT_TOKEN env var (see slack_publish.py)
  checkpointer / store          -> provided by Aegra (PostgreSQL)

Your course files (agent.py, tools/, middleware/, skills/, brand.json) are reused
unchanged, so `mda dev` / `mda deploy` keep working as before.
"""

from __future__ import annotations

import os
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend, LocalShellBackend

from middleware.brand_lint import brand_lint
from selfhost.slack_publish import publish_design
from tools.brand import get_brand

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = PROJECT_ROOT / "skills"
WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))
MODEL = os.environ.get("AGENT_MODEL", "anthropic:claude-sonnet-4-6")

# The agent's files and shell live in this container. /workspace is a Docker volume,
# so designs survive restarts. The shell gets a minimal environment on purpose:
# your API keys are not passed to commands the agent runs.
WORKSPACE.mkdir(parents=True, exist_ok=True)
shell = LocalShellBackend(
    root_dir="/",
    virtual_mode=True,
    timeout=300,
    env={
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(WORKSPACE),
        "LANG": "C.UTF-8",
    },
)

# /skills/... is served read-only-in-practice from the project's skills/ folder;
# every other path (/workspace/designs, /workspace/out, ...) goes to the shell backend.
backend = CompositeBackend(
    default=shell,
    routes={"/skills/": FilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)},
)

graph = create_deep_agent(
    name="design-studio",
    model=MODEL,
    system_prompt=(PROJECT_ROOT / "instructions.md").read_text(),
    tools=[get_brand, publish_design],
    middleware=[brand_lint],
    interrupt_on={"publish_design": True},
    backend=backend,
    skills=["/skills/"],
    subagents=[
        {
            "name": "critic",
            "description": (
                "Reviews one finished design against the brand guidelines and returns "
                "a short list of concrete fixes. Give it the design's file path and what it's for."
            ),
            "system_prompt": (
                "You are a senior brand designer reviewing one design. Load the "
                "brand-guidelines skill first. Read the design with read_file: the PNG in "
                "/workspace/out/ if there is one, otherwise the SVG. "
                "Return only a numbered list of at most five concrete fixes, most "
                "important first, or 'No changes needed.' Don't redesign it or praise it."
            ),
            "tools": [get_brand],
            "skills": ["/skills/"],
        },
    ],
)
