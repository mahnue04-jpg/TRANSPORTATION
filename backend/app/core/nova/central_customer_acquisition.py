"""Central customer acquisition engine — 15-stage pipeline.

Coordinates discovery through retention. Never fabricates buyer responses,
contracts, payments or customers. Reports actual pipeline stage when empty.
"""
from __future__ import annotations

from .central_owner_ops import sanitize_text

ACQUISITION_STAGES = (
    (1, "identify_products", "Identify commercially available products"),
    (2, "discover_buyers", "Discover genuine prospective buyers"),
    (3, "qualify_needs", "Qualify buyer needs"),
    (4, "select_services", "Select suitable AMICOR services"),
    (5, "prepare_offers", "Prepare customer-friendly offers"),
    (6, "coordinate_promotion", "Coordinate authorized promotion"),
    (7, "track_inquiries", "Track customer inquiries"),
    (8, "prepare_followups", "Prepare approved follow-ups"),
    (9, "schedule_demos", "Schedule demonstrations"),
    (10, "prepare_quotations", "Prepare quotations"),
    (11, "coordinate_sales", "Coordinate authorized sales"),
    (12, "verify_payment", "Verify payment"),
    (13, "assign_fulfillment", "Assign customer fulfillment"),
    (14, "verify_delivery", "Verify delivery"),
    (15, "track_retention", "Track customer satisfaction and retention"),
)

STAGE_BY_NUMBER = {n: key for n, key, _ in ACQUISITION_STAGES}
STAGE_LABEL = {key: label for _, key, label in ACQUISITION_STAGES}
DAILY_QUALIFIED_CONTACT_TARGET = 20


def stage_catalog() -> list[dict]:
    return [
        {"stage": n, "key": key, "label": label}
        for n, key, label in ACQUISITION_STAGES
    ]


def ensure_pipeline(store, *, organization_id: str, owner_user_id: str, objective_id: str) -> dict:
    """Create or return the active acquisition pipeline for the objective."""
    existing = store.get_acquisition_pipeline(
        organization_id=organization_id,
        objective_id=objective_id,
    )
    if existing:
        return existing
    return store.create_acquisition_pipeline(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        objective_id=objective_id,
        stage=1,
        stage_key="identify_products",
        status="active",
        idempotency_key=f"acq-{objective_id}",
    )


def advance_pipeline(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    pipeline_id: str,
    to_stage: int,
    evidence: str | None = None,
    prospect_ref: str | None = None,
    product_id: str | None = None,
    require_owner_authorization: bool = False,
    authorization_granted: bool = False,
) -> dict:
    if to_stage not in STAGE_BY_NUMBER:
        raise ValueError("Invalid acquisition stage")
    if require_owner_authorization and not authorization_granted:
        raise ValueError("Owner authorization required to advance stage")
    key = STAGE_BY_NUMBER[to_stage]
    cleaned_evidence = sanitize_text(evidence, max_len=1000) if evidence else None
    cleaned_prospect = sanitize_text(prospect_ref, max_len=200) if prospect_ref else None
    return store.update_acquisition_pipeline(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        pipeline_id=pipeline_id,
        stage=to_stage,
        stage_key=key,
        evidence=cleaned_evidence,
        prospect_ref=cleaned_prospect,
        product_id=product_id,
    )


def pipeline_report(pipeline: dict | None, *, prospects: list | None = None, payments_verified: int | None = None) -> dict:
    """Honest acquisition status for owner reporting."""
    prospect_list = prospects if isinstance(prospects, list) else []
    if pipeline is None:
        return {
            "active": False,
            "current_stage": None,
            "current_stage_label": None,
            "pipeline_status": "not_started",
            "qualified_prospects_observed": len(prospect_list),
            "daily_qualified_contact_target": DAILY_QUALIFIED_CONTACT_TARGET,
            "buyer_responses": None,
            "appointments": None,
            "proposals": None,
            "genuine_customers_acquired": payments_verified,
            "verified_payments": payments_verified,
            "fabricated": False,
            "note": "Acquisition pipeline not started.",
        }
    stage = pipeline.get("stage")
    return {
        "active": pipeline.get("status") == "active",
        "pipeline_id": pipeline.get("id"),
        "current_stage": stage,
        "current_stage_key": pipeline.get("stage_key"),
        "current_stage_label": STAGE_LABEL.get(pipeline.get("stage_key")),
        "pipeline_status": pipeline.get("status"),
        "prospect_ref": pipeline.get("prospect_ref"),
        "product_id": pipeline.get("product_id"),
        "evidence": pipeline.get("evidence"),
        "qualified_prospects_observed": len(prospect_list),
        "daily_qualified_contact_target": DAILY_QUALIFIED_CONTACT_TARGET,
        "buyer_responses": None if stage is None or stage < 7 else "unknown_until_recorded",
        "appointments": None if stage is None or stage < 9 else "unknown_until_recorded",
        "proposals": None if stage is None or stage < 5 else "unknown_until_recorded",
        "genuine_customers_acquired": payments_verified,
        "verified_payments": payments_verified,
        "mass_outreach_authorized": False,
        "fabricated": False,
        "stages": stage_catalog(),
    }
