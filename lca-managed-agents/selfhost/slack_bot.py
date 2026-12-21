"""Slack bot for the self-hosted design-studio agent.

Self-hosted stand-in for the course's `channels/slack.py`. Managed Agents hosts
the Slack app for you; here this small service does the same job:

  @mention in Slack  ->  run of the agent (one agent thread per Slack thread)
  agent reply        ->  posted in the same Slack thread, with files from upload_files
  choose_concept     ->  a button per concept; the click resumes the run
  publish_design     ->  Approve / Reject buttons; nothing posts publicly without a click

It uses Slack Socket Mode, so it needs no public URL: it works on your Mac.

Env vars (selfhost/.env): SLACK_BOT_TOKEN (xoxb-...), SLACK_APP_TOKEN (xapp-...),
AGENT_API_KEY. In Docker, AGENT_URL is http://agent:2026.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from langgraph_sdk import get_client
from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
from slack_bolt.async_app import AsyncApp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("slack-bot")

GRAPH_ID = "design-studio"
WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))
RUN_CONFIG = {"configurable": {"channel": "slack"}}

app = AsyncApp(token=os.environ["SLACK_BOT_TOKEN"])
agent = get_client(
    url=os.environ.get("AGENT_URL", "http://localhost:2026"),
    api_key=os.environ["AGENT_API_KEY"],
)


# ---------- agent threads: one per Slack thread ----------------------------

def slack_key(channel: str, thread_ts: str) -> str:
    return f"{channel}:{thread_ts}"


async def agent_thread_for(channel: str, thread_ts: str) -> str:
    """Find the agent thread for this Slack thread, or start one."""
    key = slack_key(channel, thread_ts)
    found = await agent.threads.search(metadata={"slack_thread": key}, limit=1)
    if found:
        return found[0]["thread_id"]
    thread = await agent.threads.create(metadata={"slack_thread": key, "source": "slack"})
    return thread["thread_id"]


# ---------- running the agent and replying --------------------------------

def message_text(msg: dict) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


async def run_and_reply(thread_id: str, channel: str, thread_ts: str, **run_kwargs: Any) -> None:
    """Run the agent (new message or resume), then post its reply in Slack."""
    before = await agent.threads.get_state(thread_id)
    seen = len((before.get("values") or {}).get("messages", []))
    try:
        result = await agent.runs.wait(thread_id, GRAPH_ID, config=RUN_CONFIG, **run_kwargs)
    except Exception as exc:  # noqa: BLE001
        log.exception("run failed")
        await app.client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"⚠️ The run failed: {exc}")
        return
    if isinstance(result, dict) and result.get("__error__"):
        await app.client.chat_postMessage(
            channel=channel, thread_ts=thread_ts, text=f"⚠️ The run failed: {result['__error__'].get('message', result['__error__'])}"
        )
        return

    state = await agent.threads.get_state(thread_id)
    new_msgs = (state.get("values") or {}).get("messages", [])[seen:]

    # Files the agent asked to attach with upload_files
    files: list[str] = []
    for m in new_msgs:
        for call in m.get("tool_calls") or []:
            if call.get("name") == "upload_files":
                files += [p for p in call.get("args", {}).get("paths", []) if p not in files]

    # Final words: the last AI message with text
    reply = next((message_text(m) for m in reversed(new_msgs) if m.get("type") == "ai" and message_text(m).strip()), "")
    await post_reply(channel, thread_ts, reply, files)

    # Paused for a button? (choose_concept or publish approval)
    interrupts = [i for t in state.get("tasks", []) for i in t.get("interrupts", [])]
    if interrupts:
        await post_buttons(channel, thread_ts, thread_id, interrupts[0].get("value"))


async def post_reply(channel: str, thread_ts: str, text: str, files: list[str]) -> None:
    uploads = []
    for p in files:
        path = Path(p).resolve()
        if path.is_file() and path.is_relative_to(WORKSPACE):
            uploads.append({"file": str(path), "filename": path.name, "title": path.stem})
        else:
            log.warning("skipping attachment %s (not a file under %s)", p, WORKSPACE)
    if uploads:
        await app.client.files_upload_v2(
            channel=channel, thread_ts=thread_ts, file_uploads=uploads, initial_comment=text or None
        )
    elif text:
        await app.client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)


# ---------- buttons --------------------------------------------------------

async def post_buttons(channel: str, thread_ts: str, thread_id: str, value: Any) -> None:
    if isinstance(value, dict) and value.get("type") == "choose_concept":
        question = value.get("question") or "Which concept?"
        buttons = [
            {
                "type": "button",
                "action_id": f"concept-{i}",
                "text": {"type": "plain_text", "text": label[:75]},
                "value": json.dumps({"thread_id": thread_id, "choice": label[:1900]}),
            }
            for i, label in enumerate(value.get("options", []))
        ]
        text = question
    else:
        # HumanInTheLoopMiddleware (publish_design): {"action_requests": [{"name", "args"}...]}
        req = (value or {}).get("action_requests", [{}])[0] if isinstance(value, dict) else {}
        args = req.get("args", {})
        text = f"*Approve {req.get('name', 'this action')}?*"
        if req.get("name") == "publish_design":
            text = f"*Publish `{args.get('name')}` to the public channel?*\nCaption: {args.get('caption', '')}"
        payload = json.dumps({"thread_id": thread_id})
        buttons = [
            {"type": "button", "action_id": "approve", "style": "primary", "text": {"type": "plain_text", "text": "Approve"}, "value": payload},
            {"type": "button", "action_id": "reject", "style": "danger", "text": {"type": "plain_text", "text": "Reject"}, "value": payload},
        ]
    await app.client.chat_postMessage(
        channel=channel,
        thread_ts=thread_ts,
        text=text,
        blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": text}}, {"type": "actions", "elements": buttons}],
    )


async def handle_click(body: dict, resume: Any, note: str) -> None:
    """Replace the buttons with who clicked what, then resume the run."""
    channel = body["channel"]["id"]
    msg = body["message"]
    thread_ts = msg.get("thread_ts") or msg["ts"]
    thread_id = json.loads(body["actions"][0]["value"])["thread_id"]
    user = body["user"]["id"]
    await app.client.chat_update(
        channel=channel, ts=msg["ts"], text=f"{msg.get('text', '')}\n{note} by <@{user}>", blocks=[
            {"type": "section", "text": {"type": "mrkdwn", "text": f"{msg.get('text', '')}\n{note} by <@{user}>"}}
        ],
    )
    await run_and_reply(thread_id, channel, thread_ts, command={"resume": resume})


@app.action(re.compile(r"^concept-\d+$"))
async def on_concept(ack, body):
    await ack()
    choice = json.loads(body["actions"][0]["value"])["choice"]
    asyncio.create_task(handle_click(body, choice, f"✅ Chose *{choice}*"))


@app.action("approve")
async def on_approve(ack, body):
    await ack()
    asyncio.create_task(handle_click(body, {"decisions": [{"type": "approve"}]}, "✅ Approved"))


@app.action("reject")
async def on_reject(ack, body):
    await ack()
    resume = {"decisions": [{"type": "reject", "message": "A person rejected this in Slack. Don't publish it."}]}
    asyncio.create_task(handle_click(body, resume, "❌ Rejected"))


# ---------- @mentions ------------------------------------------------------

@app.event("app_mention")
async def on_mention(event, client):
    channel, ts = event["channel"], event["ts"]
    thread_ts = event.get("thread_ts") or ts
    text = re.sub(r"<@[A-Z0-9]+>", "", event.get("text", "")).strip()
    if not text:
        return
    try:
        await client.reactions_add(channel=channel, timestamp=ts, name="eyes")
    except Exception:  # noqa: BLE001 - reacting is nice-to-have
        pass
    thread_id = await agent_thread_for(channel, thread_ts)
    prompt = f"[Slack message from <@{event.get('user')}>] {text}"
    asyncio.create_task(run_and_reply(thread_id, channel, thread_ts, input={"messages": [{"role": "user", "content": prompt}]}))


@app.event("message")
async def ignore_other_messages():
    """Plain channel messages (without an @mention) are ignored."""


async def main() -> None:
    auth = await app.client.auth_test()
    log.info("Connected to Slack as %s in %s", auth["user"], auth["team"])
    await AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start_async()


if __name__ == "__main__":
    asyncio.run(main())
