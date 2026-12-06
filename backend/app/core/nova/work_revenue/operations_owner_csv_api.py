"""Owner-only supervised Operations CSV intake, review, and restart API.

Default-off. Reuses #541/#559 durable job mechanics and #559 paid Starter
binding. Explicit owner scope confirmation is required before processing.
Queued lease workers from #541 are not started here; when lease tables are
absent the durable path remains available and fail-closed for queued jobs.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.router import require_nova_access
from app.core.nova.work_revenue import service
from app.core.nova.work_revenue.owner_auth import require_work_revenue_owner
from app.core.nova.work_revenue.operations_csv_cleanup import (
    SpreadsheetInputError,
    clean_csv_text,
)
from app.core.nova.work_revenue.operations_delivery_authorization import (
    _check_saved_csv_assignment,
    _completed_task_ids,
    _eligible_engagement,
    _eligible_task,
    _reject_queued_job_in_legacy_path,
)
from app.db.session import get_db

router = APIRouter(
    prefix="/operations",
    tags=["nova-operations-owner-csv"],
    dependencies=[Depends(require_nova_access), Depends(require_work_revenue_owner)],
)

LIMIT_BYTES = 1_000_000
CSV_MIME_TYPES = {"text/csv", "application/csv", "application/vnd.ms-excel"}
SCOPE_CONFIRMED = "owner-confirmed-client-authorization"


def _owner_csv_enabled() -> bool:
    return os.getenv("NOVA_OPERATIONS_OWNER_CSV_ENABLED", "").strip().lower() == "true"


async def owner_csv_cleanup(
    request: Request,
    owner_action: str | None = Header(default=None, alias="X-Nova-Owner-Action"),
    filename: str | None = Header(default=None, alias="X-Nova-File-Name"),
    owner: UserContext = Depends(require_work_revenue_owner),
) -> Response:
    """Return a non-persisted CSV candidate for explicit owner inspection."""
    if not _owner_csv_enabled():
        raise HTTPException(status_code=503, detail="Operations CSV processing not enabled")
    if owner_action != "process-csv-for-owner-review":
        raise HTTPException(status_code=403, detail="Explicit owner action header required")
    org = getattr(owner, "organization_id", None)
    if not isinstance(org, str) or not org.strip() or org.strip().lower() == "global":
        raise HTTPException(status_code=403, detail="Specific owner organization required")
    name = filename or ""
    if not name or len(name) > 180 or not name.lower().endswith(".csv") or any(
        ord(char) < 32 or ord(char) == 127 or char in "/\\" for char in name
    ):
        raise HTTPException(status_code=400, detail="Valid CSV filename required")
    mime = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if mime not in CSV_MIME_TYPES:
        raise HTTPException(status_code=415, detail="Only CSV files supported")
    length = request.headers.get("content-length")
    if length is not None:
        try:
            amount = int(length)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid request size") from exc
        if amount > LIMIT_BYTES:
            raise HTTPException(status_code=413, detail="CSV exceeds 1 MB limit")
        if amount < 0:
            raise HTTPException(status_code=400, detail="Invalid request size")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > LIMIT_BYTES:
            raise HTTPException(status_code=413, detail="CSV exceeds 1 MB limit")
        content.extend(chunk)
    try:
        raw = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must use UTF-8") from exc
    try:
        cleaned = clean_csv_text(raw, max_bytes=LIMIT_BYTES, max_rows=10_000)
    except SpreadsheetInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        cleaned.cleaned_csv.encode("utf-8"),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="nova-cleaned-review.csv"',
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "X-Nova-Input-Rows": str(cleaned.input_rows),
            "X-Nova-Output-Rows": str(cleaned.output_rows),
            "X-Nova-Output-SHA256": cleaned.output_sha256,
            "X-Nova-Owner-Review-Required": "true",
        },
    )


@router.post("/engagements/{engagement_id}/tasks/{task_id}/starter-payment-bindings/{lead_id}")
def authorize_starter_payment_binding(
    engagement_id: str,
    task_id: str,
    lead_id: str,
    owner_action: str | None = Header(default=None, alias="X-Nova-Owner-Action"),
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Owner-only binding of a verified paid $49 lead to a saved task."""
    from .operations_starter_payment_binding import bind_paid_starter

    if owner_action != "bind-paid-starter-to-task":
        raise HTTPException(403, "Explicit owner binding action required")
    org = str(getattr(owner, "organization_id", "") or "").strip()
    if not org or org.lower() == "global":
        raise HTTPException(403, "Specific owner organization required")
    if not lead_id or len(lead_id) > 36:
        raise HTTPException(400, "Valid paid lead identifier required")
    if not engagement_id or not task_id or len(engagement_id) > 120 or len(task_id) > 120:
        raise HTTPException(400, "Valid engagement and task required")
    try:
        engagement = service.get_engagement(db, engagement_id, organization_id=org, user=owner)
    except service.NovaWorkError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    if (
        str(engagement.get("engagement_id") or "") != engagement_id
        or not _eligible_engagement(engagement, org, str(owner.user_id))
    ):
        raise HTTPException(409, "Engagement not eligible for paid task")
    task = next(
        (
            item for item in (engagement.get("tasks") or [])
            if isinstance(item, dict) and str(item.get("task_id") or "") == task_id
        ),
        None,
    )
    if task is None or not _eligible_task(task, _completed_task_ids(engagement)):
        raise HTTPException(409, "Saved task not eligible for Starter Task payment")
    bind_paid_starter(
        db,
        lead_id=lead_id,
        organization_id=org,
        owner_user_id=str(owner.user_id),
        engagement_id=engagement_id,
        task_id=task_id,
        client_name=str(engagement.get("client_name") or ""),
    )
    return {
        "status": "bound_for_owner_review",
        "engagement_id": engagement_id,
        "task_id": task_id,
    }


@router.post("/engagements/{engagement_id}/tasks/{task_id}/csv-clean")
async def scoped_owner_csv_cleanup(
    engagement_id: str,
    task_id: str,
    request: Request,
    filename: str | None = Header(default=None, alias="X-Nova-File-Name"),
    owner_action: str | None = Header(default=None, alias="X-Nova-Owner-Action"),
    scope_confirmed: str | None = Header(default=None, alias="X-Nova-Scope-Confirmed"),
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
) -> Response:
    """Process a CSV only for an existing, active, owner-visible Nova task."""
    if not _owner_csv_enabled():
        raise HTTPException(status_code=503, detail="Operations CSV processing not enabled")
    if scope_confirmed != SCOPE_CONFIRMED:
        raise HTTPException(
            status_code=403,
            detail="Owner must confirm contract and data-processing authority",
        )
    if not engagement_id or not task_id or len(engagement_id) > 120 or len(task_id) > 120:
        raise HTTPException(status_code=400, detail="Valid engagement and task IDs required")
    org = str(getattr(owner, "organization_id", "") or "").strip()
    if not org or org.lower() == "global":
        raise HTTPException(status_code=403, detail="Owner organization scope required")
    try:
        engagement = service.get_engagement(
            db, engagement_id, organization_id=org, user=owner,
        )
    except service.NovaWorkError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if (
        str(engagement.get("engagement_id") or "") != engagement_id
        or not _eligible_engagement(engagement, org, str(owner.user_id))
    ):
        raise HTTPException(
            status_code=409,
            detail="Engagement must be active, owner-scoped and unblocked",
        )
    task = next(
        (
            item for item in engagement.get("tasks") or []
            if isinstance(item, dict) and str(item.get("task_id") or "") == task_id
        ),
        None,
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found on authorized engagement")
    if not _eligible_task(task, _completed_task_ids(engagement)):
        raise HTTPException(
            status_code=409,
            detail="Task is not ready for supervised Nova processing",
        )
    from .operations_starter_payment_binding import require_paid_starter

    require_paid_starter(
        db,
        organization_id=org,
        owner_user_id=str(owner.user_id),
        engagement_id=engagement_id,
        task_id=task_id,
    )
    result = await owner_csv_cleanup(
        request, owner_action=owner_action, filename=filename, owner=owner,
    )
    result.headers["X-Nova-Engagement-ID"] = engagement_id
    result.headers["X-Nova-Task-ID"] = task_id
    result.headers["X-Nova-Delivery-Status"] = "owner-review-only-not-delivered"
    return result


from . import operations_customer_csv_jobs as durable_csv


def _durable_error(exc: durable_csv.CustomerCSVBlocked):
    raise HTTPException(exc.code, str(exc)) from exc


@router.post("/durable/engagements/{engagement_id}/tasks/{task_id}/jobs", status_code=202)
async def create_durable_csv_job(
    engagement_id: str,
    task_id: str,
    request: Request,
    request_key: str | None = Header(default=None, alias="Idempotency-Key"),
    filename: str | None = Header(default=None, alias="X-Nova-File-Name"),
    scope_confirmed: str | None = Header(default=None, alias="X-Nova-Scope-Confirmed"),
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    """Authenticated intake with confirmed scope and paid entitlement gate."""
    if scope_confirmed != SCOPE_CONFIRMED:
        raise HTTPException(403, "Owner data processing authorization required")
    if (
        not isinstance(filename, str)
        or not filename.lower().endswith(".csv")
        or len(filename) > 180
        or any(ord(c) < 32 or ord(c) == 127 or c in "/\\" for c in filename)
    ):
        raise HTTPException(400, "Safe CSV filename required")
    if (request.headers.get("content-type") or "").split(";")[0].strip().lower() not in CSV_MIME_TYPES:
        raise HTTPException(415, "Only CSV supported")
    try:
        durable_csv.require_runtime(db)
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)
    _check_saved_csv_assignment(
        db, owner=owner, engagement_id=engagement_id, task_id=task_id,
    )
    from .operations_starter_payment_binding import require_paid_starter

    def authorize_paid_task():
        # Refresh the identity-map state: a Stripe refund/dispute or scope
        # change may arrive while the upload is being read or stored.
        db.expire_all()
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=engagement_id, task_id=task_id,
        )
        require_paid_starter(
            db,
            organization_id=str(owner.organization_id),
            owner_user_id=str(owner.user_id),
            engagement_id=engagement_id,
            task_id=task_id,
        )

    authorize_paid_task()
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > LIMIT_BYTES:
            raise HTTPException(413, "CSV exceeds 1 MB")
        content.extend(chunk)
    try:
        return durable_csv.submit_review_job(
            db,
            org=str(owner.organization_id),
            owner=str(owner.user_id),
            engagement_id=engagement_id,
            task_id=task_id,
            request_key=request_key or "",
            raw=bytes(content),
            authorize=authorize_paid_task,
        )
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)
    except (UnicodeDecodeError, SpreadsheetInputError) as exc:
        raise HTTPException(400, "CSV content invalid") from exc


@router.get("/durable/jobs/{job_id}")
def durable_csv_job_status(
    job_id: str,
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    try:
        data = durable_csv.job_status(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=data["engagement_id"], task_id=data["task_id"],
        )
        _reject_queued_job_in_legacy_path(db, job_id=job_id, owner=owner)
        return data
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)


@router.post("/durable/jobs/{job_id}/review")
async def durable_csv_review(
    job_id: str,
    request: Request,
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    try:
        data = durable_csv.job_status(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=data["engagement_id"], task_id=data["task_id"],
        )
        _reject_queued_job_in_legacy_path(db, job_id=job_id, owner=owner)
        payload = await request.json()
        if not isinstance(payload, dict) or type(payload.get("approve")) is not bool:
            raise HTTPException(400, "Boolean approve required")
        if payload["approve"]:
            from .operations_starter_payment_binding import require_paid_starter

            db.expire_all()
            require_paid_starter(
                db, organization_id=str(owner.organization_id),
                owner_user_id=str(owner.user_id),
                engagement_id=data["engagement_id"], task_id=data["task_id"],
            )
        return durable_csv.review_job(
            db,
            org=str(owner.organization_id),
            owner=str(owner.user_id),
            job_id=job_id,
            approve=payload["approve"],
        )
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)


@router.post("/durable/jobs/{job_id}/recover")
def recover_durable_csv_job(
    job_id: str,
    owner_action: str | None = Header(default=None, alias="X-Nova-Owner-Action"),
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    """Explicit restart fence for stranded PROCESSING jobs. Never auto-resubmits."""
    if owner_action != "recover-stale-csv-job":
        raise HTTPException(403, "Explicit owner recovery action required")
    try:
        data = durable_csv.job_status(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=data["engagement_id"], task_id=data["task_id"],
        )
        _reject_queued_job_in_legacy_path(db, job_id=job_id, owner=owner)
        return durable_csv.recover_stale_job(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)


@router.get("/durable/jobs/{job_id}/delivery-readiness")
def durable_csv_delivery_readiness(
    job_id: str,
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    """Owner-only evidence before an explicit customer delivery grant."""
    org, owner_id = str(owner.organization_id), str(owner.user_id)
    try:
        row = durable_csv._owned(db, job_id, org, owner_id)
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=row["engagement_id"], task_id=row["task_id"],
        )
        _reject_queued_job_in_legacy_path(db, job_id=job_id, owner=owner)
        if row["status"] != "APPROVED_FOR_DOWNLOAD":
            raise HTTPException(409, "Owner-approved CSV result required")
        from .operations_starter_payment_binding import require_paid_starter

        require_paid_starter(
            db,
            organization_id=org,
            owner_user_id=owner_id,
            engagement_id=row["engagement_id"],
            task_id=row["task_id"],
        )
        content = durable_csv.download_review(
            db, org=org, owner=owner_id, job_id=job_id,
        )
        from .operations_customer_delivery import customer_delivery_mode

        delivery_gate = customer_delivery_mode()
        return JSONResponse(
            content={
                "job_id": job_id,
                "task_id": row["task_id"],
                "engagement_id": row["engagement_id"],
                "review_approved": True,
                "payment_bound": True,
                "integrity_verified": True,
                "output_sha256": row["output_sha256"],
                "output_bytes": len(content),
                "customer_delivery_gate": delivery_gate or "disabled",
                "customer_delivery_ready": False,
                "delivered": False,
                "remaining_action": (
                    "Issue an explicit owner delivery grant after verifying the "
                    "customer account; review-only output is not customer delivery."
                ),
            },
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)


@router.get("/durable/jobs/{job_id}/download")
def durable_csv_download(
    job_id: str,
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
):
    try:
        data = durable_csv.job_status(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
        _check_saved_csv_assignment(
            db, owner=owner, engagement_id=data["engagement_id"], task_id=data["task_id"],
        )
        _reject_queued_job_in_legacy_path(db, job_id=job_id, owner=owner)
        content = durable_csv.download_review(
            db, org=str(owner.organization_id), owner=str(owner.user_id), job_id=job_id,
        )
        return Response(
            content=content,
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="nova-cleaned-review.csv"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Nova-Delivery-Status": "not-delivered",
            },
        )
    except durable_csv.CustomerCSVBlocked as exc:
        _durable_error(exc)


@router.get("/eligible-csv-tasks")
def eligible_csv_tasks(
    owner: UserContext = Depends(require_work_revenue_owner),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """List eligible saved Nova tasks only for the authenticated owner."""
    if not _owner_csv_enabled():
        raise HTTPException(status_code=503, detail="Operations CSV processing not enabled")
    org = str(getattr(owner, "organization_id", "") or "").strip()
    if not org or org.lower() == "global":
        raise HTTPException(status_code=403, detail="Owner organization scope required")
    engagements = service.list_engagements(db, organization_id=org, user=owner)
    eligible = []
    for engagement in engagements:
        if not _eligible_engagement(engagement, org, str(owner.user_id)):
            continue
        completed = _completed_task_ids(engagement)
        for task in engagement.get("tasks") or []:
            if not isinstance(task, dict) or not _eligible_task(task, completed):
                continue
            eligible.append({
                "engagement_id": engagement["engagement_id"],
                "engagement_title": str(
                    engagement.get("title") or engagement.get("service") or ""
                )[:120],
                "task_id": task["task_id"],
                "task_title": str(task.get("title") or "")[:120],
                "task_status": task["status"],
                "review_required": True,
            })
            if len(eligible) >= 100:
                break
        if len(eligible) >= 100:
            break
    return {
        "tasks": eligible,
        "count": len(eligible),
        "owner_only": True,
        "execution_authorized": False,
        "handoff_created": False,
    }


@router.post("/queued/engagements/{engagement_id}/tasks/{task_id}/jobs", status_code=503)
async def queued_csv_not_mounted_on_commercial_candidate(
    engagement_id: str,
    task_id: str,
):
    """#541 lease-queued path is not mounted on this commercial candidate.

    Keep the route visible so callers fail closed instead of falling through.
    """
    raise HTTPException(
        503,
        "Supervised queued CSV lease path is not enabled on this release candidate",
    )
