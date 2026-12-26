"""Design Studio web app: request designs outside Slack (Module 3 stretch goal).

A small Streamlit page in front of the self-hosted agent, following the Custom
Frontend lesson's Python option: the server talks to the agent with the LangGraph
SDK, and the API key stays on the server, never in the browser.

  - type a request, see the agent's reply and the PNGs it attaches (upload_files)
  - pick a concept with a button (choose_concept)
  - Approve / Reject before anything is published (publish_design)

Run with Docker: docker compose -f selfhost/docker-compose.yml --profile web up -d --build
Then open http://localhost:8501
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from langgraph_sdk import get_sync_client

GRAPH_ID = "design-studio"
WORKSPACE = Path(os.environ.get("AGENT_WORKSPACE", "/workspace"))
RUN_CONFIG = {"configurable": {"channel": "web"}}
PREFIX = "[Web app request: like in Slack, attach finished PNGs with upload_files] "

st.set_page_config(page_title="Design Studio", page_icon="🎨", layout="centered")


@st.cache_resource
def client():
    return get_sync_client(
        url=os.environ.get("AGENT_URL", "http://localhost:2026"),
        api_key=os.environ["AGENT_API_KEY"],
    )


def text_of(msg: dict) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def attached(msg: dict) -> list[Path]:
    paths = []
    for call in msg.get("tool_calls") or []:
        if call.get("name") == "upload_files":
            for p in call.get("args", {}).get("paths", []):
                path = Path(p).resolve()
                if path.is_relative_to(WORKSPACE) and path.is_file():
                    paths.append(path)
    return paths


def run(**kwargs) -> None:
    """Run the agent (new message or resume) and wait for it to finish or pause."""
    with st.spinner("Designing… this can take a minute or two"):
        try:
            client().runs.wait(st.session_state.thread_id, GRAPH_ID, config=RUN_CONFIG, **kwargs)
        except Exception as exc:  # noqa: BLE001
            st.session_state.error = str(exc)
    st.rerun()


# ---------- examples dialog (first-time help) -------------------------------
EXAMPLES = [
    {"icon": "📣", "title": "Social card", "what": "Announcements, launches and events.",
     "prompts": ["Make a social card announcing our spring sale: 20% off all recipes this weekend."]},
    {"icon": "💬", "title": "Quote card", "what": "A customer review or testimonial.",
     "prompts": ['Make a quote card from this review: "Fast, friendly, and exactly what I needed." It\'s from Sam R.']},
    {"icon": "🔢", "title": "Stat card", "what": "One big number or milestone.",
     "prompts": ["Make a square stat card saying we reached 500 customers this month."]},
    {"icon": "📊", "title": "Chart", "what": "Compare a few numbers in a bar chart.",
     "prompts": ["Make a bar chart of our weekly orders: 2,610, 2,744, 2,980 and 3,128 for the last four weeks."]},
    {"icon": "🎨", "title": "Concepts to choose from", "what": "Open-ended asks get 2 or 3 versions. Pick one with a button.",
     "prompts": ["Make something for our spring sale. Give me two concepts to choose from."]},
    {"icon": "📈", "title": "Weekly stats", "what": "Uses the agent's own weekly numbers, with the change from last week.",
     "prompts": ["Make this week's stats card."]},
    {"icon": "📝", "title": "From your Notion", "what": "Reads a Notion page shared with the design-studio connection.",
     "prompts": ["Make a stat card from my Launch doc in Notion."]},
    {"icon": "📐", "title": "Other formats", "what": "Formats: social card, square, story, slide. Ask after a design is made.",
     "prompts": ["Now make the same design as a story.", "Now make it as a slide."]},
    {"icon": "✏️", "title": "Revise", "what": "Ask for changes in the same conversation.",
     "prompts": ["Make the headline bigger and shorten the caption."]},
    {"icon": "🚀", "title": "Publish (with approval)", "what": "Posts to the public channel only after you click Approve.",
     "prompts": ["Publish it with the caption: Happy anniversary to us!"]},
    {"icon": "🧭", "title": "Brand questions", "what": "Ask about the brand the agent designs with.",
     "prompts": ["What are our brand colors, fonts and canvas sizes?"]},
]

# Opens diagonally: grows from the top-left corner to the bottom-right
st.markdown(
    """
    <style>
    [data-testid="stDialog"] [role="dialog"] {
      transform-origin: top left;
      animation: studio-open-diagonal .5s cubic-bezier(.2, .8, .2, 1) both;
    }
    @keyframes studio-open-diagonal {
      0%   { opacity: 0; transform: scale(.06); clip-path: inset(0 100% 100% 0 round 14px); }
      55%  { opacity: 1; }
      100% { opacity: 1; transform: scale(1);   clip-path: inset(0 0 0 0 round 14px); }
    }
    @media (prefers-reduced-motion: reduce) {
      [data-testid="stDialog"] [role="dialog"] { animation: none; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def close_examples() -> None:
    st.session_state.examples_open = False


# Stays open until you close it: the ✕ button, Esc, or a click outside the box
@st.dialog("What can I ask?", width="large", icon="💡", dismissible=True, on_dismiss=close_examples)
def show_examples() -> None:
    st.caption("Click **Use this** to send an example. Requests take a minute or two.")
    cols = st.columns(2)
    for n, ex in enumerate(EXAMPLES):
        with cols[n % 2].container(border=True):
            st.markdown(f"#### {ex['icon']} {ex['title']}")
            st.caption(ex["what"])
            for k, prompt in enumerate(ex["prompts"]):
                st.markdown(f"> {prompt}")
                if st.button("Use this", key=f"ex-{n}-{k}", icon="➡️"):
                    st.session_state.pending = prompt
                    st.session_state.examples_open = False
                    st.rerun()
    st.info("Tips: replies come with the PNG. Use **New request** in the sidebar to start over.", icon="ℹ️")


# ---------- sidebar --------------------------------------------------------
with st.sidebar:
    st.title("🎨 Design Studio")
    st.caption("On-brand graphics: cards, charts and slides.")
    if st.button("➕ New request", use_container_width=True) or "thread_id" not in st.session_state:
        st.session_state.thread_id = client().threads.create(metadata={"source": "web"})["thread_id"]
        st.session_state.pop("error", None)
    if st.button("Examples", icon="💡", use_container_width=True, help="See what you can ask"):
        st.session_state.examples_open = True
    st.caption(f"Thread `{st.session_state.thread_id[:8]}`")

# ---------- conversation ---------------------------------------------------
state = client().threads.get_state(st.session_state.thread_id)
messages = (state.get("values") or {}).get("messages", [])

if not messages:
    st.markdown("### What should I make?")
    with st.container(border=True):
        st.markdown("👋 **New here?** Ask for a card, a chart or a slide in plain words. "
                    "See every feature with ready-to-use examples.")
        if st.button("Show examples", icon="💡", type="primary"):
            st.session_state.examples_open = True

for m in messages:
    if m.get("type") == "human":
        with st.chat_message("user"):
            st.markdown(text_of(m).removeprefix(PREFIX))
    elif m.get("type") == "ai":
        words, images = text_of(m).strip(), attached(m)
        tools = [c["name"] for c in m.get("tool_calls") or [] if c.get("name") != "upload_files"]
        if not (words or images or tools):
            continue
        with st.chat_message("assistant", avatar="🎨"):
            if words:
                st.markdown(words)
            for path in images:
                st.image(str(path), caption=path.name)
            if tools:
                st.caption("🔧 " + ", ".join(tools))

if st.session_state.get("examples_open"):
    show_examples()

if err := st.session_state.pop("error", None):
    st.error(f"The run failed: {err}")

# ---------- paused for a decision? -----------------------------------------
interrupts = [i for t in state.get("tasks", []) for i in t.get("interrupts", [])]
if interrupts:
    value = interrupts[0].get("value") or {}
    with st.container(border=True):
        if value.get("type") == "choose_concept":
            st.markdown(f"**{value.get('question', 'Which concept?')}**")
            cols = st.columns(len(value.get("options", [])) or 1)
            for col, option in zip(cols, value.get("options", [])):
                if col.button(option, use_container_width=True):
                    run(command={"resume": option})
        else:
            req = (value.get("action_requests") or [{}])[0]
            args = req.get("args", {})
            if req.get("name") == "publish_design":
                st.markdown(f"**Publish `{args.get('name')}` to the public channel?**")
                st.caption(f"Caption: {args.get('caption', '')}")
            else:
                st.markdown(f"**Approve {req.get('name', 'this action')}?**")
            ok, no = st.columns(2)
            if ok.button("✅ Approve", type="primary", use_container_width=True):
                run(command={"resume": {"decisions": [{"type": "approve"}]}})
            if no.button("❌ Reject", use_container_width=True):
                run(command={"resume": {"decisions": [{"type": "reject", "message": "A person rejected this in the web app. Don't publish it."}]}})

# ---------- new message ----------------------------------------------------
example = st.session_state.pop("pending", None)
if example and not interrupts:
    run(input={"messages": [{"role": "user", "content": PREFIX + example}]})
if prompt := st.chat_input("Ask for a graphic…  (💡 Examples in the sidebar)", disabled=bool(interrupts)):
    run(input={"messages": [{"role": "user", "content": PREFIX + prompt}]})
