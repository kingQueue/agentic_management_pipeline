from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

from agent_server.google_workspace_mcp import SCOPES


def validate_client_file(client_file: Path) -> None:
    try:
        data = json.loads(client_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"OAuth client JSON is not valid: {error}") from error
    client = data.get("installed")
    if not isinstance(client, dict):
        raise SystemExit("OAuth JSON must contain an 'installed' Desktop application client.")
    missing = [key for key in ("client_id", "client_secret", "auth_uri", "token_uri") if not client.get(key)]
    if missing:
        raise SystemExit("OAuth Desktop client JSON is missing: " + ", ".join(missing))


def main() -> None:
    parser = argparse.ArgumentParser(description="Authorize Google Workspace for the local Kaepora agent.")
    parser.add_argument("--check", action="store_true", help="Validate configuration without opening a browser.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", override=False)
    client_file = Path(os.getenv("GOOGLE_OAUTH_CLIENT", ROOT / "config" / "google-oauth-client.json"))
    token_file = Path(os.getenv("GOOGLE_OAUTH_TOKEN", ROOT / "rag_data" / "oauth" / "google-token.json"))

    if not client_file.is_file():
        raise SystemExit(
            f"Missing {client_file}. Create a Google OAuth Desktop client marked 'Use this client for an AI-powered agent', then save its JSON there."
        )
    validate_client_file(client_file)
    if args.check:
        print(f"OAuth Desktop client JSON is valid: {client_file}")
        return

    token_file.parent.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    credentials = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token_file.write_text(credentials.to_json(), encoding="utf-8")
    print(f"Google Workspace OAuth token saved to {token_file}")


if __name__ == "__main__":
    main()
