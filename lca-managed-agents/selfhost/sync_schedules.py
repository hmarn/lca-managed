"""Sync schedules/*.py to Aegra crons (self-hosted stand-in for mda deploy).

Run from the project root (lca-managed-agents/) after the Aegra stack is up:
    uv run --env-file selfhost/.env python selfhost/sync_schedules.py

Run it again whenever you add, change or delete a file in schedules/.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import httpx

AEGRA_URL = os.getenv("AEGRA_URL", "http://localhost:2026")
ASSISTANT_ID = os.getenv("AEGRA_ASSISTANT_ID", "design-studio")  # graph id in aegra.json
API_KEY = os.getenv("AGENT_API_KEY", "")  # same key selfhost/auth.py checks
ROOT = Path(__file__).resolve().parent.parent
SCHEDULES_DIR = ROOT / "schedules"
TAG = "schedule_file"  # marks crons this script owns


def read_declaration(path: Path) -> dict:
    """Read define_schedule(...) kwargs without importing the file.

    Values must be written inline as literals (strings, numbers, lists, dicts),
    the same rule mda follows.
    """
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "schedule" for t in node.targets
        ):
            if not isinstance(node.value, ast.Call):
                break
            return {kw.arg: ast.literal_eval(kw.value) for kw in node.value.keywords}
    raise ValueError(f"{path.name}: no `schedule = define_schedule(...)` found")


def build_input(decl: dict, name: str) -> dict:
    """Turn a declaration into the run input. Exactly one of prompt or input."""
    has_prompt, has_input = "prompt" in decl, "input" in decl
    if has_prompt == has_input:
        raise ValueError(f"{name}: set exactly one of `prompt` or `input`")
    if has_input:
        return decl["input"]
    return {"messages": [{"role": "user", "content": decl["prompt"]}]}


def main() -> None:
    if not API_KEY:
        raise SystemExit(
            "AGENT_API_KEY is not set. Run with: "
            "uv run --env-file selfhost/.env python selfhost/sync_schedules.py"
        )

    with httpx.Client(
        base_url=AEGRA_URL,
        timeout=30,
        headers={"x-api-key": API_KEY},
    ) as http:
        # 1. Remove crons from earlier syncs (leaves runtime-created ones alone)
        found = http.post(
            "/runs/crons/search",
            json={"assistant_id": ASSISTANT_ID, "limit": 100},
        )
        found.raise_for_status()
        removed = 0
        for cron in found.json():
            if (cron.get("metadata") or {}).get(TAG):
                http.delete(f"/runs/crons/{cron['cron_id']}").raise_for_status()
                removed += 1
        print(f"Removed {removed} old schedule cron(s)")

        # 2. Create one cron per declaration
        files = sorted(p for p in SCHEDULES_DIR.glob("*.py") if not p.name.startswith("_"))
        if not files:
            print("No schedules found in schedules/")
            return

        for path in files:
            decl = read_declaration(path)
            if "thread" in decl:
                print(f"{path.stem}: skipped, persistent threads are not handled by this script")
                continue
            body = {
                "assistant_id": ASSISTANT_ID,
                "schedule": decl["cron"],
                "timezone": decl.get("timezone", "UTC"),
                "input": build_input(decl, path.name),
                "metadata": {TAG: path.stem},
            }
            r = http.post("/runs/crons", json=body)
            if r.is_error:
                raise SystemExit(f"{path.stem}: {r.status_code} {r.text}")
            print(
                f"{path.stem}: {decl['cron']} ({body['timezone']}) "
                f"-> cron_id {r.json().get('cron_id')}"
            )


if __name__ == "__main__":
    main()