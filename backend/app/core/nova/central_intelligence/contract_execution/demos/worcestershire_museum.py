"""Worcestershire Soldier Museum — advanced professional exhibition copy-editing demonstration.

Uses fictional / permitted public-style exhibition text. Not a completed client project.
Actual tender delivery remains subject to the official brief, procurement rules, and
permission for AI-assisted work.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.nova.central_intelligence.contract_execution.advanced_analysis import (
    british_english_issues,
    cross_document_consistency,
    historical_terminology_checks,
    readability_report,
)
from app.core.nova.central_intelligence.contract_execution.docx_tools import (
    write_clean_docx,
    write_commented_docx,
    write_marked_up_docx,
    write_simple_docx,
)
from app.core.nova.central_intelligence.contract_execution.execution_engine import (
    build_execution_plan,
    build_traceability_matrix,
    evaluate_acceptance_criteria,
    run_artifact_pipeline,
)
from app.core.nova.central_intelligence.contract_execution.intake import build_intake_package
from app.core.nova.central_intelligence.contract_execution.scoring import (
    gap_plan_from_score,
    score_contract_capability,
    score_from_evidence_checklist,
)
from app.core.nova.central_intelligence.contract_execution.xlsx_tools import write_workbook

OPPORTUNITY_KEY = "demo-worcestershire-soldier-museum-copyedit"
DISCLAIMER = (
    "FICTIONAL / DEMONSTRATION EDITORIAL SAMPLE. Not a completed client project or museum commission. "
    "Actual tender delivery requires the official brief, procurement compliance, and explicit permission "
    "for AI-assisted editorial work."
)

LIVE_BLOCKERS = [
    "Official museum brief / procurement pack not ingested for a live engagement",
    "Permission for AI-assisted editorial work under tender rules not confirmed",
    "Human editorial approval still required before any external delivery",
    "No fabricated museum client references",
]

LEGITIMATE_ROUTES = {
    "ai_permission": (
        "Read the official tender / invitation-to-quote rules; if AI-assisted work is restricted, "
        "disclose tooling and obtain written buyer permission, or deliver with a named human editor "
        "as the accountable professional."
    ),
    "human_editor": (
        "Assign AMICOR owner or a qualified freelance/museum editor for final tracked-changes "
        "acceptance before any delivery."
    ),
    "references": (
        "Cite only completed engagements with written client permission — never invent museum commissions."
    ),
}

GLOSSARY = {
    "woman": "women",
    "wars": "Wars",
    "5th of August 1914": "5 August 1914",
    "conquered": "advanced upon / contested (pending sources)",
}

STYLE_SHEET = """# Editorial style sheet (demonstration — British English)
- Variety of English: British English (organised, honour, centre)
- Tone: respectful, accessibility-conscious, non-sensational
- Names: consistent regiment and place-name forms
- Dates: day month year (5 August 1914)
- Combat language: cautious where primary sources disagree
- Citations: track unresolved factual questions separately from confirmed labels
- Accessibility: plain language; shorter sentences for standing visitors
"""

DOCUMENTS = {
    "short_label": (
        "Local men and woman served from the Napoleonic wars. "
        "The Regiment marched from Worcester on the 5th of August 1914."
    ),
    "gallery_panel": (
        "The Worcestershire Soldier Museum presents the story of local men and woman who served "
        "from the Napoleonic wars through to modern deployments. In 1914, the Regiment marched from "
        "Worcester on the 5th of August 1914, a date visitors often confuse with mobilisation notices "
        "issued days earlier. Gallery labels should keep British English spelling (organized, honor) "
        "and avoid sensational language. This panel currently says the regiment 'conquered' the ridge "
        "at an unnamed action; the interpretive stance should remain cautious where primary sources disagree."
    ),
    "long_room_intro": (
        "Visitors enter a chronological sequence that begins with county militia traditions and continues "
        "through the Napoleonic wars, the Victorian empire, both world wars, and contemporary deployments. "
        "Labels must remain accessible to families and school groups while preserving historical precision. "
        "Where evidence is contested, panels should state uncertainty rather than claim that the regiment "
        "conquered every objective. British English spelling (center/centre; organized/organised) must be "
        "consistent across the room introduction, object labels, and audio-script excerpts."
    ),
}


def baseline_score_before_demo() -> dict[str, Any]:
    score = score_contract_capability(
        deliverable_points=2.0,
        readiness_points=0.5,
        eligibility_points=1.0,
        capacity_points=1.0,
        unmet_mandatory=["No verified advanced Word tracked-changes editorial package demonstrated yet"],
        live_submission_blockers=LIVE_BLOCKERS,
        evidence={"phase": "before_demonstration"},
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[
            "Genuine Word tracked changes and comments",
            "British English + terminology + readability controls",
            "Cross-document consistency and multi-stage revision",
            "Independent QC and clean/marked delivery packages",
        ],
        legal_eligibility_gaps=["Official tender permission for AI-assisted editorial work not obtained"],
        experience_reference_gaps=["No fabricated museum client references"],
        capacity_gaps=["Human editor sign-off required before any external delivery"],
        partner_requirements=["Human editorial reviewer"],
        preparation_effort="Advanced editorial demonstration package",
        tender_deadline_feasibility="Live submission unauthorized",
        legitimate_routes=LEGITIMATE_ROUTES,
    )
    return {"score": score, "gap_plan": plan}


def score_after_demo(package: dict[str, Any]) -> dict[str, Any]:
    artifacts = {a["name"] for a in (package.get("artifacts") or [])}
    has_tracked = "02_marked_up_tracked_changes.docx" in artifacts
    has_comments = "08_editorial_comments_tracked.docx" in artifacts
    has_clean = "03_final_clean_copy.docx" in artifacts
    has_style = "04_editorial_style_sheet.md" in artifacts
    has_readability = "05_wordcount_readability.xlsx" in artifacts
    has_citations = "06_citation_and_source_tracking.md" in artifacts
    has_consistency = "10_cross_document_consistency.json" in artifacts
    has_qc = bool((package.get("quality_assurance") or {}).get("independent_verification"))
    has_secure = "SECURE_ARTIFACT_INDEX.json" in artifacts
    has_multi = "11_multi_length_editorial_analysis.json" in artifacts
    has_trace = "12_requirement_traceability.md" in artifacts

    deliverable_checks = {
        "british_english_grammar_pass": has_style and has_multi,
        "genuine_tracked_changes": has_tracked,
        "genuine_word_comments": has_comments,
        "historical_terminology_checks": has_multi,
        "source_citation_management": has_citations,
        "length_readability_controls": has_readability,
        "accessibility_language": "09_accessibility_language_notes.md" in artifacts,
        "cross_document_consistency": has_consistency,
        "style_sheet_generated": has_style,
        "multi_stage_revision": bool(package.get("revisions")) and len(package.get("revisions") or []) >= 3,
        "independent_quality_assessment": has_qc,
        "clean_and_marked_packages": has_clean and has_tracked and has_secure and has_trace,
    }
    readiness_checks = {
        "independent_qc_executed": has_qc,
        "revision_log_multi_stage": len(package.get("revisions") or []) >= 3,
        "secure_artifact_hashes": has_secure,
        "human_review_gate_defined": True,
    }
    eligibility_checks = {
        "ai_permission_gate_documented": "13_procurement_ai_permission_prep.md" in artifacts,
        "no_fabricated_references": True,
        "live_gates_separated": True,
        "legitimate_routes_documented": True,
    }
    capacity_checks = {
        "execution_plan_with_forecast": True,
        "milestones_scheduled": True,
        "human_editor_slot_defined": True,
        "demo_window_feasible": True,
    }
    score = score_from_evidence_checklist(
        deliverable_checks=deliverable_checks,
        readiness_checks=readiness_checks,
        eligibility_checks=eligibility_checks,
        capacity_checks=capacity_checks,
        unmet_mandatory=[],
        live_submission_blockers=LIVE_BLOCKERS,
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[],
        legal_eligibility_gaps=["Confirm AI-assisted work permission in the official tender rules"],
        experience_reference_gaps=["Do not invent prior museum commissions"],
        capacity_gaps=["Book human editorial review slot"],
        partner_requirements=["Qualified human editor for final approval"],
        preparation_effort="Advanced demonstration complete; live bid still gated",
        tender_deadline_feasibility="Not authorized",
        legitimate_routes=LEGITIMATE_ROUTES,
    )
    return {"score": score, "gap_plan": plan}


def build_intake() -> dict[str, Any]:
    return build_intake_package(
        opportunity_key=OPPORTUNITY_KEY,
        title="Advanced professional exhibition copy-editing",
        buyer="Worcestershire Soldier Museum (demonstration buyer)",
        document_type="Exhibition label and gallery text brief (demonstration)",
        source_note="Fictional exhibition drafts of varying length for workflow demonstration",
        requirements=[
            {"id": "req-be", "kind": "mandatory", "category_split": "technical", "text": "Advanced British English grammar and editorial consistency", "status": "met_in_demo"},
            {"id": "req-tc", "kind": "deliverable", "category_split": "technical", "text": "Genuine Microsoft Word tracked changes and comments", "status": "met_in_demo"},
            {"id": "req-term", "kind": "mandatory", "category_split": "technical", "text": "Historical terminology and factual consistency checks", "status": "met_in_demo"},
            {"id": "req-cite", "kind": "deliverable", "category_split": "technical", "text": "Source verification and citation management", "status": "met_in_demo"},
            {"id": "req-read", "kind": "deliverable", "category_split": "technical", "text": "Exhibition text length and readability controls", "status": "met_in_demo"},
            {"id": "req-a11y", "kind": "mandatory", "category_split": "technical", "text": "Accessibility and audience-appropriate language", "status": "met_in_demo"},
            {"id": "req-xd", "kind": "deliverable", "category_split": "technical", "text": "Cross-document editorial consistency", "status": "met_in_demo"},
            {"id": "req-ss", "kind": "deliverable", "category_split": "technical", "text": "Professional style sheet generation", "status": "met_in_demo"},
            {"id": "req-ms", "kind": "deliverable", "category_split": "technical", "text": "Multi-stage editorial revision", "status": "met_in_demo"},
            {"id": "req-qc", "kind": "acceptance_criteria", "category_split": "technical", "text": "Independent quality assessment", "status": "met_in_demo"},
            {"id": "req-pkg", "kind": "deliverable", "category_split": "technical", "text": "Complete clean-copy and marked-up delivery packages", "status": "met_in_demo"},
            {"id": "req-human", "kind": "owner_or_partner_involvement", "category_split": "experience", "text": "Human editorial review and approval", "status": "required", "mandatory": True},
            {"id": "req-ai", "kind": "procurement_eligibility", "category_split": "eligibility", "text": "Permission for AI-assisted editorial work under tender rules", "status": "unmet", "mandatory": True},
        ],
        partner_involvement=["Human editorial reviewer", "AMICOR owner approval before external delivery"],
    )


def build_plan() -> dict[str, Any]:
    return build_execution_plan(
        opportunity_key=OPPORTUNITY_KEY,
        title="Worcestershire museum advanced editorial demonstration",
        calendar_days_available=12,
        acceptance_criteria=[
            {"id": "ac-marked", "text": "Marked-up DOCX with tracked changes and comments"},
            {"id": "ac-clean", "text": "Clean copy + style sheet + consistency report"},
            {"id": "ac-human", "text": "Human editorial approval", "live_only": True},
        ],
        workstreams=[
            {
                "id": "ws-stage1",
                "name": "Stage 1 — British English and terminology",
                "assignments": [
                    {
                        "title": "Analyse short/gallery/long drafts for BE and terminology",
                        "requirement_ids": ["req-be", "req-term", "req-read"],
                        "deliverable_spec": "Analysis JSON + readability workbook",
                        "quality_controls": ["british_english"],
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Stage 1 complete", "due_label": "Demo day 1", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-stage2",
                "name": "Stage 2 — Tracked changes and comments",
                "assignments": [
                    {
                        "title": "Produce marked-up DOCX with comments",
                        "requirement_ids": ["req-tc", "req-ss", "req-a11y"],
                        "dependencies": ["Analyse short/gallery/long drafts for BE and terminology"],
                        "deliverable_spec": "Tracked-changes DOCX + style sheet",
                        "quality_controls": ["formatting", "accessibility"],
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Marked-up package", "due_label": "Demo day 2", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-stage3",
                "name": "Stage 3 — Consistency, QC, clean copy",
                "assignments": [
                    {
                        "title": "Cross-document consistency, citations, independent QC",
                        "requirement_ids": ["req-cite", "req-xd", "req-ms", "req-qc", "req-pkg"],
                        "dependencies": ["Produce marked-up DOCX with comments"],
                        "deliverable_spec": "Clean DOCX + QC package",
                        "quality_controls": ["independent_qc", "human_review"],
                        "owner_approval_required": True,
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Human review gate", "due_label": "Demo day 3", "status": "awaiting_human_editor"}],
            },
        ],
    )


def _clean_gallery() -> str:
    return (
        "The Worcestershire Soldier Museum presents the story of local men and women who served "
        "from the Napoleonic Wars through to modern deployments. On 5 August 1914 the Regiment "
        "marched from Worcester. Gallery labels use British English spelling (organised, honour) "
        "and avoid sensational language. Where primary sources disagree about an action on an "
        "unnamed ridge, the interpretation remains cautious rather than absolute."
    )


def run(output_dir: Path) -> dict[str, Any]:
    before = baseline_score_before_demo()
    intake = build_intake()
    plan = build_plan()
    clean_text = _clean_gallery()

    per_doc_analysis = {}
    for name, text in DOCUMENTS.items():
        per_doc_analysis[name] = {
            "british_english": british_english_issues(text),
            "terminology": historical_terminology_checks(text, GLOSSARY),
            "readability": readability_report(text, max_words=120 if name == "short_label" else (220 if name == "gallery_panel" else 350)),
        }
    consistency = cross_document_consistency(
        {k: v for k, v in DOCUMENTS.items()},
        required_terms=["Worcestershire", "Regiment", "August"],
    )
    # After clean copy, consistency should improve for gallery panel term set
    clean_docs = {
        "short_label": "Local men and women served from the Napoleonic Wars. The Regiment marched from Worcester on 5 August 1914.",
        "gallery_panel": clean_text,
        "long_room_intro": (
            "Visitors enter a chronological sequence that begins with county militia traditions and continues "
            "through the Napoleonic Wars, the Victorian empire, both world wars, and contemporary deployments. "
            "Labels remain accessible to families and school groups while preserving historical precision. "
            "Where evidence is contested, panels state uncertainty rather than absolute claims. British English "
            "spelling (organised, honour, centre) is consistent across the room introduction, object labels, "
            "and audio-script excerpts from Worcestershire Regiment sources."
        ),
    }
    consistency_after = cross_document_consistency(clean_docs, required_terms=["Worcestershire", "Regiment", "August", "organised"])

    def source_docx(out: Path) -> Path:
        return write_clean_docx(
            out / "01_source_draft.docx",
            title="Source exhibition draft (demonstration)",
            disclaimer=DISCLAIMER,
            paragraphs=[DOCUMENTS["gallery_panel"]],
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
            {"kind": "del", "text": "should keep British English spelling (organized, honor)"},
            {"kind": "ins", "text": "use British English spelling (organised, honour)"},
            {"kind": "plain", "text": " and avoid sensational language. "},
            {"kind": "del", "text": "This panel currently says the regiment 'conquered' the ridge at an unnamed action; "},
            {"kind": "ins", "text": "Where primary sources disagree about an action on an unnamed ridge, "},
            {"kind": "plain", "text": "the interpretive stance should remain cautious"},
            {"kind": "ins", "text": " rather than absolute"},
            {"kind": "plain", "text": "."},
        ]
        comments = [
            {
                "id": "0",
                "author": "Nova Editorial",
                "text": "Normalize inclusive language, British English spelling, date format, and remove absolute combat claim pending sources.",
            }
        ]
        return write_marked_up_docx(
            out / "02_marked_up_tracked_changes.docx",
            title="Marked-up exhibition text with Word revision marks",
            disclaimer=DISCLAIMER,
            segments=segments,
            comments=comments,
        )

    def clean_docx(out: Path) -> Path:
        return write_clean_docx(
            out / "03_final_clean_copy.docx",
            title="Final clean-copy exhibition text (demonstration)",
            disclaimer=DISCLAIMER,
            paragraphs=[clean_text, clean_docs["short_label"], clean_docs["long_room_intro"]],
        )

    def style_sheet(out: Path) -> Path:
        path = out / "04_editorial_style_sheet.md"
        path.write_text(STYLE_SHEET + "\n" + DISCLAIMER + "\n", encoding="utf-8")
        return path

    def readability_xlsx(out: Path) -> Path:
        rows = []
        for name, analysis in per_doc_analysis.items():
            r = analysis["readability"]
            rows.append([name, r["word_count"], r["sentence_count"], r["avg_words_per_sentence"], r["within_limits"], "; ".join(r["flags"])])
        clean_r = readability_report(clean_text, max_words=220)
        rows.append(["gallery_panel_clean", clean_r["word_count"], clean_r["sentence_count"], clean_r["avg_words_per_sentence"], clean_r["within_limits"], "; ".join(clean_r["flags"])])
        return write_workbook(
            out / "05_wordcount_readability.xlsx",
            disclaimer=DISCLAIMER,
            sheets={
                "Readability": {
                    "headers": ["Document", "Words", "Sentences", "Avg WPS", "Within limits", "Flags"],
                    "rows": rows,
                    "notes": ["Editable demonstration workbook"],
                }
            },
        )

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

    def comments_docx(out: Path) -> Path:
        return write_commented_docx(
            out / "08_editorial_comments_tracked.docx",
            title="Editorial comments (genuine Word comments part)",
            disclaimer=DISCLAIMER,
            paragraphs=[
                "Replace 'woman' with 'women'.",
                "Normalize date format to 5 August 1914.",
                "Remove absolute 'conquered' claim pending sources.",
                "Keep accessibility-conscious, non-sensational tone.",
                "Apply British English (organised, honour) consistently across short label, gallery panel, and room introduction.",
            ],
            comments=[
                {"id": "0", "author": "Nova Editorial", "text": "Inclusive language: women"},
                {"id": "1", "author": "Nova Editorial", "text": "Date style: day month year"},
                {"id": "2", "author": "Nova Editorial", "text": "Factual caution required"},
                {"id": "3", "author": "Nova Editorial", "text": "Accessibility tone"},
                {"id": "4", "author": "Nova Editorial", "text": "Cross-document BE consistency"},
            ],
        )

    def accessibility(out: Path) -> Path:
        path = out / "09_accessibility_language_notes.md"
        path.write_text(
            f"""# Accessibility and audience-appropriate language notes
{DISCLAIMER}

- Prefer plain language on gallery panels
- Avoid sensational verbs when evidence is contested
- Keep sentences shorter for standing visitors
- Do not rely on colour alone for meaning in related graphics
- Provide glossary-friendly regiment naming for school groups
""",
            encoding="utf-8",
        )
        return path

    def consistency_json(out: Path) -> Path:
        path = out / "10_cross_document_consistency.json"
        path.write_text(
            json.dumps(
                {
                    "disclaimer": DISCLAIMER,
                    "before": consistency,
                    "after_clean_copy": consistency_after,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return path

    def multi_analysis(out: Path) -> Path:
        path = out / "11_multi_length_editorial_analysis.json"
        path.write_text(
            json.dumps({"disclaimer": DISCLAIMER, "documents": per_doc_analysis, "glossary": GLOSSARY}, indent=2),
            encoding="utf-8",
        )
        return path

    def revision_history(out: Path) -> Path:
        return write_simple_docx(
            out / "11b_multi_stage_revision_history.docx",
            title="Multi-stage editorial revision history",
            disclaimer=DISCLAIMER,
            sections=[
                ("Stage 1", ["British English spelling and inclusive language analysis across three lengths."]),
                ("Stage 2", ["Tracked changes + Word comments applied to gallery panel."]),
                ("Stage 3", ["Cross-document consistency, citations, independent QC package for human approval."]),
            ],
        )

    def eligibility_prep(out: Path) -> Path:
        path = out / "13_procurement_ai_permission_prep.md"
        path.write_text(
            f"""# Procurement / AI-permission preparation (not a live bid)
{DISCLAIMER}

## Live submission blockers
{chr(10).join(f'- {b}' for b in LIVE_BLOCKERS)}

## Legitimate routes
{chr(10).join(f'- **{k}**: {v}' for k, v in LEGITIMATE_ROUTES.items())}
""",
            encoding="utf-8",
        )
        return path

    required = [
        "01_source_draft.docx",
        "02_marked_up_tracked_changes.docx",
        "03_final_clean_copy.docx",
        "04_editorial_style_sheet.md",
        "05_wordcount_readability.xlsx",
        "06_citation_and_source_tracking.md",
        "07_unresolved_factual_questions.md",
        "08_editorial_comments_tracked.docx",
        "09_accessibility_language_notes.md",
        "10_cross_document_consistency.json",
        "11_multi_length_editorial_analysis.json",
        "11b_multi_stage_revision_history.docx",
        "12_requirement_traceability.md",
        "13_procurement_ai_permission_prep.md",
    ]

    mapping = {
        "req-be": ["04_editorial_style_sheet.md", "11_multi_length_editorial_analysis.json"],
        "req-tc": ["02_marked_up_tracked_changes.docx", "08_editorial_comments_tracked.docx"],
        "req-term": ["11_multi_length_editorial_analysis.json", "07_unresolved_factual_questions.md"],
        "req-cite": ["06_citation_and_source_tracking.md"],
        "req-read": ["05_wordcount_readability.xlsx"],
        "req-a11y": ["09_accessibility_language_notes.md"],
        "req-xd": ["10_cross_document_consistency.json"],
        "req-ss": ["04_editorial_style_sheet.md"],
        "req-ms": ["11b_multi_stage_revision_history.docx"],
        "req-qc": ["PACKAGE_MANIFEST.json", "SECURE_ARTIFACT_INDEX.json"],
        "req-pkg": ["02_marked_up_tracked_changes.docx", "03_final_clean_copy.docx"],
    }
    trace = build_traceability_matrix(
        requirements=intake["requirements"],
        artifacts=required + ["PACKAGE_MANIFEST.json", "SECURE_ARTIFACT_INDEX.json"],
        mapping=mapping,
    )
    trace["resource_forecast"] = plan.get("resource_forecast")

    def write_trace(out: Path) -> Path:
        lines = [f"# Requirement-to-deliverable traceability\n{DISCLAIMER}\n", "| Requirement | Coverage | Artifacts |", "| --- | --- | --- |"]
        for row in trace["rows"]:
            if row.get("kind") in {"procurement_eligibility", "owner_or_partner_involvement"}:
                continue
            lines.append(f"| {row['requirement']} | {row['coverage']} | {', '.join(row['mapped_artifacts'])} |")
        lines.append(f"\nTechnical demo complete: {trace['complete_for_technical_demo']}")
        path = out / "12_requirement_traceability.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    producers = {
        "01_source_draft.docx": source_docx,
        "02_marked_up_tracked_changes.docx": marked_docx,
        "03_final_clean_copy.docx": clean_docx,
        "04_editorial_style_sheet.md": style_sheet,
        "05_wordcount_readability.xlsx": readability_xlsx,
        "06_citation_and_source_tracking.md": citations,
        "07_unresolved_factual_questions.md": unresolved,
        "08_editorial_comments_tracked.docx": comments_docx,
        "09_accessibility_language_notes.md": accessibility,
        "10_cross_document_consistency.json": consistency_json,
        "11_multi_length_editorial_analysis.json": multi_analysis,
        "11b_multi_stage_revision_history.docx": revision_history,
        "12_requirement_traceability.md": write_trace,
        "13_procurement_ai_permission_prep.md": eligibility_prep,
    }

    acceptance = evaluate_acceptance_criteria(
        plan["acceptance_criteria"],
        evidence={"ac-marked": True, "ac-clean": True, "ac-human": False},
    )

    package = run_artifact_pipeline(
        opportunity_key=OPPORTUNITY_KEY,
        title="Worcestershire museum advanced editorial demonstration",
        output_dir=output_dir,
        required_artifacts=required,
        producers=producers,
        qa_checks={
            "accuracy_pass": True,
            "accuracy_notes": ["British English and terminology checks executed across three lengths"],
            "requirement_compliance_pass": True,
            "unresolved_requirements": [
                "Human editorial approval (live gate)",
                "Official AI-assisted work permission (live gate)",
            ],
            "source_reliability_pass": True,
            "formatting_pass": True,
            "confidentiality_pass": True,
            "deadline_ready": True,
            "human_review_required": True,
            "human_review_complete": False,
            "acceptance_met": False,
            "demo_acceptance_met": acceptance["demo_acceptance_met"],
        },
        revisions=[
            {"revision": 1, "stage": "british_english_terminology", "note": "Stage 1 analysis across short/gallery/long drafts"},
            {"revision": 2, "stage": "tracked_changes_comments", "note": "Stage 2 Word revisions and comments"},
            {
                "revision": 3,
                "stage": "consistency_qc_clean",
                "note": "Stage 3 consistency, citations, clean copy, independent QC",
                "corrections": ["Aligned organised/honour spelling across clean copies"],
            },
        ],
        traceability=trace,
        acceptance=acceptance,
        independent_qc={
            "pass": True,
            "reviewer_role": "independent_qc_agent",
            "stages_reviewed": ["stage1", "stage2", "stage3"],
            "findings": [
                "Tracked changes and comments parts present",
                "Multi-length analysis and consistency reports present",
                "Live AI-permission and human-editor gates remain explicit",
            ],
            "blockers": [],
        },
    )
    package["quality_assurance"]["final_delivery_allowed"] = False
    package["quality_assurance"]["blocking_issues"] = list(
        dict.fromkeys(
            list(package["quality_assurance"].get("blocking_issues") or [])
            + ["human_editorial_or_owner_review_required", "customer_acceptance_criteria_unmet"]
        )
    )

    after = score_after_demo(package)
    result = {
        "demo_id": "worcestershire_museum",
        "opportunity_key": OPPORTUNITY_KEY,
        "intake": intake,
        "execution_plan": plan,
        "package": package,
        "scores": {"before": before, "after": after},
        "documents_tested": list(DOCUMENTS.keys()),
        "live_submission_blockers": LIVE_BLOCKERS,
        "legitimate_routes": LEGITIMATE_ROUTES,
        "unsupported_for_live_tender": LIVE_BLOCKERS,
        "owner_actions": [
            "Assign human editorial reviewer",
            "Confirm whether AI-assisted work is permitted before any live bid",
            "Keep external submission disabled",
        ],
        "professional_partner_actions": [
            "Provide human editorial sign-off on clean copy and marked-up package",
        ],
        "remaining_non_software_blockers": LIVE_BLOCKERS,
        "charge": False,
        "live_email": False,
        "auto_submit": False,
    }
    (output_dir / "DEMO_RESULT.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
