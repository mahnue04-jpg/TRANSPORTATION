"""Review-only access guard; not exposed through routes."""
from fastapi import HTTPException
from app.modules.lifesaver.models import LifesaverProfile, LifesaverConsent
from app.modules.lifesaver.security import tenant_key

def require_maternal_self_access(db, ctx, profile_id):
    org = tenant_key(ctx)
    subject = db.query(LifesaverProfile).filter(
        LifesaverProfile.id == profile_id,
        LifesaverProfile.organization_id == org,
        LifesaverProfile.user_id == ctx.user_id,
    ).first()
    if subject is None:
        raise HTTPException(status_code=404, detail="Care record unavailable.")
    consent = db.query(LifesaverConsent).filter(
        LifesaverConsent.organization_id == org,
        LifesaverConsent.profile_id == subject.id,
        LifesaverConsent.consent_type == "maternal_care",
        LifesaverConsent.granted.is_(True),
        LifesaverConsent.revoked_at.is_(None),
    ).first()
    if consent is None:
        raise HTTPException(status_code=403, detail="Maternal care consent required.")
    return subject

def require_newborn_delegated_access(*args, **kwargs):
    # No verified guardian registry exists in this review component.
    # Never inherit access from a pregnancy episode or maternal Care Circle.
    raise HTTPException(status_code=403, detail="Verified newborn authorization unavailable.")

# Register consent type, audit decisions, implement verified guardian grants,
# and validate with synthetic records before exposing these guards in routes.
