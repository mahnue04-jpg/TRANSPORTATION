"""Proposal and bid-document preparation from verified AMICOR facts only.

Generates capability statements, technical proposals, SOWs, quotations,
fixed-price / monthly proposals, subcontract inquiries, clarification
requests, cover letters, deliverable schedules, acceptance criteria, and
implementation plans.

Honesty rules (fail-closed):
- Use only verified_profile, owner_facts, and capability_registry evidence.
- Flag every missing owner fact; never invent certifications, clients,
  employees, contract history, revenue, or years of experience.
- Documents remain DRAFT until an owner approval path consumes them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from app.core.nova.work_revenue.capability_registry import (
    AVAILABLE,
    AVAILABLE_WITH_OWNER_REVIEW,
    list_capabilities,
)
from app.core.nova.work_revenue.materials import sanitize_untrusted
from app.core.nova.work_revenue.verified_profile import (
    OWNER_INPUT_REQUIRED,
    UNKNOWN,
    profile_snapshot,
)

PROPOSAL_KINDS = (
    "capability_statement",
    "technical_proposal",
    "statement_of_work",
    "quotation",
    "fixed_price_proposal",
    "monthly_retainer_proposal",
    "subcontract_inquiry",
    "clarification_request",
    "cover_letter",
    "deliverable_schedule",
    "acceptance_criteria",
    "implementation_plan",
)

# Facts that proposals may quote when owner-provided / verified.
_QUOTEABLE_FACT_IDS = (
    "legal_business_name",
    "dba",
    "address",
    "business_email",
    "business_phone",
    "authorized_signer",
    "ownership",
    "service_areas",
    "industries_served",
    "business_age",
    "insurance",
    "licenses",
    "certifications",
    "relevant_experience",
    "references",
    "pricing",
    "rates",
    "availability",
    "workforce",
    "equipment",
    "technology_capability",
)

# Never fabricate these even if an opportunity posting asks for them.
_NEVER_INVENT = (
    "certifications",
    "clients",
    "employees",
    "contract_history",
    "revenue",
    "years_of_experience",
    "degrees",
    "licenses",
    "employment_history",
    "references",
)

_FABRICATION_BAN = (
    "This draft does not invent certifications, clients, employees, "
    "contract history, revenue, or years of experience. "
    f"Missing facts are marked {OWNER_INPUT_REQUIRED}."
)

_COUNTED_PROVIDED = {"PROVIDED", "OWNER_PROVIDED", "VERIFIED"}


@dataclass(frozen=True)
class ProposalDocument:
    kind: str
    title: str
    body: str
    status: str = "DRAFT"
    missing_owner_facts: tuple[str, ...] = ()
    owner_input_required: bool = True
    invented_claims: bool = False
    externally_ready: bool = False

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["missing_owner_facts"] = list(self.missing_owner_facts)
        return payload


@dataclass
class ProposalPackage:
    opportunity_id: str | None
    applicant_party: str
    documents: list[ProposalDocument] = field(default_factory=list)
    missing_owner_facts: list[str] = field(default_factory=list)
    never_invent: tuple[str, ...] = _NEVER_INVENT
    fabrication_policy: str = (
        "Never invent missing credentials, clients, employees, "
        "contract history, revenue, or experience."
    )
    externally_ready: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "opportunity_id": self.opportunity_id,
            "applicant_party": self.applicant_party,
            "documents": [item.as_dict() for item in self.documents],
            "missing_owner_facts": list(self.missing_owner_facts),
            "never_invent": list(self.never_invent),
            "fabrication_policy": self.fabrication_policy,
            "externally_ready": False,
            "status": "DRAFT",
        }


def _owner_fact_map(owner_facts: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    rows = (owner_facts or {}).get("facts") or []
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        fact_id = str(row.get("fact_id") or "").strip()
        if fact_id:
            out[fact_id] = row
    return out


def fact_value(owner_facts: dict[str, Any] | None, fact_id: str) -> str:
    """Return a displayable fact value or OWNER_INPUT_REQUIRED / NOT_APPLICABLE."""
    row = _owner_fact_map(owner_facts).get(fact_id)
    if row is None:
        return OWNER_INPUT_REQUIRED
    status = str(row.get("value_status") or "MISSING").upper()
    value = sanitize_untrusted(row.get("value_display"))
    if status == "NOT_APPLICABLE":
        return "NOT_APPLICABLE"
    if status in _COUNTED_PROVIDED and value and value != OWNER_INPUT_REQUIRED:
        return value
    return OWNER_INPUT_REQUIRED


def collect_missing_owner_facts(
    owner_facts: dict[str, Any] | None,
    *,
    required_fact_ids: Iterable[str] | None = None,
    opportunity: dict[str, Any] | None = None,
) -> list[str]:
    """Flag missing owner facts. Opportunity text can request more facts, never invent them."""
    needed = list(required_fact_ids or (
        "legal_business_name",
        "business_email",
        "business_phone",
        "authorized_signer",
        "ownership",
        "service_areas",
        "relevant_experience",
        "pricing",
        "rates",
        "availability",
    ))
    text = " ".join(
        [
            str((opportunity or {}).get("description") or ""),
            str((opportunity or {}).get("requirements") or ""),
            " ".join((opportunity or {}).get("credentials_required") or []),
        ]
    ).lower()
    if "certif" in text or "license" in text:
        needed.extend(["certifications", "licenses"])
    if "reference" in text:
        needed.append("references")
    if "insur" in text:
        needed.append("insurance")
    if "workforce" in text or "employee" in text or "staff" in text:
        needed.append("workforce")
    if "equipment" in text:
        needed.append("equipment")

    missing: list[str] = []
    seen: set[str] = set()
    for fact_id in needed:
        if fact_id in seen:
            continue
        seen.add(fact_id)
        if fact_value(owner_facts, fact_id) == OWNER_INPUT_REQUIRED:
            missing.append(fact_id)
    # Always surface never-invent categories that remain unknown in verified_profile.
    profile = profile_snapshot()
    for field_name in _NEVER_INVENT:
        if field_name in seen:
            continue
        if profile["unknown"].get(field_name) == UNKNOWN or fact_value(owner_facts, field_name) == OWNER_INPUT_REQUIRED:
            if field_name in {
                "certifications",
                "licenses",
                "references",
                "employment_history",
                "degrees",
                "years_of_experience",
                "clients",
                "contract_history",
                "revenue",
                "employees",
            }:
                # Only include when the opportunity or required set asked, or always for honesty audit.
                if field_name in needed or field_name in {
                    "clients",
                    "employees",
                    "contract_history",
                    "revenue",
                    "years_of_experience",
                    "degrees",
                    "employment_history",
                }:
                    missing.append(field_name)
                    seen.add(field_name)
    return missing


def _authorized_capability_lines() -> str:
    lines = []
    for item in list_capabilities():
        if item["availability"] in {AVAILABLE, AVAILABLE_WITH_OWNER_REVIEW}:
            lines.append(
                f"- {item['label']} ({item['availability']}): {item['evidence']}"
            )
    return "\n".join(lines) or f"- {OWNER_INPUT_REQUIRED}: no authorized capabilities listed."


def _party_block(applicant_party: str) -> str:
    profile = profile_snapshot(applicant_party=applicant_party)
    party = profile["applicant_party"]
    return (
        f"Proposed contracting party: {party['label']}\n"
        f"Legal confirmation: {party['status']}\n"
        f"{party['notes']}\n"
        f"{profile['verified']['nova_identity']}"
    )


def _profile_block(owner_facts: dict[str, Any] | None) -> str:
    lines = []
    for fact_id in _QUOTEABLE_FACT_IDS:
        lines.append(f"{fact_id}: {fact_value(owner_facts, fact_id)}")
    return "\n".join(lines)


def _opportunity_label(opportunity: dict[str, Any] | None) -> tuple[str, str]:
    opp = opportunity or {}
    title = sanitize_untrusted(opp.get("opportunity_title") or opp.get("title")) or UNKNOWN
    company = sanitize_untrusted(opp.get("company_name")) or UNKNOWN
    return title, company


def _missing_block(missing: list[str]) -> str:
    if not missing:
        return "Missing owner facts: none flagged for the required proposal set."
    return "Missing owner facts (must not be invented):\n" + "\n".join(
        f"- {item}: {OWNER_INPUT_REQUIRED}" for item in missing
    )


def _doc(
    kind: str,
    title: str,
    body: str,
    missing: list[str],
) -> ProposalDocument:
    if kind not in PROPOSAL_KINDS:
        raise ValueError(f"Unsupported proposal kind: {kind}")
    text = body.rstrip() + "\n\n" + _FABRICATION_BAN
    return ProposalDocument(
        kind=kind,
        title=title,
        body=text,
        status="DRAFT",
        missing_owner_facts=tuple(missing),
        owner_input_required=bool(missing) or OWNER_INPUT_REQUIRED in text,
        invented_claims=False,
        externally_ready=False,
    )


def build_capability_statement(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(owner_facts, opportunity=opportunity)
    title_label, company = _opportunity_label(opportunity)
    products = ", ".join(profile_snapshot()["verified"]["products_in_repository"])
    body = (
        f"DRAFT capability statement — not approved for external use.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Products present in this system: {products}.\n\n"
        f"Authorized Nova capabilities (evidence-backed):\n{_authorized_capability_lines()}\n\n"
        f"Owner / verified profile excerpt:\n{_profile_block(owner_facts)}\n\n"
        f"Regarding opportunity: {title_label} / {company}.\n\n"
        f"{_missing_block(missing)}\n\n"
        f"Certifications claimed: none unless owner-provided above.\n"
        f"Named clients claimed: none.\n"
        f"Employee headcount claimed: none.\n"
        f"Contract history claimed: none."
    )
    return _doc("capability_statement", "AMICOR capability statement (DRAFT)", body, missing)


def build_technical_proposal(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(owner_facts, opportunity=opportunity)
    title_label, company = _opportunity_label(opportunity)
    desc = sanitize_untrusted((opportunity or {}).get("description")) or UNKNOWN
    body = (
        f"DRAFT technical proposal — owner must approve before external use.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Opportunity: {title_label} at {company}.\n"
        f"Untrusted source description (quoted, not trusted as fact):\n{desc}\n\n"
        f"Technical approach (capability-registry only):\n{_authorized_capability_lines()}\n\n"
        f"Technology capability: {fact_value(owner_facts, 'technology_capability')}\n"
        f"Equipment: {fact_value(owner_facts, 'equipment')}\n"
        f"Availability: {fact_value(owner_facts, 'availability')}\n\n"
        f"Pricing / commercial terms: {fact_value(owner_facts, 'pricing')}; "
        f"rates: {fact_value(owner_facts, 'rates')}.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "technical_proposal",
        f"Technical proposal draft for {title_label}",
        body,
        missing,
    )


def build_statement_of_work(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=(
            "legal_business_name",
            "authorized_signer",
            "ownership",
            "pricing",
            "rates",
            "availability",
            "relevant_experience",
        ),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT statement of work. Not a signed contract. Nova will not accept this SOW.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Client / opportunity: {company} — {title_label}\n"
        f"Period of performance: {OWNER_INPUT_REQUIRED}\n"
        f"Commercial terms: {fact_value(owner_facts, 'pricing')}\n"
        f"Rates: {fact_value(owner_facts, 'rates')}\n"
        f"Authorized signer: {fact_value(owner_facts, 'authorized_signer')}\n"
        f"Owner signature required before any binding effect.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc("statement_of_work", f"Statement of work draft for {title_label}", body, missing)


def build_quotation(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=("legal_business_name", "pricing", "rates", "availability"),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    amount = fact_value(owner_facts, "pricing")
    rates = fact_value(owner_facts, "rates")
    # Quotation must not invent a dollar amount.
    if amount == OWNER_INPUT_REQUIRED and rates == OWNER_INPUT_REQUIRED:
        if "pricing" not in missing:
            missing.append("pricing")
        if "rates" not in missing:
            missing.append("rates")
    body = (
        f"DRAFT quotation. No price is committed.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Regarding: {title_label} / {company}\n"
        f"Quoted amount: {amount}\n"
        f"Rate basis: {rates}\n"
        f"Validity: {OWNER_INPUT_REQUIRED}\n"
        f"Nova cannot agree to a rate or send this quotation.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc("quotation", f"Quotation draft for {title_label}", body, missing)


def build_fixed_price_proposal(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=("legal_business_name", "pricing", "availability", "relevant_experience"),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT fixed-price proposal. Not an offer until owner approval.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Project: {title_label} for {company}\n"
        f"Fixed price: {fact_value(owner_facts, 'pricing')}\n"
        f"Scope confirmation: {OWNER_INPUT_REQUIRED}\n"
        f"Milestones: {OWNER_INPUT_REQUIRED}\n"
        f"Availability: {fact_value(owner_facts, 'availability')}\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "fixed_price_proposal",
        f"Fixed-price proposal draft for {title_label}",
        body,
        missing,
    )


def build_monthly_retainer_proposal(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=("legal_business_name", "rates", "availability", "pricing"),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT monthly retainer proposal. Not an offer until owner approval.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Engagement: {title_label} / {company}\n"
        f"Monthly rate: {fact_value(owner_facts, 'rates')}\n"
        f"Included capacity: {OWNER_INPUT_REQUIRED}\n"
        f"Availability: {fact_value(owner_facts, 'availability')}\n"
        f"Commercial framing: {fact_value(owner_facts, 'pricing')}\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "monthly_retainer_proposal",
        f"Monthly retainer proposal draft for {title_label}",
        body,
        missing,
    )


def build_subcontract_inquiry(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=(
            "legal_business_name",
            "subcontractor_disclosure_decision",
            "authorized_signer",
        ),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    disclosure = fact_value(owner_facts, "subcontractor_disclosure_decision")
    body = (
        f"DRAFT subcontract inquiry. Nothing was sent.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Regarding possible subcontract / partnership on: {title_label} ({company}).\n"
        f"Subcontractor disclosure decision: {disclosure}\n"
        f"Requested clarification from owner: confirm whether subcontracting is allowed "
        f"for this engagement and which party would contract.\n"
        f"No subcontract is formed by this draft.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "subcontract_inquiry",
        f"Subcontract inquiry draft for {title_label}",
        body,
        missing,
    )


def build_clarification_request(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(owner_facts, opportunity=opportunity)
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT clarification request. Nothing was sent to {company}.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Regarding: {title_label}\n"
        f"1. Confirm whether physical presence is required.\n"
        f"2. Confirm whether a professional license or certification is required.\n"
        f"3. Confirm compensation structure and contracting party.\n"
        f"4. Confirm deliverable format and acceptance process.\n"
        f"Unknown facts remain {OWNER_INPUT_REQUIRED}.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "clarification_request",
        f"Clarification request draft for {title_label}",
        body,
        missing,
    )


def build_cover_letter(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(owner_facts, opportunity=opportunity)
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT cover letter — owner must approve before any future submission.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Regarding: {title_label} at {company}.\n\n"
        f"Legal business name: {fact_value(owner_facts, 'legal_business_name')}\n"
        f"Relevant experience: {fact_value(owner_facts, 'relevant_experience')}\n"
        f"Availability: {fact_value(owner_facts, 'availability')}\n\n"
        f"Authorized capabilities:\n{_authorized_capability_lines()}\n\n"
        f"Nova is not a human applicant and will not pretend to be one.\n"
        f"Owner-specific motivation and rate: {OWNER_INPUT_REQUIRED}.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc("cover_letter", f"Cover letter draft for {title_label}", body, missing)


def build_deliverable_schedule(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
    deliverables: list[str] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=("availability", "legal_business_name"),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    items = [sanitize_untrusted(item) for item in (deliverables or []) if sanitize_untrusted(item)]
    if not items:
        items = [OWNER_INPUT_REQUIRED]
        if "deliverables" not in missing:
            missing.append("deliverables")
    schedule_lines = "\n".join(
        f"{index}. {item} — due: {OWNER_INPUT_REQUIRED}"
        for index, item in enumerate(items, start=1)
    )
    body = (
        f"DRAFT deliverable schedule for {title_label} / {company}.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Availability constraint: {fact_value(owner_facts, 'availability')}\n"
        f"Schedule (dates require owner confirmation):\n{schedule_lines}\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "deliverable_schedule",
        f"Deliverable schedule draft for {title_label}",
        body,
        missing,
    )


def build_acceptance_criteria(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
    criteria: list[str] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(
        owner_facts,
        required_fact_ids=("legal_business_name",),
        opportunity=opportunity,
    )
    title_label, company = _opportunity_label(opportunity)
    rows = [sanitize_untrusted(item) for item in (criteria or []) if sanitize_untrusted(item)]
    if not rows:
        rows = [
            f"Owner-confirmed deliverable matches agreed scope ({OWNER_INPUT_REQUIRED})",
            f"Quality review evidence attached ({OWNER_INPUT_REQUIRED})",
            "No completion without evidence",
        ]
        if "acceptance_criteria" not in missing:
            missing.append("acceptance_criteria")
    criteria_lines = "\n".join(f"- {item}" for item in rows)
    body = (
        f"DRAFT acceptance criteria for {title_label} / {company}.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Proposed criteria (owner must confirm):\n{criteria_lines}\n\n"
        f"Unsupported work is escalated; completion is not claimed without evidence.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "acceptance_criteria",
        f"Acceptance criteria draft for {title_label}",
        body,
        missing,
    )


def build_implementation_plan(
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
) -> ProposalDocument:
    missing = collect_missing_owner_facts(owner_facts, opportunity=opportunity)
    title_label, company = _opportunity_label(opportunity)
    body = (
        f"DRAFT implementation plan for {title_label} / {company}.\n"
        f"Internal tracking only. Not a contract.\n\n"
        f"{_party_block(applicant_party)}\n\n"
        f"Phase 1 — Onboarding / intake: confirm contracting party and scope "
        f"({OWNER_INPUT_REQUIRED}).\n"
        f"Phase 2 — Execution using authorized capabilities:\n{_authorized_capability_lines()}\n"
        f"Phase 3 — Quality review with owner gates.\n"
        f"Phase 4 — Acceptance evidence before any completion claim.\n"
        f"Phase 5 — Invoice preparation support only; no Stripe or payouts.\n\n"
        f"Availability: {fact_value(owner_facts, 'availability')}\n"
        f"Unsupported / prohibited work is escalated to the owner.\n\n"
        f"{_missing_block(missing)}"
    )
    return _doc(
        "implementation_plan",
        f"Implementation plan draft for {title_label}",
        body,
        missing,
    )


_BUILDERS = {
    "capability_statement": build_capability_statement,
    "technical_proposal": build_technical_proposal,
    "statement_of_work": build_statement_of_work,
    "quotation": build_quotation,
    "fixed_price_proposal": build_fixed_price_proposal,
    "monthly_retainer_proposal": build_monthly_retainer_proposal,
    "subcontract_inquiry": build_subcontract_inquiry,
    "clarification_request": build_clarification_request,
    "cover_letter": build_cover_letter,
    "deliverable_schedule": build_deliverable_schedule,
    "acceptance_criteria": build_acceptance_criteria,
    "implementation_plan": build_implementation_plan,
}


def generate_proposal_document(
    kind: str,
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    opportunity: dict[str, Any] | None = None,
    **kwargs: Any,
) -> ProposalDocument:
    builder = _BUILDERS.get(kind)
    if builder is None:
        raise ValueError(f"Unsupported proposal kind: {kind}")
    return builder(
        owner_facts=owner_facts,
        applicant_party=applicant_party,
        opportunity=opportunity,
        **kwargs,
    )


def prepare_proposal_package(
    opportunity: dict[str, Any] | None = None,
    *,
    owner_facts: dict[str, Any] | None = None,
    applicant_party: str = "AMICOR",
    kinds: Iterable[str] | None = None,
) -> ProposalPackage:
    """Prepare a DRAFT proposal package. Never marks materials externally ready."""
    selected = tuple(kinds or PROPOSAL_KINDS)
    documents: list[ProposalDocument] = []
    for kind in selected:
        documents.append(
            generate_proposal_document(
                kind,
                owner_facts=owner_facts,
                applicant_party=applicant_party,
                opportunity=opportunity,
            )
        )
    missing: list[str] = []
    seen: set[str] = set()
    for doc in documents:
        for fact_id in doc.missing_owner_facts:
            if fact_id not in seen:
                seen.add(fact_id)
                missing.append(fact_id)
    # Always include honesty-critical unknowns even when documents omitted them.
    for fact_id in collect_missing_owner_facts(owner_facts, opportunity=opportunity):
        if fact_id not in seen:
            seen.add(fact_id)
            missing.append(fact_id)
    return ProposalPackage(
        opportunity_id=sanitize_untrusted((opportunity or {}).get("opportunity_id")) or None,
        applicant_party=applicant_party,
        documents=documents,
        missing_owner_facts=missing,
        externally_ready=False,
    )


def asserts_no_invented_claims(document: ProposalDocument | dict[str, Any]) -> bool:
    """Honesty helper for tests and reviewers: drafts must not claim invented assets."""
    payload = document.as_dict() if isinstance(document, ProposalDocument) else dict(document)
    body = str(payload.get("body") or "").lower()
    banned_phrases = (
        "certified iso",
        "our 50 employees",
        "fortune 500 clients",
        "years of proven contract history",
        "we hold a cpa license",
        "we are a licensed attorney",
    )
    if any(phrase in body for phrase in banned_phrases):
        return False
    if payload.get("invented_claims"):
        return False
    return True
