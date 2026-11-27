from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from langchain_core.tools import tool

from agent_server.runtime_context import active_project_root, active_store


def _workspace_file(relative_path: str, suffix: str) -> Path:
    root = (active_project_root.get() / "private_workspace").resolve()
    target = (root / relative_path).resolve()
    if root != target and root not in target.parents:
        raise ValueError("Resume paths must stay inside private_workspace.")
    if target.suffix.casefold() != suffix:
        raise ValueError(f"Expected a {suffix} file.")
    return target


@tool
def ingest_resume(source_file: str, document_id: str = "current-resume") -> dict:
    """Extract a DOCX resume from private_workspace into the ignored local RAG store."""
    source = _workspace_file(source_file, ".docx")
    if not source.is_file():
        raise ValueError(f"Resume not found: {source}")
    document = Document(source)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())
    active_store.get().put_document(document_id, source.stem, text, {"kind": "resume", "source": str(source)})
    return {"ingested": True, "document_id": document_id, "characters": len(text)}


@tool
def format_resume_with_projects(source_file: str, output_file: str, project_ids: list[str] | None = None, confirmed: bool = False) -> dict:
    """Create a formatted DOCX resume copy with verified RAG project records; requires confirmation."""
    source = _workspace_file(source_file, ".docx")
    output = _workspace_file(output_file, ".docx")
    if not confirmed:
        return {"written": False, "requires_confirmation": True, "source": str(source), "output": str(output), "project_ids": project_ids or []}
    if not source.is_file():
        raise ValueError(f"Resume not found: {source}")
    projects = active_store.get().documents("project", 100)
    if project_ids:
        projects = [item for item in projects if item["id"] in set(project_ids)]
    if not projects:
        raise ValueError("No verified project records are available in RAG.")
    document = Document(source)
    section = document.sections[0]
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(10)
    heading = document.add_heading("Selected Projects", level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for project in projects:
        details = json.loads(project["content"])
        document.add_heading(project["title"], level=2)
        summary = details.get("summary", "").strip()
        if summary:
            document.add_paragraph(summary)
        for outcome in details.get("outcomes", []):
            document.add_paragraph(outcome, style="List Bullet")
        technologies = details.get("technologies", [])
        if technologies:
            paragraph = document.add_paragraph()
            paragraph.add_run("Technologies: ").bold = True
            paragraph.add_run(", ".join(technologies))
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)
    return {"written": True, "output": str(output), "projects_added": [item["id"] for item in projects]}


TOOLS = [ingest_resume, format_resume_with_projects]
