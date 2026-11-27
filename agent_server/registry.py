from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

from langchain_core.tools import BaseTool

from .runtime_context import BUILTIN_TOOLS


@dataclass(frozen=True)
class Skill:
    name: str
    instructions: str
    path: Path


class ExtensionRegistry:
    """Loads trusted local Python tools and Markdown skills from disk."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.tools_dir = self.root / "tools"
        self.skills_dir = self.root / "skills"
        self.tools_dir.mkdir(parents=True, exist_ok=True)
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.tools: list[BaseTool] = []
        self.skills: dict[str, Skill] = {}
        self.errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        self.errors = []
        tools: list[BaseTool] = list(BUILTIN_TOOLS)
        for path in sorted(self.tools_dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            module_name = f"agent_server_user_tool_{path.stem}"
            try:
                spec = importlib.util.spec_from_file_location(module_name, path)
                if spec is None or spec.loader is None:
                    raise RuntimeError("Could not create an import spec")
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                exported = getattr(module, "TOOLS", None)
                if not isinstance(exported, (list, tuple)):
                    raise TypeError("Module must export a TOOLS list")
                if not all(isinstance(item, BaseTool) for item in exported):
                    raise TypeError("Every TOOLS item must be a LangChain BaseTool")
                tools.extend(exported)
            except Exception as error:
                self.errors.append(f"{path.name}: {type(error).__name__}: {error}")
        names = [item.name for item in tools]
        if len(names) != len(set(names)):
            duplicates = sorted({name for name in names if names.count(name) > 1})
            self.errors.append("Duplicate tool names: " + ", ".join(duplicates))
            tools = list(BUILTIN_TOOLS)
        self.tools = tools

        skills: dict[str, Skill] = {}
        for path in sorted(self.skills_dir.glob("*.md")):
            if path.name.casefold() == "readme.md" or path.name.startswith("_"):
                continue
            try:
                content = path.read_text(encoding="utf-8").strip()
                if content:
                    skills[path.stem] = Skill(path.stem, content, path)
            except Exception as error:
                self.errors.append(f"{path.name}: {type(error).__name__}: {error}")
        self.skills = skills

    def tool_summary(self) -> list[dict]:
        return [{"name": item.name, "description": item.description} for item in self.tools]

    def skill_summary(self) -> list[dict]:
        return [{"name": item.name, "path": str(item.path)} for item in self.skills.values()]

    def skill_prompt(self, names: list[str] | None) -> str:
        selected = list(self.skills) if not names else names
        missing = [name for name in selected if name not in self.skills]
        if missing:
            raise ValueError("Unknown skills: " + ", ".join(missing))
        return "\n\n".join(f"## Skill: {name}\n{self.skills[name].instructions}" for name in selected)
