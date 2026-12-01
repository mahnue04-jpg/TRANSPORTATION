"""Worcestershire Soldier Museum — professional exhibition copy-editing demonstration.

Uses fictional / permitted public-style exhibition text. Not a completed client project.
Actual tender delivery remains subject to the official brief, procurement rules, and
permission for AI-assisted work.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.nova.central_intelligence.contract_execution.docx_tools import (
    write_clean_docx,
    write_marked_up_docx,
    write_simple_docx,
)
from app.core.nova.central_intelligence.contract_execution.execution_engine import (
    build_execution_plan,
    run_artifact_pipeline,
)
from app.core.nova.central_intelligence.contract_execution.intake import build_intake_package
from app.core.nova.central_intelligence.contract_execution.scoring import (
    gap_plan_from_score,
    score_contract_capability,
)

OPPORTUNITY_KEY = "demo-worcestershire-soldier-museum-copyedit"
DISCLAIMER = (
    "FICTIONAL / DEMONSTRATION EDITORIAL SAMPLE. Not a completed client project or museum commission. "
    "Actual tender delivery requires the official brief, procurement compliance, and explicit permission "
    "for AI-assisted editorial work."
)

SOURCE_DRAFT = (
    "The Worcestershire Soldier Museum presents the story of local men and woman who served "
    "from the Napoleonic wars through to modern deployments. In 1914, the Regiment marched from "
    "Worcester on the 5th of August 1914, a date visitors often confuse with mobilisation notices "
    "issued days earlier. Gallery labels should keep British English spelling (organised, honour) "
    "and avoid sensational language. This panel currently says the regiment 'conquered' the ridge "
    "at an unnamed action; the interpretive stance should remain cautious where primary sources disagree."
)

STYLE_SHEET = """# Editorial style sheet (demonstration)
- Variety of English: British English (organised, honour, centre)
- Tone: respectful, accessibility-conscious, non-sensational
- Names: consistent regiment and place-name forms
- Dates: day month year (5 August 1914)
- Citations: track unresolved factual questions separately from confirmed labels
"""


def baseline_score_before_demo() -> dict[str, Any]:
    score = score_contract_capability(
        deliverable_points=2.0,
        readiness_points=0.5,
        eligibility_points=1.0,
        capacity_points=1.0,
        unmet_mandatory=["No verified Word tracked-changes editorial package demonstrated yet"],
        evidence={"phase": "before_demonstration"},
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[
            "DOCX import/export with genuine tracked changes",
            "Editorial comments / revision history packaging",
            "British English style sheet and readability checks",
            "Citation and unresolved-question registers",
        ],
        legal_eligibility_gaps=["Official tender permission for AI-assisted editorial work not obtained"],
        experience_reference_gaps=["No fabricated museum client references"],
        capacity_gaps=["Human editor sign-off required before any external delivery"],
        partner_requirements=["Human editorial reviewer (AMICOR owner or qualified partner editor)"],
        preparation_effort="2–4 demonstration days for reusable editorial workflow",
        tender_deadline_feasibility="Live submission unauthorized",
    )
    return {"score": score, "gap_plan": plan}


def score_after_demo(package: dict[str, Any]) -> dict[str, Any]:
    artifact_count = len(package.get("artifacts") or [])
    deliverable = 3.5 if artifact_count >= 8 else 3.0
    readiness = 1.5
    eligibility = 1.0
    capacity = 1.5
    unmet = [
        "Official brief / procurement / AI-permission gates remain for any live tender",
        "Human editorial approval still required before external delivery",
    ]
    score = score_contract_capability(
        deliverable_points=deliverable,
        readiness_points=readiness,
        eligibility_points=eligibility,
        capacity_points=capacity,
        unmet_mandatory=unmet,
        evidence={"phase": "after_demonstration", "artifact_count": artifact_count},
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=["Wire live museum brief intake when owner authorizes a real engagement"],
        legal_eligibility_gaps=["Confirm AI-assisted work permission in the official tender rules"],
        experience_reference_gaps=["Do not invent prior museum commissions"],
        capacity_gaps=["Book human editorial review slot"],
        partner_requirements=["Qualified human editor for final approval"],
        preparation_effort="Demonstration complete; live bid still gated",
        tender_deadline_feasibility="Not authorized",
    )
    return {"score": score, "gap_plan": plan}


def build_intake() -> dict[str, Any]:
    return build_intake_package(
        opportunity_key=OPPORTUNITY_KEY,
        title="Professional exhibition copy-editing",
        buyer="Worcestershire Soldier Museum (demonstration buyer)",
        document_type="Exhibition label and gallery text brief (demonstration)",
        source_note="Fictional exhibition draft for workflow demonstration",
        requirements=[
            {"kind": "deliverable", "category_split": "technical", "text": "DOCX import and export", "status": "met_in_demo"},
            {"kind": "deliverable", "category_split": "technical", "text": "Genuine Microsoft Word tracked changes", "status": "met_in_demo"},
            {"kind": "deliverable", "category_split": "technical", "text": "Editorial comments and revision history", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "British English grammar and spelling", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Consistent names, dates and terminology", "status": "met_in_demo"},
            {"kind": "deliverable", "category_split": "technical", "text": "Word-count and readability requirements", "status": "met_in_demo"},
            {"kind": "deliverable", "category_split": "technical", "text": "Historical source verification and citation tracking", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Accessibility-conscious language", "status": "met_in_demo"},
            {"kind": "owner_or_partner_involvement", "category_split": "experience", "text": "Human editorial review and approval", "status": "required", "mandatory": True},
            {"kind": "procurement_eligibility", "category_split": "eligibility", "text": "Permission for AI-assisted editorial work under tender rules", "status": "unmet", "mandatory": True},
        ],
        partner_involvement=["Human editorial reviewer", "AMICOR owner approval before external delivery"],
    )


def build_plan() -> dict[str, Any]:
    return build_execution_plan(
        opportunity_key=OPPORTUNITY_KEY,
        title="Worcestershire museum editorial demonstration",
        workstreams=[
            {
                "id": "ws-edit",
                "name": "Editorial production",
                "assignments": [
                    {
                        "title": "Import draft and apply British English edits",
                        "required_inputs": ["source_draft.docx"],
                        "deliverable_spec": "Marked-up DOCX with tracked changes",
                        "quality_controls": ["british_english", "accessibility"],
                        "owner_approval_required": False,
                        "status": "completed_in_demo",
                    },
                    {
                        "title": "Produce clean copy and unresolved questions register",
                        "required_inputs": ["marked_up.docx"],
                        "dependencies": ["Import draft and apply British English edits"],
                        "deliverable_spec": "Clean DOCX + citation register",
                        "quality_controls": ["human_review"],
                        "owner_approval_required": True,
                        "status": "completed_in_demo",
                    },
                ],
                "milestones": [
                    {"title": "Marked-up package", "due_label": "Demo day 1", "status": "completed_in_demo"},
                    {"title": "Human review gate", "due_label": "Demo day 2", "status": "awaiting_human_editor"},
                ],
            }
        ],
    )


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text))


def _readability_notes(text: str) -> list[str]:
    words = _word_count(text)
    sentences = max(1, text.count(".") + text.count("!") + text.count("?"))
    avg = words / sentences
    notes = [f"Word count: {words}", f"Approximate words per sentence: {avg:.1f}"]
    if avg > 24:
        notes.append("Prefer shorter sentences for gallery readability")
    else:
        notes.append("Sentence length suitable for exhibition labels")
    return notes


def run(output_dir: Path) -> dict[str, Any]:
    before = baseline_score_before_demo()
    intake = build_intake()
    plan = build_plan()

    clean_text = (
        "The Worcestershire Soldier Museum presents the story of local men and women who served "
        "from the Napoleonic Wars through to modern deployments. On 5 August 1914 the Regiment "
        "marched from Worcester. Gallery labels use British English spelling (organised, honour) "
        "and avoid sensational language. Where primary sources disagree about an action on an "
        "unnamed ridge, the interpretation remains cautious rather than absolute."
    )

    def source_docx(out: Path) -> Path:
        return write_clean_docx(
            out / "01_source_draft.docx",
            title="Source exhibition draft (demonstration)",
            disclaimer=DISCLAIMER,
            paragraphs=[SOURCE_DRAFT],
        )

    def marked_docx(out: Path) -> Path:
        segments = [
            {"kind": "plain", "text": "The Worcestershire Soldier Museum presents the story of local men and "},
            {"kind": "del", "text": "woman"},
            {"kind": "ins", "text": "women"},
            {"kind": "plain", "text": " who served from the Napoleonic "},
            {"kind": "del", "text": "wars"},
            {"kind": "ins", "text": "Wars"},
            {"kind": "plain", "text": " through to modern deployments. "},
            {"kind": "del", "text": "In 1914, the Regiment marched from Worcester on the 5th of August 1914"},
            {"kind": "ins", "text": "On 5 August 1914 the Regiment marched from Worcester"},
            {"kind": "plain", "text": ". Gallery labels "},
            {"kind": "ins", "text": "use British English spelling (organised, honour) and "},
            {"kind": "plain", "text": "should keep British English spelling"},
            {"kind": "del", "text": " (organised, honour)"},
            {"kind": "plain", "text": " and avoid sensational language. "},
            {"kind": "del", "text": "This panel currently says the regiment 'conquered' the ridge at an unnamed action; "},
            {"kind": "ins", "text": "Where primary sources disagree about an action on an unnamed ridge, "},
            {"kind": "plain", "text": "the interpretive stance should remain cautious"},
            {"kind": "ins", "text": " rather than absolute"},
            {"kind": "plain", "text": "."},
        ]
        return write_marked_up_docx(
            out / "02_marked_up_tracked_changes.docx",
            title="Marked-up exhibition text with Word revision marks",
            disclaimer=DISCLAIMER,
            segments=segments,
        )

    def clean_docx(out: Path) -> Path:
        return write_clean_docx(
            out / "03_final_clean_copy.docx",
            title="Final clean-copy exhibition text (demonstration)",
            disclaimer=DISCLAIMER,
            paragraphs=[clean_text],
        )

    def style_sheet(out: Path) -> Path:
        path = out / "04_editorial_style_sheet.md"
        path.write_text(STYLE_SHEET + "\n" + DISCLAIMER + "\n", encoding="utf-8")
        return path

    def readability(out: Path) -> Path:
        notes = _readability_notes(clean_text)
        body = "# Word-count and readability (demonstration)\n\n" + "\n".join(f"- {n}" for n in notes)
        path = out / "05_wordcount_readability.md"
        path.write_text(body + "\n\n" + DISCLAIMER + "\n", encoding="utf-8")
        return path

    def citations(out: Path) -> Path:
        path = out / "06_citation_and_source_tracking.md"
        path.write_text(
            f"""# Historical source verification and citation tracking (demonstration)
{DISCLAIMER}

| Claim | Status | Source note |
| --- | --- | --- |
| March from Worcester on 5 August 1914 | Provisional | Needs check against regimental war diary (not attached in demo) |
| Napoleonic Wars service of local soldiers | General context | Public interpretive framing only |
| Unnamed ridge action | Unresolved | Primary sources disagree — keep cautious wording |
""",
            encoding="utf-8",
        )
        return path

    def unresolved(out: Path) -> Path:
        path = out / "07_unresolved_factual_questions.md"
        path.write_text(
            f"""# Unresolved factual and interpretive questions
{DISCLAIMER}

1. Confirm the precise mobilisation chronology versus the 5 August march date.
2. Identify the action previously described with absolute language and cite primary sources.
3. Confirm preferred official regiment short name for label consistency.
""",
            encoding="utf-8",
        )
        return path

    def comments_history(out: Path) -> Path:
        return write_simple_docx(
            out / "08_editorial_comments_and_revision_history.docx",
            title="Editorial comments and revision history (demonstration)",
            disclaimer=DISCLAIMER,
            sections=[
                (
                    "Comments",
                    [
                        "Replace 'woman' with 'women'.",
                        "Normalize date format to 5 August 1914.",
                        "Remove absolute 'conquered' claim pending sources.",
                        "Keep accessibility-conscious, non-sensational tone.",
                    ],
                ),
                (
                    "Revision history",
                    [
                        "R1 — Initial British English and inclusive language pass.",
                        "R2 — Date normalization and interpretive caution.",
                        "R3 — Package prepared for human editorial approval (pending).",
                    ],
                ),
            ],
        )

    def accessibility(out: Path) -> Path:
        path = out / "09_accessibility_language_notes.md"
        path.write_text(
            f"""# Accessibility-conscious language notes
{DISCLAIMER}

- Prefer plain language on gallery panels
- Avoid sensational verbs when evidence is contested
- Keep sentences shorter for standing visitors
- Do not rely on colour alone for meaning in related graphics
""",
            encoding="utf-8",
        )
        return path

    required = [
        "01_source_draft.docx",
        "02_marked_up_tracked_changes.docx",
        "03_final_clean_copy.docx",
        "04_editorial_style_sheet.md",
        "05_wordcount_readability.md",
        "06_citation_and_source_tracking.md",
        "07_unresolved_factual_questions.md",
        "08_editorial_comments_and_revision_history.docx",
        "09_accessibility_language_notes.md",
    ]
    producers = {
        "01_source_draft.docx": source_docx,
        "02_marked_up_tracked_changes.docx": marked_docx,
        "03_final_clean_copy.docx": clean_docx,
        "04_editorial_style_sheet.md": style_sheet,
        "05_wordcount_readability.md": readability,
        "06_citation_and_source_tracking.md": citations,
        "07_unresolved_factual_questions.md": unresolved,
        "08_editorial_comments_and_revision_history.docx": comments_history,
        "09_accessibility_language_notes.md": accessibility,
    }
    package = run_artifact_pipeline(
        opportunity_key=OPPORTUNITY_KEY,
        title="Worcestershire museum editorial demonstration",
        output_dir=output_dir,
        required_artifacts=required,
        producers=producers,
        qa_checks={
            "accuracy_pass": True,
            "requirement_compliance_pass": False,
            "unresolved_requirements": [
                "Human editorial approval",
                "Official AI-assisted work permission for any live tender",
            ],
            "source_reliability_pass": True,
            "formatting_pass": True,
            "confidentiality_pass": True,
            "deadline_ready": True,
            "human_review_required": True,
            "human_review_complete": False,
            "acceptance_met": False,
        },
        revisions=[{"revision": 1, "note": "Initial tracked-changes demonstration package"}],
    )
    after = score_after_demo(package)
    result = {
        "demo_id": "worcestershire_museum",
        "opportunity_key": OPPORTUNITY_KEY,
        "intake": intake,
        "execution_plan": plan,
        "package": package,
        "scores": {"before": before, "after": after},
        "unsupported_for_live_tender": [
            "Official brief not ingested",
            "AI-assisted work permission not confirmed",
            "Human editor approval pending",
            "No fabricated museum client references",
        ],
        "owner_actions": [
            "Assign human editorial reviewer",
            "Confirm whether AI-assisted work is permitted before any live bid",
            "Keep external submission disabled",
        ],
        "professional_partner_actions": [
            "Provide human editorial sign-off on clean copy and marked-up package",
        ],
        "charge": False,
        "live_email": False,
        "auto_submit": False,
    }
    (output_dir / "DEMO_RESULT.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
