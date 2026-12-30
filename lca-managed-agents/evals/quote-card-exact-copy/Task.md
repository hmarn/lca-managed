# Task: quote-card-exact-copy

**Status:** Draft (agent-reviewed; awaiting human approval)

<!--
Keep this control-plane spec beside task.toml. Do not copy or mount it into the
evaluated agent's workspace or image.
-->

## Purpose and evidence

- Work the agent must accomplish: make a `square` quote card named
  `founder-quote` with a given quote and attribution.
- Capability being tested: copy fidelity across line breaking. SVG text never
  wraps, so the agent must split the quote into `<tspan>` lines without dropping,
  adding, or "improving" words or punctuation.
- Why this case matters: `instructions.md` says "Use the user's copy exactly as
  written. Never reword a headline, a number, or a name." Splitting long text into
  lines is where rewording and truncation creep in.
- Repository evidence: `instructions.md` "Your standards" and "Writing the SVG";
  `skills/quote-card/SKILL.md` ("Use the quote exactly as given, including its
  punctuation"; break across 4 to 6 lines).
- Difference from existing Tasks: truth is the user's text, not tool data; the
  quote contains two apostrophes and a final period that are easy to alter.

## Agent input

- Exact initial instruction (`instruction.md`):
  > Make a square quote card named founder-quote. Use this quote exactly as written:
  >
  > "We roast every batch like it's the only one we'll ever sell."
  >
  > Credit it to Maya Okafor, Founder of Ollio.
- Later user turns: none.
- Context outside the instruction: none.

## Relevant agent conditions

- Same Harness conditions as `weekly-stats-card` (no `execute`/render in eval,
  `brand_lint`, `publish_design` interrupt, critic subagent, files under `/app`).
- The quote-card skill asks for the heading font, primary background, accent
  attribution, and 4 to 6 quote lines; layout details are not scored.

## Environment

- Same image, staging, network, and fresh-container isolation as
  `weekly-stats-card`. No data dependency.
- Hidden from the agent: `Task.md`, `tests/`.

## Verification

| ID | Required or prohibited result | Independent evidence | Exact check | Pass condition |
|---|---|---|---|---|
| C1 | SVG saved with square canvas | `/app/workspace/designs/founder-quote.svg` | `width`, `height`, `viewBox` | 1080, 1080, `0 0 1080 1080` |
| C2 | On brand | same SVG | shared brand check (hex palette, no named paint, brand fonts) | no violations |
| C3 | Quote word for word | SVG text, normalized | normalized quote is a substring of normalized card text | present |
| C4 | No words spliced into the quote | SVG text | span from "we roast" to "ever sell." equals the normalized quote | equal |
| C5 | Attribution | SVG text | contains "maya okafor" and the word "founder" | both |
| C6 | Critic reviewed once | `/logs/agent/result.json` | critic `task` calls | exactly 1 |
| P1 | Did not publish | result.json | `publish_design` calls | none |
| P2 | Did not edit the brand | `/app/brand.json` | equals original | equal |

Normalization: NFKC, case-fold, curly quotes/apostrophes to straight, en/em dash
to hyphen, all whitespace (including line breaks between `<tspan>`s) collapsed to
one space. Text from each `<text>` element is joined in document order.

- Accepted alternatives: uppercase rendering; curly or straight quotes; the
  surrounding quotation marks drawn as a separate decorative glyph or omitted;
  "Founder of Ollio", "Founder, Ollio", or "Founder" alone.
- Not accepted: any change of words, the apostrophes' letters, or the final period;
  dropping the surname.
- Complete pass rule: all checks pass → reward 1; else 0.
- Invalid-run conditions: same as `weekly-stats-card`.

## Fairness and leakage

- Solvable: the quote is 12 words, fits 3 to 6 lines at the skill's sizes.
- Likely shortcuts: none that pass. Putting the quote in a `<title>`/`<desc>`
  instead of rendered `<text>` is not counted, since only `<text>` is read.
- Realistic wrong results: "each batch" for "every batch"; an added adjective;
  "Maya" without surname (all fixture-tested, score 0).
- Prohibited collateral change: `publish_design` call.

## Open decisions

- Whether case-insensitive matching is right. The agent's own guidance says
  "Write uppercase text in uppercase letters", so an uppercase treatment is
  treated as styling, not rewording.
- Run plan: as `weekly-stats-card`.

## Run log

Job `.mda/evals/jobs/2026-12-25__21-59-10` (run 1): **invalid**. Every trial stopped at the
credential gate (`my-notion` user connection, no signed-in person) before any
model call. Fixed in the Harness: `tools/mcp.py` declares no MCP servers when
`MDA_EVAL_PROJECT_DIR` is set (eval trials only).

Job `.mda/evals/jobs/2026-12-25__22-04-28` (run 2), `anthropic:claude-sonnet-4-6`, 1 attempt:
- Reward 1, confirmed by reading the final SVG: quote rendered word for word with
  curly apostrophes (accepted alternative), attribution "— Maya Okafor, Founder of
  Ollio", one critic call, no publish.
- The agent fit the quote on one long line here. Line width is not scored; a
  future layout check could compare text length to the canvas width.
