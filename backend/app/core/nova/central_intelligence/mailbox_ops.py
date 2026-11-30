"""AMICOR business mailbox readiness and synthetic correspondence handling.

Never sends external email. Never connects an unapproved mailbox.
Healthcare / personal correspondence is classified and held separate from Nova business mail.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from typing import Any

from app.core.nova.growth_agent.authorized_mail import (
    authorized_email_configured,
    authorized_inbox_configured,
    mailbox_connection_status,
    mailbox_readiness,
    reply_monitoring_status,
)

_TRUE = {"1", "true", "yes", "on"}

_HEALTHCARE_SIGNALS = re.compile(
    r"\b("
    r"patient|phi\b|hipaa|ride request|non[- ]emergency medical|nemt|"
    r"appointment transport|dialysis|clinic visit|medicaid|medicare|"
    r"health isf|lifesaver|medical transport"
    r")\b",
    re.I,
)
_PERSONAL_SIGNALS = re.compile(
    r"\b(family|personal|birthday|vacation|grocery|school pickup)\b",
    re.I,
)
_BUSINESS_SIGNALS = re.compile(
    r"\b("
    r"amicor|nova|proposal|contract|partnership|rfp|quotation|invoice|"
    r"software|website|automation|crm|market research|digital services|"
    r"vendor|procurement|statement of work|sow\b"
    r")\b",
    re.I,
)
_INQUIRY_SIGNALS = re.compile(
    r"\b(inquiry|interested|quote|pricing|demo|capabilities|can you help)\b",
    re.I,
)
_CONTRACT_SIGNALS = re.compile(
    r"\b(contract|agreement|msa|nda|statement of work|sow|partnership)\b",
    re.I,
)
_OPT_OUT = re.compile(r"\b(unsubscribe|opt[- ]out|stop contacting|do not contact|remove me)\b", re.I)
_ESCALATE = re.compile(
    r"\b(legal|lawsuit|attorney|urgent|complaint|breach|security incident|ceo|owner only)\b",
    re.I,
)


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _enabled(name: str) -> bool:
    return _env(name).lower() in _TRUE


def _mask_address(value: str) -> str | None:
    text = (value or "").strip()
    if not text or "@" not in text:
        return None
    local, _, domain = text.partition("@")
    if len(local) <= 2:
        shown = "*"
    else:
        shown = local[0] + "***" + local[-1]
    return f"{shown}@{domain}"


def thread_key(*, message_id: str | None, subject: str, sender: str) -> str:
    """Thread identity for duplicate-reply prevention.

    Prefer normalized subject + sender so replies stay in one thread even when
    each message has a distinct Message-ID. Fall back to message_id only when
    subject and sender are both empty.
    """
    normalized_subject = re.sub(r"^(re|fw|fwd):\s*", "", (subject or "").strip().lower())
    normalized_sender = (sender or "").strip().lower()
    if normalized_subject or normalized_sender:
        raw = f"{normalized_subject}|{normalized_sender}"
    else:
        raw = (message_id or "").strip().lower() or "empty"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def classify_correspondence(message: dict[str, Any]) -> dict[str, Any]:
    """Classify a single message. Safe for synthetic tests. No network I/O."""
    subject = str(message.get("subject") or "")
    body = str(message.get("body") or message.get("text") or "")
    sender = str(message.get("from") or message.get("sender") or "")
    blob = f"{subject}\n{body}\n{sender}"
    message_id = str(message.get("message_id") or message.get("id") or "")
    thread = thread_key(message_id=message_id, subject=subject, sender=sender)

    lane = "nova_business"
    if _HEALTHCARE_SIGNALS.search(blob):
        lane = "healthcare_separate"
    elif _PERSONAL_SIGNALS.search(blob) and not _BUSINESS_SIGNALS.search(blob):
        lane = "personal_separate"
    elif not _BUSINESS_SIGNALS.search(blob) and not _INQUIRY_SIGNALS.search(blob):
        lane = "unrelated_hold"

    category = "general_business"
    if _CONTRACT_SIGNALS.search(blob):
        category = "contract_or_partnership"
    elif _INQUIRY_SIGNALS.search(blob):
        category = "customer_inquiry"

    opt_out = bool(_OPT_OUT.search(blob))
    escalate = bool(_ESCALATE.search(blob) or opt_out)
    auto_reply_allowed = (
        lane == "nova_business"
        and not opt_out
        and not escalate
        and category in {"customer_inquiry", "general_business"}
    )

    next_action = "monitor"
    if lane != "nova_business":
        next_action = "keep_separate_do_not_auto_handle"
    elif opt_out:
        next_action = "enforce_opt_out_and_suppress"
    elif escalate:
        next_action = "escalate_to_owner"
    elif category == "contract_or_partnership":
        next_action = "prepare_owner_review_reply"
    elif auto_reply_allowed:
        next_action = "prepare_authorized_auto_response"
    else:
        next_action = "prepare_reply_draft"

    return {
        "lane": lane,
        "category": category,
        "thread_key": thread,
        "sender_masked": _mask_address(sender),
        "subject": subject[:180] or "(no subject)",
        "opt_out": opt_out,
        "escalate_to_owner": escalate,
        "auto_reply_prepared": auto_reply_allowed,
        "auto_reply_sent": False,
        "duplicate_reply_prevention": True,
        "attachment_analysis": "prepared_not_executed" if message.get("attachments") else "none",
        "customer_relationship_update": lane == "nova_business",
        "recommended_next_action": next_action,
        "live_email": False,
        "external_send": False,
        "is_synthetic": bool(message.get("is_synthetic", True)),
    }


def message_identity(message: dict[str, Any]) -> str:
    """Stable message-level identity for duplicate prevention across restarts."""
    message_id = str(message.get("message_id") or message.get("id") or "").strip().lower()
    if message_id:
        return hashlib.sha256(f"mid:{message_id}".encode("utf-8")).hexdigest()[:40]
    # Fallback only when providers omit Message-ID — include body hash so new
    # legitimate replies in the same thread are not discarded.
    subject = re.sub(r"^(re|fw|fwd):\s*", "", str(message.get("subject") or "").strip().lower())
    sender = str(message.get("from") or message.get("sender") or "").strip().lower()
    body = str(message.get("body") or message.get("text") or "").strip().lower()[:500]
    raw = f"fallback|{subject}|{sender}|{body}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def process_synthetic_mailbox(
    messages: list[dict[str, Any]],
    *,
    seen_message_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Run the mailbox pipeline on isolated synthetic messages only.

    Duplicate prevention is message-level. New legitimate replies inside an
    existing thread are kept; only exact message identities are skipped.
    """
    seen = set(seen_message_ids or ())
    classified: list[dict[str, Any]] = []
    duplicates = 0
    threads_seen: set[str] = set()
    for raw in messages:
        item = dict(raw)
        item.setdefault("is_synthetic", True)
        result = classify_correspondence(item)
        mid = message_identity(item)
        result["message_identity"] = mid
        result["thread_continued"] = result["thread_key"] in threads_seen
        threads_seen.add(result["thread_key"])
        if mid in seen:
            duplicates += 1
            result["duplicate_message"] = True
            result["recommended_next_action"] = "skip_duplicate_message"
        else:
            seen.add(mid)
            result["duplicate_message"] = False
            # Thread membership alone never discards a new reply.
            if result["thread_continued"] and result["recommended_next_action"] == "monitor":
                result["recommended_next_action"] = "continue_thread_review"
        classified.append(result)

    by_lane: dict[str, int] = {}
    for row in classified:
        by_lane[row["lane"]] = by_lane.get(row["lane"], 0) + 1

    return {
        "mode": "synthetic_isolated",
        "evaluated": len(classified),
        "duplicates_prevented": duplicates,
        "duplicate_prevention": "message_level_persistent",
        "thread_tracking": True,
        "new_replies_in_existing_threads_kept": True,
        "seen_message_ids": sorted(seen),
        "by_lane": by_lane,
        "messages": classified,
        "external_send": False,
        "live_email": False,
        "charge": False,
    }


def persist_mailbox_message_identities(
    db,
    organization_id: str,
    message_ids: list[str],
) -> dict[str, Any]:
    """Persist message identities so duplicates survive process restarts."""
    from uuid import uuid4

    from app.core.nova.growth_agent.models import GaIdempotencyKey

    stored = 0
    skipped = 0
    for mid in message_ids:
        existing = (
            db.query(GaIdempotencyKey)
            .filter_by(organization_id=organization_id, scope="ci_mailbox_message", key=mid[:128])
            .one_or_none()
        )
        if existing is not None:
            skipped += 1
            continue
        db.add(
            GaIdempotencyKey(
                id=str(uuid4()),
                organization_id=organization_id,
                scope="ci_mailbox_message",
                key=mid[:128],
                response_json={"stored": True, "live_email": False},
            )
        )
        stored += 1
    try:
        db.commit()
    except Exception:
        db.rollback()
        return {"stored": 0, "skipped": skipped, "error": "persist_failed"}
    return {"stored": stored, "skipped": skipped, "live_email": False}


def load_mailbox_message_identities(db, organization_id: str) -> set[str]:
    from app.core.nova.growth_agent.models import GaIdempotencyKey

    rows = (
        db.query(GaIdempotencyKey)
        .filter_by(organization_id=organization_id, scope="ci_mailbox_message")
        .all()
    )
    return {str(row.key) for row in rows}


def business_mailbox_status(*, probe: bool = False) -> dict[str, Any]:
    """Investigate configured mailbox without sending mail."""
    smtp_from = _env("MARKETING_SMTP_FROM")
    smtp_host = _env("MARKETING_SMTP_HOST")
    smtp_user = _env("MARKETING_SMTP_USER")
    readiness = mailbox_readiness(probe=probe)
    connection = mailbox_connection_status()
    monitoring = reply_monitoring_status()

    # Dedicated AMICOR business mailbox uses MARKETING_SMTP_* when present.
    # Connected owner Gmail (IntegrationAccount) is a separate inbox path and
    # must not be treated as the dedicated business mailbox without authorization.
    dedicated_business = bool(smtp_host and smtp_from)
    looks_gmail = "gmail" in (smtp_host or "").lower() or "gmail.com" in (smtp_from or "").lower()
    healthcare_overlap_risk = looks_gmail or "health" in (smtp_from or "").lower()

    authorization_required = [
        {
            "flag": "NOVA_GROWTH_AUTHORIZED_EMAIL",
            "purpose": "Authorize outbound sends on the existing AMICOR SMTP account",
            "currently_set": authorized_email_configured(),
        },
        {
            "flag": "NOVA_GROWTH_AUTHORIZED_INBOX",
            "purpose": "Authorize inbound monitoring of the approved business inbox",
            "currently_set": authorized_inbox_configured(),
        },
        {
            "item": "Owner confirmation of dedicated business address",
            "purpose": "Confirm MARKETING_SMTP_FROM is the dedicated AMICOR Nova business mailbox, not healthcare Gmail",
            "currently_set": dedicated_business and not healthcare_overlap_risk,
        },
        {
            "item": "Owner approval for automatic responses",
            "purpose": "Allow prepared auto-replies after classification, opt-out, and escalation checks",
            "currently_set": False,
        },
    ]

    capabilities_prepared = {
        "incoming_email_monitoring": authorized_inbox_configured(),
        "nova_business_identification": True,
        "customer_inquiry_classification": True,
        "contract_and_partnership_correspondence": True,
        "reply_preparation": True,
        "authorized_automatic_responses": False,
        "follow_up_monitoring": True,
        "attachment_analysis": True,
        "customer_relationship_updates": True,
        "duplicate_reply_prevention": True,
        "email_thread_tracking": True,
        "opt_out_enforcement": True,
        "owner_escalation": True,
        "healthcare_separation": True,
    }

    provider_ready = bool(smtp_host and smtp_from and smtp_user)
    address_confirmed = bool(dedicated_business and not healthcare_overlap_risk)
    return {
        "mailbox_kind": "dedicated_business_smtp" if dedicated_business else "not_configured",
        "provider": "existing_amicor_smtp" if dedicated_business else "none",
        "provider_ready": provider_ready,
        "dedicated_business_address_confirmed": address_confirmed,
        "address_masked": _mask_address(smtp_from),
        "smtp_host_set": bool(smtp_host),
        "smtp_user_set": bool(smtp_user),
        "smtp_from_set": bool(smtp_from),
        "credentials_exposed": False,
        "message_sent": False,
        "healthcare_gmail_overlap_risk": healthcare_overlap_risk,
        "using_healthcare_gmail_as_business": bool(healthcare_overlap_risk and dedicated_business),
        "configured": dedicated_business,
        "authorized_send": authorized_email_configured(),
        "authorized_inbox": authorized_inbox_configured(),
        "connection": connection,
        "readiness": readiness,
        "reply_monitoring": monitoring,
        "capabilities_prepared": capabilities_prepared,
        "schedules_prepared": {
            "two_hour_correspondence_monitoring": True,
            "two_hour_follow_up": True,
            "activation_requires_inbox_authorization": True,
        },
        "authorization_required_for_activation": authorization_required,
        "activation_preparation": {
            "provider": "existing_amicor_smtp" if dedicated_business else "not_configured",
            "verified_address_masked": _mask_address(smtp_from),
            "healthcare_separation": not healthcare_overlap_risk,
            "credentials_still_required": [
                name
                for name, present in (
                    ("MARKETING_SMTP_HOST", bool(smtp_host)),
                    ("MARKETING_SMTP_FROM", bool(smtp_from)),
                    ("MARKETING_SMTP_USER", bool(smtp_user)),
                    ("MARKETING_SMTP_PASSWORD (existing secret; never exposed here)", bool(_env("MARKETING_SMTP_PASSWORD"))),
                )
                if not present
            ],
            "owner_authorization_still_required": [
                item
                for item in authorization_required
                if not item.get("currently_set")
            ],
            "live_sending_disabled_until_authorized": True,
            "automatic_replies_disabled_until_authorized": True,
            "do_not_access_healthcare_correspondence": True,
        },
        "live_email": False,
        "external_send_enabled": False,
        "external_send": False,
        "probe_performed": bool(probe),
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "executive_summary": (
            (
                f"Dedicated AMICOR business mailbox {_mask_address(smtp_from)} is configured on the "
                "existing SMTP provider. Credentials were not exposed and no message was sent. "
                "Live send and inbox monitoring stay off until authorization flags are set."
                if address_confirmed
                else (
                    f"SMTP mailbox {_mask_address(smtp_from)} is present but may overlap healthcare Gmail. "
                    "Owner confirmation of the dedicated AMICOR business address is still required. "
                    "No credentials exposed; no message sent."
                )
            )
            if dedicated_business
            else "No dedicated AMICOR business SMTP mailbox is configured in this environment. "
            "Do not connect an unapproved mailbox. Activation requires MARKETING_SMTP_* plus "
            "NOVA_GROWTH_AUTHORIZED_EMAIL / NOVA_GROWTH_AUTHORIZED_INBOX. No message was sent."
        ),
        "charge": False,
    }
