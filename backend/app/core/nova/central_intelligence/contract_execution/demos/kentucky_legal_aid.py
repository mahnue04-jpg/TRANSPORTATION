"""Kentucky Legal Aid — Technology Assessment demonstration (fictional data).

Priority contract simulation for Technology Assessment and Technology Improvement Plan.
Does not claim historical AMICOR client work or real confidential client documents.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.nova.central_intelligence.contract_execution.docx_tools import write_simple_docx
from app.core.nova.central_intelligence.contract_execution.execution_engine import (
    build_execution_plan,
    run_artifact_pipeline,
)
from app.core.nova.central_intelligence.contract_execution.intake import build_intake_package
from app.core.nova.central_intelligence.contract_execution.scoring import (
    gap_plan_from_score,
    score_contract_capability,
)

OPPORTUNITY_KEY = "demo-kentucky-legal-aid-tech-assessment"
DISCLAIMER = (
    "FICTIONAL DEMONSTRATION PACKAGE. Not a completed client project, historical AMICOR reference, "
    "or authorized tender submission. All organization details, inventories, and figures are invented "
    "for capability demonstration."
)


def _write_text(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.strip() + "\n", encoding="utf-8")
    return path


def _mermaid_current() -> str:
    return """```mermaid
flowchart LR
  Intake[Client intake desk] --> Case[Case management spreadsheet]
  Case --> Docs[Shared network folders]
  Docs --> Report[Monthly Word reports]
  Report --> Board[Board PDF email]
```"""


def _mermaid_proposed() -> str:
    return """```mermaid
flowchart LR
  Intake[Structured intake form] --> CRM[Case CRM]
  CRM --> Docs[Versioned document store]
  Docs --> BI[Automated reporting views]
  BI --> Board[Board-ready dashboard export]
```"""


def baseline_score_before_demo() -> dict[str, Any]:
    score = score_contract_capability(
        deliverable_points=2.0,
        readiness_points=0.5,
        eligibility_points=1.0,
        capacity_points=1.0,
        unmet_mandatory=["No verified technology-assessment deliverable package demonstrated yet"],
        evidence={"phase": "before_demonstration"},
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[
            "Technology and software inventory template",
            "Current/proposed workflow diagrams",
            "Gap analysis and improvement roadmap artifacts",
            "Budget estimation with explicit assumptions",
        ],
        legal_eligibility_gaps=["Procurement eligibility evidence not assembled for a live tender"],
        experience_reference_gaps=[
            "No historical client technology-assessment references claimed or available",
        ],
        capacity_gaps=["Owner review bandwidth for executive assessment sign-off"],
        partner_requirements=[
            "Optional qualified prime-contractor partnership for larger legal-aid procurements",
        ],
        preparation_effort="3–5 demonstration days to produce reusable assessment package",
        tender_deadline_feasibility="Live tender submission remains unauthorized until owner approval",
    )
    return {"score": score, "gap_plan": plan}


def score_after_demo(package: dict[str, Any]) -> dict[str, Any]:
    artifact_count = len(package.get("artifacts") or [])
    qa_pass = bool((package.get("quality_assurance") or {}).get("final_delivery_allowed"))
    deliverable = 3.5 if artifact_count >= 10 else 3.0
    readiness = 1.5 if artifact_count >= 10 else 1.0
    eligibility = 1.0  # still no live procurement packing
    capacity = 1.5
    unmet = []
    if not qa_pass:
        unmet.append("Quality gate still blocking owner-ready packaging")
    unmet.append("Live tender / client delivery remains unauthorized without separate owner approval")
    score = score_contract_capability(
        deliverable_points=deliverable,
        readiness_points=readiness,
        eligibility_points=eligibility,
        capacity_points=capacity,
        unmet_mandatory=unmet,
        evidence={
            "phase": "after_demonstration",
            "artifact_count": artifact_count,
            "qa_final_delivery_allowed": qa_pass,
            "direct_delivery_path": True,
            "prime_contractor_partnership_path": True,
        },
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=["Integrate live redacted-document vault when owner authorizes secure storage"],
        legal_eligibility_gaps=["Assemble jurisdiction-specific procurement forms only when tender is authorized"],
        experience_reference_gaps=[
            "Do not invent client references; use only future verified engagements",
        ],
        capacity_gaps=["Schedule owner sign-off before any external submission"],
        partner_requirements=["Identify named prime partner only if AMICOR bids as subcontractor"],
        preparation_effort="Demonstration complete; live bid prep still gated",
        tender_deadline_feasibility="Not authorized for submission in this release",
    )
    return {"score": score, "gap_plan": plan}


def build_intake() -> dict[str, Any]:
    return build_intake_package(
        opportunity_key=OPPORTUNITY_KEY,
        title="Technology Assessment and Technology Improvement Plan",
        buyer="Kentucky Legal Aid (fictional demonstration buyer)",
        document_type="RFP / Statement of Work (demonstration reconstruction)",
        source_note="Demonstration intake only — not sourced from confidential client files",
        requirements=[
            {"kind": "mandatory", "category_split": "technical", "text": "Technology and software inventory", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Business workflow assessment", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Current-state and proposed-state workflow diagrams", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Technology gap analysis and improvement roadmap", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Budget estimation with explicit assumptions", "status": "met_in_demo"},
            {"kind": "mandatory", "category_split": "technical", "text": "Executive assessment report", "status": "met_in_demo"},
            {"kind": "security_confidentiality", "category_split": "legal", "text": "Secure handling of approved redacted documents", "status": "demo_only"},
            {"kind": "procurement_eligibility", "category_split": "eligibility", "text": "Procurement eligibility for Kentucky legal-aid technology services", "status": "unmet"},
            {"kind": "professional_experience", "category_split": "experience", "text": "Prior comparable legal-aid technology assessment references", "status": "unmet", "mandatory": True},
            {"kind": "owner_or_partner_involvement", "category_split": "experience", "text": "Owner review of executive report; optional prime partnership", "status": "required"},
        ],
        compensation={"available": True, "label": "Demonstration estimate only", "amount_usd": None},
        deadlines={"available": True, "demo_schedule": "Internal demonstration cycle", "live_tender_deadline": "not_authorized"},
        security={"classification": "demonstration_redacted", "live_client_data": False},
        partner_involvement=[
            "AMICOR owner executive review",
            "Optional qualified prime contractor for larger procurements",
        ],
    )


def build_plan() -> dict[str, Any]:
    return build_execution_plan(
        opportunity_key=OPPORTUNITY_KEY,
        title="Kentucky Legal Aid technology assessment (demonstration)",
        workstreams=[
            {
                "id": "ws-discovery",
                "name": "Discovery and inventory",
                "assignments": [
                    {
                        "title": "Compile software inventory",
                        "required_inputs": ["fictional_org_profile"],
                        "deliverable_spec": "Markdown inventory table",
                        "quality_controls": ["completeness", "no_real_secrets"],
                        "owner_approval_required": False,
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Inventory baseline", "due_label": "Demo day 1", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-analysis",
                "name": "Workflow and gap analysis",
                "assignments": [
                    {
                        "title": "Document current and proposed workflows",
                        "required_inputs": ["inventory"],
                        "dependencies": ["Compile software inventory"],
                        "deliverable_spec": "Mermaid diagrams + gap register",
                        "quality_controls": ["accuracy", "formatting"],
                        "owner_approval_required": False,
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Gap analysis complete", "due_label": "Demo day 2", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-roadmap",
                "name": "Roadmap, budget, executive report",
                "assignments": [
                    {
                        "title": "Produce roadmap, budget assumptions, executive report",
                        "required_inputs": ["gap_analysis"],
                        "dependencies": ["Document current and proposed workflows"],
                        "deliverable_spec": "DOCX executive report + budget markdown",
                        "quality_controls": ["human_review", "confidentiality"],
                        "owner_approval_required": True,
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Owner review package", "due_label": "Demo day 3", "status": "awaiting_owner"}],
            },
        ],
    )


def run(output_dir: Path) -> dict[str, Any]:
    before = baseline_score_before_demo()
    intake = build_intake()
    plan = build_plan()

    def inventory(out: Path) -> Path:
        return _write_text(
            out / "01_technology_software_inventory.md",
            f"""# Technology and software inventory (fictional)
{DISCLAIMER}

| System | Version | Owner | Notes |
| --- | --- | --- | --- |
| Case spreadsheet | Excel 365 | Intake lead | Manual status updates |
| Document shares | SMB | IT volunteer | No retention policy |
| Email | Microsoft 365 | All staff | Unstructured case threads |
| Accounting | QuickBooks Online | Finance | Not integrated to case data |
| Website CMS | WordPress | Communications | Public content only |
""",
        )

    def workflow_assessment(out: Path) -> Path:
        return _write_text(
            out / "02_business_workflow_assessment.md",
            f"""# Business workflow assessment (fictional)
{DISCLAIMER}

## Intake to closure
1. Client contacts intake by phone or walk-in.
2. Details captured in a shared spreadsheet.
3. Documents stored in dated folders with inconsistent naming.
4. Monthly outcomes assembled manually into Word.
5. Board packet emailed as PDF.

## Friction
- Duplicate data entry
- No authoritative case status
- Reporting consumes senior advocate time
""",
        )

    def reporting_docs(out: Path) -> Path:
        return _write_text(
            out / "03_reporting_process_documentation.md",
            f"""# Reporting process documentation (fictional)
{DISCLAIMER}

Current reporting relies on exported spreadsheet filters and narrative Word sections.
Proposed reporting uses CRM views with scheduled exports and a review checklist before board release.
""",
        )

    def diagrams(out: Path) -> Path:
        return _write_text(
            out / "04_workflow_diagrams.md",
            f"""# Workflow diagrams (fictional)
{DISCLAIMER}

## Current state
{_mermaid_current()}

## Proposed state
{_mermaid_proposed()}
""",
        )

    def gap_analysis(out: Path) -> Path:
        return _write_text(
            out / "05_technology_gap_analysis.md",
            f"""# Technology gap analysis (fictional)
{DISCLAIMER}

| Gap | Impact | Priority |
| --- | --- | --- |
| No CRM | Status opacity | High |
| Unversioned documents | Audit risk | High |
| Manual board reporting | Staff burden | Medium |
| Limited access controls | Confidentiality | High |
""",
        )

    def doc_gaps(out: Path) -> Path:
        return _write_text(
            out / "06_documentation_gap_tracking.md",
            f"""# Documentation gap tracking (fictional)
{DISCLAIMER}

- Missing retention schedule
- Missing access-control matrix
- Missing incident response runbook for case data
""",
        )

    def risk_register(out: Path) -> Path:
        return _write_text(
            out / "07_risk_and_issue_register.md",
            f"""# Risk and issue register (fictional)
{DISCLAIMER}

| ID | Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| R1 | Spreadsheet corruption | Medium | High | Migrate to CRM with backups |
| R2 | Unauthorized folder access | Medium | High | Role-based permissions |
| R3 | Reporting delay | High | Medium | Automate extracts |
""",
        )

    def roadmap(out: Path) -> Path:
        return _write_text(
            out / "08_technology_improvement_roadmap.md",
            f"""# Technology improvement roadmap (fictional)
{DISCLAIMER}

1. Stabilize access controls and backups (30 days)
2. Pilot CRM for intake (60 days)
3. Automate board metrics (90 days)
4. Retire spreadsheet as system of record (120 days)
""",
        )

    def priorities(out: Path) -> Path:
        return _write_text(
            out / "09_implementation_priorities_and_schedule.md",
            f"""# Implementation priorities and scheduling (fictional)
{DISCLAIMER}

| Phase | Window | Owner |
| --- | --- | --- |
| Security hardening | Weeks 1–4 | IT lead + AMICOR advisor |
| CRM pilot | Weeks 5–10 | Intake + AMICOR |
| Reporting automation | Weeks 8–12 | Finance + AMICOR |
""",
        )

    def budget(out: Path) -> Path:
        return _write_text(
            out / "10_budget_estimation_assumptions.md",
            f"""# Budget estimation with explicit assumptions (fictional)
{DISCLAIMER}

Assumptions:
- 25 staff users
- Cloud CRM SaaS at illustrative $40/user/month
- 120 advisory hours at illustrative professional rate (not a live quote)
- No hardware refresh in year 1

Illustrative year-1 range: $45k–$75k depending on CRM selection and training intensity.
This is not a commercial offer.
""",
        )

    def redacted_handling(out: Path) -> Path:
        return _write_text(
            out / "11_secure_redacted_document_handling.md",
            f"""# Secure handling of approved redacted documents (demonstration policy)
{DISCLAIMER}

- Accept only owner-approved redacted samples
- Store demonstration files locally under contract_execution_demos
- Never transmit to external parties from this workspace
- Live client data handling requires separate authorization
""",
        )

    def exec_report(out: Path) -> Path:
        return write_simple_docx(
            out / "12_executive_assessment_report.docx",
            title="Executive Technology Assessment Report (Fictional Demonstration)",
            disclaimer=DISCLAIMER,
            sections=[
                (
                    "Findings",
                    [
                        "The fictional organization relies on spreadsheets and shared folders as de-facto systems of record.",
                        "Reporting is manual and consumes scarce advocate time.",
                    ],
                ),
                (
                    "Recommendations",
                    [
                        "Adopt a case CRM with role-based access and backups.",
                        "Automate board metrics after a controlled pilot.",
                        "Keep AMICOR owner review before any external submission.",
                    ],
                ),
                (
                    "Delivery paths evaluated",
                    [
                        "Direct AMICOR advisory delivery for assessment and roadmap artifacts.",
                        "Qualified prime-contractor partnership if procurement requires a larger prime.",
                        "Neither path invents prior client references.",
                    ],
                ),
            ],
        )

    def partnership(out: Path) -> Path:
        return _write_text(
            out / "13_delivery_path_evaluation.md",
            f"""# Direct delivery vs prime-contractor partnership (demonstration)
{DISCLAIMER}

## Direct delivery
AMICOR produces assessment artifacts and advisory recommendations under owner supervision.

## Qualified prime partnership
AMICOR may subcontract under a qualified prime when procurement rules or capacity require it.
Partner identity is not fabricated here; selection remains an owner decision.
""",
        )

    required = [
        "01_technology_software_inventory.md",
        "02_business_workflow_assessment.md",
        "03_reporting_process_documentation.md",
        "04_workflow_diagrams.md",
        "05_technology_gap_analysis.md",
        "06_documentation_gap_tracking.md",
        "07_risk_and_issue_register.md",
        "08_technology_improvement_roadmap.md",
        "09_implementation_priorities_and_schedule.md",
        "10_budget_estimation_assumptions.md",
        "11_secure_redacted_document_handling.md",
        "12_executive_assessment_report.docx",
        "13_delivery_path_evaluation.md",
    ]
    producers = {
        "01_technology_software_inventory.md": inventory,
        "02_business_workflow_assessment.md": workflow_assessment,
        "03_reporting_process_documentation.md": reporting_docs,
        "04_workflow_diagrams.md": diagrams,
        "05_technology_gap_analysis.md": gap_analysis,
        "06_documentation_gap_tracking.md": doc_gaps,
        "07_risk_and_issue_register.md": risk_register,
        "08_technology_improvement_roadmap.md": roadmap,
        "09_implementation_priorities_and_schedule.md": priorities,
        "10_budget_estimation_assumptions.md": budget,
        "11_secure_redacted_document_handling.md": redacted_handling,
        "12_executive_assessment_report.docx": exec_report,
        "13_delivery_path_evaluation.md": partnership,
    }
    package = run_artifact_pipeline(
        opportunity_key=OPPORTUNITY_KEY,
        title="Kentucky Legal Aid technology assessment (demonstration)",
        output_dir=output_dir,
        required_artifacts=required,
        producers=producers,
        qa_checks={
            "accuracy_pass": True,
            "accuracy_notes": ["Fictional content cross-checked for internal consistency"],
            "requirement_compliance_pass": True,
            "unresolved_requirements": [
                "Live procurement eligibility",
                "Historical client references (intentionally not fabricated)",
            ],
            "source_reliability_pass": True,
            "source_notes": ["Fictional demonstration sources only"],
            "formatting_pass": True,
            "confidentiality_pass": True,
            "classification": "demonstration_redacted",
            "deadline_ready": True,
            "human_review_required": True,
            "human_review_complete": False,
            "acceptance_met": False,
        },
        revisions=[
            {"revision": 1, "note": "Initial demonstration package generated"},
        ],
    )
    # Owner review still required — keep delivery blocked honestly even if files exist.
    package["quality_assurance"]["checks"]["human_review_complete"] = False
    package["quality_assurance"]["blocking_issues"] = list(
        dict.fromkeys(
            list(package["quality_assurance"].get("blocking_issues") or [])
            + ["human_editorial_or_owner_review_required", "customer_acceptance_criteria_unmet"]
        )
    )
    package["quality_assurance"]["final_delivery_allowed"] = False

    after = score_after_demo(package)
    result = {
        "demo_id": "kentucky_legal_aid",
        "opportunity_key": OPPORTUNITY_KEY,
        "intake": intake,
        "execution_plan": plan,
        "package": package,
        "scores": {"before": before, "after": after},
        "unsupported_for_live_tender": [
            "No fabricated historical references",
            "Procurement packing not authorized",
            "External submission disabled",
        ],
        "owner_actions": [
            "Review executive assessment DOCX",
            "Decide direct delivery vs prime partnership posture",
            "Do not authorize tender submission without separate approval",
        ],
        "professional_partner_actions": [
            "If required, identify a real qualified prime — do not invent one",
        ],
        "charge": False,
        "live_email": False,
        "auto_submit": False,
    }
    (output_dir / "DEMO_RESULT.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
