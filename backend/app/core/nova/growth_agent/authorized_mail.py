"""Authorized AMICOR mailbox. Sends only with consent and the existing SMTP account.

No new provider account is created. Inbox reads reuse the owner's connected
mailbox. Both paths stay off unless their explicit flags are set.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any
from uuid import uuid4

from app.core.nova.growth_agent.providers.base import DeliveryResult

_TRUE = {"1", "true", "yes", "on"}


def _enabled(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in _TRUE


def authorized_email_configured() -> bool:
    return (
        _enabled("NOVA_GROWTH_AUTHORIZED_EMAIL")
        and bool((os.getenv("MARKETING_SMTP_HOST") or "").strip())
        and bool((os.getenv("MARKETING_SMTP_FROM") or "").strip())
    )


def authorized_inbox_configured() -> bool:
    return _enabled("NOVA_GROWTH_AUTHORIZED_INBOX")


def mailbox_connection_status() -> dict[str, bool]:
    """Report whether the existing AMICOR SMTP account is configured. No connection."""
    host = bool((os.getenv("MARKETING_SMTP_HOST") or "").strip())
    sender = bool((os.getenv("MARKETING_SMTP_FROM") or "").strip())
    return {
        "configured": host and sender,
        "authorized": authorized_email_configured(),
        "inbox_authorized": authorized_inbox_configured(),
        "probed": False,
        "sent": False,
    }


class AuthorizedAmicorMailer:
    """Existing AMICOR SMTP account. Refuses mail that lacks recorded consent."""

    name = "amicor_smtp"
    live = True

    def send(self, *, channel: str, payload: dict[str, Any]) -> DeliveryResult:
        if channel != "email":
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code="CHANNEL_UNSUPPORTED",
            )
        if payload.get("marketing_consent") is not True:
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code="CONSENT_REQUIRED",
            )
        recipient = str(payload.get("to") or "").strip()
        if not recipient or "@" not in recipient:
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code="RECIPIENT_REQUIRED",
            )
        if not authorized_email_configured():
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code="MAILBOX_NOT_AUTHORIZED",
            )
        host = (os.getenv("MARKETING_SMTP_HOST") or "").strip()
        mail_from = (os.getenv("MARKETING_SMTP_FROM") or "").strip()
        user = (os.getenv("MARKETING_SMTP_USER") or "").strip()
        password = os.getenv("MARKETING_SMTP_PASSWORD") or ""
        try:
            port = int((os.getenv("MARKETING_SMTP_PORT") or "587").strip())
        except ValueError:
            return DeliveryResult(status="suppressed", provider=self.name, error_code="invalid_port")
        use_tls = (os.getenv("MARKETING_SMTP_USE_TLS") or "1").strip().lower() in _TRUE
        message = EmailMessage()
        message["Subject"] = str(payload.get("subject") or "AMICOR")[:200]
        message["From"] = mail_from
        message["To"] = recipient
        message.set_content(str(payload.get("body") or ""))
        try:
            if use_tls:
                context = ssl.create_default_context()
                with smtplib.SMTP(host, port, timeout=20) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                    if user:
                        smtp.login(user, password)
                    smtp.send_message(message)
            else:
                with smtplib.SMTP(host, port, timeout=20) as smtp:
                    if user:
                        smtp.login(user, password)
                    smtp.send_message(message)
        except Exception as exc:
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code=type(exc).__name__[:40],
            )
        return DeliveryResult(
            status="sent",
            provider=self.name,
            cost_estimate_usd=0,
            external_id=f"amicor-smtp-{uuid4().hex[:12]}",
        )


class AuthorizedInbox:
    """Poll the organization owner's connected mailbox. No send."""

    def __init__(self, db, messages: list[dict[str, Any]] | None = None, reader=None) -> None:
        self.db = db
        self.messages = list(messages or [])
        self.reader = reader

    def poll(self, organization_id: str) -> list[dict[str, Any]]:
        rows = [
            dict(item)
            for item in self.messages
            if item.get("organization_id") in {None, organization_id}
        ]
        if not authorized_inbox_configured():
            return rows
        reader = self.reader or _owner_mailbox_replies
        try:
            fetched = list(reader(self.db, organization_id) or [])
        except Exception:
            fetched = []
        for item in fetched:
            item = dict(item)
            item.setdefault("organization_id", organization_id)
            rows.append(item)
        return rows


def _owner_mailbox_replies(db, organization_id: str) -> list[dict[str, Any]]:
    """Read one owner's authorized inbox. Never scans another customer's mailbox."""
    from app.core.nova.growth_agent.models import GaBusinessProfile
    from app.core.nova.today.mailbox import fetch_provider_messages
    from app.db.models import IntegrationAccount

    profile = (
        db.query(GaBusinessProfile)
        .filter_by(organization_id=organization_id)
        .one_or_none()
    )
    if profile is None or not profile.owner_user_id:
        return []
    account = (
        db.query(IntegrationAccount)
        .filter_by(user_id=str(profile.owner_user_id), service="email")
        .one_or_none()
    )
    if account is None:
        return []
    replies: list[dict[str, Any]] = []
    for row in fetch_provider_messages(account, limit=12):
        sender = str(row.get("from") or row.get("sender") or "")
        address = sender
        if "<" in sender and ">" in sender:
            address = sender.split("<", 1)[1].split(">", 1)[0]
        replies.append({
            "organization_id": organization_id,
            "email": address.strip().lower(),
            "text": str(row.get("subject") or row.get("snippet") or row.get("body") or ""),
        })
    return replies
