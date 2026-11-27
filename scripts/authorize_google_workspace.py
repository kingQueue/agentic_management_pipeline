from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

from agent_server.google_workspace_mcp import SCOPES


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)
client_file = Path(os.getenv("GOOGLE_OAUTH_CLIENT", ROOT / "config" / "google-oauth-client.json"))
token_file = Path(os.getenv("GOOGLE_OAUTH_TOKEN", ROOT / "rag_data" / "oauth" / "google-token.json"))

if not client_file.is_file():
    raise SystemExit(
        f"Missing {client_file}. Create a Google OAuth Desktop client marked 'Use this client for an AI-powered agent', then save its JSON there."
    )

token_file.parent.mkdir(parents=True, exist_ok=True)
flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
credentials = flow.run_local_server(port=0, access_type="offline", prompt="consent")
token_file.write_text(credentials.to_json(), encoding="utf-8")
print(f"Google Workspace OAuth token saved to {token_file}")
