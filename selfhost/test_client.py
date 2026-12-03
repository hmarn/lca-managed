"""Talk to your self-hosted agent.

Usage (from the project root):
    uv run --with langgraph-sdk python selfhost/test_client.py "Make a social card announcing our spring sale"

It's a chat: after each reply you can answer the agent. Type 'exit' to quit.
To continue an earlier conversation:
    uv run --with langgraph-sdk python selfhost/test_client.py --thread <thread-id>

Env vars:
    AGENT_URL      default http://localhost:2026  (on the VM: https://<your DOMAIN>)
    AGENT_API_KEY  same value as in selfhost/.env

When the agent wants to publish to Slack it pauses for approval; this script asks you
y/n in the terminal and resumes the run.
"""

import asyncio
import os
import sys
from pathlib import Path

from langgraph_sdk import get_client


def load_key() -> str:
    key = os.environ.get("AGENT_API_KEY")
    if key:
        return key
    env_file = Path(__file__).with_name(".env")
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("AGENT_API_KEY="):
                return line.split("=", 1)[1].strip()
    sys.exit("Set AGENT_API_KEY (or put it in selfhost/.env)")


async def stream(client, thread_id, **kwargs):
    async for chunk in client.runs.stream(thread_id, "design-studio", stream_mode="updates", **kwargs):
        if chunk.event == "error":
            print(f"\n❌ Run failed: {chunk.data}")
            continue
        if chunk.event != "updates" or not chunk.data:
            continue
        for node, update in chunk.data.items():
            if node == "__interrupt__":
                continue
            for msg in (update or {}).get("messages", []) if isinstance(update, dict) else []:
                if isinstance(msg, dict) and msg.get("type") == "ai":
                    content = msg.get("content")
                    text = content if isinstance(content, str) else " ".join(
                        b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
                    )
                    if text.strip():
                        print(f"\n🤖 {text.strip()}")
                    for call in msg.get("tool_calls", []):
                        print(f"   🔧 {call['name']}")


async def handle_approvals(client, thread_id):
    """publish_design pauses for approval; ask y/n and resume."""
    while True:
        state = await client.threads.get_state(thread_id)
        interrupts = [i for task in state.get("tasks", []) for i in task.get("interrupts", [])]
        if not interrupts:
            return
        print(f"\n⏸  Approval needed: {interrupts[0].get('value')}")
        ok = input("Approve? [y/N] ").strip().lower() == "y"
        decision = {"type": "approve"} if ok else {"type": "reject", "message": "Not approved."}
        await stream(client, thread_id, command={"resume": {"decisions": [decision]}})


async def main() -> None:
    args = sys.argv[1:]
    thread_id = None
    if args[:1] == ["--thread"] and len(args) >= 2:
        thread_id, args = args[1], args[2:]

    client = get_client(
        url=os.environ.get("AGENT_URL", "http://localhost:2026"),
        api_key=load_key(),  # sent as the x-api-key header
    )
    if thread_id is None:
        thread_id = (await client.threads.create())["thread_id"]
    print(f"thread: {thread_id}   (type 'exit' to quit; resume later with --thread {thread_id})")

    prompt = " ".join(args).strip()
    while True:
        if not prompt:
            try:
                prompt = input("\n🧑 ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if prompt.lower() in {"exit", "quit"}:
                break
            if not prompt:
                continue
        else:
            print(f"\n🧑 {prompt}")
        await stream(client, thread_id, input={"messages": [{"role": "user", "content": prompt}]})
        await handle_approvals(client, thread_id)
        prompt = ""


if __name__ == "__main__":
    asyncio.run(main())
