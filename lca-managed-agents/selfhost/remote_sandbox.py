"""Agent-side client for the sandbox container (selfhost/sandbox_server.py).

deepagents' BaseSandbox builds every file tool (ls, read, write, edit, grep, glob)
on top of execute / upload / download, so with this backend ALL the agent's
shell commands and /workspace files live in the sandbox container, which has no
API keys. The agent server's secrets are out of reach.
"""

from __future__ import annotations

import base64
import os

import httpx
from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse
from deepagents.backends.sandbox import BaseSandbox


class RemoteSandbox(BaseSandbox):
    def __init__(self, url: str | None = None, token: str | None = None, default_timeout: int = 300) -> None:
        self.url = (url or os.environ.get("SANDBOX_URL", "http://sandbox:8080")).rstrip("/")
        self.token = token or os.environ["SANDBOX_TOKEN"]
        self.default_timeout = default_timeout
        self._http = httpx.Client(timeout=httpx.Timeout(30.0, read=660.0),
                                  headers={"Authorization": f"Bearer {self.token}"})

    @property
    def id(self) -> str:
        return "selfhost-sandbox"

    def _post(self, path: str, body: dict) -> dict:
        r = self._http.post(f"{self.url}{path}", json=body)
        r.raise_for_status()
        return r.json()

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        try:
            data = self._post("/exec", {"command": command, "timeout": timeout or self.default_timeout})
        except httpx.HTTPError as exc:
            return ExecuteResponse(output=f"Sandbox unavailable: {exc}", exit_code=1)
        return ExecuteResponse(output=data["output"], exit_code=data["exit_code"], truncated=data["truncated"])

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        try:
            data = self._post("/upload", {"files": [
                {"path": p, "content_b64": base64.b64encode(c).decode()} for p, c in files]})
        except httpx.HTTPError:
            return [FileUploadResponse(path=p, error="permission_denied") for p, _ in files]
        return [FileUploadResponse(path=r["path"], error=r["error"]) for r in data["results"]]

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        try:
            data = self._post("/download", {"paths": paths})
        except httpx.HTTPError:
            return [FileDownloadResponse(path=p, content=None, error="permission_denied") for p in paths]
        return [
            FileDownloadResponse(
                path=r["path"],
                content=base64.b64decode(r["content_b64"]) if r["content_b64"] is not None else None,
                error=r["error"],
            )
            for r in data["results"]
        ]
