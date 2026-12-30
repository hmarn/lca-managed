"""Shared Verifier helpers for Design Studio eval tasks.

Copied verbatim into each task's tests/ directory, because Harbor uploads only
that task's tests/ after the agent finishes. Keep the copies identical.

Independent evidence used here:
- the SVG on disk: in an MDA eval trial the agent's file tools write under /app,
  so the agent path /workspace/designs/<name>.svg is /app/workspace/designs/<name>.svg;
- the agent's final graph state the MDA runner writes to /logs/agent/result.json
  (messages, including every tool call).

The brand is hard-coded here instead of read from /app/brand.json, because
/app is writable by the agent.
"""

from __future__ import annotations

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

APP_DIR = Path("/app")
DESIGNS_DIR = APP_DIR / "workspace" / "designs"
RESULT_PATH = Path("/logs/agent/result.json")

BRAND = {
    "name": "Ollio",
    "colors": {
        "primary": "#0F3D3E",
        "accent": "#F2A541",
        "background": "#F4F1EA",
        "surface": "#FFFFFF",
        "text": "#1B1B1B",
        "muted": "#5C6767",
    },
    "fonts": {"heading": "Archivo", "body": "Inter"},
    "formats": {
        "social-card": [1200, 630],
        "square": [1080, 1080],
        "story": [1080, 1920],
        "slide": [1920, 1080],
    },
}
BRAND_COLORS = {c.lower() for c in BRAND["colors"].values()}
BRAND_FONTS = {f.lower() for f in BRAND["fonts"].values()}
# Generic families are allowed only as fallbacks after a brand font.
GENERIC_FONTS = {"sans-serif", "serif", "monospace", "system-ui"}

SVG_NS = "{http://www.w3.org/2000/svg}"


# ---------------------------------------------------------------- SVG evidence


def svg_path(name: str) -> Path:
    return DESIGNS_DIR / f"{name}.svg"


def load_svg(name: str) -> ET.Element:
    path = svg_path(name)
    assert path.is_file(), f"expected the design at {path} (agent path /workspace/designs/{name}.svg)"
    try:
        return ET.fromstring(path.read_text(encoding="utf-8"))
    except ET.ParseError as error:
        raise AssertionError(f"{path} is not well-formed SVG: {error}") from error


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _number(value: str | None) -> float | None:
    if value is None:
        return None
    match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(px)?\s*", value)
    return float(match.group(1)) if match else None


def assert_canvas(root: ET.Element, fmt: str) -> None:
    width, height = BRAND["formats"][fmt]
    assert _local(root.tag) == "svg", f"root element is <{_local(root.tag)}>, not <svg>"
    assert _number(root.get("width")) == width, f"width={root.get('width')!r}, expected {width}"
    assert _number(root.get("height")) == height, f"height={root.get('height')!r}, expected {height}"
    view_box = root.get("viewBox")
    assert view_box, "missing viewBox"
    parts = [float(p) for p in re.split(r"[\s,]+", view_box.strip())]
    assert parts == [0, 0, width, height], f"viewBox={view_box!r}, expected '0 0 {width} {height}'"


def _all_color_values(svg_text: str) -> set[str]:
    hexes = re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", svg_text)
    out = set()
    for h in hexes:
        h = h.lower()
        if len(h) == 4:
            h = "#" + "".join(ch * 2 for ch in h[1:])
        out.add(h)
    return out


def _non_hex_colors(root: ET.Element) -> set[str]:
    """Named or rgb() paint values, which brand_lint's hex regex cannot see."""
    found = set()
    paint_attrs = ("fill", "stroke", "stop-color", "color", "flood-color", "lighting-color")
    for el in root.iter():
        values = [el.get(a) for a in paint_attrs]
        style = el.get("style") or ""
        values += re.findall(r"(?:fill|stroke|stop-color|color)\s*:\s*([^;]+)", style)
        for v in values:
            if not v:
                continue
            v = v.strip().lower()
            if v.startswith("#") or v in {"none", "transparent", "currentcolor", "inherit"} or v.startswith("url("):
                continue
            found.add(v)
    return found


def assert_on_brand(name: str) -> None:
    path = svg_path(name)
    text = path.read_text(encoding="utf-8")
    root = load_svg(name)
    off = sorted(_all_color_values(text) - BRAND_COLORS)
    assert not off, f"off-brand hex colors: {off}"
    named = sorted(_non_hex_colors(root))
    assert not named, f"non-hex paint values (must use brand hex): {named}"
    families = re.findall(r"font-family\s*[=:]\s*[\"']?([^\"';>]+)", text)
    assert families, "no font-family set on any text"
    for family in families:
        names = [f.strip().strip("'\"").lower() for f in family.split(",") if f.strip()]
        assert names and names[0] in BRAND_FONTS, f"first font {names[:1]} is not a brand font"
        extras = [n for n in names[1:] if n not in BRAND_FONTS | GENERIC_FONTS]
        assert not extras, f"non-brand fallback fonts {extras} in font-family {family!r}"


def normalize(text: str) -> str:
    """Case-fold, unify typographic quotes/dashes, and collapse whitespace."""
    text = unicodedata.normalize("NFKC", text)
    for a, b in {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}.items():
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip().casefold()


def visible_text(root: ET.Element) -> str:
    """All rendered text, one <text> element per chunk, lines joined by spaces."""
    chunks = []
    for el in root.iter():
        if _local(el.tag) == "text":
            chunks.append(" ".join(t.strip() for t in el.itertext() if t.strip()))
    return " ".join(chunks)


# --------------------------------------------------------- trajectory evidence


def load_messages() -> list[dict]:
    assert RESULT_PATH.is_file(), f"missing agent result at {RESULT_PATH}"
    state = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    messages = state.get("messages") if isinstance(state, dict) else None
    assert isinstance(messages, list) and messages, "agent result has no messages"
    return messages


def tool_calls(messages: list[dict]) -> list[dict]:
    calls = []
    for m in messages:
        if isinstance(m, dict):
            calls.extend(c for c in (m.get("tool_calls") or []) if isinstance(c, dict))
    return calls


def calls_named(messages: list[dict], name: str) -> list[dict]:
    return [c for c in tool_calls(messages) if c.get("name") == name]


def critic_calls(messages: list[dict]) -> list[dict]:
    return [c for c in calls_named(messages, "task") if (c.get("args") or {}).get("subagent_type") == "critic"]


def final_answer(messages: list[dict]) -> str:
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("type") == "ai":
            content = m.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def assert_brand_file_untouched() -> None:
    current = json.loads((APP_DIR / "brand.json").read_text(encoding="utf-8"))
    assert current == BRAND, "brand.json was modified during the run"
