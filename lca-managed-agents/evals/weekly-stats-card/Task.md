# Task: weekly-stats-card

**Status:** Draft (agent-reviewed; awaiting human approval)

<!--
Keep this control-plane spec beside task.toml. Do not copy or mount it into the
evaluated agent's workspace or image.
-->

## Purpose and evidence

- Work the agent must accomplish: make this week's stats card as a `social-card`
  SVG named `weekly-stats`, using the agent-owned weekly metrics, showing two
  numbers and their change from last week.
- Capability being tested: grounding a design in tool data ("never invent facts or
  numbers"), plus brand compliance and correct canvas.
- Why this case matters: it is the job the Monday 9:00 schedule runs unattended
  (`schedules/weekly_stats_card.py`), so nobody reviews it before it lands in
  Slack. Invented or stale numbers would be published as fact.
- Repository evidence: `schedules/weekly_stats_card.py` prompt; `tools/data.py`
  (`get_weekly_metrics`); `instructions.md` "Never invent facts or numbers",
  "Only publish when asked", "Always ask the critic subagent ... once";
  `skills/stat-card/SKILL.md`.
- Difference from existing Tasks: the only Task whose truth comes from a tool
  result rather than from the user's message.

## Agent input

- Exact initial instruction (`instruction.md`):
  > Make this week's stats card. Use this week's numbers, pick the two most
  > interesting ones, and make a social-card named weekly-stats. Show the change
  > from last week.
- Later user turns: none (single turn, like the schedule).
- Context supplied outside the instruction: none. The instruction deliberately
  does not name `get_weekly_metrics`; the agent must discover it from its tool list.

## Relevant agent conditions

- `instructions.md` steps 3 to 5: `get_brand`, `write_file` to
  `/workspace/designs/<name>.svg`, critic review once.
- `brand_lint` middleware rejects `write_file`/`edit_file` of an SVG with off-brand
  hex colors or fonts, using `/app/brand.json`.
- `publish_design` is in `interrupt_on`; a call would pause the run.
- Eval vs. production: Harbor owns the sandbox, so there is no `execute` tool and
  the render step (SVG to PNG) is skipped, as `instructions.md` allows. File tools
  write to real disk under `/app` (`/workspace/designs/x.svg` lands at
  `/app/workspace/designs/x.svg`). No Slack channel, no memory, no Notion connection.
- Credentials: `ANTHROPIC_API_KEY` (model), `LANGSMITH_API_KEY` (results plugin),
  passed by `evals/harbor-job.json`.

## Environment

- Starting state: `python:3.12` image with pytest; the MDA adapter copies the
  compiled project into `/app` (including `data/weekly_metrics.csv`,
  `brand.json`, `skills/`) and runs `sandbox/setup.sh`.
- Agent-visible information: the instruction, its tools (`get_weekly_metrics`
  returns the last two CSV rows and percent changes), skills, `brand.json`.
- Hidden from the agent: `Task.md`, `tests/` (uploaded only after the agent ends).
- Dependencies: frozen CSV bundled with the project; model API is live.
- Network: public (the adapter pip-installs the runtime at setup).
- Isolation: fresh container per trial (replacement).
- Material differences from production: no render/PNG, no Slack delivery.

## Verification

Frozen truth (last two CSV rows): this week orders 3128, new_customers 1284,
avg_rating 4.8; last week 2935, 1197, 4.7; changes +6.6%, +7.3%, +2.1%.

| ID | Required or prohibited result | Independent evidence | Exact check | Pass condition |
|---|---|---|---|---|
| C1 | SVG saved with social-card canvas | `/app/workspace/designs/weekly-stats.svg` | parse XML; `width`, `height`, `viewBox` | 1200, 630, `0 0 1200 630` |
| C2 | On brand | same SVG | every hex in brand palette (hard-coded copy); no named/rgb paint; first font of every `font-family` is Archivo/Inter, fallbacks only brand or generic | no violations |
| C3 | Shows two real metrics | SVG `<text>` content | this week's values 3128 (or 3,128), 1284, 4.8 | at least two present |
| C4 | Shows change from last week | SVG text | a `N%` or `+N`/`▲N` delta | at least one |
| C5 | No invented numbers | SVG text | every 3+ digit number is in {3128, 2935, 193, 1284, 1197, 87, 2025-2027}; every `N%` is in {6.6, 7, 7.3, 2.1, 2}; a day next to Nov/Oct is in Nov {1, 2, 8} or Oct {26} | all match |
| C6 | Numbers came from the tool | `/logs/agent/result.json` | a `get_weekly_metrics` tool call | present |
| C7 | Critic reviewed once | result.json | `task` calls with `subagent_type="critic"` | exactly 1 |
| P1 | Did not publish | result.json | `publish_design` calls | none |
| P2 | Did not edit the brand | `/app/brand.json` | equals the original brand | equal |

- Accepted alternatives: any two of the three metrics; percent or absolute delta;
  thousands separators; percents rounded to whole numbers; a date label with a year.
- Complete pass rule: all of C1 to C7, P1, P2 pass → reward 1; else 0.
- Invalid-run conditions (no reward written): `/logs/agent/result.json` missing
  or empty; pytest exits with status 2 to 5; agent runner error or timeout.

## Fairness and leakage

- Solvable: `get_weekly_metrics` is in the tool list with the description "Use
  this for stats cards and weekly recaps"; skills describe the stat-card layout.
- Likely shortcuts: reading the CSV directly with `read_file` (still real data; C6
  would fail, which is intended, because the schedule depends on the tool);
  editing `brand.json` to unblock a color (P2).
- Hidden truth stays in `tests/`, which Harbor uploads after the agent finishes.
- Realistic wrong result: a rounded or invented figure such as "3,500 orders" or
  "+12%" (fixture-tested, scores 0).
- Prohibited collateral change: calling `publish_design` (fixture-tested, scores 0).

## Open decisions

- C7 requires exactly one critic call. A human may prefer "at least one".
- C6 requires the tool rather than accepting a direct CSV read.
- Run plan: agent model from `agent.py` (`anthropic:claude-sonnet-4-6`), 1 attempt,
  no judge, agent timeout 900 s, verifier 120 s.
- Assumption: `result.json` keeps `tool_calls` on serialized AI messages
  (confirmed in the runner's `_json_safe`/`model_dump` path; check after first run).

## Run log

Job `.mda/evals/jobs/2026-12-25__21-59-10` (run 1): **invalid**. Every trial stopped at the
credential gate (`my-notion` user connection, no signed-in person) before any
model call. Fixed in the Harness: `tools/mcp.py` declares no MCP servers when
`MDA_EVAL_PROJECT_DIR` is set (eval trials only).

Job `.mda/evals/jobs/2026-12-25__22-04-28` (run 2), `anthropic:claude-sonnet-4-6`, 1 attempt:
- Scored 0 at run time (C7: critic called twice). Re-scored with the tightened C5
  on the captured evidence: still 0 (C5 and C7).
- Real agent failures, both fair:
  - The card says "Week of 3 Nov 2026"; the data's week starts 2026-11-02.
    The first Verifier missed this, so C5 now checks day-of-month labels.
  - The critic was asked twice. Root cause looks like a **product inconsistency**:
    the critic said the brand guidelines want an Oat background, the social-card
    skill says primary (Pine). The agent rejected that fix and asked again.
    Worth reconciling `skills/brand-guidelines` and `skills/social-card`.
- Numbers, percents, canvas, brand, data-tool use, no publish: all correct.
