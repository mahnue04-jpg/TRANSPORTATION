"""Contract Execution Intelligence — scoring, demos, QA, artifacts."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ.setdefault("TESTING", "true")

from docx import Document

from app.core.nova.central_intelligence.contract_execution.advanced_analysis import (
    analyze_software_inventory,
    british_english_issues,
    readability_report,
)
from app.core.nova.central_intelligence.contract_execution.docx_tools import write_marked_up_docx
from app.core.nova.central_intelligence.contract_execution.scoring import (
    PREFERRED_TARGET,
    QUALIFICATION_THRESHOLD,
    score_contract_capability,
    score_from_evidence_checklist,
)
from app.core.nova.central_intelligence.contract_execution.service import (
    contract_execution_snapshot,
    ensure_demonstration_packages,
    get_artifact_path,
    list_artifacts,
    run_demonstration,
)


def test_mandatory_requirement_blocks_qualification_even_with_high_points():
    score = score_contract_capability(
        deliverable_points=4,
        readiness_points=2,
        eligibility_points=2,
        capacity_points=2,
        unmet_mandatory=["Missing package artifact"],
        live_submission_blockers=["Live AI permission"],
    )
    assert score["raw_total"] == 10
    assert score["effective_total"] == 0
    assert score["qualified"] is False
    assert score["live_tender_ready"] is False
    assert score["mandatory_override_applied"] is True


def test_package_can_qualify_while_live_tender_remains_blocked():
    score = score_from_evidence_checklist(
        deliverable_checks={f"d{i}": True for i in range(4)},
        readiness_checks={f"r{i}": True for i in range(2)},
        eligibility_checks={f"e{i}": True for i in range(2)},
        capacity_checks={f"c{i}": True for i in range(2)},
        unmet_mandatory=[],
        live_submission_blockers=["Human editor approval required"],
    )
    assert score["raw_total"] == 10
    assert score["qualified"] is True
    assert score["live_tender_ready"] is False
    assert score["raw_total"] >= QUALIFICATION_THRESHOLD
    assert score["raw_total"] >= PREFERRED_TARGET


def test_tracked_changes_and_comments_docx(tmp_path: Path):
    path = write_marked_up_docx(
        tmp_path / "marked.docx",
        title="Test",
        disclaimer="demo",
        segments=[
            {"kind": "plain", "text": "Hello "},
            {"kind": "del", "text": "old"},
            {"kind": "ins", "text": "new"},
        ],
        comments=[{"id": "0", "author": "Nova Editorial", "text": "Replace old with new"}],
    )
    xml = Document(path)._element.xml
    assert "w:ins" in xml
    assert "w:del" in xml
    assert "w:delText" in xml
    assert "w:commentRangeStart" in xml
    with zipfile.ZipFile(path) as zf:
        assert "word/comments.xml" in zf.namelist()
        comments_xml = zf.read("word/comments.xml").decode("utf-8")
        assert "Replace old with new" in comments_xml


def test_advanced_analysis_helpers():
    inv = analyze_software_inventory(
        [
            {
                "name": "Legacy",
                "category": "database",
                "support_status": "unsupported",
                "end_of_life": True,
                "hosting": "on-prem",
                "stores_pii": True,
                "access_control": "open",
            }
        ]
    )
    assert inv["record_count"] == 1
    assert inv["automation_risk_index"] > 0
    issues = british_english_issues("The organized center of honor")
    assert any(i["prefer"] == "organised" for i in issues)
    report = readability_report("Short. Also short.", max_words=50)
    assert report["within_limits"] is True


def test_kentucky_and_worcestershire_advanced_end_to_end(tmp_path: Path, monkeypatch):
    root = tmp_path / "demos"
    monkeypatch.setattr(
        "app.core.nova.central_intelligence.contract_execution.service.artifact_root",
        lambda: root,
    )
    ky = run_demonstration("kentucky_legal_aid")
    worcs = run_demonstration("worcestershire_museum")

    assert ky["charge"] is False and ky["live_email"] is False and ky["auto_submit"] is False
    assert worcs["package"]["quality_assurance"]["final_delivery_allowed"] is False

    ky_after = ky["scores"]["after"]["score"]
    ky_before = ky["scores"]["before"]["score"]
    assert ky_after["raw_total"] > ky_before["raw_total"]
    assert ky_after["raw_total"] >= QUALIFICATION_THRESHOLD
    assert ky_after["qualified"] is True
    assert ky_after["live_tender_ready"] is False
    assert ky_after["components"]["deliverable_capability"]["earned"] == 4
    assert ky_after["components"]["professional_readiness_evidence"]["earned"] == 2
    assert ky_after["components"]["procurement_eligibility"]["earned"] == 2
    assert ky_after["components"]["capacity_and_scheduling"]["earned"] == 2
    assert ky_after["raw_total"] >= PREFERRED_TARGET

    worcs_after = worcs["scores"]["after"]["score"]
    assert worcs_after["raw_total"] >= QUALIFICATION_THRESHOLD
    assert worcs_after["qualified"] is True
    assert worcs_after["live_tender_ready"] is False
    assert worcs_after["raw_total"] >= PREFERRED_TARGET

    ky_files = {p.name for p in (root / "kentucky_legal_aid").iterdir() if p.is_file()}
    assert "12_executive_assessment_report.docx" in ky_files
    assert "01b_technology_inventory.xlsx" in ky_files
    assert "10_budget_cost_benefit.xlsx" in ky_files
    assert "14_multi_complexity_analysis.json" in ky_files
    assert "SECURE_ARTIFACT_INDEX.json" in ky_files
    assert set(ky["complexity_tiers_tested"]) == {"simple", "medium", "complex"}

    worcs_files = {p.name for p in (root / "worcestershire_museum").iterdir() if p.is_file()}
    assert "02_marked_up_tracked_changes.docx" in worcs_files
    assert "05_wordcount_readability.xlsx" in worcs_files
    assert "08_editorial_comments_tracked.docx" in worcs_files
    assert "11_multi_length_editorial_analysis.json" in worcs_files

    marked = Document(root / "worcestershire_museum" / "02_marked_up_tracked_changes.docx")
    assert "w:ins" in marked._element.xml
    with zipfile.ZipFile(root / "worcestershire_museum" / "02_marked_up_tracked_changes.docx") as zf:
        assert "word/comments.xml" in zf.namelist()

    analysis = json.loads((root / "kentucky_legal_aid" / "14_multi_complexity_analysis.json").read_text(encoding="utf-8"))
    assert "simple" in analysis["tiers"] and "complex" in analysis["tiers"]

    snap = contract_execution_snapshot(ensure=True)
    assert snap["live_tender_submission"] is False
    assert snap["scoring_model"]["preferred_target"] == 9.5
    assert len(snap["candidates"]) == 2
    assert all(c["not_a_client_project"] for c in snap["candidates"])
    assert all(c["live_tender_ready"] is False for c in snap["candidates"])
    assert list_artifacts("kentucky_legal_aid")
    path = get_artifact_path("kentucky_legal_aid", "PACKAGE_MANIFEST.json")
    assert path.is_file()
    assert QUALIFICATION_THRESHOLD == 8.5


def test_ensure_packages_idempotent(tmp_path: Path, monkeypatch):
    root = tmp_path / "demos2"
    monkeypatch.setattr(
        "app.core.nova.central_intelligence.contract_execution.service.artifact_root",
        lambda: root,
    )
    first = ensure_demonstration_packages(force=True)
    second = ensure_demonstration_packages(force=False)
    assert "kentucky_legal_aid" in first and "worcestershire_museum" in second
