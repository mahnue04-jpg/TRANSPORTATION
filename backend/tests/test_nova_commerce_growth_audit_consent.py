from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_audit_consent import (
    GrowthAuditConsentStore,
    GrowthAuditConsentSubmission,
    consent_gate_for_processing,
)

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org/"


@pytest.fixture
def store(tmp_path):
    return GrowthAuditConsentStore(tmp_path / "consent.sqlite3")


def test_consent_gate_fail_closed_without_record(store):
    with pytest.raises(ValueError):
        consent_gate_for_processing(
            consent_store=store,
            authorized_scope="scope-a",
            request_id="req00001a",
            site_url=SITE,
            now=NOW,
        )


def test_consent_record_and_verify(store):
    store.record_consent(
        authorized_scope="scope-a",
        owner_authenticated=True,
        submission=GrowthAuditConsentSubmission(
            request_id="req00001a",
            site_url=SITE,
            consent_version="growth_audit_v1",
            explicit_acknowledgment=True,
            allowlisted_host="example.org",
        ),
        now=NOW,
    )
    gate = consent_gate_for_processing(
        consent_store=store,
        authorized_scope="scope-a",
        request_id="req00001a",
        site_url=SITE,
        now=NOW,
    )
    assert gate["processing_allowed"] is True
    assert gate["consent_recorded"] is True
    assert gate["consent_independently_verified"] is False


def test_consent_rejects_implicit_ack(store):
    with pytest.raises(ValueError):
        store.record_consent(
            authorized_scope="scope-a",
            owner_authenticated=True,
            submission=GrowthAuditConsentSubmission(
                request_id="req00001a",
                site_url=SITE,
                consent_version="growth_audit_v1",
                explicit_acknowledgment=False,
                allowlisted_host="example.org",
            ),
            now=NOW,
        )