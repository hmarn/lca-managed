"""Sandbox service: runs the agent's shell commands and file operations.

Self-hosted stand-in for the course's LangSmith sandbox (sandbox/__init__.py).
It runs in its OWN container that holds no API keys, so even if someone tricks
the agent ("run this command…"), there is nothing secret to read or send out.

Only the agent can reach it (private Docker network "sandbox"), and every request
must carry SANDBOX_TOKEN. Standard library only.

  POST /exec      {"command": "...", "timeout": 300}      -> {"output", "exit_code", "truncated"}
  POST /upload    {"files": [{"path", "content_b64"}]}    -> {"results": [{"path", "error"}]}
  POST /download  {"paths": ["..."]}                      -> {"results": [{"path", "content_b64", "error"}]}
  GET  /health
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import signal
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get("SANDBOX_TOKEN", "")
WORKSPACE = Path(os.environ.get("SANDBOX_WORKSPACE", "/workspace"))
MAX_OUTPUT = 100_000           # bytes of command output returned to the agent
MAX_TIMEOUT = 600              # seconds
MAX_BODY = 25 * 1024 * 1024    # bytes per request
SHELL_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORKSPACE), "LANG": "C.UTF-8"}


def run(command: str, timeout: int) -> dict:
    timeout = max(1, min(int(timeout or 300), MAX_TIMEOUT))
    proc = subprocess.Popen(
        ["/bin/bash", "-c", command], cwd=WORKSPACE, env=SHELL_ENV,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)  # the command and everything it started
        out, _ = proc.communicate()
        out = (out or b"") + f"\n[Command timed out after {timeout}s]".encode()
        code = 124
    truncated = len(out) > MAX_OUTPUT
    return {"output": out[:MAX_OUTPUT].decode("utf-8", "replace"), "exit_code": code, "truncated": truncated}


def upload(files: list[dict]) -> list[dict]:
    results = []
    for f in files:
        path = Path(str(f.get("path", "")))
        try:
            if not path.is_absolute():
                raise ValueError
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base64.b64decode(f.get("content_b64", "")))
            results.append({"path": str(path), "error": None})
        except IsADirectoryError:
            results.append({"path": str(path), "error": "is_directory"})
        except PermissionError:
            results.append({"path": str(path), "error": "permission_denied"})
        except (ValueError, OSError):
            results.append({"path": str(path), "error": "invalid_path"})
    return results


def download(paths: list[str]) -> list[dict]:
    results = []
    for p in paths:
        path = Path(str(p))
        try:
            data = path.read_bytes()
            results.append({"path": str(path), "content_b64": base64.b64encode(data).decode(), "error": None})
        except FileNotFoundError:
            results.append({"path": str(path), "content_b64": None, "error": "file_not_found"})
        except IsADirectoryError:
            results.append({"path": str(path), "content_b64": None, "error": "is_directory"})
        except PermissionError:
            results.append({"path": str(path), "content_b64": None, "error": "permission_denied"})
        except OSError:
            results.append({"path": str(path), "content_b64": None, "error": "invalid_path"})
    return results


class Handler(BaseHTTPRequestHandler):
    server_version = "sandbox"

    def _reply(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            return self._reply(200, {"status": "ok"})
        self._reply(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        given = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if not TOKEN or not hmac.compare_digest(given.encode(), TOKEN.encode()):
            return self._reply(401, {"error": "unauthorized"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._reply(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._reply(400, {"error": "body must be JSON"})
        if self.path == "/exec":
            return self._reply(200, run(str(body.get("command", "")), body.get("timeout") or 300))
        if self.path == "/upload":
            return self._reply(200, {"results": upload(body.get("files", []))})
        if self.path == "/download":
            return self._reply(200, {"results": download(body.get("paths", []))})
        self._reply(404, {"error": "not found"})

    def log_message(self, fmt: str, *args) -> None:  # one short line per request, no bodies
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    if len(TOKEN) < 32:
        raise SystemExit("SANDBOX_TOKEN is missing or too short (need 32+ characters)")
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    print("sandbox listening on :8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
