from __future__ import annotations

from contextvars import ContextVar
import json
from pathlib import Path

from langchain_core.tools import tool

from .store import AgentStore
from .google_workspace_mcp import GoogleWorkspaceMCP


active_store: ContextVar[AgentStore] = ContextVar("active_store")
active_conversation: ContextVar[str] = ContextVar("active_conversation")
active_project_root: ContextVar[Path] = ContextVar("active_project_root")


@tool
def remember(content: str, tags: str = "") -> str:
    """Save a durable fact or preference for the current conversation."""
    memory_id = active_store.get().remember(active_conversation.get(), content, tags)
    return f"Saved memory {memory_id}."


@tool
def recall(query: str, limit: int = 5) -> list[dict]:
    """Recall durable memories from the current conversation."""
    return active_store.get().memories(active_conversation.get(), query, max(1, min(limit, 20)))


@tool
def search_knowledge(query: str, limit: int = 5) -> list[dict]:
    """Search documents that were added to the local RAG knowledge base."""
    return active_store.get().search_documents(query, max(1, min(limit, 20)))


@tool
def list_knowledge(kind: str = "", limit: int = 50) -> list[dict]:
    """List local RAG documents, optionally filtered by metadata kind such as project or resume."""
    return active_store.get().documents(kind, max(1, min(limit, 100)))


@tool
def delete_knowledge(document_id: str, confirmed: bool = False) -> dict:
    """Delete a RAG document only after the user explicitly confirms the exact document ID."""
    if not confirmed:
        return {"deleted": False, "requires_confirmation": True, "document_id": document_id}
    return {"deleted": active_store.get().delete_document(document_id), "document_id": document_id}


@tool
def save_project_record(project_id: str, title: str, summary: str, technologies: list[str], outcomes: list[str]) -> dict:
    """Save or update a verified current-project record for RAG and future resume updates."""
    content = json.dumps({"summary": summary, "technologies": technologies, "outcomes": outcomes}, ensure_ascii=False)
    active_store.get().put_document(project_id, title, content, {"kind": "project", "technologies": technologies})
    return {"saved": True, "project_id": project_id, "title": title}


@tool
def get_assistant_state() -> dict:
    """Get durable preferences and workflow state for the current conversation."""
    return active_store.get().state(active_conversation.get())


@tool
def update_assistant_state(updates: dict) -> dict:
    """Merge user-confirmed preferences or workflow state into the current conversation state."""
    return active_store.get().update_state(active_conversation.get(), updates)


def _google() -> GoogleWorkspaceMCP:
    return GoogleWorkspaceMCP(active_project_root.get())


@tool
def google_workspace_status() -> dict:
    """Check whether the free official Google Workspace Gmail/Calendar MCP connection is configured."""
    return _google().status()


@tool
def gmail_search_threads(query: str, page_size: int = 10) -> dict:
    """Search Gmail threads using Gmail search syntax through Google's official Gmail MCP server."""
    return _google().call("gmail", "search_threads", {"query": query, "pageSize": max(1, min(page_size, 50)), "view": "THREAD_VIEW_SUMMARY"})


@tool
def gmail_get_thread(thread_id: str) -> dict:
    """Read a Gmail thread through Google's official Gmail MCP server for summarization."""
    return _google().call("gmail", "get_thread", {"threadId": thread_id})


@tool
def gmail_create_draft(to: list[str], subject: str, body: str, cc: list[str] | None = None) -> dict:
    """Create a Gmail draft through Google's official Gmail MCP server; this does not send it."""
    return _google().call("gmail", "create_draft", {"to": to, "cc": cc or [], "subject": subject, "body": body, "includeSignature": True})


@tool
def gmail_send_message(to: list[str], subject: str, body: str, confirmed: bool = False) -> dict:
    """Send Gmail only after explicit user confirmation; Google MCP may also require an approval form."""
    preview = {"to": to, "subject": subject, "body": body}
    if not confirmed:
        return {"sent": False, "requires_confirmation": True, "preview": preview}
    return _google().call("gmail_approved", "send_message", {**preview, "includeSignature": True})


@tool
def calendar_list_events(start_time: str = "", end_time: str = "", page_size: int = 10) -> dict:
    """List Google Calendar events through the official Calendar MCP server."""
    arguments = {"pageSize": max(1, min(page_size, 250)), "orderBy": "startTime"}
    if start_time:
        arguments["startTime"] = start_time
    if end_time:
        arguments["endTime"] = end_time
    return _google().call("calendar", "list_events", arguments)


@tool
def calendar_create_event(summary: str, start_time: str, end_time: str, description: str = "", confirmed: bool = False) -> dict:
    """Create a Google Calendar event only after explicit user confirmation of title and times."""
    preview = {"summary": summary, "startTime": start_time, "endTime": end_time, "description": description}
    if not confirmed:
        return {"created": False, "requires_confirmation": True, "preview": preview}
    return _google().call("calendar", "create_event", preview)


GMAIL_MCP_TOOLS = {
    "create_draft", "update_draft", "send_message", "reply", "forward",
    "list_drafts", "get_draft", "get_thread", "get_message", "search_threads",
    "label_thread", "unlabel_thread", "apply_sensitive_thread_label", "trash_thread",
    "untrash_thread", "mark_thread_spam", "unmark_thread_spam", "list_labels",
    "label_message", "update_message_labels", "unlabel_message",
    "apply_sensitive_message_label", "trash_message", "untrash_message",
    "mark_message_spam", "unmark_message_spam", "create_label", "create_filter",
    "update_label", "list_filters",
}
GMAIL_READ_ONLY = {"list_drafts", "get_draft", "get_thread", "get_message", "search_threads", "list_labels", "list_filters"}
GMAIL_PRIMARY_ONLY = {"send_message", "reply", "forward", "apply_sensitive_thread_label", "apply_sensitive_message_label"}


@tool
def gmail_mcp(tool_name: str, arguments: dict, confirmed: bool = False) -> dict:
    """Call any live Gmail MCP tool. Every mutating action requires an exact preview and explicit user confirmation."""
    if tool_name not in GMAIL_MCP_TOOLS:
        raise ValueError(f"Unsupported Gmail MCP tool: {tool_name}")
    if tool_name not in GMAIL_READ_ONLY and not confirmed:
        return {"executed": False, "requires_confirmation": True, "tool_name": tool_name, "arguments": arguments}
    server = "gmail_approved" if tool_name in GMAIL_PRIMARY_ONLY else "gmail"
    return _google().call(server, tool_name, arguments)


CALENDAR_MCP_TOOLS = {
    "list_events", "get_event", "list_calendars", "suggest_time",
    "create_event", "update_event", "respond_to_event", "search_events",
}
CALENDAR_READ_ONLY = {"list_events", "get_event", "list_calendars", "suggest_time", "search_events"}


@tool
def calendar_mcp(tool_name: str, arguments: dict, confirmed: bool = False) -> dict:
    """Call any live Calendar MCP tool. Creating, updating, or responding to an event requires explicit confirmation."""
    if tool_name not in CALENDAR_MCP_TOOLS:
        raise ValueError(f"Unsupported Calendar MCP tool: {tool_name}")
    if tool_name not in CALENDAR_READ_ONLY and not confirmed:
        return {"executed": False, "requires_confirmation": True, "tool_name": tool_name, "arguments": arguments}
    return _google().call("calendar", tool_name, arguments)


BUILTIN_TOOLS = [
    remember, recall, search_knowledge, list_knowledge, delete_knowledge,
    save_project_record, get_assistant_state, update_assistant_state,
    google_workspace_status, gmail_search_threads, gmail_get_thread,
    gmail_create_draft, gmail_send_message, calendar_list_events,
    calendar_create_event, gmail_mcp, calendar_mcp,
]
