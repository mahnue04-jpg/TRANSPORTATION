"""Read-only evidence for the isolated Work & Revenue scheduler.

Runs in a fresh transaction after the discovery session has closed.
No provider calls, credentials, private descriptions or external actions.
"""
from __future__ import annotations

from sqlalchemy import text

EXPECTED_DB = "nova_work_staging_602"
OWNER_ID = "9cf2a583-7b16-4c72-b214-6ab4d9386022"
ORG_ID = "7ed9a152-0f34-4cb9-a5ec-f87e8c2a6021"


def readback(engine, config, period):
    if (engine.dialect.name != "postgresql"
            or engine.url.database != EXPECTED_DB
            or config.get("NOVA_WORK_AUTOPILOT_APPROVED_DATABASE") != EXPECTED_DB
            or config.get("NOVA_WORK_AUTOPILOT_OWNER_USER_ID") != OWNER_ID
            or config.get("NOVA_WORK_AUTOPILOT_OWNER_ORG_ID") != ORG_ID):
        raise RuntimeError("Isolated readback identity mismatch")
    params = {"owner": OWNER_ID, "org": ORG_ID,
              "period": "AUTO_DISCOVERY:" + period}
    scope = "organization_id = :org AND owner_user_id = :owner"
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '5000ms'"))
            if conn.execute(text("SELECT current_database()")).scalar_one() != EXPECTED_DB:
                raise RuntimeError("Actual database identity mismatch")
            owner_count = conn.execute(text(
                "SELECT count(*) FROM platform_users WHERE id = :owner "
                "AND organization_id = :org AND is_active AND is_verified"
            ), params).scalar_one()
            if owner_count != 1:
                raise RuntimeError("Verified owner readback mismatch")
            marker = conn.execute(text(
                "SELECT job_id, status FROM nova_work_scheduler_jobs WHERE "
                + scope + " AND job_kind = 'AUTO_DISCOVERY' AND period_key = :period"
            ), params).mappings().all()
            if len(marker) != 1:
                raise RuntimeError("Expected exactly one discovery period marker")
            total = conn.execute(text(
                "SELECT count(*) FROM nova_work_opportunities WHERE " + scope
                + " AND source_type = 'approved_api'"
            ), params).scalar_one()
            duplicate_groups = conn.execute(text(
                "SELECT count(*) FROM (SELECT fingerprint FROM nova_work_opportunities WHERE "
                + scope + " AND source_type = 'approved_api' AND fingerprint IS NOT NULL "
                "GROUP BY fingerprint HAVING count(*) > 1) AS duplicates"
            ), params).scalar_one()
            missing_fingerprints = conn.execute(text(
                "SELECT count(*) FROM nova_work_opportunities WHERE " + scope
                + " AND source_type = 'approved_api' AND (fingerprint IS NULL OR fingerprint = '')"
            ), params).scalar_one()
            rows = conn.execute(text(
                "SELECT opportunity_id, source, company_name, opportunity_title, "
                "qualification_outcome, status, archived FROM nova_work_opportunities WHERE "
                + scope + " AND source_type = 'approved_api' "
                "ORDER BY discovered_at DESC, opportunity_id LIMIT 8"
            ), params).mappings().all()
            applications = conn.execute(text(
                "SELECT count(*) AS total, count(*) FILTER (WHERE externally_submitted "
                "OR manual_submission_recorded) AS submitted FROM nova_work_applications WHERE "
                + scope
            ), params).mappings().one()
            payments = conn.execute(text(
                "SELECT count(*) FROM nova_work_payment_events WHERE " + scope
            ), params).scalar_one()
            qualification_rows = conn.execute(text(
                "SELECT COALESCE(qualification_outcome, 'UNKNOWN') AS outcome, count(*) AS n "
                "FROM nova_work_opportunities WHERE " + scope
                + " AND source_type = 'approved_api' "
                "GROUP BY 1 ORDER BY 1"
            ), params).mappings().all()
            requalified = conn.execute(text(
                "SELECT count(*) FROM nova_work_opportunities WHERE " + scope
                + " AND source_type = 'approved_api' "
                + "AND updated_at IS NOT NULL AND discovered_at IS NOT NULL "
                + "AND updated_at > discovered_at"
            ), params).scalar_one()
    return {
        "status": "STAGING_PERSISTENCE_READBACK",
        "database_identity_verified": True,
        "owner_verified": True,
        "period": period,
        "period_marker_count": len(marker),
        "period_marker_status": marker[0]["status"],
        "stored_live_opportunities": total,
        "duplicate_fingerprint_groups": duplicate_groups,
        "missing_fingerprints": missing_fingerprints,
        "recent_public_opportunities": [dict(row) for row in rows],
        "application_records": applications["total"],
        "submitted_application_records": applications["submitted"],
        "payment_event_records": payments,
        "qualification_outcome_counts": {
            str(row["outcome"]): int(row["n"]) for row in qualification_rows
        },
        "historical_requalified_updated_count": int(requalified or 0),
        # Owner-dashboard session is not proven by sender DB readback. Leave
        # false unless an authenticated owner GET attestation is supplied later.
        "dashboard_connected": False,
        "live_dashboard_session_verified": False,
        "external_submission_allowed": False,
    }
