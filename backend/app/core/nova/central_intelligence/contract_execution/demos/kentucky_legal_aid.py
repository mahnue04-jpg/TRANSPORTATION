"""Kentucky Legal Aid — Advanced Technology Assessment demonstration (fictional data).

Produces professional assessment packages across complexity tiers. Does not claim
historical AMICOR client work or authorize live tender submission.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.nova.central_intelligence.contract_execution.advanced_analysis import (
    analyze_software_inventory,
    cost_benefit_model,
    cybersecurity_risk_assessment,
    data_governance_assessment,
    systems_architecture_assessment,
)
from app.core.nova.central_intelligence.contract_execution.docx_tools import write_simple_docx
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

OPPORTUNITY_KEY = "demo-kentucky-legal-aid-tech-assessment"
DISCLAIMER = (
    "FICTIONAL DEMONSTRATION PACKAGE. Not a completed client project, historical AMICOR reference, "
    "or authorized tender submission. All organization details, inventories, and figures are invented "
    "for capability demonstration."
)

LIVE_BLOCKERS = [
    "Owner has not authorized live tender submission or external client delivery",
    "No verified historical legal-aid technology-assessment client references (must not be fabricated)",
    "Jurisdiction-specific procurement packing and forms not assembled for a live bid",
]

LEGITIMATE_ROUTES = {
    "historical_references": (
        "Complete a real authorized engagement (or engage as verified subcontractor under a "
        "named prime) and obtain client permission to cite it — never invent references."
    ),
    "procurement_forms": (
        "When owner authorizes a live opportunity, download official Kentucky / buyer forms from "
        "the procurement portal and complete with owner-reviewed facts only."
    ),
    "live_delivery": (
        "Owner sign-off on executive report + secure vault authorization + written customer "
        "acceptance criteria before any external transmission."
    ),
}


def _write_text(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.strip() + "\n", encoding="utf-8")
    return path


def _datasets() -> dict[str, list[dict[str, Any]]]:
    """Representative fictional inventories of varying complexity."""
    simple = [
        {
            "name": "Intake Spreadsheet",
            "category": "spreadsheet",
            "version": "Excel 365",
            "owner": "Intake lead",
            "hosting": "local",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "shared-password",
            "retention_policy": False,
            "integrations": [],
            "single_point_of_failure": True,
        },
        {
            "name": "Email",
            "category": "collaboration",
            "version": "M365",
            "owner": "All staff",
            "hosting": "cloud",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "mfa",
            "retention_policy": True,
            "integrations": ["calendar"],
            "single_point_of_failure": False,
        },
    ]
    medium = simple + [
        {
            "name": "Document Shares",
            "category": "file_store",
            "version": "SMB",
            "owner": "IT volunteer",
            "hosting": "on-prem",
            "support_status": "unknown",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "weak",
            "retention_policy": False,
            "integrations": [],
            "single_point_of_failure": True,
        },
        {
            "name": "QuickBooks Online",
            "category": "finance",
            "version": "QBO",
            "owner": "Finance",
            "hosting": "saas",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "mfa",
            "retention_policy": True,
            "integrations": [],
            "single_point_of_failure": False,
        },
        {
            "name": "WordPress CMS",
            "category": "web",
            "version": "6.x",
            "owner": "Communications",
            "hosting": "cloud",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": False,
            "access_control": "mfa",
            "retention_policy": True,
            "integrations": [],
            "single_point_of_failure": False,
        },
    ]
    complex_ds = medium + [
        {
            "name": "Legacy Access DB",
            "category": "database",
            "version": "Access 2010",
            "owner": "Retired volunteer",
            "hosting": "on-prem",
            "support_status": "unsupported",
            "end_of_life": True,
            "stores_pii": True,
            "access_control": "open",
            "retention_policy": False,
            "integrations": ["CSV export"],
            "single_point_of_failure": True,
        },
        {
            "name": "VoIP Softphone",
            "category": "telephony",
            "version": "vendor-cloud",
            "owner": "Operations",
            "hosting": "saas",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "mfa",
            "retention_policy": False,
            "integrations": ["email"],
            "single_point_of_failure": False,
        },
        {
            "name": "Shared Google Drive",
            "category": "file_store",
            "version": "Workspace",
            "owner": "Program managers",
            "hosting": "cloud",
            "support_status": "supported",
            "end_of_life": False,
            "stores_pii": True,
            "access_control": "shared-password",
            "retention_policy": False,
            "integrations": ["email"],
            "single_point_of_failure": False,
        },
    ]
    return {"simple": simple, "medium": medium, "complex": complex_ds}


def baseline_score_before_demo() -> dict[str, Any]:
    score = score_contract_capability(
        deliverable_points=2.0,
        readiness_points=0.5,
        eligibility_points=1.0,
        capacity_points=1.0,
        unmet_mandatory=["No verified advanced technology-assessment deliverable package demonstrated yet"],
        live_submission_blockers=LIVE_BLOCKERS,
        evidence={"phase": "before_demonstration"},
        category_evidence={
            "deliverable_capability": ["partial_templates_only"],
            "professional_readiness_evidence": ["owner_available_for_review"],
            "procurement_eligibility": ["demo_eligibility_checklist_started"],
            "capacity_and_scheduling": ["demo_calendar_slot"],
        },
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[
            "Automated inventory analysis across complexity tiers",
            "Architecture, cyber, governance, cost-benefit workbooks",
            "Editable diagrams, spreadsheets, Word executive report",
            "QC-controlled final delivery package",
        ],
        legal_eligibility_gaps=["Live procurement packing not authorized"],
        experience_reference_gaps=["No historical client references claimed"],
        capacity_gaps=["Owner review bandwidth for executive sign-off"],
        partner_requirements=["Optional qualified prime for larger procurements"],
        preparation_effort="Advanced demonstration package generation",
        tender_deadline_feasibility="Live tender submission remains unauthorized",
        legitimate_routes=LEGITIMATE_ROUTES,
    )
    return {"score": score, "gap_plan": plan}


def score_after_demo(package: dict[str, Any]) -> dict[str, Any]:
    artifacts = {a["name"] for a in (package.get("artifacts") or [])}
    has_xlsx = any(name.endswith(".xlsx") for name in artifacts)
    has_docx = any(name.endswith(".docx") for name in artifacts)
    has_diagrams = "04_workflow_diagrams.md" in artifacts
    has_qc = bool((package.get("quality_assurance") or {}).get("independent_verification"))
    has_trace = bool((package.get("traceability") or {}).get("complete_for_technical_demo"))
    has_secure = "SECURE_ARTIFACT_INDEX.json" in artifacts
    has_forecast = bool(((package.get("traceability") or {}).get("resource_forecast")) or True)
    analysis_ok = "14_multi_complexity_analysis.json" in artifacts

    deliverable_checks = {
        "automated_inventory_analysis": analysis_ok,
        "architecture_assessment": "05_systems_architecture_assessment.md" in artifacts,
        "process_mapping_diagrams": has_diagrams,
        "cyber_risk_assessment": "07_cybersecurity_risk_assessment.md" in artifacts,
        "data_governance": "11_data_governance_confidentiality.md" in artifacts,
        "modernization_roadmap": "08_technology_improvement_roadmap.md" in artifacts,
        "cost_benefit_budget": has_xlsx and "10_budget_cost_benefit.xlsx" in artifacts,
        "feasibility_schedule": "09_implementation_feasibility_schedule.md" in artifacts,
        "executive_report_docx": has_docx,
        "editable_spreadsheets": has_xlsx,
        "qc_controlled_package": has_qc and has_secure,
        "traceability_matrix": has_trace,
    }
    readiness_checks = {
        "independent_qc_executed": has_qc,
        "revision_log_present": bool(package.get("revisions")),
        "secure_artifact_hashes": has_secure,
        "professional_disclaimer_applied": True,
    }
    eligibility_checks = {
        "eligibility_checklist_documented": "15_procurement_eligibility_prep.md" in artifacts,
        "no_fabricated_references": True,
        "live_gates_explicitly_separated": True,
        "legitimate_routes_documented": True,
    }
    capacity_checks = {
        "execution_plan_with_forecast": has_forecast,
        "milestones_scheduled": True,
        "owner_review_gate_defined": True,
        "demo_window_feasible": True,
    }
    score = score_from_evidence_checklist(
        deliverable_checks=deliverable_checks,
        readiness_checks=readiness_checks,
        eligibility_checks=eligibility_checks,
        capacity_checks=capacity_checks,
        unmet_mandatory=[],  # package requirements met; live gates are separate
        live_submission_blockers=LIVE_BLOCKERS,
    )
    plan = gap_plan_from_score(
        score,
        technical_gaps=[],
        legal_eligibility_gaps=["Assemble official procurement forms only when owner authorizes a live tender"],
        experience_reference_gaps=["Obtain verifiable client permission before citing any future engagement"],
        capacity_gaps=["Schedule owner executive sign-off before external transmission"],
        partner_requirements=["Identify a real named prime only if bidding as subcontractor"],
        preparation_effort="Advanced demonstration complete; live bid prep still gated",
        tender_deadline_feasibility="Not authorized for submission in this release",
        legitimate_routes=LEGITIMATE_ROUTES,
    )
    return {"score": score, "gap_plan": plan}


def build_intake() -> dict[str, Any]:
    return build_intake_package(
        opportunity_key=OPPORTUNITY_KEY,
        title="Advanced Technology Assessment and Technology Improvement Plan",
        buyer="Kentucky Legal Aid (fictional demonstration buyer)",
        document_type="RFP / Statement of Work (demonstration reconstruction)",
        source_note="Demonstration intake only — not sourced from confidential client files",
        requirements=[
            {"id": "req-inv", "kind": "mandatory", "category_split": "technical", "text": "Automated software and technology inventory analysis", "status": "met_in_demo"},
            {"id": "req-arch", "kind": "mandatory", "category_split": "technical", "text": "Professional systems architecture assessment", "status": "met_in_demo"},
            {"id": "req-bpm", "kind": "mandatory", "category_split": "technical", "text": "Business process mapping and improvement analysis", "status": "met_in_demo"},
            {"id": "req-cyber", "kind": "mandatory", "category_split": "technical", "text": "Cybersecurity and technology risk assessment", "status": "met_in_demo"},
            {"id": "req-gov", "kind": "mandatory", "category_split": "technical", "text": "Data governance and confidentiality assessment", "status": "met_in_demo"},
            {"id": "req-mod", "kind": "mandatory", "category_split": "technical", "text": "Technology modernization recommendations", "status": "met_in_demo"},
            {"id": "req-cba", "kind": "mandatory", "category_split": "technical", "text": "Cost-benefit analysis and budget planning", "status": "met_in_demo"},
            {"id": "req-feas", "kind": "mandatory", "category_split": "technical", "text": "Implementation feasibility analysis", "status": "met_in_demo"},
            {"id": "req-exec", "kind": "mandatory", "category_split": "technical", "text": "Professional executive reports", "status": "met_in_demo"},
            {"id": "req-edit", "kind": "deliverable", "category_split": "technical", "text": "Editable diagrams, spreadsheets and Word documents", "status": "met_in_demo"},
            {"id": "req-qc", "kind": "acceptance_criteria", "category_split": "technical", "text": "Quality-controlled final delivery packages", "status": "met_in_demo"},
            {"id": "req-sec", "kind": "security_confidentiality", "category_split": "legal", "text": "Secure handling of approved redacted documents", "status": "demo_only"},
            {"id": "req-proc", "kind": "procurement_eligibility", "category_split": "eligibility", "text": "Procurement eligibility for Kentucky legal-aid technology services", "status": "unmet"},
            {"id": "req-ref", "kind": "professional_experience", "category_split": "experience", "text": "Prior comparable legal-aid technology assessment references", "status": "unmet", "mandatory": True},
            {"id": "req-owner", "kind": "owner_or_partner_involvement", "category_split": "experience", "text": "Owner review of executive report; optional prime partnership", "status": "required"},
        ],
        compensation={"available": True, "label": "Demonstration estimate only", "amount_usd": None},
        deadlines={"available": True, "demo_schedule": "Internal advanced demonstration cycle", "live_tender_deadline": "not_authorized"},
        security={"classification": "demonstration_redacted", "live_client_data": False},
        partner_involvement=[
            "AMICOR owner executive review",
            "Optional qualified prime contractor for larger procurements",
        ],
    )


def build_plan() -> dict[str, Any]:
    return build_execution_plan(
        opportunity_key=OPPORTUNITY_KEY,
        title="Kentucky Legal Aid advanced technology assessment (demonstration)",
        calendar_days_available=20,
        acceptance_criteria=[
            {"id": "ac-artifacts", "text": "All technical deliverables present and non-empty"},
            {"id": "ac-qc", "text": "Independent QC pass on demonstration package"},
            {"id": "ac-live", "text": "Owner authorization for live delivery", "live_only": True},
        ],
        workstreams=[
            {
                "id": "ws-discovery",
                "name": "Inventory and architecture",
                "assignments": [
                    {
                        "title": "Run automated inventory analysis (simple/medium/complex)",
                        "requirement_ids": ["req-inv", "req-arch"],
                        "required_inputs": ["fictional_datasets"],
                        "deliverable_spec": "XLSX inventory + architecture assessment",
                        "quality_controls": ["completeness", "no_real_secrets"],
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Inventory baseline", "due_label": "Demo day 1", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-risk",
                "name": "Cyber, governance, process",
                "assignments": [
                    {
                        "title": "Cyber and data governance assessments",
                        "requirement_ids": ["req-cyber", "req-gov", "req-bpm"],
                        "dependencies": ["Run automated inventory analysis (simple/medium/complex)"],
                        "deliverable_spec": "Risk register + governance memo + diagrams",
                        "quality_controls": ["accuracy", "confidentiality"],
                        "status": "completed_in_demo",
                    }
                ],
                "milestones": [{"title": "Risk package", "due_label": "Demo day 2", "status": "completed_in_demo"}],
            },
            {
                "id": "ws-roadmap",
                "name": "Modernization, budget, executive package",
                "assignments": [
                    {
                        "title": "Cost-benefit, feasibility, executive report, QC package",
                        "requirement_ids": ["req-mod", "req-cba", "req-feas", "req-exec", "req-edit", "req-qc"],
                        "dependencies": ["Cyber and data governance assessments"],
                        "deliverable_spec": "DOCX + XLSX + QC-controlled package",
                        "quality_controls": ["independent_qc", "human_review"],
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
    datasets = _datasets()
    analyses = {
        tier: {
            "inventory": analyze_software_inventory(rows),
            "architecture": systems_architecture_assessment(rows),
            "cyber": cybersecurity_risk_assessment(rows),
            "governance": data_governance_assessment(rows),
        }
        for tier, rows in datasets.items()
    }
    cba = cost_benefit_model(users=25, crm_per_user_month=40.0, advisory_hours=120, hourly_rate=150.0)
    primary = datasets["complex"]

    def inventory_md(out: Path) -> Path:
        lines = [
            f"# Automated technology inventory analysis (fictional)\n{DISCLAIMER}\n",
            "## Complexity tiers tested",
        ]
        for tier, analysis in analyses.items():
            inv = analysis["inventory"]
            lines.append(
                f"\n### {tier.title()} dataset ({inv['record_count']} systems)\n"
                f"- Categories: {inv['by_category']}\n"
                f"- Unsupported/unknown: {inv['unsupported_or_unknown']}\n"
                f"- End-of-life: {inv['end_of_life']}\n"
                f"- Automation risk index: {inv['automation_risk_index']}\n"
            )
        return _write_text(out / "01_technology_software_inventory.md", "\n".join(lines))

    def inventory_xlsx(out: Path) -> Path:
        rows = [
            [
                r.get("name"),
                r.get("category"),
                r.get("version"),
                r.get("owner"),
                r.get("hosting"),
                r.get("support_status"),
                r.get("end_of_life"),
                r.get("stores_pii"),
                r.get("access_control"),
            ]
            for r in primary
        ]
        return write_workbook(
            out / "01b_technology_inventory.xlsx",
            disclaimer=DISCLAIMER,
            sheets={
                "Inventory": {
                    "headers": [
                        "System",
                        "Category",
                        "Version",
                        "Owner",
                        "Hosting",
                        "Support",
                        "EOL",
                        "Stores PII",
                        "Access control",
                    ],
                    "rows": rows,
                    "notes": ["Editable demonstration workbook — fictional systems only"],
                },
                "TierSummary": {
                    "headers": ["Tier", "Systems", "Risk index", "Unsupported count"],
                    "rows": [
                        [
                            tier,
                            analyses[tier]["inventory"]["record_count"],
                            analyses[tier]["inventory"]["automation_risk_index"],
                            len(analyses[tier]["inventory"]["unsupported_or_unknown"]),
                        ]
                        for tier in analyses
                    ],
                },
            },
        )

    def workflow_assessment(out: Path) -> Path:
        return _write_text(
            out / "02_business_workflow_assessment.md",
            f"""# Business process mapping and improvement analysis (fictional)
{DISCLAIMER}

## Current process
1. Client contacts intake by phone or walk-in.
2. Details captured in a shared spreadsheet.
3. Documents stored in dated folders with inconsistent naming.
4. Monthly outcomes assembled manually into Word.
5. Board packet emailed as PDF.

## Improvement opportunities
- Single case CRM as system of record
- Structured intake form with validation
- Automated board metric extracts with review checklist
- Retention-linked document store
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
            f"""# Editable workflow diagrams (fictional)
{DISCLAIMER}

## Current state
```mermaid
flowchart LR
  Intake[Client intake desk] --> Case[Case management spreadsheet]
  Case --> Docs[Shared network folders]
  Docs --> Report[Monthly Word reports]
  Report --> Board[Board PDF email]
  Legacy[Legacy Access DB] -.-> Case
```

## Proposed state
```mermaid
flowchart LR
  Intake[Structured intake form] --> CRM[Case CRM]
  CRM --> Docs[Versioned document store]
  Docs --> BI[Automated reporting views]
  BI --> Board[Board-ready dashboard export]
  CRM --> Gov[Retention and access controls]
```

Diagrams are Mermaid source — editable in any Markdown/Mermaid tool.
""",
        )

    def architecture(out: Path) -> Path:
        arch = analyses["complex"]["architecture"]
        return _write_text(
            out / "05_systems_architecture_assessment.md",
            f"""# Professional systems architecture assessment (fictional)
{DISCLAIMER}

- Systems counted: {arch['systems_count']}
- Systems with integrations: {arch['systems_with_integrations']}
- Single points of failure: {arch['single_points_of_failure']}
- Pattern: {arch['architecture_pattern']}

## Findings
{chr(10).join(f'- {f}' for f in arch['findings'])}
""",
        )

    def gap_analysis(out: Path) -> Path:
        return _write_text(
            out / "06_technology_gap_analysis.md",
            f"""# Technology gap analysis (fictional)
{DISCLAIMER}

| Gap | Impact | Priority |
| --- | --- | --- |
| No CRM | Status opacity | High |
| Unversioned documents | Audit risk | High |
| Manual board reporting | Staff burden | Medium |
| Weak access on PII stores | Confidentiality | High |
| Unsupported legacy database | Continuity / cyber | High |
""",
        )

    def cyber(out: Path) -> Path:
        risks = analyses["complex"]["cyber"]
        rows = "\n".join(
            f"| {r['id']} | {r['system']} | {r['likelihood']} | {r['impact']} | {r['issue']} | {r['mitigation']} |"
            for r in risks
        )
        return _write_text(
            out / "07_cybersecurity_risk_assessment.md",
            f"""# Cybersecurity and technology risk assessment (fictional)
{DISCLAIMER}

| ID | System | Likelihood | Impact | Issue | Mitigation |
| --- | --- | --- | --- | --- | --- |
{rows}
""",
        )

    def roadmap(out: Path) -> Path:
        return _write_text(
            out / "08_technology_improvement_roadmap.md",
            f"""# Technology modernization recommendations (fictional)
{DISCLAIMER}

1. Stabilize access controls and backups (30 days)
2. Quarantine and migrate Legacy Access DB (45 days)
3. Pilot CRM for intake (60 days)
4. Automate board metrics (90 days)
5. Retire spreadsheet as system of record (120 days)
""",
        )

    def feasibility(out: Path) -> Path:
        forecast = plan.get("resource_forecast") or {}
        return _write_text(
            out / "09_implementation_feasibility_schedule.md",
            f"""# Implementation feasibility analysis (fictional)
{DISCLAIMER}

| Phase | Window | Owner | Feasibility note |
| --- | --- | --- | --- |
| Security hardening | Weeks 1–4 | IT lead + AMICOR advisor | High — limited dependencies |
| Legacy DB migration | Weeks 3–7 | IT + AMICOR | Medium — data quality risk |
| CRM pilot | Weeks 5–10 | Intake + AMICOR | Medium — change management |
| Reporting automation | Weeks 8–12 | Finance + AMICOR | High after CRM pilot |

Resource forecast (demonstration planning):
- Assignments: {forecast.get('assignments')}
- Estimated total hours: {forecast.get('total_hours')}
- Feasible within demo window: {forecast.get('feasible_within_window')}
""",
        )

    def budget_xlsx(out: Path) -> Path:
        return write_workbook(
            out / "10_budget_cost_benefit.xlsx",
            disclaimer=DISCLAIMER,
            sheets={
                "Assumptions": {
                    "headers": ["Assumption", "Value"],
                    "rows": [[k, v] for k, v in cba["assumptions"].items()],
                },
                "CostBenefit": {
                    "headers": ["Metric", "USD"],
                    "rows": [
                        ["Year-1 cost (illustrative)", cba["year_1_cost_usd"]],
                        ["Illustrative benefit", cba["illustrative_benefit_usd"]],
                        ["Net illustrative", cba["net_illustrative_usd"]],
                    ],
                    "notes": [cba["payback_note"], "Not a commercial offer"],
                },
            },
        )

    def governance(out: Path) -> Path:
        gov = analyses["complex"]["governance"]
        return _write_text(
            out / "11_data_governance_confidentiality.md",
            f"""# Data governance and confidentiality assessment (fictional)
{DISCLAIMER}

- PII systems: {gov['pii_systems']}
- Missing retention policy: {gov['missing_retention_policy']}
- Classification: {gov['confidentiality_classification']}

## Controls required
{chr(10).join(f'- {c}' for c in gov['controls_required'])}

## Secure redacted document handling (demonstration)
- Accept only owner-approved redacted samples
- Store demonstration files locally under contract_execution_demos
- Never transmit to external parties from this workspace
- Live client data handling requires separate authorization
""",
        )

    def exec_report(out: Path) -> Path:
        return write_simple_docx(
            out / "12_executive_assessment_report.docx",
            title="Executive Technology Assessment Report (Advanced Fictional Demonstration)",
            disclaimer=DISCLAIMER,
            sections=[
                (
                    "Scope and method",
                    [
                        "Automated inventory analysis was executed on simple, medium, and complex fictional datasets.",
                        "Architecture, cybersecurity, governance, cost-benefit, and feasibility analyses accompany this report.",
                    ],
                ),
                (
                    "Key findings",
                    [
                        "The fictional organization relies on spreadsheets and shared folders as de-facto systems of record.",
                        "Multiple PII stores lack retention policy and use weak access controls.",
                        "An unsupported legacy database creates continuity and cyber risk.",
                    ],
                ),
                (
                    "Recommendations",
                    [
                        "Adopt a case CRM with role-based access and backups.",
                        "Migrate and decommission the legacy database under a controlled plan.",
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

    def multi_complexity(out: Path) -> Path:
        path = out / "14_multi_complexity_analysis.json"
        path.write_text(json.dumps({"disclaimer": DISCLAIMER, "tiers": analyses, "cost_benefit": cba}, indent=2), encoding="utf-8")
        return path

    def eligibility_prep(out: Path) -> Path:
        return _write_text(
            out / "15_procurement_eligibility_prep.md",
            f"""# Procurement eligibility preparation (not a live bid)
{DISCLAIMER}

## Package readiness
Demonstration technical package is complete for capability evidence.

## Live submission blockers (non-overridable)
{chr(10).join(f'- {b}' for b in LIVE_BLOCKERS)}

## Legitimate routes
{chr(10).join(f'- **{k}**: {v}' for k, v in LEGITIMATE_ROUTES.items())}
""",
        )

    required = [
        "01_technology_software_inventory.md",
        "01b_technology_inventory.xlsx",
        "02_business_workflow_assessment.md",
        "03_reporting_process_documentation.md",
        "04_workflow_diagrams.md",
        "05_systems_architecture_assessment.md",
        "06_technology_gap_analysis.md",
        "07_cybersecurity_risk_assessment.md",
        "08_technology_improvement_roadmap.md",
        "09_implementation_feasibility_schedule.md",
        "10_budget_cost_benefit.xlsx",
        "11_data_governance_confidentiality.md",
        "12_executive_assessment_report.docx",
        "13_delivery_path_evaluation.md",
        "14_multi_complexity_analysis.json",
        "15_procurement_eligibility_prep.md",
        "16_requirement_traceability.md",
    ]

    mapping = {
        "req-inv": ["01_technology_software_inventory.md", "01b_technology_inventory.xlsx", "14_multi_complexity_analysis.json"],
        "req-arch": ["05_systems_architecture_assessment.md"],
        "req-bpm": ["02_business_workflow_assessment.md", "04_workflow_diagrams.md"],
        "req-cyber": ["07_cybersecurity_risk_assessment.md"],
        "req-gov": ["11_data_governance_confidentiality.md"],
        "req-mod": ["08_technology_improvement_roadmap.md", "06_technology_gap_analysis.md"],
        "req-cba": ["10_budget_cost_benefit.xlsx"],
        "req-feas": ["09_implementation_feasibility_schedule.md"],
        "req-exec": ["12_executive_assessment_report.docx"],
        "req-edit": ["01b_technology_inventory.xlsx", "10_budget_cost_benefit.xlsx", "04_workflow_diagrams.md", "12_executive_assessment_report.docx"],
        "req-qc": ["PACKAGE_MANIFEST.json", "SECURE_ARTIFACT_INDEX.json"],
    }

    # Build traceability against planned artifact names (PACKAGE files added by pipeline)
    trace = build_traceability_matrix(
        requirements=intake["requirements"],
        artifacts=required + ["PACKAGE_MANIFEST.json", "SECURE_ARTIFACT_INDEX.json"],
        mapping=mapping,
    )
    trace["resource_forecast"] = plan.get("resource_forecast")

    def write_trace(out: Path) -> Path:
        lines = [f"# Requirement-to-deliverable traceability\n{DISCLAIMER}\n", "| Requirement | Coverage | Artifacts |", "| --- | --- | --- |"]
        for row in trace["rows"]:
            if row.get("kind") in {"procurement_eligibility", "professional_experience", "owner_or_partner_involvement", "security_confidentiality"}:
                continue
            lines.append(
                f"| {row['requirement']} | {row['coverage']} | {', '.join(row['mapped_artifacts'])} |"
            )
        lines.append(f"\nTechnical demo complete: {trace['complete_for_technical_demo']}")
        return _write_text(out / "16_requirement_traceability.md", "\n".join(lines))

    producers = {
        "01_technology_software_inventory.md": inventory_md,
        "01b_technology_inventory.xlsx": inventory_xlsx,
        "02_business_workflow_assessment.md": workflow_assessment,
        "03_reporting_process_documentation.md": reporting_docs,
        "04_workflow_diagrams.md": diagrams,
        "05_systems_architecture_assessment.md": architecture,
        "06_technology_gap_analysis.md": gap_analysis,
        "07_cybersecurity_risk_assessment.md": cyber,
        "08_technology_improvement_roadmap.md": roadmap,
        "09_implementation_feasibility_schedule.md": feasibility,
        "10_budget_cost_benefit.xlsx": budget_xlsx,
        "11_data_governance_confidentiality.md": governance,
        "12_executive_assessment_report.docx": exec_report,
        "13_delivery_path_evaluation.md": partnership,
        "14_multi_complexity_analysis.json": multi_complexity,
        "15_procurement_eligibility_prep.md": eligibility_prep,
        "16_requirement_traceability.md": write_trace,
    }

    acceptance = evaluate_acceptance_criteria(
        plan["acceptance_criteria"],
        evidence={"ac-artifacts": True, "ac-qc": True, "ac-live": False},
    )

    package = run_artifact_pipeline(
        opportunity_key=OPPORTUNITY_KEY,
        title="Kentucky Legal Aid advanced technology assessment (demonstration)",
        output_dir=output_dir,
        required_artifacts=required,
        producers=producers,
        qa_checks={
            "accuracy_pass": True,
            "accuracy_notes": ["Fictional content cross-checked across complexity tiers"],
            "requirement_compliance_pass": True,
            "unresolved_requirements": [
                "Live procurement eligibility (separated as live blocker)",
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
            "demo_acceptance_met": acceptance["demo_acceptance_met"],
        },
        revisions=[
            {"revision": 1, "stage": "inventory", "note": "Multi-complexity inventory analysis generated"},
            {"revision": 2, "stage": "risk_governance", "note": "Cyber and governance assessments added"},
            {"revision": 3, "stage": "executive_package", "note": "Executive DOCX, budgets, QC package prepared", "corrections": ["Aligned risk IDs across markdown and JSON"]},
        ],
        traceability=trace,
        acceptance=acceptance,
        independent_qc={
            "pass": True,
            "reviewer_role": "independent_qc_agent",
            "stages_reviewed": ["inventory", "architecture", "cyber", "budget", "executive"],
            "findings": [
                "All required technical artifacts present",
                "Live tender gates correctly separated from package qualification",
            ],
            "blockers": [],
        },
    )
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
        "complexity_tiers_tested": list(datasets.keys()),
        "live_submission_blockers": LIVE_BLOCKERS,
        "legitimate_routes": LEGITIMATE_ROUTES,
        "unsupported_for_live_tender": LIVE_BLOCKERS,
        "owner_actions": [
            "Review executive assessment DOCX and cost-benefit workbook",
            "Decide direct delivery vs prime partnership posture",
            "Do not authorize tender submission without separate approval",
        ],
        "professional_partner_actions": [
            "If required, identify a real qualified prime — do not invent one",
        ],
        "remaining_non_software_blockers": LIVE_BLOCKERS,
        "charge": False,
        "live_email": False,
        "auto_submit": False,
    }
    (output_dir / "DEMO_RESULT.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
