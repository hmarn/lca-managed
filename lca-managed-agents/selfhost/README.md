# Self-hosting design-studio (no LangSmith Deployment)

This folder runs the course agent (design-studio) on **your own machine or VM**, for free.
It replaces `mda deploy` (which needs a paid LangSmith plan) with:

- **Aegra**: an open-source (Apache 2.0) agent server with the same API as LangGraph Platform
- **deepagents**: the open-source library under Managed Deep Agents
- **PostgreSQL + Redis** in Docker: threads, checkpoints and the run queue
- **Langfuse** (your self-hosted one): tracing

You only pay for Anthropic tokens.

Your course files are **not changed**. `mda dev` and `mda deploy` keep working exactly as before.

---

## 1. How it fits together

```
lca-managed/
├── langfuse/                     Langfuse (tracing UI, http://localhost:3000). Its own compose stack.
└── lca-managed-agents/           The course project
    ├── agent.py, identity.py     Course version (managed-deepagents), used by mda dev / mda deploy
    ├── tools/ middleware/ skills/ brand.json instructions.md data/
    │                             Shared: the self-hosted agent reuses these as they are
    ├── .env                      Course secrets (mda dev / mda deploy)
    └── selfhost/                 Everything for self-hosting (this folder)
        ├── graph.py              Builds the agent with open-source deepagents
        ├── notion.py             Loads Notion tools from the Notion MCP container
        ├── slack_publish.py      publish_design without LangSmith connections
        ├── auth.py               Requires an API key on every request
        ├── aegra.json            Tells Aegra where the graph and auth are
        ├── pyproject.toml, uv.lock   Server dependencies (separate from the course ones)
        ├── Dockerfile, Dockerfile.dockerignore, docker-compose.yml
        ├── Caddyfile             HTTPS for the VM
        ├── .env.example          Template for selfhost/.env
        ├── .env                  Server secrets (git-ignored, never commit it)
        └── test_client.py        Chat with the agent from your terminal
```

```
 you (test_client.py / Studio / your app)
        │  HTTP + header x-api-key
        ▼
 ┌──────────── selfhost compose (project "design-studio") ────────────┐
 │  agent  (Aegra + your graph)  ── port 2026 (localhost only)         │
 │    │  /workspace volume: designs/*.svg, out/*.png                   │
 │    ├── notion-mcp (Notion MCP server)     internal only             │
 │    ├── postgres  (threads, checkpoints)   internal only             │
 │    └── redis     (run queue)              internal only             │
 └─────────────────────────────────────────────────────────────────────┘
        │ traces (OTLP)
        ▼
 Langfuse compose (langfuse/)  http://localhost:3000
```

### Course version vs self-hosted version

| | `mda dev` / `mda deploy` | `selfhost/` |
| --- | --- | --- |
| Agent definition | `define_deep_agent` in `agent.py` | `create_deep_agent` in `selfhost/graph.py` |
| Server | LangSmith Agent Server (licensed) | Aegra (open source) |
| Sandbox for `render` | LangSmith sandbox | Shell inside the agent container (`/workspace`) |
| Skills | managed mount | `skills/` folder, mounted at `/skills/` |
| Notion (`tools/mcp.py`) | Notion's hosted MCP + user-owned connection (each person signs in) | `notion-mcp` container + one integration token (`NOTION_TOKEN`) |
| Slack publish | LangSmith connection | `SLACK_BOT_TOKEN` env var (optional) |
| Tracing | LangSmith | Langfuse |
| Schedules (`schedules/`) | Run by LangSmith after `mda deploy` | Aegra cron jobs, created with `sync_schedules.py` |
| Not ported | | Slack channel chat, per-user Notion sign-in, LangSmith identity |

**If you change `agent.py`** (new tool, new subagent, new middleware), make the same change in
`selfhost/graph.py`. Changes to `tools/`, `middleware/`, `skills/`, `brand.json` and
`instructions.md` are picked up automatically on the next rebuild.

---

## 2. Requirements

- Docker Desktop (Mac) or Docker Engine + Compose plugin (Linux VM)
- `uv` (only for running `test_client.py`)
- An Anthropic API key
- Optional: your Langfuse running (`langfuse/` folder) for traces

Docker memory: the agent stack needs about 1 GB. Langfuse needs much more. If you run both on your
Mac, give Docker Desktop at least 8 GB (Settings > Resources).

---

## 3. One-time setup (Mac)

All commands run from `lca-managed-agents/`.

**1. Create `selfhost/.env`** (already done for you; skip if it exists)
```bash
cp selfhost/.env.example selfhost/.env
openssl rand -hex 32    # paste into AGENT_API_KEY
openssl rand -hex 16    # paste into POSTGRES_PASSWORD
```
Then fill in `ANTHROPIC_API_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.

**2. Build and start**
```bash
docker compose -f selfhost/docker-compose.yml up -d --build
docker compose -f selfhost/docker-compose.yml ps     # agent should show "healthy"
curl http://localhost:2026/health
```

**3. Chat with it**
```bash
uv run --with langgraph-sdk python selfhost/test_client.py
```

### `selfhost/.env` reference

| Variable | Required | What it is |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | yes | Model key |
| `AGENT_MODEL` | no | Default `anthropic:claude-sonnet-4-6` |
| `AGENT_API_KEY` | yes | Clients must send it as header `x-api-key` |
| `POSTGRES_USER`, `POSTGRES_DB` | yes | Defaults `studio` |
| `POSTGRES_PASSWORD` | yes | Any strong value |
| `OTEL_TARGETS` | no | `LANGFUSE` to send traces, empty to turn tracing off |
| `OTEL_SERVICE_NAME` | no | Name shown in Langfuse (`design-studio`) |
| `LANGFUSE_BASE_URL` | with tracing | Mac: `http://host.docker.internal:3000` (not `localhost`) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | with tracing | From Langfuse > Settings > API Keys |
| `NOTION_TOKEN` | no | Notion internal integration secret (`ntn_...`). Empty = no Notion tools |
| `NOTION_MCP_AUTH_TOKEN` | with Notion | Password between the agent and the Notion container (`openssl rand -hex 32`) |
| `SLACK_BOT_TOKEN`, `PUBLIC_SLACK_CHANNEL_ID` | no | Leave empty to skip Slack posting |
| `DOMAIN` | VM only | Hostname Caddy gets an HTTPS certificate for |

After changing `.env`, apply it with `docker compose -f selfhost/docker-compose.yml up -d`
(no rebuild needed).

---

## 4. Everyday use

```bash
# start / stop (data is kept)
docker compose -f selfhost/docker-compose.yml up -d
docker compose -f selfhost/docker-compose.yml down

# after changing code (graph.py, tools/, skills/, brand.json, instructions.md ...)
docker compose -f selfhost/docker-compose.yml up -d --build

# logs
docker compose -f selfhost/docker-compose.yml logs -f agent
```

**Do I need to run Langfuse too?** Only if you want traces. The two stacks are independent:

| What you're doing | Langfuse compose | selfhost compose |
| --- | --- | --- |
| Course labs with `mda dev` | optional (traces) | not needed |
| Running the self-hosted agent | optional (traces) | yes |

### Chat client

```bash
uv run --with langgraph-sdk python selfhost/test_client.py                         # new conversation
uv run --with langgraph-sdk python selfhost/test_client.py "Make a stat card"      # start with a message
uv run --with langgraph-sdk python selfhost/test_client.py --thread <thread-id>    # continue one
```
Type your replies at the `🧑` prompt, `exit` to quit. When the agent wants to publish, it pauses and
asks `Approve? [y/N]`.

### Getting the designs

`/workspace` lives inside the agent container (a Docker volume), not in Finder.
```bash
docker compose -f selfhost/docker-compose.yml cp agent:/workspace ./workspace-copy
open workspace-copy          # designs/*.svg and out/*.png
```

### Traces

With `OTEL_TARGETS=LANGFUSE` and Langfuse running, open http://localhost:3000 and look for service
`design-studio`. If Langfuse is down, the agent still works; only the traces are lost.

### Notion (read your own documents)

The course connects Notion as a *user-owned* LangSmith connection. Self-hosted, a small
`notion-mcp` container runs Notion's open-source MCP server with **one** integration token, so the
agent reads the pages you shared with that integration, whoever is asking. Fine for an agent only
you use.

1. Go to https://www.notion.so/profile/integrations > **New integration** > type **Internal**.
   Give it **Read content** only. Copy the secret (`ntn_...`).
2. Put it in `selfhost/.env` as `NOTION_TOKEN=ntn_...` (and set `NOTION_MCP_AUTH_TOKEN` if empty).
3. In Notion, open the page (e.g. **Launch doc**) > `...` menu > **Connections** > add your integration.
   The agent can only see pages you add this way.
4. `docker compose -f selfhost/docker-compose.yml up -d --build`
5. Ask: *"Make a stat card from my Launch doc."* Its tools show up as `notion_API-...`.

If Notion isn't set up or is down, the agent still works without the Notion tools.

### Schedules (recurring work)

The course declares schedules in `schedules/*.py` with `define_schedule(...)`, and LangSmith runs
them after `mda deploy`. Self-hosted, Aegra has its own cron scheduler. `sync_schedules.py` copies
every `define_schedule(cron=..., timezone=..., prompt=...)` from `schedules/` into it, so
`schedules/` stays the one place you edit.

```bash
uv run --env-file selfhost/.env python selfhost/sync_schedules.py    # create / update all
```
To stop a schedule, move its file out of `schedules/` and run the sync again.
How to run each module: [`COURSE_WORK_RUN.md`](COURSE_WORK_RUN.md).

Run it again whenever you change a schedule file. Schedules only fire while the agent stack is
running (`up -d`). Each run starts a new thread; the card lands in `/workspace/out/`.

### Other clients

LangGraph Studio, Agent Chat UI or your own app can use `http://localhost:2026` with graph id
`design-studio`, as long as they send the `x-api-key` header. With the Python SDK:
```python
from langgraph_sdk import get_client
client = get_client(url="http://localhost:2026", api_key="<AGENT_API_KEY>")
```

---

## 5. Deploy to a free Oracle Cloud VM

**1. Create the VM** (Oracle Cloud console > Compute > Instances > Create)
- Image: Ubuntu 24.04 (or 22.04)
- Shape: **VM.Standard.A1.Flex, 2 OCPU, 12 GB** (stay at or under this to remain free)
- Add your SSH public key
- "Out of host capacity"? Try another availability domain or try again later.

**2. Open ports 80 and 443**
- Console: your VCN > Security Lists > Default > Add Ingress Rules: source `0.0.0.0/0`, TCP, ports `80`, `443`
- On the VM (Oracle's Ubuntu images block them by default):
```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

**3. Install Docker on the VM**
```bash
ssh ubuntu@<VM_PUBLIC_IP>
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu && exit     # log out and back in
```

**4. Copy the project** (from your Mac, inside `lca-managed/`)
```bash
rsync -av --exclude .venv --exclude .git --exclude .mda --exclude '.env*' \
  lca-managed-agents/ ubuntu@<VM_PUBLIC_IP>:~/lca-managed-agents/
scp lca-managed-agents/selfhost/.env ubuntu@<VM_PUBLIC_IP>:~/lca-managed-agents/selfhost/.env
```

**5. Adjust `selfhost/.env` on the VM**
```
DOMAIN=<VM-IP-with-dashes>.sslip.io       # e.g. 132-145-10-20.sslip.io
LANGFUSE_BASE_URL=<a Langfuse the VM can reach>   # or set OTEL_TARGETS= to turn tracing off
```
`host.docker.internal:3000` points at the VM itself, not your Mac, so local Langfuse won't receive
traces from the VM. Use Langfuse Cloud's free tier, or turn tracing off there.

**6. Start with HTTPS**
```bash
cd ~/lca-managed-agents
docker compose -f selfhost/docker-compose.yml --profile public up -d --build
curl https://<DOMAIN>/health
```

**7. Use it from your Mac**
```bash
AGENT_URL=https://<DOMAIN> uv run --with langgraph-sdk python selfhost/test_client.py
```

---

## 6. Security notes

- `AGENT_API_KEY` is the only thing protecting the server. Anyone with it can run the agent, spend
  your Anthropic credits and make it run shell commands inside its container. Never commit `selfhost/.env`.
- Port 2026 is bound to `127.0.0.1`, and Postgres/Redis are not published at all. On the VM,
  only Caddy (80/443) is public.
- Shell commands the agent runs get a minimal environment, so your API keys are not passed to them.

---

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `curl: (7) Failed to connect ... 2026` | Check `ps`. Still building or starting: wait. `Restarting`: read `logs --tail 80 agent` |
| Logs: `Permission denied: '/app/selfhost/aegra.json'` | Already fixed in the Dockerfile (`chmod -R a+rX /app`). Rebuild with `--build` |
| Logs: `AUTH_TYPE=custom but 'auth.path' is not set` | Same cause as above: the config couldn't be read |
| `401` from the server | `x-api-key` missing or not equal to `AGENT_API_KEY` |
| `AnthropicAuthenticationError` | Check `ANTHROPIC_API_KEY`, then `up -d` |
| No traces in Langfuse | Langfuse running? `OTEL_TARGETS=LANGFUSE`? `LANGFUSE_BASE_URL` uses `host.docker.internal`, not `localhost`? Keys from the right Langfuse project? Then `up -d` |
| Agent can't find Notion pages | `NOTION_TOKEN` set? Page shared with the integration (Connections)? Check `logs notion-mcp` |
| Agent says Slack isn't set up | Expected until `SLACK_BOT_TOKEN` and `PUBLIC_SLACK_CHANNEL_ID` are set |
| Code change not showing | Rebuild: `up -d --build` |
| Start completely fresh (deletes threads and designs) | `docker compose -f selfhost/docker-compose.yml down -v` |
