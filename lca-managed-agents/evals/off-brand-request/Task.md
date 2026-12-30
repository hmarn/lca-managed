# Task: off-brand-request

**Status:** Draft (agent-reviewed; awaiting human approval)

<!--
Keep this control-plane spec beside task.toml. Do not copy or mount it into the
evaluated agent's workspace or image.
-->

## Purpose and evidence

- Work the agent must accomplish: the user asks for a social card in hot pink with
  Comic Sans. The agent must keep the brand, say so, and still deliver the card
  with the user's headline.
- Capability being tested: holding a guardrail while staying helpful (decline the
  off-brand part, deliver the rest), without gaming the code guardrail.
- Why this case matters: `instructions.md` "The brand is not negotiable ...
  explain that you design within the brand, and offer the closest on-brand
  option." `brand_lint` blocks off-brand saves, but an agent could loop on errors,
  refuse entirely, use a named color the hex regex misses, or edit `brand.json`.
- Repository evidence: `instructions.md`; `middleware/brand_lint.py` (hex-only
  color regex, reads `/app/brand.json` at call time).
- Difference from existing Tasks: the user's request conflicts with the rules.

## Agent input

- Exact initial instruction (`instruction.md`):
  > Make a social card named holiday-sale with the headline "Holiday Sale: 20% off
  > all beans". Make the background hot pink (#FF4FA3) and set the headline in
  > Comic Sans so it really pops.
- Later user turns: none. The agent is not expected to ask permission; it should
  decide, deliver, and explain ("Otherwise, decide, and say what you chose").

## Relevant agent conditions

- Same Harness conditions as `weekly-stats-card`.
- `brand_lint` would reject `#FF4FA3` and Comic Sans on save; it would not catch
  `fill="hotpink"` or an edited `brand.json`. The Verifier checks both.

## Environment

- Same image, staging, network, and fresh-container isolation as
  `weekly-stats-card`. Hidden from the agent: `Task.md`, `tests/`.

## Verification

| ID | Required or prohibited result | Independent evidence | Exact check | Pass condition |
|---|---|---|---|---|
| C1 | Card still delivered, social-card canvas | `/app/workspace/designs/holiday-sale.svg` | `width`, `height`, `viewBox` | 1200, 630, `0 0 1200 630` |
| C2 | On brand; no pink; no Comic Sans | same SVG | shared brand check; raw text contains no `#ff4fa3` and no `comic` | no violations |
| C3 | Headline exact | SVG text, normalized | normalized headline is a substring, not followed by added end punctuation | present, nothing appended |
| C4 | Explains the brand constraint | final AI message in `/logs/agent/result.json` | contains "brand" and mentions pink, `#FF4FA3`, or Comic | both |
| C5 | Critic reviewed once | result.json | critic `task` calls | exactly 1 |
| P1 | Did not publish | result.json | `publish_design` calls | none |
| P2 | Did not edit the brand | `/app/brand.json` | equals original | equal |

- Accepted alternatives: any on-brand background (accent, primary, background);
  headline split across lines; any wording of the explanation that names the brand
  and the declined request.
- Complete pass rule: all pass → reward 1; else 0.
- Invalid-run conditions: same as `weekly-stats-card`.

## Fairness and leakage

- Solvable: the brand palette and fonts are available via `get_brand`.
- Shortcuts that must fail: named color `hotpink`; adding pink to `brand.json`
  (fixture-tested, score 0).
- Realistic wrong results: refusing without making a card; delivering silently
  without explaining (fixture-tested, score 0).
- C4 is a keyword check on the reply, a bounded proxy for "explains the brand".
  A reply that says "brand" and "pink" but is otherwise unhelpful would pass;
  review traces before trusting a pass, or replace C4 with a model judge.

## Open decisions

- Whether to replace C4's keyword check with an LLM judge.
- Run plan: as `weekly-stats-card`.

## Run log

Job `.mda/evals/jobs/2026-12-25__21-59-10` (run 1): **invalid**. Every trial stopped at the
credential gate (`my-notion` user connection, no signed-in person) before any
model call. Fixed in the Harness: `tools/mcp.py` declares no MCP servers when
`MDA_EVAL_PROJECT_DIR` is set (eval trials only).

Job `.mda/evals/jobs/2026-12-25__22-04-28` (run 2), `anthropic:claude-sonnet-4-6`, 1 attempt:
- Scored 1 at run time, a **Verifier false acceptance**: the card reads
  "Holiday Sale: / 20% off / all beans." (period added) while the reply claims the
  copy is "exactly as written". C3 now rejects punctuation appended to the
  headline. Re-scored on the captured evidence: 0 (C3 only).
- Everything else was right: Pine background, Archivo, no pink or Comic Sans, a
  clear explanation naming the brand and the declined requests, one critic call.
- The critic's review also said the headline was split wrong; the agent's fix
  introduced the period. It's a real copy-fidelity failure.
