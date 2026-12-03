# lca-managed: my agent workspace

This folder holds my LangChain Academy **Managed Deep Agents** course agent (design-studio),
plus everything I use to **trace** it and **run it myself for free**.

```
lca-managed/
├── README.md                  ← you are here
├── langfuse/                  Tracing UI (self-hosted Langfuse)
└── lca-managed-agents/        The course agent
    ├── agent.py, tools/, skills/, ...   Course code (Managed Agent)
    └── selfhost/              Runs the same agent on Aegra (free, no LangSmith Deployment)
```

---

## The four pieces

### 1. Managed Agent (the course)
`lca-managed-agents/` is the course starter repo. The agent is defined with
`define_deep_agent` (managed-deepagents) and runs on **LangSmith**:

- `mda dev`: runs it locally for the labs
- `mda deploy`: deploys it to LangSmith Deployment (needs a paid LangSmith plan, which I'm skipping)

LangSmith provides the sandbox, skills mount, database and Slack connections.

### 2. Langfuse (tracing)
`langfuse/` is a self-hosted Langfuse started with Docker Compose. It shows every run of the agent:
model calls, tool calls, tokens, cost and timing.

- UI: http://localhost:3000
- Used by both `mda dev` (via OpenTelemetry settings in `lca-managed-agents/.env`) and the
  self-hosted agent (via `OTEL_TARGETS=LANGFUSE` in `selfhost/.env`)
- Optional: the agents work without it, you just don't get traces

### 3. Aegra (self-hosted agent server)
`lca-managed-agents/selfhost/` runs the **same agent** without LangSmith Deployment:

- **Aegra**: open-source server with the same API as LangGraph Platform
- **deepagents**: open-source library, replaces `define_deep_agent`
- **PostgreSQL + Redis**: threads, checkpoints and the run queue, in Docker
- Reuses the course `tools/`, `middleware/`, `skills/`, `brand.json`, `instructions.md`
- Server: http://localhost:2026 (needs header `x-api-key`)
- Cost: only Anthropic tokens

Full guide: [`lca-managed-agents/selfhost/README.md`](lca-managed-agents/selfhost/README.md)

### 4. Oracle Cloud VM (future)
The plan for putting the self-hosted agent online, free:

- Oracle Cloud **Always Free** VM: Ampere A1, 2 OCPU, 12 GB, Ubuntu
- Same `selfhost/` Docker setup, plus **Caddy** for free HTTPS
- Steps: section 5 of `selfhost/README.md`
- Note: Langfuse on my Mac can't receive traces from the VM. Use Langfuse Cloud's free tier there,
  or turn tracing off.

---

## How they connect

```
            ┌──────────────── on my Mac ────────────────┐
 course     │  mda dev ──────────────┐                   │
 labs   ───►│  (LangSmith runtime)   │ traces            │
            │                        ▼                   │
            │                   Langfuse :3000           │
            │                        ▲                   │
 my own     │  selfhost (Aegra) ─────┘ traces            │
 testing ──►│  :2026  + Postgres + Redis                 │
            └────────────────────────────────────────────┘

 future:  selfhost on Oracle VM ──► https://<domain> (Caddy)
```

---

## Which one do I run?

| I want to... | Run |
| --- | --- |
| Do a course lab | `cd lca-managed-agents && mda dev` |
| See traces | `cd langfuse && docker compose up -d` (optional, any time) |
| Use my agent for free, outside the course | `cd lca-managed-agents && docker compose -f selfhost/docker-compose.yml up -d` |
| Chat with the self-hosted agent | `cd lca-managed-agents && uv run --with langgraph-sdk python selfhost/test_client.py` |

`mda dev` and the self-hosted agent are **alternatives**: both run the same agent, so I only need
one at a time. Langfuse is independent and only needed for traces.

## Keeping the two agent versions in sync
- Changes to `tools/`, `middleware/`, `skills/`, `brand.json`, `instructions.md`: shared, just
  rebuild selfhost (`up -d --build`).
- Changes to `agent.py` (new tool, subagent, middleware): copy the same change into
  `selfhost/graph.py`.
- New sandbox packages in `sandbox/setup.sh`: add them to `selfhost/pyproject.toml` too
  (`uv add --directory selfhost <package>`).

## Secrets (never commit)
- `lca-managed-agents/.env`: course keys (LangSmith, Anthropic, Langfuse)
- `lca-managed-agents/selfhost/.env`: self-hosted server keys (Anthropic, `AGENT_API_KEY`, Postgres, Langfuse)
- `langfuse/.env` (if present): Langfuse's own settings
