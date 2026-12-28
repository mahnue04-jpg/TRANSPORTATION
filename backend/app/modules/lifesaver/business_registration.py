"""Business registration persistence; requires separately provisioned review schema."""
import json
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from .business_models import BusinessPilotRecord
from .business_onboarding import SEGMENTS, SERVICES

def register_business(db, ctx, *, request_key, segment, services):
    org = (ctx.organization_id or "").strip()
    actor = (ctx.user_id or "").strip()
    if not org or not actor or len(org)>64 or len(actor)>36:
        raise HTTPException(403, "Verified organization context required")
    if not isinstance(request_key, str) or not request_key.strip() or len(request_key)>64:
        raise HTTPException(422, "Invalid request key")
    if segment not in SEGMENTS or not services or any(s not in SERVICES for s in services):
        raise HTTPException(422, "Unsupported business scope")
    encoded = json.dumps(sorted(set(services)))
    def lookup():
        return db.query(BusinessPilotRecord).filter_by(organization_id=org, request_key=request_key).first()
    row = lookup()
    if row is None:
        row = BusinessPilotRecord(organization_id=org, created_by=actor, request_key=request_key,
                                  segment=segment, services_json=encoded)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = lookup()
            if row is None:
                raise
    if row.created_by != actor:
        raise HTTPException(404, "Registration not found")
    if row.segment != segment or row.services_json != encoded:
        raise HTTPException(409, "Request key already used for different scope")
    return {"id": row.id, "state": row.state, "segment": row.segment,
            "services": json.loads(row.services_json), "release_stop": True,
            "customer_activated": False, "payment_enabled": False}
