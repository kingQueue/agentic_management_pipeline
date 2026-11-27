import tempfile
import unittest
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

from agent_server.registry import ExtensionRegistry
from agent_server.google_workspace_mcp import GoogleWorkspaceMCP
from agent_server.store import AgentStore


class AgentStoreTests(unittest.TestCase):
    def test_history_memory_and_rag_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            store = AgentStore(Path(folder) / "agent.sqlite3")
            store.append_messages("room-1", [HumanMessage(content="hello"), AIMessage(content="hi")])
            self.assertEqual([item.content for item in store.history("room-1")], ["hello", "hi"])
            store.remember("room-1", "The user prefers concise answers", "preference")
            self.assertIn("concise", store.memories("room-1", "concise")[0]["content"])
            store.put_document("guide", "Guide", "LangGraph agents can call tools.")
            self.assertEqual(store.search_documents("LangGraph")[0]["id"], "guide")
            self.assertEqual(store.update_state("room-1", {"timezone": "America/New_York"})["timezone"], "America/New_York")
            self.assertEqual(store.state("room-1")["timezone"], "America/New_York")
            self.assertEqual(store.documents()[0]["id"], "guide")

    def test_registry_loads_tools_and_skills(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "skills").mkdir(parents=True)
            (root / "tools").mkdir(parents=True)
            (root / "skills" / "demo.md").write_text("Use short answers.", encoding="utf-8")
            (root / "tools" / "demo.py").write_text(
                "from langchain_core.tools import tool\n"
                "@tool\n"
                "def echo(text: str) -> str:\n"
                "    \"\"\"Echo text.\"\"\"\n"
                "    return text\n"
                "TOOLS=[echo]\n",
                encoding="utf-8",
            )
            registry = ExtensionRegistry(root)
            self.assertFalse(registry.errors)
            self.assertIn("echo", [tool.name for tool in registry.tools])
            self.assertIn("demo", registry.skills)

    def test_google_workspace_reports_unconfigured_without_secrets(self):
        with tempfile.TemporaryDirectory() as folder:
            status = GoogleWorkspaceMCP(Path(folder)).status()
            self.assertFalse(status["configured"])
            self.assertIn("gmail", status["servers"])


if __name__ == "__main__":
    unittest.main()
