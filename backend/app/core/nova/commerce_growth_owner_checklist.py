"""Consolidate remaining owner approvals and configuration requirements.

Single checklist module for Growth Intelligence commercial release gates.
Statuses are honest: incomplete until the owner records evidence.
"""
from datetime import timezone

_CHECKLIST = (
    {
        "item_id": "staging_owner_auth",
        "category": "configuration",
        "title": "Staging owner authentication boundary",
        "detail": "Cloudflare Access or equivalent protects owner staging UI/API before render",
        "blocker_if_open": True,
    },
    {
        "item_id": "staging_db_isolation",
        "category": "configuration",
        "title": "Dedicated commerce staging database isolation",
        "detail": "Worker/reader roles pass preflight; original Growth Postgres not deleted",
        "blocker_if_open": True,
    },
    {
        "item_id": "stripe_test_only",
        "category": "billing",
        "title": "Stripe remains TEST-only",
        "detail": "No live keys, no customer charges, checkout simulation only",
        "blocker_if_open": True,
    },
    {
        "item_id": "offer_49_margin",
        "category": "profitability",
        "title": "Approve $49 audit delivery margin",
        "detail": "Owner reviews proposed audit economics before catalog activation",
        "blocker_if_open": True,
    },
    {
        "item_id": "offer_99_margin",
        "category": "profitability",
        "title": "Approve $99 monthly marketing margin",
        "detail": "Owner reviews proposed monthly pilot economics before activation",
        "blocker_if_open": True,
    },
    {
        "item_id": "customer_acceptance_49",
        "category": "acceptance",
        "title": "Complete supervised $49 audit TEST acceptance",
        "detail": "Hosted acceptance prep executed end-to-end in TEST mode",
        "blocker_if_open": True,
    },
    {
        "item_id": "customer_acceptance_99",
        "category": "acceptance",
        "title": "Complete supervised $99 monthly TEST acceptance",
        "detail": "Monthly calendar and private delivery accepted in staging",
        "blocker_if_open": True,
    },
    {
        "item_id": "private_delivery_channel",
        "category": "delivery",
        "title": "Private report delivery channel confirmed",
        "detail": "Owner shares grants out-of-band; email blast / outreach remain disabled",
        "blocker_if_open": True,
    },
    {
        "item_id": "creative_bridge_prepare",
        "category": "handoff",
        "title": "Growth→Creative bridge prepare package reviewed",
        "detail": "Approved strategy maps to Creative brief request; no paid generation or outreach",
        "blocker_if_open": True,
    },
    {
        "item_id": "rollback_package",
        "category": "deployment",
        "title": "Rollback evidence package recorded",
        "detail": "Machine-readable rollback package names prior SHA and disable flags",
        "blocker_if_open": True,
    },
    {
        "item_id": "production_deploy_approval",
        "category": "deployment",
        "title": "Explicit production deploy approval",
        "detail": "No production deploy authorized until owner records this item complete",
        "blocker_if_open": True,
    },
    {
        "item_id": "live_billing_approval",
        "category": "billing",
        "title": "Explicit live billing approval",
        "detail": "Live Stripe and catalog price activation remain blocked without this signoff",
        "blocker_if_open": True,
    },
    {
        "item_id": "domain_ownership",
        "category": "configuration",
        "title": "Confirm getamicor.com ownership and routing",
        "detail": "Do not target unrelated public domains; verify hosting repository before live edits",
        "blocker_if_open": True,
    },
)


def checklist_ids_from_test_workflow(workflow_result):
    """Map a supervised TEST workflow result to checklist item ids that may close.

    Completing TEST workflows never closes production deploy, live billing,
    domain ownership, or staging auth/database configuration items.
    """
    if not isinstance(workflow_result, dict):
        raise ValueError("Workflow result required")
    if workflow_result.get("status") != "TEST_WORKFLOW_COMPLETE":
        return ()
    if workflow_result.get("stripe_mode") != "TEST":
        raise ValueError("Only TEST-mode workflows may close acceptance checklist items")
    if workflow_result.get("customer_charged") is True:
        raise ValueError("Customer charge recorded; checklist mapping refused")
    if workflow_result.get("billing_authorized") is True:
        raise ValueError("Billing authorized; checklist mapping refused")
    if workflow_result.get("paid_generation_authorized") is True:
        raise ValueError("Paid generation authorized; checklist mapping refused")

    offer_id = workflow_result.get("offer_id")
    completed = []
    if offer_id == "growth_website_audit_49":
        completed.append("customer_acceptance_49")
    elif offer_id == "growth_monthly_marketing_99":
        completed.append("customer_acceptance_99")
    else:
        raise ValueError("Supported $49/$99 offer required")

    private = workflow_result.get("private_delivery") or {}
    if private.get("status") in {"PRIVATE_DELIVERY_READY", "RETRIEVED"}:
        completed.append("private_delivery_channel")

    bridge = workflow_result.get("creative_bridge") or {}
    if bridge.get("status") == "READY_FOR_CREATIVE_OWNER_REVIEW":
        completed.append("creative_bridge_prepare")

    # Stripe TEST-only is evidenced by workflow invariants, not LIVE approval.
    completed.append("stripe_test_only")
    return tuple(dict.fromkeys(completed))


def build_owner_release_checklist(*, now, completed_item_ids=(), notes=None):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if not isinstance(completed_item_ids, (tuple, list, set, frozenset)):
        raise ValueError("Completed item ids required")
    known = {item["item_id"] for item in _CHECKLIST}
    completed = set()
    for item_id in completed_item_ids:
        if not isinstance(item_id, str) or item_id not in known:
            raise ValueError("Unknown checklist item")
        completed.add(item_id)
    if notes is None:
        notes = {}
    if not isinstance(notes, dict):
        raise ValueError("Notes must be a mapping")
    for key, value in notes.items():
        if key not in known or not isinstance(value, str) or len(value) > 500:
            raise ValueError("Invalid checklist note")
    items = []
    open_blockers = []
    for item in _CHECKLIST:
        status = "COMPLETE" if item["item_id"] in completed else "OPEN"
        row = {
            **item,
            "status": status,
            "note": notes.get(item["item_id"], ""),
        }
        items.append(row)
        if status == "OPEN" and item["blocker_if_open"]:
            open_blockers.append(item["item_id"])
    return {
        "schema_version": 1,
        "checklist_type": "nova_growth_commercial_release_owner_checklist",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "items": items,
        "complete_count": len(completed),
        "open_count": len(_CHECKLIST) - len(completed),
        "open_blockers": open_blockers,
        "release_authorized": False,
        "production_deploy_authorized": False,
        "live_billing_authorized": False,
        "catalog_activation_authorized": False,
        "customer_outreach_authorized": False,
        "status": "OWNER_ACTION_REQUIRED" if open_blockers else "OWNER_REVIEW",
        "note": (
            "Consolidated remaining owner approvals and configuration requirements. "
            "Completing checklist items does not by itself authorize production deploy."
        ),
    }
