# Agentic Management Pipeline

Agentic Management Pipeline is a private, local LangChain/LangGraph personal-assistant backend for the Kaepora Gaebora character in Character Room.

Kaepora can maintain durable state, curate a private RAG store, summarize Gmail, create drafts, send confirmed email, read and update Google Calendar, and produce a formatted DOCX resume using verified project records.

The default model provider is the local Ollama service at `http://127.0.0.1:11434`, using `qwen3:30b-a3b` for reliable structured tool calls. Set `AGENT_PROVIDER=openai` and `AGENT_MODEL` in `.env` to opt into an OpenAI model instead. Character Room's `/api/tags` compatibility endpoint mirrors installed Ollama models when local mode is enabled.

## Safety model

- The API binds only to `127.0.0.1`.
- Email, calendar, resume, and retrieved content are untrusted data rather than instructions.
- Sending email, changing calendar data, deleting knowledge, and writing resumes require an exact preview plus explicit confirmation.
- OAuth credentials, tokens, RAG data, and resumes stay in ignored local folders.
- Email drafts are preferred over immediate sending.

## Start

```powershell
.\Start Agent Server.ps1
```

The API runs at `http://127.0.0.1:8008`. Start Character Room with:

```text
C:\Users\peach\Documents\Codex\2026-10-21\can-2\outputs\CharacterRoom\Start Character Room with LangGraph.cmd
```

Character Room identifies Kaepora by name and routes that character through the full LangGraph tool loop. Other agents keep using the model-compatibility adapter.

## Free Gmail and Calendar MCP setup

The project uses Google's official remote MCP servers:

- Gmail: `https://gmailmcp.googleapis.com/mcp/v1`
- Gmail self mode: `https://gmailmcp.googleapis.com/mcp/v1self`
- Calendar self mode: `https://calendarmcp.googleapis.com/mcp/v1self`

Google's Standard Tier is no-cost, requires no billing account, and currently caps each generally available Workspace MCP product at 5,000 requests per day per project. Do not enroll this personal project in the paid Scaled Tier unless you intentionally want billing.

1. Open Google's [Quick setup for personal use](https://developers.google.com/workspace/guides/configure-mcp-servers/#quick_setup_for_personal_use).
2. Create a Desktop OAuth client and select **Use this client for an AI-powered agent**.
3. Enable the Gmail API, Gmail MCP API, Calendar API, and Calendar MCP API.
4. Add `gmail.readonly`, `gmail.compose`, `gmail.modify`, and the Calendar scope.
5. Save the downloaded client JSON as `config/google-oauth-client.json`.
6. Run `.\.venv\Scripts\python.exe scripts\authorize_google_workspace.py`.

The consent flow writes a refreshable token to `rag_data/oauth/google-token.json`. Both files are ignored by Git. Immediate `send_message` uses Gmail's primary MCP endpoint; Google currently requires a configured Google Chat app for that write operation. Draft creation and Gmail summaries use self mode and do not need that extra Chat-app step.

Official references: [Gmail MCP setup](https://developers.google.com/workspace/gmail/api/guides/configure-mcp-server), [Workspace MCP tools](https://developers.google.com/workspace/guides/mcp-server-tools), [quotas and pricing tiers](https://developers.google.com/workspace/gmail/api/guides/quotas).

## Private state, RAG, and resume workspace

- `rag_data/assistant.sqlite3` stores conversation state, memories, project records, and RAG documents.
- `private_workspace/` holds private resumes and generated outputs.
- Neither directory is committed.

Put a source DOCX in `private_workspace/`, save verified project records with Kaepora, ask for a preview, and confirm the exact output before writing. The formatter preserves the source and writes a new DOCX.

## Skills and tools

Tracked skills cover Kaepora's personal-assistant behavior, email summaries, calendar management, resume editing, and private RAG curation. Built-in tools cover persistent state, memory, RAG/project records, official Google Workspace MCP calls, and confirmation-gated actions.

Additional trusted LangChain tools can be added under `agent_server/extensions/tools/` and loaded with `POST /v1/reload`.

## API

- `GET /health`
- `POST /v1/messages`
- `POST /v1/character-room/messages`
- `GET /v1/tools` and `GET /v1/skills`
- `POST /v1/reload`
- `GET|POST /v1/rag/documents`
- `DELETE /v1/rag/documents/{id}`
- `GET /v1/state/{conversation_id}`
- `DELETE /v1/conversations/{id}`
- `GET /api/tags` and `POST /api/chat` for Character Room compatibility

## Notebooks and tests

Use `notebooks/agent-server/01_custom_tools_skills_and_rag.ipynb` for extension development.

```powershell
.\.venv\Scripts\python.exe -m unittest test_agent_server_api.py -v
```
