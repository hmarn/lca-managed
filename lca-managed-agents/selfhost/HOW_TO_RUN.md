# Course work: how to run (self-hosted)

Run everything from `lca-managed-agents/`, with Docker Desktop open:
```bash
cd ~/Desktop/MyAgents/lca-managed/lca-managed-agents
```

## Everyday

| Do | Command |
| --- | --- |
| Start | `docker compose -f selfhost/docker-compose.yml up -d` |
| Start after code / data change | `docker compose -f selfhost/docker-compose.yml up -d --build` |
| Status | `docker compose -f selfhost/docker-compose.yml ps` |
| Logs | `docker compose -f selfhost/docker-compose.yml logs -f agent` |
| Stop (keeps data) | `docker compose -f selfhost/docker-compose.yml down` |

Never add `-v` to `down` (deletes threads and designs).

---

## Module 1: Design agent

### First-time setup
```bash
cp selfhost/.env.example selfhost/.env   # then fill in ANTHROPIC_API_KEY, AGENT_API_KEY, POSTGRES_PASSWORD
docker compose -f selfhost/docker-compose.yml up -d --build
curl http://localhost:2026/health
```

### Chat with the agent
```bash
uv run --with langgraph-sdk python selfhost/test_client.py                            # new chat
uv run --with langgraph-sdk python selfhost/test_client.py "Make a social card ..."   # start with a message
uv run --with langgraph-sdk python selfhost/test_client.py --thread <thread-id>       # continue a chat
```
- Type replies at `🧑`, `exit` to quit.
- Publish asks `Approve? [y/N]`.

### See the designs
```bash
docker compose -f selfhost/docker-compose.yml cp agent:/workspace ./workspace-copy
open workspace-copy/out        # PNGs (designs/ has the SVGs)
```

### Traces (Langfuse)
```bash
cd ../langfuse && docker compose up -d && cd ../lca-managed-agents
```
- `selfhost/.env`: `OTEL_TARGETS=LANGFUSE`
- Open http://localhost:3000, service `design-studio`

### After editing course files
| Changed | Do |
| --- | --- |
| `tools/`, `skills/`, `middleware/`, `brand.json`, `instructions.md`, `data/` | `up -d --build` |
| `agent.py` | Copy the same change into `selfhost/graph.py`, then `up -d --build` |
| `sandbox/setup.sh` (new package) | `uv add --directory selfhost <package>`, then `up -d --build` |
| `selfhost/.env` | `up -d` |

---

## Module 2: Sandbox, Notion, Schedules

### Task 1: Work like Real Computer (with Sandbox)
Already built in (commands run inside the agent container). Test:
```bash
uv run --with langgraph-sdk python selfhost/test_client.py "Make a social card announcing our spring sale"
```
A PNG in `workspace-copy/out` means rendering works.

### Task 2: Work from Your Own Documents (with Notion)
One time:
1. Notion > Settings > **Connections** > New connection: `design-studio`, **API token**
2. `selfhost/.env`: `NOTION_TOKEN=ntn_...`
3. `docker compose -f selfhost/docker-compose.yml up -d --build`

Each page the agent should read: page **•••** > **Connections** > add `design-studio`.

```bash
uv run --with langgraph-sdk python selfhost/test_client.py "Make a stat card from my Launch doc"
```
Not finding the page? `docker compose -f selfhost/docker-compose.yml logs --tail 40 notion-mcp`

### Task 3: Add Repitation (Schedule weekly stats card)
Files: `data/weekly_metrics.csv`, `schedules/weekly_stats_card.py`

Test the tool:
```bash
uv run --with langgraph-sdk python selfhost/test_client.py "Make this week's stats card."
```

Load / update the schedule (after any change in `schedules/`):
```bash
uv run --env-file selfhost/.env python selfhost/sync_schedules.py
```

Change the time: edit `cron` in `schedules/weekly_stats_card.py`, then sync again.

| Cron | Runs |
| --- | --- |
| `0 9 * * 1` | Mondays 9:00am |
| `25 19 * * *` | Daily 7:25pm (testing) |

Check it ran:
```bash
docker compose -f selfhost/docker-compose.yml logs --since 15m agent | grep -i cron
docker compose -f selfhost/docker-compose.yml cp agent:/workspace ./workspace-copy
open workspace-copy/out        # weekly-stats.png
```

Stop it: move the file out of `schedules/`, then sync again.

Notes:
- Fires only while Docker is running.
- `cron_id None` in the output is fine.
- `data/weekly_metrics.csv` changed? `up -d --build`.

---

## Module 3: Slack

Self-hosted stand-in for `channels/slack.py`: the `slack-bot` container (`selfhost/slack_bot.py`).
@mention -> agent run -> reply + PNGs in the thread. Concepts and publish approvals are buttons.

### Task 1: Move into Slack

One-time setup:
1. https://api.slack.com/apps > **Create New App** > **From a manifest** > your workspace
   > paste `selfhost/slack-app-manifest.yml` > Create
2. **Basic Information** > App-Level Tokens > **Generate**, scope `connections:write`
   > copy `xapp-...`
3. **Install App** > Install to workspace > copy **Bot User OAuth Token** `xoxb-...`
4. `selfhost/.env`:
   ```
   SLACK_APP_TOKEN=xapp-...
   SLACK_BOT_TOKEN=xoxb-...
   PUBLIC_SLACK_CHANNEL_ID=C...
   ```
   Channel ID: open `#announcements` > channel name > bottom of **About**.
5. In Slack: `/invite @Design Studio` in `#design-requests` and `#announcements`.

Start / stop with Slack:
```bash
docker compose -f selfhost/docker-compose.yml --profile slack up -d --build
docker compose -f selfhost/docker-compose.yml logs -f slack-bot     # "Connected to Slack as ..."
docker compose -f selfhost/docker-compose.yml --profile slack down
```

Try it in `#design-requests`:
```text
@Design Studio make a quote card from this review: "Fast, friendly, and exactly what I needed." It's from Sam R.
```
- 👀 reaction, then the reply + PNG in the thread.
- Continue: @mention again in the same thread.
- Concepts: one button each. Publishing: **Approve / Reject**.

Not responding? `docker compose -f selfhost/docker-compose.yml logs --tail 40 slack-bot agent`

### Stretch: Deliver the weekly card to Slack
1. `schedules/weekly_stats_card.py`: add to the prompt `Attach the PNG to your reply.` and add:
   ```python
   deliver_to={
       "channel": "slack",
       "to": {"type": "provider_conversation", "conversation_id": "C..."},  # #design-requests ID
   },
   ```
2. Restart the bot and sync:
   ```bash
   docker compose -f selfhost/docker-compose.yml --profile slack up -d --build
   uv run --env-file selfhost/.env python selfhost/sync_schedules.py      # "... -> Slack C..."
   ```
3. At the fire time the card + PNG is posted in `#design-requests` (within ~30 s of the run finishing).

Check: `docker compose -f selfhost/docker-compose.yml logs --since 15m slack-bot | grep -i deliver`

### Stretch: Web app (request designs outside Slack)
Streamlit page `selfhost/web_app.py`: chat, PNGs, concept buttons, Approve / Reject.
The API key stays on the server (Custom Frontend lesson, Python option).

```bash
docker compose -f selfhost/docker-compose.yml --profile web up -d --build
open http://localhost:8501
```
With Slack too: `--profile slack --profile web`.
Stop: `docker compose -f selfhost/docker-compose.yml --profile web down`

### Stretch: HTTP channel (webhooks -> draft graphics)
Another service POSTs JSON to the Slack bot; the draft + PNG appears in `#design-requests`.
Needs the bot: `--profile slack`. `selfhost/.env`: `WEBHOOK_SECRET`, `WEBHOOK_SLACK_CHANNEL_ID` (already set).

```bash
docker compose -f selfhost/docker-compose.yml --profile slack up -d --build
SECRET=$(grep ^WEBHOOK_SECRET= selfhost/.env | cut -d= -f2)

# a fake Shopify "new product" event
curl -X POST http://localhost:8787/webhooks/shopify \
  -H "Content-Type: application/json" -H "X-Webhook-Secret: $SECRET" \
  -d '{"event": "product_created", "product": {"name": "Ollio Fresh Bowls", "price": "$24", "launch": "April 15"}}'

# optional: say exactly what to make
curl -X POST http://localhost:8787/webhooks/reviews \
  -H "Content-Type: application/json" -H "X-Webhook-Secret: $SECRET" \
  -d '{"request": "Make a quote card", "rating": 5, "author": "Sam R.", "text": "Fast, friendly, and exactly what I needed."}'
```
- Reply `202 accepted` = OK. Slack: "📥 New *shopify* event", then the draft in its thread (1 to 3 min).
- `401` = wrong secret. Logs: `docker compose -f selfhost/docker-compose.yml logs --tail 40 slack-bot`

