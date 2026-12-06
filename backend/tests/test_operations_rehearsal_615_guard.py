"""Offline compatibility checks for the synthetic rehearsal entrypoint.

No app import, network, Stripe calls, database connections, or secrets.
Exercise the actual fulfillment function with isolated fake collaborators.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID
import pytest

SOURCE = Path(__file__).resolve().parents[1] / "operations_starter_delivery_rehearsal.py"

class RehearsalHTTPError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail

def fixture(status="AWAITING_REVIEW", revoked=False, payment_active=True):
    tree = ast.parse(SOURCE.read_text())
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "fulfill")
    func.decorator_list = []
    tree = ast.fix_missing_locations(ast.Module(body=[func], type_ignores=[]))
    db = Mock()
    db.get.return_value = SimpleNamespace(work_email="synthetic@example.invalid", stripe_checkout_session_id="cs_test_fixture")
    db.execute.return_value.first.return_value = SimpleNamespace(revoked_at="revoked") if revoked else None
    jobs = Mock()
    delivery = Mock()
    auth = Mock()
    def require_paid(*args, **kwargs):
        if not payment_active:
            raise RehearsalHTTPError(409, "Payment no longer active")
        auth(*args, **kwargs)
    def submit(*args, **kwargs):
        kwargs["authorize"]()
        return {"job_id": "a"*32, "status": status, "output_sha256": "b"*64}
    jobs.submit_review_job.side_effect = submit
    namespace = dict(UUID=UUID, Session=object, Depends=lambda _: None, get_db=None,
        MarketingWebsiteLead=object, HTTPException=RehearsalHTTPError,
        OWNER_ORG="test-org", OWNER_ID="test-owner", TASK="test-task",
        CSV=b"Name,Status\nSynthetic,Active\n", CUSTOMER="/test",
        bind_paid_starter=Mock(), require_paid_starter=require_paid,
        _test_user=lambda *args: SimpleNamespace(id=args[1], organization_id=args[3]),
        jobs=jobs, delivery=delivery, sa=Mock(), JSONResponse=lambda data, **kw: data,
        create_access_token=lambda payload: "synthetic-token", secrets=Mock())
    exec(compile(tree, str(SOURCE), "exec"), namespace)
    return namespace["fulfill"], db, jobs, delivery, auth

def test_paid_task_checks_entitlement_before_review_and_delivery():
    fulfill, db, jobs, delivery, auth = fixture()
    result = fulfill(UUID(int=1), db)
    assert result["download"].endswith("a"*32)
    assert auth.call_count == 3
    assert db.expire_all.call_count == 3
    jobs.review_job.assert_called_once()
    delivery.issue_grant.assert_called_once()
    assert "retry_synthetic_failure" not in jobs.submit_review_job.call_args.kwargs

@pytest.mark.parametrize("status", ["FAILED", "PROCESSING", "REJECTED"])
def test_nonready_job_fails_closed(status):
    fulfill, db, jobs, delivery, auth = fixture(status=status)
    with pytest.raises(RehearsalHTTPError) as exc:
        fulfill(UUID(int=1), db)
    assert exc.value.status_code == 409
    jobs.review_job.assert_not_called()
    delivery.issue_grant.assert_not_called()

def test_revoked_delivery_cannot_be_reissued():
    fulfill, db, jobs, delivery, auth = fixture(status="APPROVED_FOR_DOWNLOAD", revoked=True)
    with pytest.raises(RehearsalHTTPError, match="revoked"):
        fulfill(UUID(int=1), db)
    delivery.issue_grant.assert_not_called()

def test_revoked_payment_blocks_processing_and_delivery():
    fulfill, db, jobs, delivery, auth = fixture(payment_active=False)
    with pytest.raises(RehearsalHTTPError, match="Payment no longer active"):
        fulfill(UUID(int=1), db)
    jobs.review_job.assert_not_called()
    delivery.issue_grant.assert_not_called()
