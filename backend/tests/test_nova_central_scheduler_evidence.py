from app.core.nova.central_scheduler_evidence import build_scheduler_evidence


def test_empty_rows_never_invent_heartbeat():
    evidence = build_scheduler_evidence(
        owner_control={"paused": False, "next_run_at": None},
        execution_rows=[],
    )
    assert evidence["last_heartbeat_at"] is None
    assert evidence["heartbeat_source"] == "none"
    assert evidence["worker_activity_verified"] is False
    assert evidence["owner_refresh_is_not_worker_heartbeat"] is True
    assert evidence["dispatch_authorized"] is False


def test_ledger_rows_drive_heartbeat_and_failures():
    evidence = build_scheduler_evidence(
        owner_control={"paused": True, "next_run_at": "2026-12-12T00:00:00+00:00"},
        execution_rows=[{
            "job": "buyer_review",
            "status": "RUNNING",
            "started_at": "2026-12-10T15:00:00+00:00",
            "finished_at": None,
            "summary": None,
        }, {
            "job": "sam_discovery",
            "status": "FAILED",
            "started_at": "2026-12-10T14:00:00+00:00",
            "finished_at": "2026-12-10T14:01:00+00:00",
            "summary": {"observed": 0, "qualified": 0, "held": 0, "errors": 2},
        }],
    )
    assert evidence["paused"] is True
    assert evidence["running"] is True
    assert evidence["last_heartbeat_at"] == "2026-12-10T15:00:00+00:00"
    assert evidence["failure_count"] == 1
    assert evidence["next_run_source"] == "owner_recorded"
    assert evidence["worker_activity_verified"] is True
