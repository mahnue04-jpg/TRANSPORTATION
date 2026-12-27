"""Batch 1 commercial catalog, marketing, pipeline readiness, and teaming."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.commercial_revenue.marketing import (
    indexing_readiness,
    marketing_performance,
    record_attribution,
    visibility_drafts,
)
from app.core.nova.commercial_revenue.pipeline import create_opportunity
from app.core.nova.commercial_revenue.sales_ops import (
    list_teaming,
    pipeline_readiness,
    prepare_proposal,
    record_teaming,
)
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.commercial_revenue.service_catalog import commercial_service_catalog
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'batch1.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_moneymaker_schema(engine)
    ensure_nova_commercial_revenue_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_proposed_catalog_keeps_live_sales_off():
    catalog = commercial_service_catalog()
    proposed = {row["offer_id"]: row for row in catalog["proposed_offers"]}
    assert catalog["live_sales_enabled"] is False
    assert proposed["proposed_website_assessment_29"]["price_cents"] == 2900
    assert proposed["proposed_spreadsheet_services_49"]["price_cents"] == 4900
    assert proposed["proposed_workflow_assessment_99"]["price_cents"] == 9900
    assert proposed["proposed_custom_quotation"]["billing"] == "custom_quote"
    for row in proposed.values():
        assert row["deliverables"]
        assert row["turnaround"]
        assert row["quality_checks"]
        assert row["acceptance_criteria"]
        assert row["live_checkout_authorized"] is False


def test_attribution_and_visibility_drafts_stay_unpublished(db):
    recorded = record_attribution(
        db,
        "org-mkt",
        source="google",
        medium="cpc",
        campaign="website_assessment",
        referral="partner-a",
        landing_path="/website-assessment/",
        offer_id="proposed_website_assessment_29",
        lead_recorded=True,
    )
    rejected = record_attribution(db, "org-mkt", source="not-allowed", landing_path="/website-assessment/")
    report = marketing_performance(db, "org-mkt")
    drafts = visibility_drafts()
    assert recorded["source"] == "google"
    assert recorded["outreach_sent"] is False
    assert rejected["source"] == ""
    assert report["lead_count"] == 1
    assert report["published"] is False
    assert drafts["published"] is False
    assert drafts["openai_business_hub"]["submitted"] is False
    assert drafts["google_business_visibility"]["listing_updated"] is False
    assert drafts["testimonials_fabricated"] is False


def test_indexing_readiness_covers_commercial_pages():
    report = indexing_readiness()
    assert report["indexing_submitted"] is False
    assert report["pages"]
    assert all(page["file_present"] for page in report["pages"])
    assert report["ready"] is True, report["issues"]


def test_indexing_readiness_reports_missing_website_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("AMICOR_WEBSITE_ROOT", str(tmp_path / "missing-website"))
    report = indexing_readiness()
    assert report["ready"] is False
    assert "website_tree_missing" in report["issues"]


def test_proposal_pipeline_and_teaming_reject_fees(db):
    created = create_opportunity(
        db,
        "org-sales",
        company_name="Fictional Assessment Co",
        offer_id="proposed_website_assessment_29",
        need_summary="Needs a public website assessment",
    )
    proposal = prepare_proposal(
        db,
        "org-sales",
        created["id"],
        deadline="2026-12-31",
        responsibilities=["Owner reviews the draft"],
    )
    ready = pipeline_readiness(db, "org-sales")
    teaming = record_teaming(
        db,
        "org-sales",
        role="subcontractor",
        partner_name="Fictional Prime LLC",
        title="Spreadsheet cleanup subcontract",
        source="owner_supplied",
        source_url="https://example.com/teaming",
        deadline="2026-12-30",
    )
    listed = list_teaming(db, "org-sales")
    assert proposal["sent"] is False
    assert proposal["deadline"] == "2026-12-31"
    assert proposal["qualification_requirements"]
    assert ready["items"][0]["proposal_prepared"] is True
    assert ready["live_sales_enabled"] is False
    assert teaming["role"] == "subcontractor"
    assert listed["count"] == 1
    with pytest.raises(Exception) as fee:
        record_teaming(
            db,
            "org-sales",
            role="prime",
            partner_name="Fee Partner",
            title="Pay application fee to join",
        )
    assert "application_fee" in str(fee.value) or getattr(fee.value, "code", "") == "application_fee_rejected"
    with pytest.raises(Exception) as processing:
        record_teaming(
            db,
            "org-sales",
            role="teaming",
            partner_name="Fee Partner",
            title="Pay processing fee to join the team",
        )
    assert getattr(processing.value, "code", "") == "application_fee_rejected"


def test_commercial_quote_links_prefill_selected_offer():
    import html
    import json
    import shutil
    import subprocess

    website = Path(__file__).resolve().parents[2] / "website"
    expected = {
        "website-assessment": "website-assessment",
        "spreadsheet-services": "spreadsheet-services",
        "workflow-assessment": "workflow-assessment",
        "commercial-services": "custom-quotation",
    }
    for page, offer in expected.items():
        content = html.unescape((website / page / "index.html").read_text(encoding="utf-8"))
        assert f"/early-access/?product=Business%20Services&intent=quote&offer={offer}" in content

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to execute the inquiry form script")
    script = r"""
const fs = require('fs');
const vm = require('vm');
const source = fs.readFileSync(process.argv[1], 'utf8');
function render(search, existing = '') {
  const product = {value: ''};
  const message = {value: existing};
  const document = {
    querySelector(selector) { return selector === '[name=message]' ? message : null; },
    querySelectorAll() { return []; },
    getElementById(id) { return id === 'product' ? product : null; }
  };
  const window = {location: {search}, AMICOR_SITE: {}};
  vm.runInNewContext(source, {document, window, URLSearchParams, sessionStorage: {getItem() {return '';}, setItem() {}}});
  return {product: product.value, message: message.value};
}
const base = '?product=Business%20Services&intent=quote';
const offers = ['website-assessment', 'spreadsheet-services', 'workflow-assessment', 'custom-quotation', '__proto__', '<script>'];
const result = Object.create(null);
for (const offer of offers) result[offer] = render(base + '&offer=' + encodeURIComponent(offer));
result.generic = render(base);
result.existing = render(base + '&offer=website-assessment', 'Existing draft');
result.operations = render('?product=Nova%20Operations%20Agent&plan=Starter%20Plan');
console.log(JSON.stringify(result));
"""
    completed = subprocess.run(
        [node, "-e", script, str(website / "assets/js/site.js")],
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads(completed.stdout)
    labels = {
        "website-assessment": "Website assessment ($29 proposed)",
        "spreadsheet-services": "Spreadsheet services ($49 proposed)",
        "workflow-assessment": "Workflow assessment ($99 proposed)",
        "custom-quotation": "Custom quotation",
    }
    generic = "Project goal:\nDeliverables needed:\nApproximate volume:\nDeadline:\n"
    for offer, label in labels.items():
        assert result[offer] == {
            "product": "Business Services",
            "message": f"Requested commercial offer: {label}\n" + generic,
        }
    for case in ("generic", "__proto__", "<script>"):
        assert result[case]["message"] == generic
    assert result["existing"]["message"] == "Existing draft"
    assert result["operations"]["message"].startswith("Requested Operations plan: Starter Plan")
