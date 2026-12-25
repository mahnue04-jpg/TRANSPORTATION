"""AMICOR commercial opportunity discovery for deliverable paid work.

Uses existing offer catalogs, Work & Revenue records, and permitted Growth
public-directory contacts. Does not invent buyers, scrape paid boards, charge
application fees, or send outreach.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.catalog import customer_offers
from app.core.nova.moneymaker.discovery import discover_prospects

DELIVERABLE_CATEGORIES = (
    "private_sector_contract",
    "small_business_technology",
    "prime_contracting",
    "subcontracting",
    "paid_pilot",
    "software_development",
    "data_analysis",
    "spreadsheet_services",
    "business_process_automation",
    "market_research",
    "website_assessment",
    "reporting_admin",
    "recurring_service",
)

REJECT_TOKENS = (
    "application fee",
    "pay to apply",
    "processing fee",
    "upfront fee",
    "training fee",
    "pay to get started",
    "wire transfer only",
    "crypto only",
    "guaranteed income",
    "send money first",
)

UNSUPPORTED_QUALIFICATIONS = (
    "medical license",
    "law license",
    "cdl required",
    "security clearance required",
    "on-site warehouse",
    "registered nurse",
)

CATEGORY_HINTS = (
    ("website audit", "website_assessment"),
    ("website inspection", "website_assessment"),
    ("spreadsheet", "spreadsheet_services"),
    ("excel", "spreadsheet_services"),
    ("data analysis", "data_analysis"),
    ("data cleanup", "data_analysis"),
    ("market research", "market_research"),
    ("research report", "market_research"),
    ("workflow automation", "business_process_automation"),
    ("process automation", "business_process_automation"),
    ("software", "software_development"),
    ("api ", "software_development"),
    ("pilot", "paid_pilot"),
    ("subcontract", "subcontracting"),
    ("prime contract", "prime_contracting"),
    ("monthly", "recurring_service"),
    ("retainer", "recurring_service"),
    ("reporting", "reporting_admin"),
    ("administrative", "reporting_admin"),
    ("crm", "small_business_technology"),
)

FIRST_CUSTOMER_OFFERS = {
    "moneymaker_website_inspection": 95,
    "growth_website_audit_49": 90,
    "growth_monthly_marketing_99": 72,
    "creative_studio_commercial_49": 40,
}

OFFER_CATEGORY = {
    "moneymaker_website_inspection": "website_assessment",
    "growth_website_audit_49": "website_assessment",
    "growth_monthly_marketing_99": "recurring_service",
    "creative_studio_commercial_49": "small_business_technology",
}

OFFER_DELIVERABLES = {
    "moneymaker_website_inspection": ["Written website inspection findings"],
    "growth_website_audit_49": ["Website audit report"],
    "growth_monthly_marketing_99": ["Owner-reviewed monthly marketing support"],
    "creative_studio_commercial_49": ["30-second commercial draft after owner acceptance"],
}


def _blob(raw: dict[str, Any]) -> str:
    return " ".join(
        str(raw.get(key) or "")
        for key in (
            "title",
            "description",
            "eligibility",
            "notes",
            "compensation",
            "requirements",
            "skills_required",
            "credentials_required",
        )
    ).lower()


def infer_category(raw: dict[str, Any]) -> str:
    category = str(raw.get("category") or "").strip()
    if category in DELIVERABLE_CATEGORIES:
        return category
    text = _blob(raw)
    for hint, mapped in CATEGORY_HINTS:
        if hint in text:
            return mapped
    return category or "private_sector_contract"


def _market_from(raw: dict[str, Any]) -> str:
    location = " ".join(
        str(raw.get(key) or "") for key in ("market", "location", "locality", "remote_status")
    ).lower()
    if any(token in location for token in ("international", "worldwide", "global", "remote")):
        return "domestic_and_international"
    if location.strip():
        return "domestic"
    return str(raw.get("market") or "unspecified")


def _capability_block(raw: dict[str, Any]) -> str | None:
    try:
        from app.core.nova.work_revenue.capability_classification import classify_opportunity_capability
    except Exception:
        return None
    try:
        result = classify_opportunity_capability(
            {
                "title": raw.get("title") or raw.get("opportunity_title"),
                "opportunity_title": raw.get("title") or raw.get("opportunity_title"),
                "description": raw.get("description"),
                "requirements": raw.get("requirements") or raw.get("eligibility"),
                "skills_required": raw.get("skills_required"),
                "credentials_required": raw.get("credentials_required"),
                "physical_presence_required": raw.get("physical_presence_required"),
                "engagement_type": raw.get("engagement_type"),
            }
        )
    except Exception:
        return None
    if str(result.get("capability_classification") or "") == "CANNOT_PERFORM":
        return str(result.get("blocking_reason") or "amicor_cannot_deliver")
    return None


def _offer_opportunity(offer: dict[str, Any]) -> dict[str, Any]:
    offer_id = str(offer.get("offer_id") or "")
    price = int(offer.get("price_cents") or 0)
    custom_quote = str(offer.get("billing") or "") == "custom_quote" or price <= 0
    score = int(FIRST_CUSTOMER_OFFERS.get(offer_id, 50))
    first_customer = offer_id in {"moneymaker_website_inspection", "growth_website_audit_49"}
    return {
        "opportunity_id": f"offer:{offer_id}",
        "title": offer.get("name"),
        "category": OFFER_CATEGORY.get(offer_id, "private_sector_contract"),
        "source": "amicor_existing_offer_catalog",
        "source_url": offer.get("customer_path"),
        "availability": "available_owner_gated",
        "compensation_disclosed": not custom_quote,
        "compensation_cents": None if custom_quote else price,
        "currency": offer.get("currency") or "usd",
        "eligibility": "private_sector_buyer_with_inbound_consent",
        "deadline": None,
        "deliverables": list(OFFER_DELIVERABLES.get(offer_id) or [str(offer.get("name"))]),
        "estimated_execution_cost_cents": 0,
        "qualification_score": score,
        "first_customer_priority": first_customer,
        "acceptance_probability": "realistic_first_customer" if first_customer else "secondary",
        "market": "domestic_and_international",
        "rejected": False,
        "reject_reasons": [],
        "fabricated": False,
        "paid_apis": False,
    }


def evaluate_opportunity(raw: dict[str, Any]) -> dict[str, Any]:
    blob = _blob(raw)
    reasons: list[str] = []
    if any(token in blob for token in REJECT_TOKENS):
        reasons.append("application_fee_or_fraud_signal")
    if any(token in blob for token in UNSUPPORTED_QUALIFICATIONS):
        reasons.append("unsupported_mandatory_qualification")
    if raw.get("deliverable") is False:
        reasons.append("amicor_cannot_deliver")
    blocked = _capability_block(raw)
    if blocked:
        reasons.append("amicor_cannot_deliver")
    category = infer_category(raw)
    if category and category not in DELIVERABLE_CATEGORIES:
        reasons.append("unsupported_category")
    score = int(raw.get("qualification_score") or 0)
    compensation = raw.get("compensation_cents")
    if not reasons and compensation in (None, ""):
        score = min(score or 40, 40)
    compensation_cents = None if compensation in (None, "") else int(compensation)
    first_customer = bool(raw.get("first_customer_priority")) or (
        compensation_cents is not None and 0 < compensation_cents <= 9900 and not reasons
    )
    if compensation_cents is not None and compensation_cents > 250000:
        first_customer = False
        if not reasons:
            score = min(score or 35, 45)
    item = {
        "opportunity_id": raw.get("opportunity_id") or raw.get("title"),
        "title": raw.get("title"),
        "category": category or "unspecified",
        "source": raw.get("source") or "owner_supplied",
        "source_url": raw.get("source_url"),
        "availability": raw.get("availability") or "unverified",
        "compensation_disclosed": compensation_cents is not None,
        "compensation_cents": compensation_cents,
        "currency": raw.get("currency") or "usd",
        "eligibility": raw.get("eligibility") or "owner_review_required",
        "deadline": raw.get("deadline"),
        "deliverables": list(raw.get("deliverables") or []),
        "estimated_execution_cost_cents": int(raw.get("estimated_execution_cost_cents") or 0),
        "qualification_score": 0 if reasons else score,
        "first_customer_priority": first_customer and not reasons,
        "acceptance_probability": "rejected" if reasons else ("realistic_first_customer" if first_customer else "owner_review"),
        "market": _market_from(raw),
        "rejected": bool(reasons),
        "reject_reasons": reasons,
        "capability_block": blocked,
        "fabricated": False,
        "paid_apis": False,
    }
    return item


def _work_revenue_rows(db: Session | None, organization_id: str | None) -> list[dict[str, Any]]:
    if db is None or not organization_id:
        return []
    try:
        from app.core.nova.work_revenue.models import NovaWorkOpportunity
    except Exception:
        return []
    try:
        rows = (
            db.query(NovaWorkOpportunity)
            .filter(
                NovaWorkOpportunity.organization_id == organization_id,
                NovaWorkOpportunity.archived.is_(False),
            )
            .limit(100)
            .all()
        )
    except Exception:
        return []
    items: list[dict[str, Any]] = []
    for row in rows:
        amount = row.compensation_amount if row.compensation_amount is not None else row.estimated_value
        compensation_cents = None if amount is None else int(round(float(amount) * 100))
        deadline = None
        if row.application_deadline is not None:
            deadline = row.application_deadline.isoformat()
        items.append(
            evaluate_opportunity(
                {
                    "opportunity_id": f"work:{row.opportunity_id}",
                    "title": row.opportunity_title,
                    "description": row.description,
                    "category": row.category,
                    "source": row.source or "work_revenue",
                    "source_url": row.source_url,
                    "availability": str(row.status or "discovered").lower(),
                    "compensation_cents": compensation_cents,
                    "currency": row.currency or "usd",
                    "eligibility": row.requirements or row.credentials_required or "owner_review_required",
                    "deadline": deadline,
                    "deliverables": [row.opportunity_title] if row.opportunity_title else [],
                    "estimated_execution_cost_cents": int(round(float(row.expenses or 0) * 100)),
                    "qualification_score": 70 if str(row.qualification_outcome or "").upper() in {"QUALIFIED", "ACCEPT"} else 50,
                    "location": row.location,
                    "remote_status": row.remote_status,
                    "requirements": row.requirements,
                    "skills_required": row.skills_required,
                    "credentials_required": row.credentials_required,
                    "physical_presence_required": row.physical_presence_required,
                    "engagement_type": row.engagement_type,
                    "notes": row.notes,
                    "market": "domestic_and_international" if str(row.remote_status or "").lower() in {"remote", "hybrid"} else None,
                }
            )
        )
    return items


def discover_commercial_opportunities(
    *,
    locality: str | None = None,
    db: Session | None = None,
    organization_id: str | None = None,
) -> dict[str, Any]:
    accepted = [_offer_opportunity(offer) for offer in customer_offers()]
    rejected: list[dict[str, Any]] = []
    work_rows = _work_revenue_rows(db, organization_id)
    for row in work_rows:
        if row["rejected"]:
            rejected.append(row)
        else:
            accepted.append(row)
    prospects = discover_prospects(locality=locality or "global")
    buyer_leads = []
    for row in prospects.get("discovered") or []:
        buyer_leads.append(
            {
                "lead_id": row.get("growth_prospect_id"),
                "company": row.get("company"),
                "source": row.get("source"),
                "source_url": row.get("public_source_url"),
                "availability": "public_directory_contact",
                "eligibility": row.get("contact_role"),
                "locality": row.get("locality"),
                "market": "domestic_and_international",
                "compensation_cents": None,
                "qualification_score": 55,
                "first_customer_priority": True,
                "fabricated": False,
            }
        )
    for row in prospects.get("rejected") or []:
        rejected.append(
            evaluate_opportunity(
                {
                    "opportunity_id": row.get("growth_prospect_id"),
                    "title": row.get("company") or row.get("name"),
                    "category": "private_sector_contract",
                    "source": row.get("source"),
                    "source_url": row.get("public_source_url"),
                    "availability": "rejected_contact",
                    "eligibility": ",".join(row.get("reject_reasons") or []),
                    "deliverable": False,
                }
            )
        )
    accepted.sort(
        key=lambda row: (
            0 if row.get("first_customer_priority") else 1,
            -int(row.get("qualification_score") or 0),
            1 if row.get("compensation_cents") in (None, "") else 0,
            int(row.get("compensation_cents") or 0),
        )
    )
    categories_present = sorted({str(row.get("category")) for row in accepted if row.get("category")})
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "paid_apis": False,
        "automatic_outreach": False,
        "categories": list(DELIVERABLE_CATEGORIES),
        "categories_with_accepted_rows": categories_present,
        "accepted": accepted,
        "rejected": rejected,
        "buyer_leads": buyer_leads,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "buyer_lead_count": len(buyer_leads),
        "work_revenue_count": len(work_rows),
        "prospect_discovered_count": prospects.get("discovered_count", 0),
        "first_customer_priority": [row["opportunity_id"] for row in accepted if row.get("first_customer_priority")],
        "note": (
            "Accepted rows come from the existing AMICOR offer catalog and stored Work & Revenue records. "
            "No external paid opportunity was invented. Buyer leads are Growth public-directory contacts, not paid contracts."
        ),
    }
