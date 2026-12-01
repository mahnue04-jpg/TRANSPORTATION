"""Contract Execution Intelligence — scoring, demos, QA, artifacts."""

from __future__ import annotations

import os
from pathlib import Path

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ.setdefault("TESTING", "true")

from docx import Document

from app.core.nova.central_intelligence.contract_execution.docx_tools import write_marked_up_docx
from app.core.nova.central_intelligence.contract_execution.scoring import (
    QUALIFICATION_THRESHOLD,
    score_contract_capability,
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
        unmet_mandatory=["Missing AI permission"],
    )
    assert score["raw_total"] == 10
    assert score["effective_total"] == 0
    assert score["qualified"] is False
    assert score["mandatory_override_applied"] is True


def test_tracked_changes_docx_contains_revision_marks(tmp_path: Path):
    path = write_marked_up_docx(
        tmp_path / "marked.docx",
        title="Test",
        disclaimer="demo",
        segments=[
            {"kind": "plain", "text": "Hello "},
            {"kind": "del", "text": "old"},
            {"kind": "ins", "text": "new"},
        ],
    )
    xml = Document(path)._element.xml
    assert "w:ins" in xml
    assert "w:del" in xml
    assert "w:delText" in xml


def test_kentucky_and_worcestershire_end_to_end_packages(tmp_path: Path, monkeypatch):
    root = tmp_path / "demos"
    monkeypatch.setattr(
        "app.core.nova.central_intelligence.contract_execution.service.artifact_root",
        lambda: root,
    )
    ky = run_demonstration("kentucky_legal_aid")
    worcs = run_demonstration("worcestershire_museum")

    assert ky["demo_id"] == "kentucky_legal_aid"
    assert worcs["demo_id"] == "worcestershire_museum"
    assert ky["charge"] is False and ky["live_email"] is False and ky["auto_submit"] is False
    assert worcs["package"]["quality_assurance"]["final_delivery_allowed"] is False

    ky_after = ky["scores"]["after"]["score"]["raw_total"]
    ky_before = ky["scores"]["before"]["score"]["raw_total"]
    assert ky_after > ky_before
    assert ky["scores"]["after"]["score"]["qualified"] is False  # unmet live gates remain

    ky_files = {p.name for p in (root / "kentucky_legal_aid").iterdir() if p.is_file()}
    assert "12_executive_assessment_report.docx" in ky_files
    assert "02_marked_up_tracked_changes.docx" in {p.name for p in (root / "worcestershire_museum").iterdir()}

    marked = Document(root / "worcestershire_museum" / "02_marked_up_tracked_changes.docx")
    assert "w:ins" in marked._element.xml

    snap = contract_execution_snapshot(ensure=True)
    assert snap["live_tender_submission"] is False
    assert len(snap["candidates"]) == 2
    assert all(c["not_a_client_project"] for c in snap["candidates"])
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
