from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from langchain_core.messages import BaseMessage, messages_from_dict, message_to_dict


class AgentStore:
    """Small local SQLite store for chat history, memories, and RAG documents."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def _initialize(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS messages_conversation
                    ON messages(conversation_id, id);
                CREATE TABLE IF NOT EXISTS memories(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS memories_conversation
                    ON memories(conversation_id, id);
                CREATE TABLE IF NOT EXISTS documents(
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS assistant_state(
                    conversation_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL DEFAULT '{}',
                    updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

    def history(self, conversation_id: str, limit: int = 40) -> list[BaseMessage]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT payload FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                (conversation_id, limit),
            ).fetchall()[::-1]
        return messages_from_dict([json.loads(row["payload"]) for row in rows])

    def append_messages(self, conversation_id: str, messages: list[BaseMessage]) -> None:
        records = [(conversation_id, json.dumps(message_to_dict(message), ensure_ascii=False)) for message in messages]
        with self._lock, self._connect() as con:
            con.executemany("INSERT INTO messages(conversation_id,payload) VALUES (?,?)", records)

    def clear_conversation(self, conversation_id: str) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            con.execute("DELETE FROM memories WHERE conversation_id=?", (conversation_id,))

    def remember(self, conversation_id: str, content: str, tags: str = "") -> int:
        with self._lock, self._connect() as con:
            cursor = con.execute(
                "INSERT INTO memories(conversation_id,content,tags) VALUES (?,?,?)",
                (conversation_id, content.strip(), tags.strip()),
            )
            return int(cursor.lastrowid)

    def memories(self, conversation_id: str, query: str = "", limit: int = 8) -> list[dict]:
        terms = self._terms(query)
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT id,content,tags,created FROM memories WHERE conversation_id=? ORDER BY id DESC LIMIT 100",
                (conversation_id,),
            ).fetchall()
        ranked = self._rank(rows, terms, ("content", "tags"))
        return [dict(row) for row in ranked[:limit]]

    def put_document(self, document_id: str, title: str, content: str, metadata: dict | None = None) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO documents(id,title,content,metadata) VALUES (?,?,?,?)",
                (document_id, title.strip(), content, json.dumps(metadata or {}, ensure_ascii=False)),
            )

    def delete_document(self, document_id: str) -> bool:
        with self._lock, self._connect() as con:
            return con.execute("DELETE FROM documents WHERE id=?", (document_id,)).rowcount > 0

    def documents(self, kind: str = "", limit: int = 100) -> list[dict]:
        with self._lock, self._connect() as con:
            rows = con.execute("SELECT id,title,content,metadata,created FROM documents ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item["metadata"])
            if not kind or item["metadata"].get("kind") == kind:
                results.append(item)
        return results

    def state(self, conversation_id: str) -> dict:
        with self._lock, self._connect() as con:
            row = con.execute("SELECT payload FROM assistant_state WHERE conversation_id=?", (conversation_id,)).fetchone()
        return json.loads(row["payload"]) if row else {}

    def update_state(self, conversation_id: str, updates: dict) -> dict:
        current = self.state(conversation_id)
        current.update(updates)
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO assistant_state(conversation_id,payload,updated) VALUES (?,?,CURRENT_TIMESTAMP)",
                (conversation_id, json.dumps(current, ensure_ascii=False)),
            )
        return current

    def search_documents(self, query: str, limit: int = 5) -> list[dict]:
        terms = self._terms(query)
        with self._lock, self._connect() as con:
            rows = con.execute("SELECT id,title,content,metadata,created FROM documents").fetchall()
        ranked = self._rank(rows, terms, ("title", "content"))
        results = []
        for row in ranked[:limit]:
            item = dict(row)
            item["metadata"] = json.loads(item["metadata"])
            item["content"] = item["content"][:4000]
            results.append(item)
        return results

    @staticmethod
    def _terms(query: str) -> list[str]:
        return [term.casefold() for term in re.findall(r"[A-Za-z0-9_-]{2,}", query)][:20]

    @staticmethod
    def _rank(rows: list[sqlite3.Row], terms: list[str], fields: tuple[str, ...]) -> list[sqlite3.Row]:
        if not terms:
            return list(rows)
        scored = []
        for row in rows:
            haystack = " ".join(str(row[field]) for field in fields).casefold()
            score = sum(haystack.count(term) for term in terms)
            if score:
                scored.append((score, row))
        scored.sort(key=lambda item: (item[0], item[1]["id"]), reverse=True)
        return [row for _, row in scored]
