"""Dashboard refresh must never fabricate a worker heartbeat."""

from datetime import datetime, timezone

from app.core.nova.work_revenue.scheduler_evidence import scheduler_evidence


class _FakeQuery:
    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def all(self):
        return []


class _FakeDB:
    def query(self, *args, **kwargs):
        return _FakeQuery()


def test_empty_scheduler_evidence_is_no_records_not_heartbeat():
    result = scheduler_evidence(
        _FakeDB(),
        organization_id="org-1",
        owner_user_id="owner-1",
        at=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert result["status"] == "NO_RECORDS"
    assert result["production_verified"] is False
    assert result["scheduled_host_verified"] is False
    assert result["history"] == []
    # Refresh semantics: absence of rows is not a live heartbeat.
    assert "heartbeat" not in result
    assert result.get("worker_heartbeat_fabricated") is not True
