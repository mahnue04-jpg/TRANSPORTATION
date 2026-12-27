"""Purchased-offer matching for commercial fulfillment."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.batch2 import (
    Batch2Error,
    financial_report,
    fulfill_paid_order,
    resolve_purchased_offer,
)
from app.core.nova.commercial_revenue.db_models import NovaCommercialDelivery
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import NovaMoneyMakerOffer, NovaMoneyMakerOrder, NovaMoneyMakerPayment
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base

HTML = "<html><head><title>Example</title></head><body><h1>Hello</h1><p>Public page</p></body></html>"
SHEET = {"key_field": "id", "rows": [{"id": "1", "email": "a@example.com"}, {"id": "1", "email": ""}]}
WORKFLOW = {"steps": ["intake", "owner review", "customer acceptance"], "gaps": ["no owner sign-off"]}
RESEARCH = {"sources": ["https://www.irs.gov/"], "findings": ["Public filing rules only"]}

SERVICES = {
    "website": {
        "catalog": "proposed_website_assessment_29",
        "aliases": ("proposed_website_assessment_29", "website_assessment", "moneymaker_website_inspection"),
        "wrong": "proposed_spreadsheet_services_49",
        "amount": 2900,
        "inputs": {"url": "https://example.com", "html": HTML},
        "kind": "website_assessment",
    },
    "spreadsheet": {
        "catalog": "proposed_spreadsheet_services_49",
        "aliases": ("proposed_spreadsheet_services_49",),
        "wrong": "proposed_website_assessment_29",
        "amount": 4900,
        "inputs": SHEET,
        "kind": "spreadsheet_reconciliation",
    },
    "workflow": {
        "catalog": "proposed_workflow_assessment_99",
        "aliases": ("proposed_workflow_assessment_99",),
        "wrong": "proposed_website_assessment_29",
        "amount": 9900,
        "inputs": WORKFLOW,
        "kind": "workflow_assessment",
    },
    "research": {
        "catalog": "research",
        "aliases": ("research",),
        "wrong": "proposed_website_assessment_29",
        "amount": 2900,
        "inputs": RESEARCH,
        "kind": "research",
    },
}


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'offer_match.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _seed(
    db,
    *,
    order_id: str,
    offer_id: str,
    catalog: str | None,
    amount: int,
    organization_id: str = "org-match",
    payment_status: str = "paid",
    payment_mode: str = "test",
    with_offer: bool = True,
    draft: dict | None = None,
    offer_price: int | None = None,
) -> None:
    if with_offer:
        payload = {"catalog_offer_id": catalog} if catalog else {}
        if draft:
            payload.update(draft)
        db.add(
            NovaMoneyMakerOffer(
                id=offer_id,
                organization_id=organization_id,
                prospect_id="prospect-1",
                status="approved",
                price_cents=amount if offer_price is None else offer_price,
                draft_json=json.dumps(payload),
                owner_approved=True,
                outreach_sent=False,
                created_at="2026-12-18T00:00:00Z",
                updated_at="2026-12-18T00:00:00Z",
            )
        )
    db.add(
        NovaMoneyMakerOrder(
            id=order_id,
            organization_id=organization_id,
            offer_id=offer_id,
            prospect_id="prospect-1",
            status="paid" if payment_status == "paid" else payment_status,
            payment_status=payment_status,
            payment_mode=payment_mode,
            amount_cents=amount,
            currency="usd",
            stripe_checkout_session_id=f"cs_{order_id}",
            stripe_payment_intent_id=f"pi_{order_id}",
            created_at="2026-12-18T00:00:00Z",
            updated_at="2026-12-18T00:00:00Z",
        )
    )
    if payment_status == "paid":
        db.add(
            NovaMoneyMakerPayment(
                id=f"pay_{order_id}",
                organization_id=organization_id,
                order_id=order_id,
                status="verified",
                amount_cents=amount,
                currency="usd",
                payment_mode=payment_mode,
                stripe_checkout_session_id=f"cs_{order_id}",
                stripe_payment_intent_id=f"pi_{order_id}",
                refunded_cents=0,
                verified_at="2026-12-18T00:00:00Z",
                created_at="2026-12-18T00:00:00Z",
            )
        )
    db.commit()


def _delivery_count(db, organization_id: str = "org-match") -> int:
    return db.query(NovaCommercialDelivery).filter(NovaCommercialDelivery.organization_id == organization_id).count()


@pytest.mark.parametrize("service_name", sorted(SERVICES))
def test_moneymaker_offer_id_fulfills_purchased_service(db, service_name: str):
    spec = SERVICES[service_name]
    offer_id = f"mmo_{service_name}"
    order_id = f"ord_{service_name}"
    _seed(db, order_id=order_id, offer_id=offer_id, catalog=spec["catalog"], amount=spec["amount"])
    order = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.id == order_id).one()
    resolved = resolve_purchased_offer(db, order)
    assert resolved["service"] == service_name
    assert offer_id in resolved["allowed_offer_ids"]
    delivered = fulfill_paid_order(
        db,
        "org-match",
        order_id,
        offer_id=offer_id,
        inputs=spec["inputs"],
    )
    duplicate = fulfill_paid_order(
        db,
        "org-match",
        order_id,
        offer_id=offer_id,
        inputs=spec["inputs"],
    )
    assert delivered["status"] == "delivered"
    assert delivered["deliverable"]["kind"] == spec["kind"]
    assert delivered["offer_id"] == offer_id
    assert duplicate["duplicate"] is True
    finance = financial_report(db, "org-match")
    assert finance["actual_revenue_cents"] == 0
    assert finance["test_revenue_cents"] == spec["amount"]
    assert finance["net_cents"] == 0


@pytest.mark.parametrize("service_name", sorted(SERVICES))
def test_legitimate_alias_fulfills_same_service(db, service_name: str):
    spec = SERVICES[service_name]
    offer_id = f"mmo_alias_{service_name}"
    order_id = f"ord_alias_{service_name}"
    _seed(db, order_id=order_id, offer_id=offer_id, catalog=spec["catalog"], amount=spec["amount"])
    alias = spec["aliases"][0]
    delivered = fulfill_paid_order(db, "org-match", order_id, offer_id=alias, inputs=spec["inputs"])
    assert delivered["deliverable"]["kind"] == spec["kind"]
    assert delivered["status"] == "delivered"


@pytest.mark.parametrize("service_name", sorted(SERVICES))
def test_cross_service_alias_is_rejected_without_delivery(db, service_name: str):
    spec = SERVICES[service_name]
    offer_id = f"mmo_wrong_{service_name}"
    order_id = f"ord_wrong_{service_name}"
    _seed(db, order_id=order_id, offer_id=offer_id, catalog=spec["catalog"], amount=spec["amount"])
    before = financial_report(db, "org-match")
    with pytest.raises(Batch2Error) as rejected:
        fulfill_paid_order(
            db,
            "org-match",
            order_id,
            offer_id=spec["wrong"],
            inputs=SERVICES["website"]["inputs"] if spec["wrong"].startswith("proposed_website") else SHEET,
        )
    assert rejected.value.code == "offer_mismatch"
    assert _delivery_count(db) == 0
    after = financial_report(db, "org-match")
    assert after["actual_revenue_cents"] == before["actual_revenue_cents"] == 0
    assert after["test_revenue_cents"] == before["test_revenue_cents"]
    assert after["net_cents"] == before["net_cents"] == 0


@pytest.mark.parametrize("service_name", sorted(SERVICES))
def test_unpaid_refunded_and_cross_org_are_rejected(db, service_name: str):
    spec = SERVICES[service_name]
    unpaid_id = f"ord_unpaid_{service_name}"
    _seed(
        db,
        order_id=unpaid_id,
        offer_id=f"mmo_unpaid_{service_name}",
        catalog=spec["catalog"],
        amount=spec["amount"],
        payment_status="unpaid",
    )
    with pytest.raises(Batch2Error) as unpaid:
        fulfill_paid_order(db, "org-match", unpaid_id, offer_id=spec["catalog"], inputs=spec["inputs"])
    assert unpaid.value.code == "unpaid"

    refunded_id = f"ord_refund_{service_name}"
    offer_id = f"mmo_refund_{service_name}"
    _seed(db, order_id=refunded_id, offer_id=offer_id, catalog=spec["catalog"], amount=spec["amount"])
    order = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.id == refunded_id).one()
    payment = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.order_id == refunded_id).one()
    order.payment_status = "refunded"
    order.status = "refunded"
    payment.status = "refunded"
    db.commit()
    with pytest.raises(Batch2Error) as refunded:
        fulfill_paid_order(db, "org-match", refunded_id, offer_id=offer_id, inputs=spec["inputs"])
    assert refunded.value.code == "refunded"

    paid_id = f"ord_iso_{service_name}"
    _seed(db, order_id=paid_id, offer_id=f"mmo_iso_{service_name}", catalog=spec["catalog"], amount=spec["amount"])
    with pytest.raises(Batch2Error) as isolated:
        fulfill_paid_order(db, "org-other", paid_id, offer_id=spec["catalog"], inputs=spec["inputs"])
    assert isolated.value.code == "order_not_found"
    assert _delivery_count(db) == 0
    assert financial_report(db, "org-match")["actual_revenue_cents"] == 0


def test_legacy_moneymaker_website_draft_fulfills_own_offer_id(db):
    _seed(
        db,
        order_id="ord_legacy",
        offer_id="mmo_legacy",
        catalog=None,
        amount=2900,
        draft={
            "subject": "AMICOR MoneyMaker website inspection for Northwind Clinic",
            "price_cents": 2900,
        },
    )
    delivered = fulfill_paid_order(
        db,
        "org-match",
        "ord_legacy",
        offer_id="mmo_legacy",
        inputs={"url": "https://example.com", "html": HTML},
    )
    alias = fulfill_paid_order(
        db,
        "org-match",
        "ord_legacy",
        offer_id="proposed_website_assessment_29",
        inputs={"url": "https://example.com", "html": HTML},
    )
    assert delivered["deliverable"]["kind"] == "website_assessment"
    assert alias["duplicate"] is True


def test_spreadsheet_offer_cannot_use_website_alias(db):
    _seed(
        db,
        order_id="ord_sheet_mmo",
        offer_id="mmo_sheet",
        catalog="proposed_spreadsheet_services_49",
        amount=4900,
    )
    with pytest.raises(Batch2Error) as rejected:
        fulfill_paid_order(
            db,
            "org-match",
            "ord_sheet_mmo",
            offer_id="website_assessment",
            inputs={"url": "https://example.com", "html": HTML},
        )
    assert rejected.value.code == "offer_mismatch"
    assert _delivery_count(db) == 0


def test_unknown_and_ambiguous_mappings_are_rejected(db):
    _seed(
        db,
        order_id="ord_unknown",
        offer_id="mmo_unknown",
        catalog=None,
        amount=2900,
        draft={"subject": "Owner review only", "price_cents": 2900},
    )
    with pytest.raises(Batch2Error) as unknown:
        fulfill_paid_order(
            db,
            "org-match",
            "ord_unknown",
            offer_id="mmo_unknown",
            inputs={"url": "https://example.com", "html": HTML},
        )
    assert unknown.value.code == "offer_unmapped"

    _seed(
        db,
        order_id="ord_missing_offer",
        offer_id="mmo_missing",
        catalog=None,
        amount=2900,
        with_offer=False,
    )
    with pytest.raises(Batch2Error) as missing:
        fulfill_paid_order(
            db,
            "org-match",
            "ord_missing_offer",
            offer_id="mmo_missing",
            inputs={"url": "https://example.com", "html": HTML},
        )
    assert missing.value.code == "offer_unmapped"

    _seed(
        db,
        order_id="ord_ambiguous",
        offer_id="proposed_spreadsheet_services_49",
        catalog="proposed_website_assessment_29",
        amount=4900,
    )
    with pytest.raises(Batch2Error) as ambiguous:
        fulfill_paid_order(
            db,
            "org-match",
            "ord_ambiguous",
            offer_id="proposed_spreadsheet_services_49",
            inputs=SHEET,
        )
    assert ambiguous.value.code == "offer_ambiguous"
    assert _delivery_count(db) == 0
    finance = financial_report(db, "org-match")
    assert finance["actual_revenue_cents"] == 0
    assert finance["net_cents"] == 0
    assert finance["test_revenue_cents"] == 2900 + 2900 + 4900


def test_catalog_order_without_offer_row_still_matches_its_own_service(db):
    _seed(
        db,
        order_id="ord_catalog_sheet",
        offer_id="proposed_spreadsheet_services_49",
        catalog=None,
        amount=4900,
        with_offer=False,
    )
    delivered = fulfill_paid_order(
        db,
        "org-match",
        "ord_catalog_sheet",
        offer_id="proposed_spreadsheet_services_49",
        inputs=SHEET,
    )
    with pytest.raises(Batch2Error) as rejected:
        fulfill_paid_order(
            db,
            "org-match",
            "ord_catalog_sheet",
            offer_id="proposed_website_assessment_29",
            inputs={"url": "https://example.com", "html": HTML},
        )
    assert delivered["deliverable"]["kind"] == "spreadsheet_reconciliation"
    assert rejected.value.code == "offer_mismatch"
