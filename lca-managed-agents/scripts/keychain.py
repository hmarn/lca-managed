#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["keyring==25.7.0"]
# ///
r"""Keep this project's secrets in your OS keychain, not in .env files.

Where secrets live:
  macOS                Keychain
  Windows              Credential Manager
  Linux desktop        Secret Service (GNOME Keyring or KWallet)
  servers, CI, Docker  no keychain: secrets come from the environment the platform sets

Run on any OS:  uv run scripts/keychain.py <command>
Shortcuts:      scripts/keychain, scripts/with-secrets (macOS, Linux)
                scripts\keychain.cmd, scripts\with-secrets.cmd (Windows)

Commands
  status                 which secrets are stored and how old they are (never prints values)
  migrate                move secrets out of .env and selfhost/.env into your OS keychain
  set NAME               store a value you type (hidden input)
  rotate NAME            new value: generated for our own tokens, typed for provider keys
  rotate-due             rotate every generated token older than the rotation age
  rotate-langfuse        store a new Langfuse key pair, after checking it works
  run -- CMD ...         run CMD with the secrets added to its environment

Set SECRETS_SOURCE=env to skip the keychain and use environment variables only.

Values never appear on screen, in command arguments, or in any file.
"""
from __future__ import annotations

import base64
import getpass
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    import keyring
except ImportError:  # pragma: no cover
    sys.exit("keyring is missing. Run this with: uv run scripts/keychain.py <command>")

SERVICE = "lca-managed-agents"
ROOT = Path(__file__).resolve().parent.parent
ENV_FILES = [ROOT / ".env", ROOT / "selfhost" / ".env"]
ROTATE_DAYS = int(os.environ.get("SECRET_ROTATE_DAYS", "90"))

# Tokens this project makes up itself: safe to rotate automatically.
GENERATED = ["AGENT_API_KEY", "SANDBOX_TOKEN", "WEBHOOK_SECRET", "NOTION_MCP_AUTH_TOKEN", "POSTGRES_PASSWORD"]
# Keys a provider issues: you create the new one on their site, then type it in.
PROVIDER = {
    "ANTHROPIC_API_KEY": "console.anthropic.com > API keys",
    "LANGSMITH_API_KEY": "smith.langchain.com > Settings > API keys",
    "LANGFUSE_PUBLIC_KEY": "use rotate-langfuse",
    "LANGFUSE_SECRET_KEY": "use rotate-langfuse",
    "SLACK_BOT_TOKEN": "api.slack.com/apps > OAuth & Permissions > Rotate / reinstall",
    "SLACK_APP_TOKEN": "api.slack.com/apps > Basic Information > App-Level Tokens",
    "NOTION_TOKEN": "notion.so/profile/integrations > your integration > Refresh secret",
}
NAMES = list(PROVIDER) + GENERATED
# Lines that must never sit in an .env file: derived from other secrets at runtime.
DERIVED = ["OTEL_EXPORTER_OTLP_HEADERS"]


# ---------- where secrets live ----------
def _keychain_usable() -> bool:
    """True if this machine has an OS keychain. Headless servers and CI usually don't."""
    if os.environ.get("SECRETS_SOURCE", "").lower() == "env":
        return False
    try:
        keyring.get_password(SERVICE, "__probe__")
        return True
    except Exception:  # NoKeyringError, locked or missing Secret Service, ...
        return False


USE_KEYCHAIN = _keychain_usable()
SOURCE = ("OS keychain" if USE_KEYCHAIN else "environment (SECRETS_SOURCE=env)"
          if os.environ.get("SECRETS_SOURCE", "").lower() == "env" else "environment (no OS keychain here)")
NO_KEYCHAIN = ("There is no OS keychain on this machine (common on servers and CI). "
               "Set secrets as environment variables through your platform instead "
               "(systemd EnvironmentFile, CI secrets, a cloud secret manager). See selfhost/README.md, 'Secrets'.")


def get(name: str) -> str | None:
    if not USE_KEYCHAIN:
        return os.environ.get(name) or None
    return keyring.get_password(SERVICE, name)


def put(name: str, value: str) -> None:
    if not USE_KEYCHAIN:
        sys.exit(NO_KEYCHAIN)
    keyring.set_password(SERVICE, name, value)
    keyring.set_password(SERVICE, f"{name}__rotated_at", str(int(time.time())))
    if get(name) != value:
        sys.exit(f"The OS keychain did not keep {name}. Nothing else was changed.")


def age_days(name: str) -> int | None:
    if not USE_KEYCHAIN:
        return None
    ts = keyring.get_password(SERVICE, f"{name}__rotated_at")
    return None if ts is None else int((time.time() - int(ts)) // 86400)


# ---------- .env files ----------
def parse_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, val = s.removeprefix("export ").split("=", 1)
        val = val.strip()
        if val[:1] in "\"'" and val[0] in val[1:]:
            val = val[1:val.index(val[0], 1)]          # quoted: keep what's inside the quotes
        else:
            val = val.split(" #", 1)[0].split("\t#", 1)[0].strip()  # unquoted: drop a trailing # comment
        out[key.strip()] = val
    return out


def strip_env(path: Path, names: set[str]) -> list[str]:
    """Remove the given keys from an .env file, in place. Returns the names removed."""
    removed, kept = [], []
    for line in path.read_text().splitlines():
        key = line.strip().removeprefix("export ").split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in names:
            removed.append(key)
            note = "built at runtime from the Langfuse keys" if key in DERIVED else "kept in your OS keychain (scripts/keychain.py)"
            kept.append(f"# {key} is {note}")
        else:
            kept.append(line)
    if removed:
        tmp = path.with_suffix(".tmp")
        tmp.write_text("\n".join(kept) + "\n")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    return removed


# ---------- commands ----------
def cmd_status(_: list[str]) -> None:
    print(f"Secrets from: {SOURCE}  (service '{SERVICE}', rotate after {ROTATE_DAYS} days)")
    for name in NAMES:
        val, age = get(name), age_days(name)
        state = "missing" if val is None else f"set, {age} days old" if age is not None else "set"
        flag = "  <- rotate" if val is not None and age is not None and age >= ROTATE_DAYS else ""
        print(f"  {name:<24} {state}{flag}")
    leaks = [f"{p.relative_to(ROOT)}: {k}" for p in ENV_FILES for k, v in parse_env(p).items() if v and k in NAMES + DERIVED]
    if leaks:
        print("\nStill in .env files (run migrate):\n  " + "\n  ".join(leaks))


def cmd_migrate(_: list[str]) -> None:
    if not USE_KEYCHAIN:
        sys.exit(NO_KEYCHAIN)
    found: dict[str, str] = {}
    for path in ENV_FILES:
        for k, v in parse_env(path).items():
            if k in NAMES and v:
                if k in found and found[k] != v:
                    sys.exit(f"{k} has different values in the two .env files. Make them match, then migrate again.")
                found[k] = v
    for k, v in found.items():
        current = get(k)
        if current is not None and current != v:
            sys.exit(f"{k} in the OS keychain differs from .env. Use 'set {k}' to choose one, then migrate again.")
        put(k, v)
        print(f"  stored {k}")
    if get("SANDBOX_TOKEN") is None:
        put("SANDBOX_TOKEN", secrets.token_hex(32))
        print("  generated SANDBOX_TOKEN")
    # Only now, with every value safely in the keychain, take them out of the files.
    for path in ENV_FILES:
        if path.exists():
            gone = strip_env(path, set(NAMES + DERIVED))
            if gone:
                print(f"  removed from {path.relative_to(ROOT)}: {', '.join(gone)}")
    others = [p.name for p in ROOT.glob(".env*") if p.name not in (".env", ".env.example")]
    others += [f"selfhost/{p.name}" for p in (ROOT / "selfhost").glob(".env*") if p.name not in (".env", ".env.example")]
    if others:
        print("\nThese files may still hold old secrets. Delete them yourself: " + ", ".join(others))
    print("\nDone. Start things with scripts/with-secrets <command> (Windows: scripts\\with-secrets.cmd).")


def cmd_set(args: list[str]) -> None:
    name = _one_name(args)
    value = getpass.getpass(f"New value for {name} (hidden): ").strip().strip("\"'")
    if not value:
        sys.exit("Nothing typed. Nothing changed.")
    if any(c.isspace() for c in value):
        sys.exit("That value has spaces in it, so it was probably copied with extra text. Nothing changed.")
    put(name, value)
    print(f"Stored {name}. Restart the services that use it.")


def cmd_rotate(args: list[str]) -> None:
    name = _one_name(args)
    if name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        return cmd_rotate_langfuse([])
    if name in PROVIDER:
        print(f"Create the new {name} first: {PROVIDER[name]}")
        return cmd_set([name])
    if name == "POSTGRES_PASSWORD":
        return _rotate_postgres()
    put(name, secrets.token_hex(32))
    print(f"Rotated {name}. {RESTART}")


def cmd_rotate_due(_: list[str]) -> None:
    due = [n for n in NAMES if get(n) is not None and (age_days(n) or 0) >= ROTATE_DAYS]
    for name in due:
        if name in GENERATED and name != "POSTGRES_PASSWORD":
            put(name, secrets.token_hex(32))
            print(f"  rotated {name}")
        else:
            print(f"  {name} is due: run 'rotate {name}'")
    print("Nothing is due." if not due else RESTART)


def cmd_rotate_langfuse(_: list[str]) -> None:
    base = os.environ.get("LANGFUSE_CHECK_URL", "http://localhost:3000").rstrip("/")
    print(f"In Langfuse ({base}) > Project > Settings > API Keys, create a new key (give it an expiry).")
    pk = getpass.getpass("New public key (hidden): ").strip()
    sk = getpass.getpass("New secret key (hidden): ").strip()
    if not (pk.startswith("pk-lf-") and sk.startswith("sk-lf-")):
        sys.exit("Those don't look like Langfuse keys (pk-lf-..., sk-lf-...). Nothing changed.")
    req = urllib.request.Request(f"{base}/api/public/projects")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{pk}:{sk}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            ok = r.status == 200
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Langfuse rejected the keys or isn't running ({getattr(e, 'code', e)}). Nothing changed.")
    if not ok:
        sys.exit("Langfuse didn't accept the keys. Nothing changed.")
    put("LANGFUSE_PUBLIC_KEY", pk)
    put("LANGFUSE_SECRET_KEY", sk)
    print(f"New Langfuse keys work and are stored. Now delete the OLD key in Langfuse. {RESTART}")


def cmd_run(args: list[str]) -> None:
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        sys.exit("Usage: scripts/with-secrets <command> [args...]")
    env = dict(os.environ)
    for name in NAMES:
        val = get(name)
        if val is not None:
            env[name] = val
    env.pop("OTEL_EXPORTER_OTLP_HEADERS", None)  # never pass a stored header; agent.py builds it
    # Leave no trace of the throwaway uv environment this script runs in.
    venv = env.pop("VIRTUAL_ENV", None)
    tmp = {sys.prefix, venv} - {None}
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                  if not any(p.startswith(t) for t in tmp))
    env.pop("PYTHONHOME", None)
    exe = shutil.which(args[0], path=env.get("PATH")) or args[0]
    if os.name == "nt":  # Windows has no real exec: run it and pass its exit code on
        sys.exit(subprocess.call([exe, *args[1:]], env=env))
    os.execve(exe, args, env)


# ---------- helpers ----------
RESTART = "Restart what uses it: scripts/with-secrets docker compose -f selfhost/docker-compose.yml up -d"


def _one_name(args: list[str]) -> str:
    if len(args) != 1 or args[0] not in NAMES:
        sys.exit("Name one of: " + ", ".join(NAMES))
    return args[0]


def _rotate_postgres() -> None:
    if not USE_KEYCHAIN:
        sys.exit(NO_KEYCHAIN)
    user = parse_env(ROOT / "selfhost" / ".env").get("POSTGRES_USER", "studio")
    new = secrets.token_hex(24)
    sql = f"ALTER ROLE \"{user}\" WITH PASSWORD '{new}';\n"  # sent on stdin, never in arguments
    cmd = ["docker", "compose", "-f", str(ROOT / "selfhost" / "docker-compose.yml"),
           "exec", "-T", "postgres", "psql", "-q", "-U", user, "-d", "postgres"]
    env = dict(os.environ, POSTGRES_PASSWORD=get("POSTGRES_PASSWORD") or "")
    r = subprocess.run(cmd, input=sql, text=True, capture_output=True, env=env)
    if r.returncode != 0:
        sys.exit("Couldn't change the password in Postgres (is the stack running?). Nothing changed.")
    put("POSTGRES_PASSWORD", new)
    print(f"Rotated POSTGRES_PASSWORD in Postgres and the OS keychain. {RESTART}")


COMMANDS = {"status": cmd_status, "migrate": cmd_migrate, "set": cmd_set, "rotate": cmd_rotate,
            "rotate-due": cmd_rotate_due, "rotate-langfuse": cmd_rotate_langfuse, "run": cmd_run}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](sys.argv[2:])
