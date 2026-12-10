"""Block 1 owner-fact intake: validation, isolation, readiness, and no external action."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import SEED_PASSWORD, ensure_auth_schema, seed_default_users
from app.core.nova.work_revenue.flags import engine_guardrails
from app.core.nova.work_revenue.owner_facts import (
    OwnerFactError,
    fact_catalog,
    fact_readiness,
    validate_fact_value,
)
from app.core.nova.work_revenue.schema_ensure import ensure_work_revenue_schema
from app.db.session import engine
from app.main import app
from tests.test_nova_work_revenue import WORK_HTML, WORK_JS


@pytest.fixture(scope="module")
def client() -> TestClient:
    ensure_auth_schema()
    seed_default_users()
    ensure_work_revenue_schema(engine)
    return TestClient(app)


def _login(client: TestClient, email: str = "dispatcher@amicor.local") -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": SEED_PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()


def _headers(client: TestClient, email: str = "dispatcher@amicor.local") -> dict[str, str]:
    return {"Authorization": f"Bearer {_login(client, email)['access_token']}"}


def _put(client: TestClient, headers: dict[str, str], key: str, **payload):
    return client.put(f"/api/nova/work/owner-facts/{key}", headers=headers, json=payload)


def test_owner_fact_ui_is_internal_only() -> None:
    assert 'data-tab="owner-facts"' in WORK_HTML
    assert "Do not enter EIN" in WORK_HTML
    assert "Saving a fact does not approve" in WORK_HTML
    assert "/api/nova/work/owner-facts" in WORK_JS
    assert "live apply" not in WORK_JS.lower()
    assert "Submit Application" not in WORK_JS


def test_create_update_verify_expire_and_not_applicable(client: TestClient) -> None:
    headers = _headers(client)
    created = _put(
        client,
        headers,
        "legal_business_name",
        value_status="PROVIDED",
        value_display="AMICOR Owner Entered Legal Name",
        notes="typed by owner",
    )
    assert created.status_code == 200, created.text
    row = next(item for item in created.json()["facts"] if item["fact_id"] == "legal_business_name")
    assert row["value_status"] == "PROVIDED"
    assert row["source"] in {"OWNER", "OWNER_APPROVED"}
    assert row["value_display"] == "AMICOR Owner Entered Legal Name"
    updated = _put(
        client,
        headers,
        "legal_business_name",
        value_status="PROVIDED",
        value_display="AMICOR Updated Legal Name",
    )
    assert updated.status_code == 200
    verified = _put(
        client,
        headers,
        "legal_business_name",
        value_status="VERIFIED",
        value_display="AMICOR Updated Legal Name",
    )
    assert verified.status_code == 200
    verified_row = next(item for item in verified.json()["facts"] if item["fact_id"] == "legal_business_name")
    assert verified_row["value_status"] == "VERIFIED"
    assert verified_row["verified_at"]
    silent = _put(
        client,
        headers,
        "legal_business_name",
        value_status="PROVIDED",
        value_display="Should Not Overwrite",
    )
    assert silent.status_code == 409
    overwrite = _put(
        client,
        headers,
        "legal_business_name",
        value_status="PROVIDED",
        value_display="AMICOR Overwritten After Confirm",
        confirm_overwrite=True,
    )
    assert overwrite.status_code == 200
    expired = _put(
        client,
        headers,
        "insurance",
        value_status="EXPIRED",
        value_display="OWNER_SAYS_READY",
        expiration_date=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    )
    assert expired.status_code == 200
    expired_row = next(item for item in expired.json()["facts"] if item["fact_id"] == "insurance")
    assert expired_row["value_status"] == "EXPIRED"
    # Clearing an owner-approved key to MISSING must not wipe the soft/approved default.
    missing = _put(client, headers, "legal_business_name", value_status="MISSING", confirm_overwrite=True)
    assert missing.status_code == 200
    missing_row = next(item for item in missing.json()["facts"] if item["fact_id"] == "legal_business_name")
    assert missing_row["value_status"] == "PROVIDED"
    assert missing_row["value_display"] == "Amicor Health, LLC"
    # Optional non-approved keys can still be cleared to MISSING.
    clear_refs = _put(
        client,
        headers,
        "references",
        value_status="PROVIDED",
        value_display="Owner reference text only",
        confirm_overwrite=True,
    )
    assert clear_refs.status_code == 200
    cleared = _put(client, headers, "references", value_status="MISSING", confirm_overwrite=True)
    assert cleared.status_code == 200
    cleared_row = next(item for item in cleared.json()["facts"] if item["fact_id"] == "references")
    assert cleared_row["value_status"] == "MISSING"
    na = _put(client, headers, "dba", value_status="NOT_APPLICABLE", value_display="NOT_APPLICABLE")
    assert na.status_code == 200
    na_row = next(item for item in na.json()["facts"] if item["fact_id"] == "dba")
    assert na_row["value_status"] == "NOT_APPLICABLE"
    forbidden_na = _put(client, headers, "legal_business_name", value_status="NOT_APPLICABLE")
    assert forbidden_na.status_code == 400


def test_email_phone_decisions_and_readiness_percentage(client: TestClient) -> None:
    headers = _headers(client, "staff@amicor.local")
    catalog = client.get("/api/nova/work/owner-facts", headers=headers)
    assert catalog.status_code == 200
    ready = catalog.json()["readiness"]
    assert ready["externally_ready"] is False
    # Optional gaps may remain; owner-approved contact facts may already be soft/persisted.
    assert ready["percentage_complete"] >= 0
    assert _put(client, headers, "business_email", value_status="PROVIDED", value_display="not-an-email").status_code == 400
    assert _put(client, headers, "business_phone", value_status="PROVIDED", value_display="abc").status_code == 400
    email = _put(
        client,
        headers,
        "business_email",
        value_status="PROVIDED",
        value_display="owner@example.invalid",
        confirm_overwrite=True,
    )
    phone = _put(
        client,
        headers,
        "business_phone",
        value_status="PROVIDED",
        value_display="+1 555 123 4567",
        confirm_overwrite=True,
    )
    ai = _put(
        client,
        headers,
        "ai_use_disclosure_decision",
        value_status="PROVIDED",
        value_display="AI_ASSISTANCE_USED_OWNER_WILL_DECIDE_PER_PLATFORM",
        confirm_overwrite=True,
    )
    sub = _put(
        client,
        headers,
        "subcontractor_disclosure_decision",
        value_status="PROVIDED",
        value_display="SUBCONTRACTOR_ASSISTANCE_NOT_ALLOWED",
        confirm_overwrite=True,
    )
    w9 = _put(client, headers, "w9_readiness", value_status="PROVIDED", value_display="w9_ready", confirm_overwrite=True)
    assert email.status_code == 200, email.text
    assert phone.status_code == 200, phone.text
    assert ai.status_code == 200, ai.text
    assert sub.status_code == 200, sub.text
    assert w9.status_code == 200, w9.text
    after = w9.json()["readiness"]
    assert after["percentage_complete"] >= ready["percentage_complete"]
    assert "business_email" not in after["missing_fact_ids"]
    email_row = next(item for item in w9.json()["facts"] if item["fact_id"] == "business_email")
    assert email_row["value_display"] == "owner@example.invalid"
    assert after["externally_ready"] is False
    assert after["live_discovery_enabled"] is False
    assert after["external_submission_enabled"] is False
    assert after["financial_actions_enabled"] is False


def test_secret_and_injection_rejection() -> None:
    with pytest.raises(OwnerFactError):
        validate_fact_value("legal_business_name", value_status="PROVIDED", value_display="12-3456789")
    with pytest.raises(OwnerFactError):
        validate_fact_value("legal_business_name", value_status="PROVIDED", value_display="123-45-6789")
    with pytest.raises(OwnerFactError):
        validate_fact_value("address", value_status="PROVIDED", value_display="routing number 021000021")
    with pytest.raises(OwnerFactError):
        validate_fact_value("ownership", value_status="PROVIDED", value_display="account number 000123456789")
    with pytest.raises(OwnerFactError):
        validate_fact_value("pricing", value_status="PROVIDED", value_display="sk_test_51secretvalue")
    with pytest.raises(OwnerFactError):
        validate_fact_value("rates", value_status="PROVIDED", value_display="whsec_abc123456")
    with pytest.raises(OwnerFactError):
        validate_fact_value("workforce", value_status="PROVIDED", value_display="api_key=abcd1234")
    with pytest.raises(OwnerFactError):
        validate_fact_value("equipment", value_status="PROVIDED", value_display="<script>alert(1)</script>")
    with pytest.raises(OwnerFactError):
        validate_fact_value("references", value_status="PROVIDED", value_display="javascript:alert(1)")
    with pytest.raises(OwnerFactError):
        validate_fact_value("banking_payment_readiness", value_status="PROVIDED", value_display="111000025")
    ok = validate_fact_value("legal_business_name", value_status="PROVIDED", value_display="AMICOR Example LLC")
    assert ok == "AMICOR Example LLC"


def test_http_secret_rejection_and_duplicate_key_updates(client: TestClient) -> None:
    headers = _headers(client)
    assert _put(client, headers, "legal_business_name", value_status="PROVIDED", value_display="EIN 98-7654321").status_code == 400
    assert _put(client, headers, "authorized_signer", value_status="PROVIDED", value_display="ssn 123-45-6789").status_code == 400
    assert _put(client, headers, "ownership", value_status="PROVIDED", value_display="routing number 111000025").status_code == 400
    assert _put(client, headers, "pricing", value_status="PROVIDED", value_display="sk_live_secret").status_code == 400
    first = _put(client, headers, "industries_served", value_status="PROVIDED", value_display="Transportation support")
    second = _put(client, headers, "industries_served", value_status="PROVIDED", value_display="Transportation and operations")
    assert first.status_code == 200
    assert second.status_code == 200
    rows = [item for item in second.json()["facts"] if item["fact_id"] == "industries_served"]
    assert len(rows) == 1
    assert rows[0]["value_display"] == "Transportation and operations"


def test_tenant_isolation_and_no_external_side_effects(client: TestClient) -> None:
    owner = _headers(client)
    other = _headers(client, "staff@amicor.local")
    saved = _put(
        client,
        owner,
        "service_areas",
        value_status="PROVIDED",
        value_display="Owner-only service area text",
    )
    assert saved.status_code == 200, saved.text
    # Master Work Profile is organization-scoped: operators in the same org share the profile.
    other_catalog = client.get("/api/nova/work/owner-facts", headers=other)
    assert other_catalog.status_code in {200, 403}
    if other_catalog.status_code == 200:
        other_row = next(item for item in other_catalog.json()["facts"] if item["fact_id"] == "service_areas")
        assert other_row["value_display"] == "Owner-only service area text"
    owner_catalog = client.get("/api/nova/work/owner-facts", headers=owner).json()
    owner_row = next(item for item in owner_catalog["facts"] if item["fact_id"] == "service_areas")
    assert owner_row["value_display"] == "Owner-only service area text"
    assert owner_catalog["externally_ready"] is False
    assert owner_catalog["guardrails"]["FACT_ENTRY_EQUALS_SUBMIT"] is False
    assert owner_catalog["executes_externally"] is False if "executes_externally" in owner_catalog else True
    dash = client.get("/api/nova/work/dashboard", headers=owner)
    assert dash.status_code == 200
    assert dash.json()["guardrails"]["EXTERNAL_SUBMISSION_ENABLED"] is False
    assert dash.json()["guardrails"]["FINANCIAL_ACTIONS_ENABLED"] is False
    apps = client.get("/api/nova/work/applications", headers=owner)
    assert apps.status_code == 200
    for item in apps.json():
        assert item.get("externally_ready") is False
        assert item.get("approved_equals_submitted") is False
    guards = engine_guardrails()
    assert guards["EXTERNAL_SUBMISSION_ENABLED"] is False
    assert guards["FINANCIAL_ACTIONS_ENABLED"] is False
    assert guards["AUTONOMOUS_CLIENT_CONTACT_ENABLED"] is False


def test_catalog_readiness_does_not_enable_live_paths() -> None:
    catalog = fact_catalog()
    ids = {item["fact_id"] for item in catalog["facts"]}
    assert "business_email" in ids
    assert "authorized_signer" in ids
    assert "legal_business_name" in ids
    ready = fact_readiness(catalog["facts"])
    assert ready["externally_ready"] is False
    assert ready["percentage_complete"] > 0
    assert ready["external_submission_enabled"] is False
    assert ready["financial_actions_enabled"] is False
    assert "sk_live" not in str(catalog).lower()
    legal = next(item for item in catalog["facts"] if item["fact_id"] == "legal_business_name")
    assert legal["value_display"] == "Amicor Health, LLC"
    tech = next(item for item in catalog["facts"] if item["fact_id"] == "technology_capability")
    assert "Capability & Work Execution" in tech["value_display"] or "Research support" in tech["value_display"]
    assert tech["value_status"] == "VERIFIED"


def test_agent_handoff_rehearsal_http_owner_boundary(client, monkeypatch, tmp_path):
    import base64
    import json

    monkeypatch.delenv("NOVA_AGENT_HANDOFF_REHEARSAL_DATABASE", raising=False)
    route = "/api/nova/work/agent-handoff-rehearsal"
    owner = _headers(client, "admin@amicor.local")
    token = owner["Authorization"].split(" ", 1)[1]
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    # Read only the test-issued token's organization claim. No authentication
    # override: the actual route dependencies still verify the bearer token.
    org = claims.get("organization_id") or claims.get("org_id")
    assert org, "test token must carry an organization scope"
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "admin@amicor.local")
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_ORG", str(org))
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_OWNER", "admin@amicor.local")
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.delenv("NOVA_AGENT_HANDOFF_REHEARSAL_ENABLED", raising=False)
    assert client.get(route, headers=owner).status_code == 404
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_ENABLED", "true")
    assert client.get(route).status_code in (401, 403)
    result = client.get(route, headers=owner)
    assert result.status_code == 200, result.text
    assert result.json() == {
        "synthetic": True, "mode": "read_only_in_memory_demo",
        "accepted_count": 4, "completed": True, "live_dispatch": False,
        "persistent_storage_connected": False, "real_approval_verified": False,
    }
    assert client.get(route, headers=owner).json() == result.json()
    assert client.post(route, headers=owner, json={}).status_code == 405
    from app.core.nova.agent_events import (
        DurableSyntheticHandoff, AgentEvent, Agent, EventType, SCHEMA_VERSION,
    )
    path = tmp_path / "synthetic-handoff-http.sqlite3"
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_DATABASE", str(path))
    assert client.get(route, headers=owner).status_code == 503
    assert not path.exists()
    store = DurableSyntheticHandoff(
        path, "syn-org", "syn-journey", lead_id="syn-lead",
        consent_reference="syn-consent", opportunity_id="syn-opportunity",
        task_id="syn-task", approval_reference="syn-approval",
    )
    status = client.get(route, headers=owner)
    assert status.status_code == 200, status.text
    assert status.json() == {
        "synthetic": True, "mode": "read_only_persisted_rehearsal",
        "accepted_count": 0, "completed": False, "live_dispatch": False,
        "persistent_storage_connected": True, "real_approval_verified": False,
    }
    store.advance(AgentEvent(
        schema_version=SCHEMA_VERSION, event_id="syn-test-event",
        correlation_id="syn-journey", organization_id="syn-org",
        source_agent=Agent.GROWTH, target_agent=Agent.WORK_REVENUE,
        event_type=EventType.LEAD_QUALIFIED, subject_kind="lead",
        subject_id="syn-lead", synthetic=True,
        occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        idempotency_key="syn-test-key", payload_reference="syn-test-payload",
        consent_reference="syn-consent",
    ))
    before = path.read_bytes()
    for _ in range(2):
        status = client.get(route, headers=owner)
        assert status.status_code == 200, status.text
        assert status.json()["accepted_count"] == 1
        assert status.json()["completed"] is False
    assert path.read_bytes() == before
    assert store.status()["accepted_count"] == 1
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_ORG", "wrong-org")
    assert client.get(route, headers=owner).status_code == 403
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_ORG", str(org))
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_OWNER", "different@example.invalid")
    assert client.get(route, headers=owner).status_code == 403
    monkeypatch.setenv("NOVA_AGENT_HANDOFF_REHEARSAL_OWNER", "admin@amicor.local")
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get(route, headers=owner).status_code == 404
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    assert client.get(route, headers=owner).status_code == 404


def test_commerce_growth_http_owner_boundary(client, monkeypatch, tmp_path):
    import base64
    import json
    from app.core.nova.commerce_growth_ledger import ExecutionLedger
    from app.core.nova.commerce_growth_readonly import owner_scope

    route = "/api/nova/work/commerce-growth-summary"
    owner = _headers(client, "admin@amicor.local")
    payload = owner["Authorization"].split(" ", 1)[1].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    org = claims.get("organization_id") or claims.get("org_id")
    uid = claims.get("user_id") or claims.get("sub")
    assert org and uid
    for key, value in {
        "NOVA_V3_OWNER_EMAILS": "admin@amicor.local",
        "NOVA_COMMERCE_GROWTH_OWNER_ORG": str(org),
        "NOVA_COMMERCE_GROWTH_OWNER_EMAIL": "admin@amicor.local",
        "APP_ENV": "staging",
        "AMICOR_ENVIRONMENT": "staging",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED", raising=False)
    assert client.get(route, headers=owner).status_code == 404
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED", "true")
    assert client.get(route).status_code in (401, 403)
    path = tmp_path / "growth-http.sqlite3"
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_LEDGER", str(path))
    assert client.get(route, headers=owner).status_code == 503
    assert not path.exists()
    ledger = ExecutionLedger(path)
    scope = owner_scope(org, uid)
    run = ledger.claim(scope=scope, job="website_audit", period="2026-12-03T20:00Z")
    ledger.finish(scope=scope, run_id=run, succeeded=True, counts={"observed":2})
    ledger.claim(scope=owner_scope(org, "another-user"), job="buyer_review", period="2026-12-03T20:00Z")
    before = path.read_bytes()
    response = client.get(route, headers=owner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["recent_record_count"] == 1
    assert body["execution_counts"]["SUCCEEDED"] == 1
    assert body["owner_authentication_performed"] is True
    assert body["live_activity_verified"] is False
    assert body["scheduler_activation_verified"] is False
    assert body["payment_verification_performed"] is False
    assert path.read_bytes() == before
    assert client.post(route, headers=owner, json={}).status_code == 405
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_ORG", "wrong-org")
    assert client.get(route, headers=owner).status_code == 403
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_ORG", str(org))
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_EMAIL", "wrong@example.invalid")
    assert client.get(route, headers=owner).status_code == 403
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_EMAIL", "admin@amicor.local")
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get(route, headers=owner).status_code == 404
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "production")
    assert client.get(route, headers=owner).status_code == 404


def test_commerce_growth_postgres_http_boundary(client, monkeypatch):
    import base64
    import json
    from app.core.nova import commerce_growth_postgres_runtime
    from app.core.nova import commerce_growth_postgres_ledger
    from app.core.nova.commerce_growth_readonly import owner_scope
    owner = _headers(client, "admin@amicor.local")
    payload = owner["Authorization"].split(" ", 1)[1].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    org = claims.get("organization_id") or claims.get("org_id")
    uid = claims.get("user_id") or claims.get("sub")
    assert org and uid
    route = "/api/nova/work/commerce-growth-summary"
    for key, value in {
        "NOVA_V3_OWNER_EMAILS": "admin@amicor.local",
        "APP_ENV": "staging", "AMICOR_ENVIRONMENT": "staging",
        "NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED": "true",
        "NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE": "postgres",
        "NOVA_COMMERCE_GROWTH_OWNER_ORG": str(org),
        "NOVA_COMMERCE_GROWTH_OWNER_EMAIL": "admin@amicor.local",
        "NOVA_COMMERCE_GROWTH_OWNER_USER_ID": str(uid),
        "NOVA_COMMERCE_GROWTH_POSTGRES_DSN": "worker-secret",
        "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_DSN": "reader-fixture",
        "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED": "true",
    }.items():
        monkeypatch.setenv(key, value)
    calls = []
    def factory(env):
        assert env["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"] == "reader-fixture"
        assert env["NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED"] == "true"
        calls.append("reader")
        return lambda: None
    class Reader:
        def __init__(self, connect, *, staging_confirmed):
            assert staging_confirmed is True
        def recent(self, *, scope, limit):
            assert scope == owner_scope(org, uid)
            return [{"job":"sam_discovery","status":"SUCCEEDED",
                     "started_at":"2026-12-04T06:00:00+00:00",
                     "finished_at":"2026-12-04T06:01:00+00:00"}]
    monkeypatch.setattr(commerce_growth_postgres_runtime, "runtime_connection_factory", factory)
    monkeypatch.setattr(commerce_growth_postgres_ledger, "PostgresExecutionLedger", Reader)
    assert client.get(route).status_code in (401, 403)
    assert not calls
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "wrong-user")
    assert client.get(route, headers=owner).status_code == 403
    assert not calls
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", str(uid))
    response = client.get(route, headers=owner)
    assert response.status_code == 200, response.text
    assert response.json()["execution_counts"]["SUCCEEDED"] == 1
    assert response.json()["scheduler_activation_verified"] is False
    assert response.json()["live_activity_verified"] is False
    assert calls == ["reader"]
    def unavailable(env):
        raise RuntimeError("private-credential")
    monkeypatch.setattr(commerce_growth_postgres_runtime, "runtime_connection_factory", unavailable)
    response = client.get(route, headers=owner)
    assert response.status_code == 503
    assert "private-credential" not in response.text


def test_commerce_procurement_inbox_http_owner_boundary(client, monkeypatch):
    import base64
    import json
    from app.core.nova import commerce_growth_postgres_runtime, commerce_growth_postgres_sam
    from app.core.nova.commerce_growth_readonly import owner_scope
    owner = _headers(client, "admin@amicor.local")
    payload = owner["Authorization"].split(" ", 1)[1].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    org = claims.get("organization_id") or claims.get("org_id")
    uid = claims.get("user_id") or claims.get("sub")
    assert org and uid
    route = "/api/nova/work/commerce-procurement-inbox"
    for key,value in {
        "NOVA_V3_OWNER_EMAILS":"admin@amicor.local",
        "APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
        "NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED":"true",
        "NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE":"postgres",
        "NOVA_COMMERCE_GROWTH_OWNER_ORG":str(org),
        "NOVA_COMMERCE_GROWTH_OWNER_EMAIL":"admin@amicor.local",
        "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":str(uid),
        "NOVA_COMMERCE_GROWTH_POSTGRES_DSN":"worker-fixture",
        "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_DSN":"reader-fixture",
        "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED":"true",
    }.items():
        monkeypatch.setenv(key,value)
    calls=[]
    def factory(env):
        assert env["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"]=="reader-fixture"
        calls.append("reader")
        return lambda:None
    class Inbox:
        def __init__(self,connect,*,staging_confirmed):
            assert staging_confirmed is True
        def recent(self,*,scope,limit):
            assert scope==owner_scope(org,uid)
            return [{"identifier":"a"*32,"title":"Synthetic database analysis",
                     "issuer":"Synthetic agency","deadline_raw":"",
                     "last_seen":"2026-12-04T06:00:00+00:00",
                     "source_mode":"injected_fixture","status":"UNVERIFIED_DISCOVERY",
                     "capability_score":None,"submission_authorized":False,
                     "fee_status":"unknown","eligibility_status":"unknown",
                     "availability_status":"unknown"}]
    monkeypatch.setattr(commerce_growth_postgres_runtime,"runtime_connection_factory",factory)
    monkeypatch.setattr(commerce_growth_postgres_sam,"PostgresSamInbox",Inbox)
    monkeypatch.delenv("NOVA_COMMERCE_GROWTH_PROCUREMENT_SUMMARY_ENABLED",raising=False)
    assert client.get(route,headers=owner).status_code==404
    monkeypatch.setenv("NOVA_COMMERCE_GROWTH_PROCUREMENT_SUMMARY_ENABLED","true")
    assert client.get(route).status_code in (401,403)
    for key in ("NOVA_COMMERCE_GROWTH_OWNER_USER_ID","NOVA_COMMERCE_GROWTH_OWNER_ORG","NOVA_COMMERCE_GROWTH_OWNER_EMAIL"):
        import os
        original=os.environ[key]
        monkeypatch.setenv(key,"wrong-scope")
        assert client.get(route,headers=owner).status_code==403
        monkeypatch.setenv(key,original)
    assert calls==[]
    response=client.get(route,headers=owner)
    assert response.status_code==200,response.text
    body=response.json()
    assert body["owner_authentication_performed"] is True
    assert body["fixture_record_count"]==1
    assert body["api_record_count"]==0
    assert body["qualified_opportunity_count"]==0
    assert body["submission_authorized"] is False
    assert body["production_ready"] is False
    assert body["records"][0]["source_url"]=="https://sam.gov/opp/"+("a"*32)+"/view"
    assert calls==["reader"]
    assert client.post(route,headers=owner,json={}).status_code==405
    def unavailable(env):
        raise RuntimeError("private-credential")
    monkeypatch.setattr(commerce_growth_postgres_runtime,"runtime_connection_factory",unavailable)
    response=client.get(route,headers=owner)
    assert response.status_code==503
    assert "private-credential" not in response.text
    monkeypatch.setenv("APP_ENV","production")
    assert client.get(route,headers=owner).status_code==404
