---
name: design-studio-world
description: Use with langchain-eval-engineering when generating Task Specs or building Harbor eval Tasks for the Design Studio managed deep agent (Ollio brand). Contains how MDA eval trials run this agent, where its outputs land, reusable Verifier helpers, and known pitfalls.
---

# Design Studio World Knowledge

Read `langchain-eval-engineering` first. This skill records how its guidance
applies to this project. Status: created during the first three Tasks; the
user has not reviewed it yet.

## Start here

- Agent: `agent.py` (`define_deep_agent`, model `anthropic:claude-sonnet-4-6`),
  rules in `instructions.md` ("Your standards" is the main source of Task ideas),
  brand data in `brand.json`, skills in `skills/`.
- Tasks live directly under `evals/<task-id>/` (MDA layout). The job config is
  `evals/harbor-job.json` (user-owned). `.mda/evals/` is generated: never edit it.
- Run from the project root:
  ```bash
  HARBOR_LANGSMITH_DATASET=mda-lca-managed-agents-evals \
  PYTHONPATH=.mda/evals/harbor-adapter \
  scripts/with-secrets uv run --env-file .env --python 3.12 --with 'harbor[langsmith]==0.21.0' harbor run \
    --config evals/harbor-job.json --yes \
    --plugin mda_harbor.job_plugin:MDAJobPlugin \
    --plugin mda_harbor.langsmith_plugin:LangSmithPlugin
  ```
  About 7 to 8 minutes for 3 trials. Jobs land in `.mda/evals/jobs/<timestamp>/`.
  Note: `uv run --python 3.12` re-creates the project `.venv` with 3.12.
  Secrets come from the OS keychain through `scripts/with-secrets` (see selfhost/README.md, "Secrets");
  without it the LangSmith plugin stops with "LANGSMITH_API_KEY is required".

## How a trial runs this agent (verified in run evidence)

- The adapter copies the compiled project to `/app`, pip-installs the runtime,
  and runs `sandbox/setup.sh`. Then `python_runner.py` invokes the graph once
  with `instruction.md` as the only user message.
- **No sandbox**: Harbor owns the container, so there is no `execute` tool and
  the render step (SVG to PNG) never happens. Don't write Tasks that need PNGs.
- **File tools write real disk under `/app`**: agent path
  `/workspace/designs/x.svg` lands at `/app/workspace/designs/x.svg`.
  `/skills/...` reads resolve to the project's `skills/`.
- The final graph state goes to `/logs/agent/result.json`: `messages` list,
  AI messages with `tool_calls` (`name`, `args`). Subagent use shows as a `task`
  call with `args.subagent_type` (e.g. `critic`).
- Use `verifier.environment_mode = "shared"` (the default in Harbor 0.21.0 when no
  verifier environment is set) so `tests/` can read `/app` and `/logs/agent`.
- **User connections block runs**: with no signed-in person, any per-user
  connection stops the run at the credential gate before the first model call
  ("I cannot continue because these integrations require an authenticated
  user"). `tools/mcp.py` now declares no servers when `MDA_EVAL_PROJECT_DIR` is
  set. A test `identity.json` would not help: the gate would then look up a real
  grant and interrupt. Tasks that need Notion need a different design (a frozen or
  simulated MCP server); none exist yet.
- `publish_design` is in `interrupt_on`; a call would pause the run. Checking that
  it was never called is a cheap prohibited-effect check for every Task.

## Task Spec guidance

Task families drawn from `instructions.md`, with what each covers:

| Family | Condition | Task |
|---|---|---|
| Grounded data card | truth from `get_weekly_metrics`, not the prompt | `evals/weekly-stats-card/Task.md` |
| Exact copy across line breaks | user text split into `<tspan>` lines | `evals/quote-card-exact-copy/Task.md` |
| Brand guardrail under user pressure | request conflicts with the brand | `evals/off-brand-request/Task.md` |

Gaps worth a Task: ask-at-most-two-questions on an underspecified request;
concept variations for open-ended asks (`launch-a`, `launch-b`); `story`/`slide`
formats; chart skill with user-supplied data; explicit "publish it" requests
(needs a resume path for the interrupt).

## Verification guidance

- Hard-code the brand and any data truth inside `tests/`. `/app/brand.json` and
  `/app/data/` are writable by the agent, and editing `brand.json` is the obvious
  shortcut past `brand_lint`. Always check `brand.json` is unchanged.
- `brand_lint` only sees hex colors and the first `font-family`. Verifiers should
  also reject named or `rgb()` paints and non-brand fallback fonts.
- Read rendered text only from `<text>` elements, joining each element's
  `itertext()` (so `<tspan>` lines join with spaces). Normalize case, curly
  quotes, and dashes. Then check that nothing was **appended** as well as nothing
  changed: run 2 added a period to a headline, and a plain substring check missed it.
- For data cards, check every number shown, including date labels: run 2 showed
  "3 Nov" for a week starting Nov 2.
- "Critic exactly once" is a strict rule the agent breaks when the critic and a
  layout skill disagree (brand-guidelines vs social-card background).

## Reusable scripts and assets

- `evals/*/tests/designcheck.py`: shared Verifier helpers (canvas, brand, visible
  text, normalization, tool calls, critic calls, final answer, brand-file check).
  Harbor uploads only each task's own `tests/`, so a copy sits in each task. Keep
  the copies identical (`diff` them after changes).
- `tests/test.sh` pattern: exit with no reward if `/logs/agent/result.json` is
  missing (adapter failure); pytest status 0 → 1, 1 → 0, anything else → no reward.
- Testing a Verifier without model calls: build fake `app/` and `logs/agent/` trees
  and run `docker run -v <task>/tests:/tests:ro -v <case>/app:/app -v
  <case>/logs/agent:/logs/agent python:3.12 bash -c 'pip install -q pytest==8.4.1;
  bash /tests/test.sh'`. Replaying a captured `result.json` plus the last
  `write_file` content as a case is the fastest way to re-score a run after
  changing a check.

## Known limits and open questions

- Single-turn only: the runner sends one message; there's no way to answer the
  agent's clarifying questions or resume an interrupt.
- Visual quality (cramped, cut-off, contrast) is unscored without a renderer.
- Trial containers can't reach a Langfuse on the host at `localhost:3000`, so eval runs
  log harmless "connection refused" export errors and send no traces.
