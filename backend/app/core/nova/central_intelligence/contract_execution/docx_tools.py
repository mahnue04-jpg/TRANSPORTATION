"""DOCX helpers including genuine Word revision marks and comments."""

from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def _revision_id(seed: int = 0) -> str:
    return str((int(datetime.now(timezone.utc).timestamp()) + seed) % 1_000_000)


def _set_run_text(run_el, text: str, *, deleted: bool = False) -> None:
    text_tag = "w:delText" if deleted else "w:t"
    text_el = OxmlElement(text_tag)
    text_el.set(qn("xml:space"), "preserve")
    text_el.text = text
    run_el.append(text_el)


def add_tracked_insertion(paragraph: Paragraph, text: str, *, author: str = "Nova Editorial", seed: int = 0) -> None:
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), _revision_id(seed))
    ins.set(qn("w:author"), author)
    ins.set(qn("w:date"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    run = OxmlElement("w:r")
    run.append(OxmlElement("w:rPr"))
    _set_run_text(run, text, deleted=False)
    ins.append(run)
    paragraph._p.append(ins)


def add_tracked_deletion(paragraph: Paragraph, text: str, *, author: str = "Nova Editorial", seed: int = 0) -> None:
    delete = OxmlElement("w:del")
    delete.set(qn("w:id"), _revision_id(seed + 17))
    delete.set(qn("w:author"), author)
    delete.set(qn("w:date"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    run = OxmlElement("w:r")
    run.append(OxmlElement("w:rPr"))
    _set_run_text(run, text, deleted=True)
    delete.append(run)
    paragraph._p.append(delete)


def add_plain_run(paragraph: Paragraph, text: str) -> None:
    paragraph.add_run(text)


def add_comment_anchors(paragraph: Paragraph, comment_id: int) -> None:
    start = OxmlElement("w:commentRangeStart")
    start.set(qn("w:id"), str(comment_id))
    end = OxmlElement("w:commentRangeEnd")
    end.set(qn("w:id"), str(comment_id))
    ref = OxmlElement("w:r")
    ref_el = OxmlElement("w:commentReference")
    ref_el.set(qn("w:id"), str(comment_id))
    ref.append(ref_el)
    paragraph._p.insert(0, start)
    paragraph._p.append(end)
    paragraph._p.append(ref)


def inject_comments_part(path: Path, comments: list[dict[str, str]]) -> Path:
    """Post-process a DOCX zip to include a genuine word/comments.xml part."""
    if not comments:
        return path
    comments_xml_items = []
    for item in comments:
        cid = escape(str(item.get("id") or "0"))
        author = escape(item.get("author") or "Nova Editorial")
        text = escape(item.get("text") or "")
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        comments_xml_items.append(
            f'<w:comment w:id="{cid}" w:author="{author}" w:date="{stamp}" w:initials="NE">'
            f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:comment>"
        )
    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + "".join(comments_xml_items)
        + "</w:comments>"
    )
    tmp = path.with_suffix(".comments.tmp.docx")
    with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml" and "comments.xml" not in data.decode("utf-8", "ignore"):
                text = data.decode("utf-8")
                text = text.replace(
                    "</Types>",
                    '<Override PartName="/word/comments.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
                    "</Types>",
                )
                data = text.encode("utf-8")
            if item.filename == "word/_rels/document.xml.rels" and "comments.xml" not in data.decode("utf-8", "ignore"):
                text = data.decode("utf-8")
                text = text.replace(
                    "</Relationships>",
                    '<Relationship Id="rIdCommentsNova" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" '
                    'Target="comments.xml"/></Relationships>',
                )
                data = text.encode("utf-8")
            zout.writestr(item, data)
        zout.writestr("word/comments.xml", comments_xml)
    tmp.replace(path)
    return path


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
    comments: list[dict[str, str]] | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(disclaimer)
    paragraph = doc.add_paragraph()
    for idx, segment in enumerate(segments):
        kind = segment.get("kind") or "plain"
        text = segment.get("text") or ""
        if kind == "ins":
            add_tracked_insertion(paragraph, text, seed=idx)
        elif kind == "del":
            add_tracked_deletion(paragraph, text, seed=idx)
        else:
            add_plain_run(paragraph, text)
    comment_items = comments or []
    if comment_items:
        add_comment_anchors(paragraph, int(comment_items[0].get("id") or 0))
    doc.save(path)
    if comment_items:
        inject_comments_part(path, comment_items)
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


def write_commented_docx(
    path: Path,
    *,
    title: str,
    disclaimer: str,
    paragraphs: list[str],
    comments: list[dict[str, str]],
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(disclaimer)
    for idx, block in enumerate(paragraphs):
        p = doc.add_paragraph(block)
        if idx < len(comments):
            add_comment_anchors(p, int(comments[idx].get("id") or idx))
    doc.save(path)
    inject_comments_part(path, comments)
    return path
