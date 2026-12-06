"""Dedicated Operations email ownership proof. No schema creation or email on import.

The caller supplies the authenticated account, never a body-supplied recipient.
Existing platform is_verified flags are not evidence of mailbox ownership.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.models import User

metadata = sa.MetaData()
proofs = sa.Table(
    "nova_operations_email_proofs", metadata,
    sa.Column("user_id", sa.String(64), primary_key=True),
    sa.Column("organization_id", sa.String(64), nullable=False),
    sa.Column("email", sa.String(320), nullable=False),
    sa.Column("auth_version", sa.Integer, nullable=False),
    sa.Column("token_hash", sa.String(64), nullable=True),
    sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
)


def _utc(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _identity(user):
    return dict(user_id=str(user.id), organization_id=str(user.organization_id),
                email=str(user.email).strip().casefold(),
                auth_version=int(user.auth_version or 0))


def _account(db, context, *, lock=False):
    stmt = sa.select(User).where(User.id == context.user_id)
    if lock:
        stmt = stmt.with_for_update()
    user = db.execute(stmt.execution_options(populate_existing=True)).scalar_one_or_none()
    if (user is None or not user.is_active or user.role != "operations_customer"
            or not user.organization_id or user.organization_id != context.organization_id
            or str(user.email).casefold() != str(context.email).casefold()):
        raise HTTPException(403, "Active Operations customer required")
    return user


def _matching(row, identity):
    return row is not None and all(row[key] == value for key, value in identity.items())


def has_email_ownership(db: Session, context) -> bool:
    user = _account(db, context)
    try:
        row = db.execute(sa.select(proofs).where(
            proofs.c.user_id == user.id)).mappings().one_or_none()
    except sa.exc.SQLAlchemyError as exc:
        raise HTTPException(503, "Email verification schema unavailable") from exc
    return _matching(row, _identity(user)) and row["verified_at"] is not None


def _send_code(email, code):
    host = os.getenv("AUTH_SMTP_HOST") or os.getenv("MARKETING_SMTP_HOST")
    sender = os.getenv("AUTH_SMTP_FROM") or os.getenv("MARKETING_SMTP_FROM")
    if not host or not sender:
        raise HTTPException(503, "Email verification delivery unavailable")
    msg = EmailMessage()
    msg["Subject"] = "Verify your AMICOR Nova Operations account"
    msg["From"] = sender
    msg["To"] = email
    msg.set_content("Enter this one-time code in your signed-in Nova Operations account. "
                    "It expires in 15 minutes. Do not share it.\n\n" + code)
    try:
        port = int(os.getenv("AUTH_SMTP_PORT") or os.getenv("MARKETING_SMTP_PORT") or "587")
        username = os.getenv("AUTH_SMTP_USER") or os.getenv("MARKETING_SMTP_USER")
        password = os.getenv("AUTH_SMTP_PASSWORD") or os.getenv("MARKETING_SMTP_PASSWORD") or ""
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if username:
                smtp.login(username, password)
            smtp.send_message(msg)
    except Exception:
        raise HTTPException(503, "Email verification delivery unavailable") from None


def request_email_proof(db: Session, context) -> dict:
    """Issue at most one challenge per minute per account; no plaintext storage."""
    user = _account(db, context, lock=True)
    identity = _identity(user)
    now = datetime.now(timezone.utc)
    row = db.execute(sa.select(proofs).where(
        proofs.c.user_id == user.id).with_for_update()).mappings().one_or_none()
    if _matching(row, identity) and row["verified_at"] is not None:
        db.rollback()
        return {"status": "verified"}
    if row is not None and now - _utc(row["issued_at"]) < timedelta(minutes=1):
        db.rollback()
        raise HTTPException(429, "Wait before requesting another code")
    code = secrets.token_urlsafe(32)
    values = dict(**identity, token_hash=_digest(code), issued_at=now,
                  expires_at=now + timedelta(minutes=15), verified_at=None)
    if row is None:
        db.execute(proofs.insert().values(**values))
    else:
        db.execute(proofs.update().where(proofs.c.user_id == user.id).values(**values))
    db.commit()
    _send_code(identity["email"], code)
    return {"status": "verification_sent"}


def confirm_email_proof(db: Session, context, code: str) -> dict:
    """Atomically consume the exact account/tenant/email/session-version challenge."""
    user = _account(db, context, lock=True)
    identity = _identity(user)
    row = db.execute(sa.select(proofs).where(
        proofs.c.user_id == user.id).with_for_update()).mappings().one_or_none()
    now = datetime.now(timezone.utc)
    if (not _matching(row, identity) or row["verified_at"] is not None
            or not row["token_hash"] or _utc(row["expires_at"]) <= now
            or not isinstance(code, str) or len(code) != 43
            or not hmac.compare_digest(row["token_hash"], _digest(code))):
        db.rollback()
        raise HTTPException(400, "Invalid or expired verification code")
    db.execute(proofs.update().where(proofs.c.user_id == user.id).values(
        token_hash=None, verified_at=now))
    user.is_verified = True
    db.commit()
    return {"status": "verified"}
