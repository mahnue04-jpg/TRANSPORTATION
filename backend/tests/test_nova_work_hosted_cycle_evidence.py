import json

from app.core.nova.v3.hosted_cycle_evidence import (
    EVIDENCE_TYPE,
    build_hosted_acceptance_evidence,
    emit_hosted_acceptance_evidence,
    sanitize_failure_reason,
)
from scripts.nova_work_hosted_staging_acceptance import extract_evidence_lines, validate_evidence


def test_sanitize_strips_secrets():
    raw = "Authorization: Bearer abc.def SAM_GOV_API_KEY=supersecret postgresql://u:p@host/db"
    cleaned = sanitize_failure_reason(raw)
    assert cleaned is not None
    assert "supersecret" not in cleaned
    assert "Bearer abc" not in cleaned
    assert "postgresql://" not in cleaned


def test_build_and_emit_includes_required_fields(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "deadbeefcafebabe")
    monkeypatch.setenv("NOVA_V3_EXTERNAL_SUBMISSION_ENABLED", "false")
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    monkeypatch.setenv(
        "NOVA_WORK_REVENUE_EVIDENCE_URL",
        "https://nova-central-intelligence-staging.onrender.com/api/nova/work/enterprise/work-revenue-evidence",
    )
    evidence = build_hosted_acceptance_evidence(
        cycle_result={
            "status": "STAGING_CYCLE_COMPLETED",
            "period": "2026-12-11T14Z",
            "selected_count": 2,
            "ready_for_owner_review_count": 0,
            "live_search_status": "partial",
            "provider_result_counts": {"sam_gov": 1, "remotive": 3},
            "providers_queried": ["sam_gov", "remotive"],
            "providers_succeeded": ["sam_gov", "remotive"],
            "providers_failed": [],
            "provider_errors": [],
            "rejection_counts": {"duplicate": 1, "below_relevance_threshold": 4},
            "qualification_counts": {"QUALIFIED": 0, "NEEDS_OWNER_REVIEW": 2},
            "persistent_results": [
                {"persisted": True, "created": True, "provider_id": "sam_gov"},
                {"persisted": True, "created": False, "provider_id": "remotive"},
            ],
            "external_submission": False,
        },
        readback={
            "database_identity_verified": True,
            "owner_verified": True,
            "period": "2026-12-11T14Z",
            "period_marker_count": 1,
            "period_marker_status": "PREPARED",
            "stored_live_opportunities": 8,
            "duplicate_fingerprint_groups": 0,
            "missing_fingerprints": 0,
            "application_records": 1,
            "submitted_application_records": 0,
            "payment_event_records": 0,
            "dashboard_connected": False,
        },
        config={
            "NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "nova_work_staging_602",
        },
    )
    assert evidence["evidence_type"] == EVIDENCE_TYPE
    assert evidence["deployed_git_commit"] == "deadbeefcafebabe"
    assert evidence["scheduler_execution_period"] == "2026-12-11T14Z"
    assert evidence["federal_discovery"]["http_status"] == 200
    assert evidence["federal_discovery"]["result_count"] == 1
    assert evidence["duplicate_prevention"]["in_cycle_duplicate_rejections"] == 1
    assert evidence["historical_opportunity_requalification"]["reused_or_requalified_count"] == 1
    assert evidence["external_submission"]["enabled"] is False
    conn = evidence["enterprise_connection_status"]
    assert conn["evidence_destination_resolved"] is True
    assert conn["enterprise_api_base_configured"] is True  # destination resolved
    assert conn["nova_enterprise_api_base_configured"] is False
    assert conn["nova_work_revenue_evidence_url_configured"] is True
    assert conn["live_dashboard_session_verified"] is False
    assert conn["dashboard_connected_flag"] is False
    assert conn["connection_state"] == "unverified"
    line = emit_hosted_acceptance_evidence(evidence)
    parsed = json.loads(line)
    assert parsed["evidence_type"] == EVIDENCE_TYPE
    assert "deadbeefcafebabe" in line


def test_federal_auth_failure_is_sanitized():
    evidence = build_hosted_acceptance_evidence(
        cycle_result={
            "status": "STAGING_CYCLE_COMPLETED",
            "period": "2026-12-11T16Z",
            "provider_result_counts": {"remotive": 2},
            "providers_queried": ["sam_gov", "remotive"],
            "provider_errors": [
                {
                    "provider_id": "sam_gov",
                    "http_status": 401,
                    "error": "SamGovUnavailable: provider unavailable: SAM.gov API key rejected or expired key=abcd",
                }
            ],
            "rejection_counts": {},
            "qualification_counts": {},
            "persistent_results": [],
            "external_submission": False,
        },
        readback={"database_identity_verified": True, "period": "2026-12-11T16Z"},
        config={"NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "nova_work_staging_602"},
    )
    federal = evidence["federal_discovery"]
    assert federal["http_status"] == 401
    assert federal["failure_class"] == "AUTH_REJECTED"
    assert federal["sanitized_failure_reason"]
    assert "abcd" not in (federal["sanitized_failure_reason"] or "")


def test_log_harness_accepts_two_independent_periods():
    a = build_hosted_acceptance_evidence(
        cycle_result={
            "status": "STAGING_CYCLE_COMPLETED",
            "period": "2026-12-11T14Z",
            "provider_result_counts": {"sam_gov": 0},
            "providers_queried": ["sam_gov"],
            "provider_errors": [{"provider_id": "sam_gov", "error": "SAM_GOV_API_KEY missing"}],
            "rejection_counts": {},
            "qualification_counts": {},
            "persistent_results": [],
            "external_submission": False,
        },
        readback={
            "database_identity_verified": True,
            "owner_verified": True,
            "period": "2026-12-11T14Z",
            "period_marker_count": 1,
            "period_marker_status": "PREPARED",
            "stored_live_opportunities": 1,
            "duplicate_fingerprint_groups": 0,
            "missing_fingerprints": 0,
            "application_records": 0,
            "submitted_application_records": 0,
            "payment_event_records": 0,
            "dashboard_connected": False,
        },
        config={"NOVA_WORK_AUTOPILOT_APPROVED_DATABASE": "nova_work_staging_602"},
    )
    b = dict(a)
    b["scheduler_execution_period"] = "2026-12-11T16Z"
    log = emit_hosted_acceptance_evidence(a) + "\nnoise\n" + emit_hosted_acceptance_evidence(b) + "\n"
    rows = extract_evidence_lines(log)
    assert len(rows) == 2
    report = validate_evidence(rows)
    assert report["independent_periods_observed"] == 2
    assert report["external_submission_disabled"] is True
    assert not report["schema_issues"]
