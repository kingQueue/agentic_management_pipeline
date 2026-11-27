from __future__ import annotations

import argparse
import json
import os
import uuid
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)

from .graph import AgentRuntime
from .google_workspace_mcp import GoogleWorkspaceMCP


ROOT = Path(__file__).resolve().parent
runtime = AgentRuntime(ROOT)


class LocalOnlyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        client = scope.get("client")
        host = client[0] if client else "127.0.0.1"
        if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            response = JSONResponse({"error": "This API accepts loopback connections only."}, status_code=403)
            return await response(scope, receive, send)
        expected = os.getenv("AGENT_SERVER_TOKEN", "").strip()
        path = scope.get("path", "")
        if expected and path not in {"/health", "/api/tags"}:
            headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}
            supplied = headers.get("authorization", "").removeprefix("Bearer ").strip()
            if supplied != expected:
                response = JSONResponse({"error": "Invalid or missing bearer token."}, status_code=401)
                return await response(scope, receive, send)
        return await self.app(scope, receive, send)


async def body(request: Request) -> dict:
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Request body must be valid JSON")
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object")
    return data


async def health(_: Request) -> JSONResponse:
    return JSONResponse({
        "ok": True,
        "service": "agentic-management-pipeline",
        "provider": runtime.provider,
        "model": runtime.model_name,
        "tools": len(runtime.registry.tools),
        "skills": len(runtime.registry.skills),
        "extension_errors": runtime.registry.errors,
        "google_workspace": GoogleWorkspaceMCP(runtime.project_root).status(),
    })


async def tools(_: Request) -> JSONResponse:
    return JSONResponse({"tools": runtime.registry.tool_summary(), "errors": runtime.registry.errors})


async def skills(_: Request) -> JSONResponse:
    return JSONResponse({"skills": runtime.registry.skill_summary(), "errors": runtime.registry.errors})


async def reload_extensions(_: Request) -> JSONResponse:
    return JSONResponse(runtime.reload())


async def messages(request: Request) -> JSONResponse:
    data = await body(request)
    result = await runtime.chat(
        message=str(data.get("message", "")),
        conversation_id=str(data.get("conversation_id") or uuid.uuid4()),
        skill_names=data.get("skills"),
        system_prompt=str(data.get("system_prompt", "")),
        character=data.get("character") if isinstance(data.get("character"), dict) else None,
    )
    return JSONResponse(result)


async def clear_conversation(request: Request) -> JSONResponse:
    conversation_id = request.path_params["conversation_id"]
    runtime.store.clear_conversation(conversation_id)
    return JSONResponse({"ok": True, "conversation_id": conversation_id})


async def put_document(request: Request) -> JSONResponse:
    data = await body(request)
    document_id = str(data.get("id") or uuid.uuid4())
    title = str(data.get("title") or document_id)
    content = str(data.get("content") or "")
    if not content.strip():
        raise ValueError("content is required")
    runtime.store.put_document(document_id, title, content, data.get("metadata"))
    return JSONResponse({"ok": True, "id": document_id, "characters": len(content)})


async def list_documents(_: Request) -> JSONResponse:
    return JSONResponse({"documents": runtime.store.documents()})


async def assistant_state(request: Request) -> JSONResponse:
    return JSONResponse({"conversation_id": request.path_params["conversation_id"], "state": runtime.store.state(request.path_params["conversation_id"])})


async def delete_document(request: Request) -> JSONResponse:
    document_id = request.path_params["document_id"]
    return JSONResponse({"ok": runtime.store.delete_document(document_id), "id": document_id})


async def ollama_tags(_: Request) -> JSONResponse:
    if runtime.provider == "ollama":
        try:
            import httpx

            response = httpx.get(f"{runtime.ollama_base_url.rstrip('/')}/api/tags", timeout=10)
            response.raise_for_status()
            return JSONResponse(response.json())
        except Exception:
            pass
    return JSONResponse({"models": [{"name": runtime.model_name, "model": runtime.model_name}]})


async def ollama_chat(request: Request) -> Response:
    payload = await body(request)
    character_name = request.headers.get("x-character-name", "")
    conversation_id = request.headers.get("x-conversation-id", "")
    if character_name.casefold() == "kaepora gaebora" and conversation_id:
        result = await runtime.character_room_chat(payload, conversation_id, character_name)
        content = result["reply"]
        calls = []
    else:
        answer = await runtime.ollama_chat(payload)
        content = answer.content or ""
        calls = answer.tool_calls
    tool_calls = []
    for index, call in enumerate(calls):
        tool_calls.append({
            "type": "function",
            "function": {"index": index, "name": call["name"], "arguments": call.get("args", {})},
        })
    event = {
        "model": runtime.model_name,
        "created_at": "",
        "message": {"role": "assistant", "content": content, "tool_calls": tool_calls},
        "done": True,
        "done_reason": "stop",
    }
    encoded = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
    return StreamingResponse(iter([encoded]), media_type="application/x-ndjson")


async def error_handler(_: Request, error: Exception) -> JSONResponse:
    status = 400 if isinstance(error, ValueError) else 500
    message = str(error) if status == 400 else "The local agent server encountered an error."
    return JSONResponse({"error": message, "type": type(error).__name__}, status_code=status)


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/v1/tools", tools, methods=["GET"]),
    Route("/v1/skills", skills, methods=["GET"]),
    Route("/v1/reload", reload_extensions, methods=["POST"]),
    Route("/v1/messages", messages, methods=["POST"]),
    Route("/v1/character-room/messages", messages, methods=["POST"]),
    Route("/v1/conversations/{conversation_id}", clear_conversation, methods=["DELETE"]),
    Route("/v1/rag/documents", put_document, methods=["POST"]),
    Route("/v1/rag/documents", list_documents, methods=["GET"]),
    Route("/v1/rag/documents/{document_id}", delete_document, methods=["DELETE"]),
    Route("/v1/state/{conversation_id}", assistant_state, methods=["GET"]),
    Route("/api/tags", ollama_tags, methods=["GET"]),
    Route("/api/chat", ollama_chat, methods=["POST"]),
]

app = Starlette(
    debug=False,
    routes=routes,
    exception_handlers={Exception: error_handler},
)
app.add_middleware(LocalOnlyMiddleware)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local LangGraph server for Character Room")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("AGENT_SERVER_PORT", "8008")))
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("This server is intentionally loopback-only.")
    uvicorn.run("agent_server.app:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
