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
