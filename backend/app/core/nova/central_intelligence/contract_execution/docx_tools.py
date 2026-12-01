"""DOCX helpers including genuine Word revision marks (w:ins / w:del)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def _revision_id() -> str:
    # Word accepts numeric revision ids; keep them small and unique enough for demos.
    return str(int(datetime.now(timezone.utc).timestamp()) % 1_000_000)


def _set_run_text(run_el, text: str, *, deleted: bool = False) -> None:
    text_tag = "w:delText" if deleted else "w:t"
    text_el = OxmlElement(text_tag)
    text_el.set(qn("xml:space"), "preserve")
    text_el.text = text
    run_el.append(text_el)


def add_tracked_insertion(paragraph: Paragraph, text: str, *, author: str = "Nova Editorial") -> None:
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), _revision_id())
    ins.set(qn("w:author"), author)
    ins.set(qn("w:date"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    run.append(rpr)
    _set_run_text(run, text, deleted=False)
    ins.append(run)
    paragraph._p.append(ins)


def add_tracked_deletion(paragraph: Paragraph, text: str, *, author: str = "Nova Editorial") -> None:
    delete = OxmlElement("w:del")
    delete.set(qn("w:id"), _revision_id())
    delete.set(qn("w:author"), author)
    delete.set(qn("w:date"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    run.append(rpr)
    _set_run_text(run, text, deleted=True)
    delete.append(run)
    paragraph._p.append(delete)


def add_plain_run(paragraph: Paragraph, text: str) -> None:
    paragraph.add_run(text)


def write_clean_docx(path: Path, *, title: str, paragraphs: Iterable[str], disclaimer: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(disclaimer)
    for block in paragraphs:
        doc.add_paragraph(block)
    doc.save(path)
    return path


def write_marked_up_docx(
    path: Path,
    *,
    title: str,
    disclaimer: str,
    segments: list[dict[str, str]],
) -> Path:
    """Write a DOCX with mixed plain / inserted / deleted revision marks.

    segments: [{"kind": "plain"|"ins"|"del", "text": "..."}]
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(disclaimer)
    paragraph = doc.add_paragraph()
    for segment in segments:
        kind = segment.get("kind") or "plain"
        text = segment.get("text") or ""
        if kind == "ins":
            add_tracked_insertion(paragraph, text)
        elif kind == "del":
            add_tracked_deletion(paragraph, text)
        else:
            add_plain_run(paragraph, text)
    doc.save(path)
    return path


def write_simple_docx(path: Path, *, title: str, sections: list[tuple[str, list[str]]], disclaimer: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(disclaimer)
    for heading, paragraphs in sections:
        doc.add_heading(heading, level=2)
        for block in paragraphs:
            doc.add_paragraph(block)
    doc.save(path)
    return path
