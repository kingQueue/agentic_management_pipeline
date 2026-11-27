from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials


SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
]

SERVERS = {
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1self",
    "gmail_approved": "https://gmailmcp.googleapis.com/mcp/v1",
    "calendar": "https://calendarmcp.googleapis.com/mcp/v1self",
}


class GoogleWorkspaceMCP:
    """Minimal client for Google's official Streamable HTTP MCP endpoints."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.token_path = Path(os.getenv("GOOGLE_OAUTH_TOKEN", project_root / "rag_data" / "oauth" / "google-token.json"))

    def status(self) -> dict:
        return {
            "configured": self.token_path.is_file(),
            "token_path": str(self.token_path),
            "servers": SERVERS,
            "setup": "Run: .venv\\Scripts\\python.exe scripts\\authorize_google_workspace.py",
        }

    def _credentials(self) -> Credentials:
        if not self.token_path.is_file():
            raise RuntimeError("Google Workspace is not connected. Run scripts/authorize_google_workspace.py first.")
        credentials = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(GoogleAuthRequest())
            self.token_path.write_text(credentials.to_json(), encoding="utf-8")
        if not credentials.valid:
            raise RuntimeError("Google OAuth credentials are invalid or expired. Re-run the authorization script.")
        return credentials

    def call(self, server: str, tool_name: str, arguments: dict[str, Any]) -> dict:
        if server not in SERVERS:
            raise ValueError(f"Unknown Google Workspace MCP server: {server}")
        credentials = self._credentials()
        payload = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        response = httpx.post(
            SERVERS[server],
            headers={
                "Authorization": f"Bearer {credentials.token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            json=payload,
            timeout=90,
        )
        response.raise_for_status()
        data = self._decode(response)
        if "error" in data:
            raise RuntimeError(f"Google Workspace MCP error: {data['error']}")
        return data.get("result", data)

    @staticmethod
    def _decode(response: httpx.Response) -> dict:
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" not in content_type:
            return response.json()
        for line in reversed(response.text.splitlines()):
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise RuntimeError("Google Workspace MCP returned no JSON result.")
