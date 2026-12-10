"""Owner ops store: persistence, idempotency, tenant isolation, XSS sanitization."""
from pathlib import Path

import pytest

from app.core.nova.central_owner_ops import OwnerOpsStore, sanitize_text


@pytest.fixture()
def store(tmp_path: Path):
    return OwnerOpsStore(tmp_path / "owner-ops.sqlite")


def test_create_reply_update_and_restart(tmp_path: Path, store: OwnerOpsStore):
    comment = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="voiceledger-personal",
        body="Ship Personal preview notes", idempotency_key="c1",
    )
    reply = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="voiceledger-personal",
        body="Threaded follow-up", idempotency_key="c2", parent_id=comment["id"],
    )
    assert reply["parent_id"] == comment["id"]
    assignment = store.create_assignment(
        organization_id="org-a", owner_user_id="user-a", product_id="nova-operations-agent",
        title="Verify Operations fulfillment", idempotency_key="a1", priority="high",
        due_date="2026-12-15",
    )
    updated = store.update_assignment(
        organization_id="org-a", owner_user_id="user-a", assignment_id=assignment["id"],
        status="in_progress", agent_status="waiting_owner", progress_pct=40,
        evidence_refs=["ledger-run-1"],
    )
    assert updated["progress_pct"] == 40
    reopened = OwnerOpsStore(tmp_path / "owner-ops.sqlite")
    comments = reopened.list_comments(organization_id="org-a", owner_user_id="user-a")
    assert {row["id"] for row in comments} == {comment["id"], reply["id"]}
    assignments = reopened.list_assignments(organization_id="org-a", owner_user_id="user-a")
    assert assignments[0]["status"] == "in_progress"
    events = reopened.list_audit(organization_id="org-a")
    assert any(event["action"] == "assignment_update" for event in events)


def test_idempotent_replay(store: OwnerOpsStore):
    first = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="work-revenue",
        body="Same note", idempotency_key="same",
    )
    second = store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="work-revenue",
        body="Same note", idempotency_key="same",
    )
    assert first["id"] == second["id"]
    assert len(store.list_comments(organization_id="org-a", owner_user_id="user-a")) == 1


def test_cross_tenant_and_owner_isolation(store: OwnerOpsStore):
    store.create_comment(
        organization_id="org-a", owner_user_id="user-a", product_id="cfss-budget-copilot",
        body="Tenant A", idempotency_key="t1",
    )
    assert store.list_comments(organization_id="org-b", owner_user_id="user-a") == []
    assert store.list_comments(organization_id="org-a", owner_user_id="user-b") == []


def test_rejects_xss_secrets_and_bad_enums(store: OwnerOpsStore):
    cleaned = sanitize_text("<script>alert(1)</script>Safe", max_len=4000)
    assert "<script>" not in cleaned
    assert "Safe" in cleaned
    with pytest.raises(ValueError):
        sanitize_text("key sk_test_1234567890abcdef", max_len=4000)
    with pytest.raises(ValueError):
        store.create_assignment(
            organization_id="org-a", owner_user_id="user-a", product_id="nope",
            title="Bad product", idempotency_key="x1",
        )
    with pytest.raises(ValueError):
        store.create_assignment(
            organization_id="org-a", owner_user_id="user-a", product_id="nova-growth-agent",
            title="Bad priority", idempotency_key="x2", priority="critical",
        )


def test_scheduler_never_authorizes_dispatch(store: OwnerOpsStore):
    state = store.set_scheduler(organization_id="org-a", actor_user_id="user-a", paused=True)
    assert state["dispatch_authorized"] is False
    summary = store.summary(organization_id="org-a", owner_user_id="user-a")
    assert summary["dispatch_authorized"] is False
    assert summary["scheduler"]["paused"] is True
