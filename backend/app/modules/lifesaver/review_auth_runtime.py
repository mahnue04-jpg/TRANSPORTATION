"""Explicitly enabled Lifesaver-only staging authentication recovery and one-time acceptance."""
from __future__ import annotations

import logging
import os
import secrets
import stat
import uuid
from pathlib import Path
from urllib.parse import urlsplit

FLAG = "AMICOR_HEALTH_V3_AUTH_RECOVERY"
HOST = "amicor-lifesaver-staging.onrender.com"
LOG = logging.getLogger("amicor.v3.acceptance")


def enabled() -> bool:
    return os.getenv(FLAG) == "1"


def activate() -> None:
    """Set process-local DB configuration before any app database modules import."""
    if not enabled():
        return
    if (os.getenv("AMICOR_ENVIRONMENT") != "lifesaver_staging"
            or os.getenv("AMICOR_LIFESAVER_STAGING_ISOLATED", "").strip().lower() not in {"1", "true", "yes", "on"}
            or urlsplit(os.getenv("AMICOR_PUBLIC_URL", "")).hostname != HOST):
        raise RuntimeError("V3 auth recovery refused on non-Lifesaver staging configuration")
    from .business_review_store import review_db_path
    directory = review_db_path().parent
    filename = directory / "staging-auth.sqlite3"
    fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise PermissionError("Unsafe staging auth database")
    finally:
        os.close(fd)
    os.environ["DATABASE_URL"] = "sqlite:///" + str(filename)
    os.environ["DB_FILENAME"] = str(filename)


async def run_acceptance(app) -> None:
    """Use real mounted ASGI routes and real auth, only against synthetic staging users."""
    if not enabled():
        return
    from .business_review_store import review_db_path
    from app.db.session import SessionLocal, engine
    if engine.dialect.name != "sqlite" or Path(engine.url.database or "") != review_db_path().parent / "staging-auth.sqlite3":
        raise RuntimeError("V3 acceptance refused: wrong database")
    marker = review_db_path().parent / "hosted-acceptance-v3.done"
    if marker.exists():
        LOG.info("V3_HOSTED_ACCEPTANCE already completed in this instance")
        return
    from app.auth import hash_password
    from app.db.models import User, RefreshToken
    import httpx

    org1, org2 = str(uuid.uuid4()), str(uuid.uuid4())
    fixtures = []
    ids = []
    checks = []
    def require(condition, label):
        if not condition:
            raise RuntimeError("V3 acceptance failed: " + label)
        checks.append(label)

    try:
        with SessionLocal() as db:
            for org in (org1, org1, org2):
                uid = str(uuid.uuid4())
                email = "review-" + uid + "@example.invalid"
                password = secrets.token_urlsafe(32)
                ids.append(uid)
                db.add(User(id=uid, email=email, hashed_password=hash_password(password),
                    display_name="Synthetic staging review", role="staff", session_role="staff",
                    organization_id=org, organization_name="Synthetic review",
                    is_active=True, is_verified=True))
                fixtures.append((email, password))
            db.commit()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                base_url="https://" + HOST, timeout=20) as client:
            async def login(fixture):
                response = await client.post("/api/auth/login", json={"email":fixture[0],"password":fixture[1]})
                if response.status_code != 200:
                    raise RuntimeError("V3 real login failed, HTTP " + str(response.status_code))
                return {"Authorization":"Bearer " + response.json()["access_token"]}
            unauthorized = await client.get("/api/lifesaver/v3/business/proposal/nonexistent")
            require(unauthorized.status_code == 401, "unauthenticated-denial")
            headers = await login(fixtures[0])
            actor = await login(fixtures[1])
            tenant = await login(fixtures[2])
            require(bool(headers and actor and tenant), "real-auth-three-users")
            url = "/api/lifesaver/v3/business/register"
            payload = {"request_key":str(uuid.uuid4()),"segment":"clinic","services":["appointments"]}
            first = await client.post(url,json=payload,headers=headers)
            require(first.status_code == 200, "registration")
            record = first.json()["data"]
            replay = await client.post(url,json=payload,headers=headers)
            require(replay.status_code == 200 and replay.json()["data"]["id"] == record["id"], "persistent-idempotent-replay")
            changed = await client.post(url,json={**payload,"segment":"dental"},headers=headers)
            require(changed.status_code == 409, "scope-conflict")
            proposal_url = "/api/lifesaver/v3/business/proposal/" + record["id"]
            result = await client.get(proposal_url,headers=headers)
            require(result.status_code == 200 and result.json()["data"]["id"] == record["id"], "proposal")
            proposal = result.json()["data"]
            require(proposal["release_stop"] is True and proposal["payment_enabled"] is False
                and proposal["customer_activated"] is False and proposal["pricing_approved"] is False,
                "release-stop-payment-activation-blocked")
            require((await client.get(proposal_url,headers=actor)).status_code == 404, "actor-isolation")
            require((await client.get(proposal_url,headers=tenant)).status_code == 404, "tenant-isolation")
    finally:
        # Disable each synthetic identity and revoke its refresh tokens; never print credentials or tokens.
        if ids:
            with SessionLocal() as db:
                db.query(RefreshToken).filter(RefreshToken.user_id.in_(ids)).delete(synchronize_session=False)
                db.query(User).filter(User.id.in_(ids)).update({User.is_active:False},synchronize_session=False)
                db.commit()
    marker.write_text("PASS " + ",".join(checks) + "\n",encoding="utf-8")
    LOG.info("V3_HOSTED_ACCEPTANCE PASS checks=%d %s synthetic_accounts_disabled=true", len(checks), ",".join(checks))
