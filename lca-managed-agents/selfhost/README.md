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

Secrets (API keys, tokens, passwords) are not set here: they live in your OS keychain (`scripts/keychain set NAME`). See "Secrets" below.

After changing `.env` or a secret, apply it with `scripts/with-secrets docker compose -f selfhost/docker-compose.yml up -d`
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
scp lca-managed-agents/selfhost/.env ubuntu@<VM_PUBLIC_IP>:~/lca-managed-agents/selfhost/.env   # settings only, no secrets
```

**5. Adjust `selfhost/.env` on the VM**
```
DOMAIN=<VM-IP-with-dashes>.sslip.io       # e.g. 132-145-10-20.sslip.io
LANGFUSE_BASE_URL=<a Langfuse the VM can reach>   # or set OTEL_TARGETS= to turn tracing off
```
`host.docker.internal:3000` points at the VM itself, not your Mac, so local Langfuse won't receive
traces from the VM. Use Langfuse Cloud's free tier, or turn tracing off there.

**6. Put the secrets on the VM** (it has no keychain, so they go in a root-only file, never in the repo)
```bash
sudo install -d -m 700 /etc/lca-managed
sudo nano /etc/lca-managed/secrets.env     # ANTHROPIC_API_KEY=..., AGENT_API_KEY=..., POSTGRES_PASSWORD=..., SANDBOX_TOKEN=...
sudo chmod 600 /etc/lca-managed/secrets.env
```
Use new values for the VM (`python3 -c "import secrets; print(secrets.token_hex(32))"` for our own tokens),
not copies of your laptop's.

**7. Start with HTTPS** (loads the secrets only for this one command)
```bash
cd ~/lca-managed-agents
sudo sh -c 'set -a; . /etc/lca-managed/secrets.env; set +a; exec docker compose -f selfhost/docker-compose.yml --profile public up -d --build'
curl https://<DOMAIN>/health
```

**8. Use it from your Mac** (set `AGENT_API_KEY` on your Mac to the VM's value: `scripts/keychain set AGENT_API_KEY`)
```bash
AGENT_URL=https://<DOMAIN> scripts/with-secrets uv run --with langgraph-sdk python selfhost/test_client.py
```

---

## Secrets

No API key, token or password goes in `.env` or in the code. `scripts/keychain.py` keeps them
in the operating system's own password store, and `with-secrets` adds them to a command when it starts.

| Machine | Where secrets live | Commands |
| --- | --- | --- |
| macOS | Keychain | `scripts/keychain status`, `scripts/with-secrets <cmd>` |
| Linux desktop | Secret Service (GNOME Keyring or KWallet) | same as macOS |
| Windows | Credential Manager | `scripts\keychain.cmd status`, `scripts\with-secrets.cmd <cmd>` |
| Any OS (needs only [uv](https://docs.astral.sh/uv/)) | as above | `uv run scripts/keychain.py status`, `uv run scripts/keychain.py run -- <cmd>` |
| Server, VM, CI, container | no keychain: environment variables | see below |

First time on a new machine:
```bash
cp selfhost/.env.example selfhost/.env     # settings only
scripts/keychain set ANTHROPIC_API_KEY     # repeat for each secret you use (status lists them)
scripts/keychain status
```
Have an old `.env` with secrets in it? `scripts/keychain migrate` moves them into the keychain.

**Servers and CI (no keychain).** The tool notices there is no keychain and reads secrets from
environment variables instead; `scripts/keychain status` then says "Secrets from: environment".
Set them the way your platform does:
- **Linux VM (systemd):** a root-owned file such as `/etc/lca-managed/secrets.env` with `chmod 600`,
  loaded through `EnvironmentFile=` in the service unit. Never put it in the repo.
- **CI (GitHub Actions):** repository secrets, passed to the job as `env:`.
- **Cloud:** the provider's secret manager (for example OCI Vault, AWS Secrets Manager).

`SECRETS_SOURCE=env` forces this mode on any machine. `migrate`, `set` and `rotate` only work where a keychain exists.

## 6. Security notes

- `AGENT_API_KEY` is the only thing protecting the server. Anyone with it can run the agent, spend
  your Anthropic credits and make it run shell commands inside its container. Never commit `selfhost/.env`.
- Port 2026 is bound to `127.0.0.1`, and Postgres/Redis are not published at all. On the VM,
  only Caddy (80/443) is public.
- Shell commands the agent runs go to a separate sandbox container with no API keys and its own network.
- Secrets live in your OS keychain (or, on servers, the environment), never in `.env`; see "Secrets".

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
