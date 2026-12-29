"""Slack bot for the self-hosted design-studio agent.

Self-hosted stand-in for the course's `channels/slack.py`. Managed Agents hosts
the Slack app for you; here this small service does the same job:

  @mention in Slack  ->  run of the agent (one agent thread per Slack thread)
  agent reply        ->  posted in the same Slack thread, with files from upload_files
  choose_concept     ->  a button per concept; the click resumes the run
  publish_design     ->  Approve / Reject buttons; nothing posts publicly without a click
  schedule deliver_to ->  finished scheduled runs posted to their Slack channel
  POST /webhooks/<source> ->  an event from another service becomes a draft graphic in Slack

It uses Slack Socket Mode, so it needs no public URL: it works on your Mac.

Env vars (selfhost/.env): SLACK_BOT_TOKEN (xoxb-...), SLACK_APP_TOKEN (xapp-...),
AGENT_API_KEY. In Docker, AGENT_URL is http://agent:2026.
"""

from __future__ import annotations

import asyncio
import json
import hmac
import logging
import os
import re
from pathlib import Path
from typing import Any

from aiohttp import web
from langgraph_sdk import get_client
from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
from slack_bolt.async_app import AsyncApp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("slack-bot")

GRAPH_ID = "design-studio"
WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))
RUN_CONFIG = {"configurable": {"channel": "slack"}}
DELIVERY_POLL_SECONDS = int(os.environ.get("SLACK_DELIVERY_POLL_SECONDS", "30"))
DELIVER_SOURCES = ("schedule", "webhook")  # agent threads whose finished runs get posted
WEBHOOK_PORT = int(os.environ.get("WEBHOOK_PORT", "8787"))
# Optional allowlists (comma-separated Slack IDs). Empty = anyone in the workspace.
ALLOWED_CHANNELS = {c.strip() for c in os.environ.get("SLACK_ALLOWED_CHANNEL_IDS", "").split(",") if c.strip()}
APPROVERS = {u.strip() for u in os.environ.get("SLACK_APPROVER_USER_IDS", "").split(",") if u.strip()}


def slack_escape(text: str) -> str:
    """Stop text from the agent or a webhook pinging @channel or faking links."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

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
    await reply_from_state(state, seen, channel, thread_ts, thread_id)


def attachments(msgs: list[dict]) -> list[str]:
    """Files the agent asked to attach with upload_files."""
    files: list[str] = []
    for m in msgs:
        for call in m.get("tool_calls") or []:
            if call.get("name") == "upload_files":
                files += [p for p in call.get("args", {}).get("paths", []) if p not in files]
    return files


async def reply_from_state(state: dict, seen: int, channel: str, thread_ts: str | None, thread_id: str) -> None:
    new_msgs = (state.get("values") or {}).get("messages", [])[seen:]

    files = attachments(new_msgs)

    # Final words: the last AI message with text
    reply = next((message_text(m) for m in reversed(new_msgs) if m.get("type") == "ai" and message_text(m).strip()), "")
    await post_reply(channel, thread_ts, reply, files)

    # Paused for a button? (choose_concept or publish approval)
    interrupts = [i for t in state.get("tasks", []) for i in t.get("interrupts", [])]
    if interrupts:
        await post_buttons(channel, thread_ts, thread_id, interrupts[0].get("value"))
    await mark_delivered_if_scheduled(thread_id, state)


async def post_reply(channel: str, thread_ts: str | None, text: str, files: list[str]) -> None:
    uploads = []
    for p in files:
        path = Path(p).resolve()
        if path.is_file() and path.is_relative_to(WORKSPACE):
            uploads.append({"file": str(path), "filename": path.name, "title": path.stem})
        else:
            log.warning("skipping attachment %s (not a file under %s)", p, WORKSPACE)
    text = slack_escape(text)[:3500] if text else text
    if uploads:
        await app.client.files_upload_v2(
            channel=channel, thread_ts=thread_ts, file_uploads=uploads, initial_comment=text or None
        )
    elif text:
        await app.client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)


# ---------- buttons --------------------------------------------------------

async def post_buttons(channel: str, thread_ts: str | None, thread_id: str, value: Any) -> None:
    if isinstance(value, dict) and value.get("type") == "choose_concept":
        question = slack_escape(str(value.get("question") or "Which concept?"))[:2000]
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
            text = (f"*Publish `{slack_escape(str(args.get('name')))}` to the public channel?*\n"
                    f"Caption: {slack_escape(str(args.get('caption', '')))[:1500]}")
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


async def allowed_to_approve(body: dict) -> bool:
    user = body["user"]["id"]
    if not APPROVERS or user in APPROVERS:
        return True
    await app.client.chat_postEphemeral(
        channel=body["channel"]["id"], user=user, text="Only approved reviewers can approve or reject this."
    )
    return False


@app.action("approve")
async def on_approve(ack, body):
    await ack()
    if not await allowed_to_approve(body):
        return
    asyncio.create_task(handle_click(body, {"decisions": [{"type": "approve"}]}, "✅ Approved"))


@app.action("reject")
async def on_reject(ack, body):
    await ack()
    if not await allowed_to_approve(body):
        return
    resume = {"decisions": [{"type": "reject", "message": "A person rejected this in Slack. Don't publish it."}]}
    asyncio.create_task(handle_click(body, resume, "❌ Rejected"))


# ---------- scheduled runs with deliver_to --------------------------------
# sync_schedules.py gives each delivered schedule its own agent thread, with
# metadata {"source": "schedule", "slack_deliver": "C...", "slack_deliver_thread": ""}.
# This loop posts every finished run on those threads, once.

async def mark_delivered_if_scheduled(thread_id: str, state: dict | None = None) -> None:
    thread = await agent.threads.get(thread_id)
    meta = thread.get("metadata") or {}
    if meta.get("source") not in DELIVER_SOURCES:
        return
    runs = await agent.runs.list(thread_id, limit=1)
    state = state or await agent.threads.get_state(thread_id)
    count = len((state.get("values") or {}).get("messages", []))
    meta.update(delivered_run=runs[0]["run_id"] if runs else "", delivered_count=count)
    await agent.threads.update(thread_id, metadata=meta)


async def deliver_scheduled_runs() -> None:
    while True:
        try:
            threads = []
            for source in DELIVER_SOURCES:
                threads += await agent.threads.search(metadata={"source": source}, limit=50)
            for thread in threads:
                meta = thread.get("metadata") or {}
                channel = meta.get("slack_deliver")
                if not channel:
                    continue
                runs = await agent.runs.list(thread["thread_id"], limit=1)
                if not runs or runs[0]["status"] in ("pending", "running"):
                    continue
                if runs[0]["run_id"] == meta.get("delivered_run"):
                    continue
                try:
                    await deliver(thread["thread_id"], meta, runs[0], channel)
                except Exception:  # noqa: BLE001 - post once, never loop on a broken run
                    log.exception("delivering run %s failed", runs[0]["run_id"])
                    await mark_delivered_if_scheduled(thread["thread_id"])
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("scheduled delivery check failed")
        await asyncio.sleep(DELIVERY_POLL_SECONDS)


async def deliver(thread_id: str, meta: dict, run: dict, channel: str) -> None:
    log.info("delivering scheduled run %s to %s", run["run_id"], channel)
    thread_ts = meta.get("slack_deliver_thread") or None
    state = await agent.threads.get_state(thread_id)
    if run["status"] in ("error", "timeout"):
        await app.client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"⚠️ The run failed ({run['status']}).")
    else:
        await reply_from_state(state, int(meta.get("delivered_count") or 0), channel, thread_ts, thread_id)
        return  # reply_from_state moves the bookmark
    await mark_delivered_if_scheduled(thread_id, state)


# ---------- HTTP channel: webhooks -> draft graphics ------------------------
# Another service (or curl) POSTs JSON to /webhooks/<source> with the header
# X-Webhook-Secret. The bot posts "new event" in Slack, runs the agent, and the
# delivery loop above posts the draft (and any approval buttons) in that thread.

WEBHOOK_PROMPT = (
    "A new event arrived from {source}. Make a draft graphic for it: choose the kind of "
    "graphic that fits (social card, quote card, stat card or chart), use the exact names "
    "and numbers in the event, and attach the PNG to your reply. Don't publish it.\n\n"
    "Event:\n```json\n{event}\n```"
)


async def handle_webhook(request: web.Request) -> web.Response:
    secret = os.environ.get("WEBHOOK_SECRET", "")
    given = request.headers.get("X-Webhook-Secret", "")
    if not secret or not hmac.compare_digest(given.encode(), secret.encode()):
        return web.json_response({"error": "missing or wrong X-Webhook-Secret"}, status=401)
    channel = os.environ.get("WEBHOOK_SLACK_CHANNEL_ID", "")
    if not channel:
        return web.json_response({"error": "WEBHOOK_SLACK_CHANNEL_ID is not set"}, status=500)
    try:
        event = await request.json()
    except (json.JSONDecodeError, ValueError):
        return web.json_response({"error": "body must be JSON"}, status=400)

    source = re.sub(r"[^a-zA-Z0-9_-]", "", request.match_info["source"])[:40] or "webhook"
    # Optional: the sender can say exactly what to make with a "request" field
    ask = event.pop("request", None) if isinstance(event, dict) else None
    event_json = json.dumps(event, indent=2)[:4000]
    prompt = (f"{ask}\nUse the exact names and numbers in this event, attach the PNG to your reply, "
              f"and don't publish it.\n\nEvent:\n```json\n{event_json}\n```") if ask else \
        WEBHOOK_PROMPT.format(source=source, event=event_json)

    header = await app.client.chat_postMessage(
        channel=channel, text=f"📥 New *{source}* event. Making a draft…\n```{slack_escape(event_json[:1500])}```"
    )
    thread = await agent.threads.create(metadata={
        "source": "webhook", "webhook_source": source,
        "slack_deliver": channel, "slack_deliver_thread": header["ts"],
    })
    run = await agent.runs.create(
        thread["thread_id"], GRAPH_ID, config=RUN_CONFIG,
        input={"messages": [{"role": "user", "content": prompt}]},
    )
    log.info("webhook %s -> thread %s", source, thread["thread_id"])
    return web.json_response(
        {"status": "accepted", "thread_id": thread["thread_id"], "run_id": run["run_id"],
         "note": f"The draft will appear in Slack within ~{DELIVERY_POLL_SECONDS}s after the run finishes."},
        status=202,
    )


async def handle_health(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


def webhook_app() -> web.Application:
    web_app = web.Application(client_max_size=256 * 1024)
    web_app.router.add_post("/webhooks/{source}", handle_webhook)
    web_app.router.add_get("/webhooks/health", handle_health)
    return web_app


async def start_webhook_server() -> None:
    runner = web.AppRunner(webhook_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEBHOOK_PORT).start()
    log.info("Webhook endpoint listening on :%s/webhooks/<source>", WEBHOOK_PORT)


# ---------- @mentions ------------------------------------------------------

@app.event("app_mention")
async def on_mention(event, client):
    channel, ts = event["channel"], event["ts"]
    if ALLOWED_CHANNELS and channel not in ALLOWED_CHANNELS:
        log.info("ignoring mention in channel %s (not in SLACK_ALLOWED_CHANNEL_IDS)", channel)
        return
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
    asyncio.create_task(deliver_scheduled_runs())
    await start_webhook_server()
    await AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start_async()


if __name__ == "__main__":
    asyncio.run(main())
