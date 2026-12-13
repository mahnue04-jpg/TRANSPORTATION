from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_audit_intake import (
    GrowthAuditCustomerRequest,
    GrowthAuditIntakeStore,
)

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org/"
REQUEST = GrowthAuditCustomerRequest(
    request_id="req00001a",
    customer_ref="cust-ref-1",
    site_url=SITE,
    page_paths=("/",),
    question_texts=(
        "How do I request a quote?",
        "What services are available?",
        "How long does delivery take?",
    ),
    competitor_urls=(),
    offer_id="growth_website_audit_49",
)


@pytest.fixture
def store(tmp_path):
    return GrowthAuditIntakeStore(tmp_path / "intake.sqlite3")


def test_intake_requires_owner_auth(store):
    with pytest.raises(ValueError):
        store.record_intake(
            authorized_scope="scope-a",
            owner_authenticated=False,
            request=REQUEST,
            now=NOW,
        )


def test_intake_records_request(store):
    result = store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=REQUEST,
        now=NOW,
    )
    assert result["status"] == "INTAKE_RECEIVED"
    assert result["live_messaging_performed"] is False
    assert result["billing_authorized"] is False
    saved = store.get_request(authorized_scope="scope-a", request_id="req00001a")
    assert saved["status"] == "INTAKE_RECEIVED"
    assert saved["request"]["offer_id"] == "growth_website_audit_49"


def test_duplicate_intake_suppressed(store):
    store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=REQUEST,
        now=NOW,
    )
    dup = store.record_intake(
        authorized_scope="scope-a",
        owner_authenticated=True,
        request=REQUEST,
        now=NOW,
    )
    assert dup["status"] == "DUPLICATE_SUPPRESSED"