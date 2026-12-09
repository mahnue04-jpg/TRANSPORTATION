from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.nova.work_revenue.eligibility_guard import target_blocker
from app.core.nova.work_revenue import service, submission

@pytest.mark.parametrize("fields", [
    {"opportunity_title": "Assistant Chief Commission Veterinarian"},
    {"archived": True},
    {"status": "NOT_QUALIFIED"},
    {"status": "CLOSED"},
    {"application_deadline": datetime.now(timezone.utc) - timedelta(days=1)},
])
def test_saved_target_blocked_in_preparation_and_submission(fields):
    target = SimpleNamespace(**fields)
    assert target_blocker(target)
    with pytest.raises(service.NovaWorkError):
        service._require_application_target(target)
    with pytest.raises(service.NovaWorkError):
        submission._require_active_submission_target(target)


def test_expired_approval_blocks_send():
    with pytest.raises(service.NovaWorkError, match="expired"):
        submission._require_current_approval(SimpleNamespace(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))


def test_ordinary_software_target_and_current_approval_still_allowed():
    service._require_application_target(SimpleNamespace(opportunity_title="Database software development", status="QUALIFIED",
        application_deadline=datetime.now(timezone.utc) + timedelta(days=1)))
    submission._require_current_approval(SimpleNamespace(expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
