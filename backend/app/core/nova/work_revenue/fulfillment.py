"""Post-award fulfillment workflow scaffolding for Work & Revenue.

Stages:
  onboarding → scope_confirmation → deliverable_breakdown →
  assignment_distribution → progress → quality_review →
  acceptance → invoice_prep → payment_tracking

Rules:
- Escalate unsupported / prohibited work; do not silently accept it.
- Never mark a stage complete without evidence.
- Does not send invoices, collect payment, or sign contracts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.core.nova.work_revenue.capability_registry import (
    NOT_SUPPORTED,
    PROHIBITED,
    list_capabilities,
)
from app.core.nova.work_revenue.verified_profile import OWNER_INPUT_REQUIRED

FULFILLMENT_STAGES: tuple[str, ...] = (
    "onboarding",
    "scope_confirmation",
    "deliverable_breakdown",
    "assignment_distribution",
    "progress",
    "quality_review",
    "acceptance",
    "invoice_prep",
    "payment_tracking",
)

STAGE_LABELS: dict[str, str] = {
    "onboarding": "Onboarding",
    "scope_confirmation": "Scope confirmation",
    "deliverable_breakdown": "Deliverable breakdown",
    "assignment_distribution": "Assignment distribution",
    "progress": "Progress",
    "quality_review": "Quality review",
    "acceptance": "Acceptance",
    "invoice_prep": "Invoice preparation",
    "payment_tracking": "Payment tracking",
}

STAGE_STATUS = ("NOT_STARTED", "IN_PROGRESS", "BLOCKED", "ESCALATED", "COMPLETE")

STAGE_TRANSITIONS: dict[str, frozenset[str]] = {
    "NOT_STARTED": frozenset({"IN_PROGRESS", "BLOCKED", "ESCALATED"}),
    "IN_PROGRESS": frozenset({"COMPLETE", "BLOCKED", "ESCALATED"}),
    "BLOCKED": frozenset({"IN_PROGRESS", "ESCALATED"}),
    "ESCALATED": frozenset({"IN_PROGRESS", "BLOCKED"}),
    "COMPLETE": frozenset(),
}

# Minimum evidence kinds accepted to close each stage.
STAGE_EVIDENCE_KINDS: dict[str, frozenset[str]] = {
    "onboarding": frozenset({"owner_onboarding_ack", "kickoff_notes"}),
    "scope_confirmation": frozenset({"owner_scope_confirmation", "signed_scope_ref"}),
    "deliverable_breakdown": frozenset({"deliverable_list", "wbs_document"}),
    "assignment_distribution": frozenset({"assignment_roster", "handoff_assignment_ids"}),
    "progress": frozenset({"progress_notes", "task_completion_log"}),
    "quality_review": frozenset({"quality_checklist", "reviewer_signoff"}),
    "acceptance": frozenset({"client_acceptance", "owner_acceptance"}),
    "invoice_prep": frozenset({"invoice_draft_ref", "amount_owner_confirmed"}),
    "payment_tracking": frozenset({"owner_payment_confirmation", "payment_receipt_ref"}),
}


class FulfillmentError(ValueError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_fulfillment_id() -> str:
    return f"WR-FF-{uuid4().hex[:12]}"


@dataclass
class StageEvidence:
    kind: str
    reference: str
    summary: str = ""
    captured_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "reference": self.reference,
            "summary": self.summary,
            "captured_at": self.captured_at or _now_iso(),
        }


@dataclass
class FulfillmentStage:
    stage: str
    status: str = "NOT_STARTED"
    evidence: list[dict[str, Any]] = field(default_factory=list)
    notes: str = ""
    escalations: list[dict[str, Any]] = field(default_factory=list)
    updated_at: str = field(default_factory=_now_iso)

    def as_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "label": STAGE_LABELS.get(self.stage, self.stage),
            "status": self.status,
            "evidence": list(self.evidence),
            "notes": self.notes,
            "escalations": list(self.escalations),
            "updated_at": self.updated_at,
        }


@dataclass
class FulfillmentWorkflow:
    fulfillment_id: str
    organization_id: str
    opportunity_id: str | None = None
    engagement_id: str | None = None
    award_reference: str | None = None
    stages: dict[str, FulfillmentStage] = field(default_factory=dict)
    unsupported_escalations: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    complete: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "fulfillment_id": self.fulfillment_id,
            "organization_id": self.organization_id,
            "opportunity_id": self.opportunity_id,
            "engagement_id": self.engagement_id,
            "award_reference": self.award_reference,
            "stages": {key: stage.as_dict() for key, stage in self.stages.items()},
            "stage_order": list(FULFILLMENT_STAGES),
            "unsupported_escalations": list(self.unsupported_escalations),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "complete": self.complete,
            "invoice_sent": False,
            "payment_collected": False,
            "contract_signed_by_nova": False,
        }


def create_fulfillment_workflow(
    *,
    organization_id: str,
    opportunity_id: str | None = None,
    engagement_id: str | None = None,
    award_reference: str | None = None,
) -> FulfillmentWorkflow:
    org = str(organization_id or "").strip()
    if not org:
        raise FulfillmentError("organization_id is required", status_code=400)
    stages = {
        name: FulfillmentStage(stage=name, status="NOT_STARTED")
        for name in FULFILLMENT_STAGES
    }
    return FulfillmentWorkflow(
        fulfillment_id=_new_fulfillment_id(),
        organization_id=org,
        opportunity_id=opportunity_id,
        engagement_id=engagement_id,
        award_reference=award_reference or OWNER_INPUT_REQUIRED,
        stages=stages,
        complete=False,
    )


def _require_stage(workflow: FulfillmentWorkflow, stage: str) -> FulfillmentStage:
    token = str(stage or "").strip().lower()
    if token not in workflow.stages:
        raise FulfillmentError(f"Unknown fulfillment stage: {stage}", status_code=400)
    return workflow.stages[token]


def start_stage(workflow: FulfillmentWorkflow, stage: str, *, notes: str = "") -> FulfillmentWorkflow:
    row = _require_stage(workflow, stage)
    if row.status not in STAGE_TRANSITIONS or "IN_PROGRESS" not in STAGE_TRANSITIONS[row.status]:
        raise FulfillmentError(f"Cannot start stage {stage} from status {row.status}")
    # Prior stages must be complete (except the first).
    order = list(FULFILLMENT_STAGES)
    index = order.index(row.stage)
    for prior in order[:index]:
        if workflow.stages[prior].status != "COMPLETE":
            raise FulfillmentError(
                f"Stage {prior} must be complete before starting {row.stage}",
            )
    row.status = "IN_PROGRESS"
    row.notes = str(notes or row.notes)
    row.updated_at = _now_iso()
    workflow.updated_at = row.updated_at
    workflow.complete = False
    return workflow


def attach_stage_evidence(
    workflow: FulfillmentWorkflow,
    stage: str,
    evidence: StageEvidence | dict[str, Any],
) -> FulfillmentWorkflow:
    row = _require_stage(workflow, stage)
    payload = evidence.as_dict() if isinstance(evidence, StageEvidence) else dict(evidence)
    kind = str(payload.get("kind") or "").strip()
    reference = str(payload.get("reference") or "").strip()
    if not kind or not reference:
        raise FulfillmentError("Stage evidence requires kind and reference", status_code=400)
    accepted = STAGE_EVIDENCE_KINDS[row.stage]
    if kind not in accepted:
        raise FulfillmentError(
            f"Evidence kind {kind!r} is not accepted for stage {row.stage}; "
            f"accepted: {sorted(accepted)}",
            status_code=400,
        )
    row.evidence.append(
        {
            "kind": kind,
            "reference": reference,
            "summary": str(payload.get("summary") or "").strip(),
            "captured_at": str(payload.get("captured_at") or _now_iso()),
        }
    )
    if row.status == "NOT_STARTED":
        row.status = "IN_PROGRESS"
    row.updated_at = _now_iso()
    workflow.updated_at = row.updated_at
    return workflow


def complete_stage(workflow: FulfillmentWorkflow, stage: str) -> FulfillmentWorkflow:
    """Mark a stage complete only when accepted evidence is present."""
    row = _require_stage(workflow, stage)
    if row.status == "COMPLETE":
        return workflow
    if row.status not in {"IN_PROGRESS", "BLOCKED"}:
        raise FulfillmentError(
            f"Stage {stage} cannot be completed from status {row.status}",
        )
    if not row.evidence:
        raise FulfillmentError(
            f"Cannot mark {stage} complete without evidence",
            status_code=409,
        )
    accepted = STAGE_EVIDENCE_KINDS[row.stage]
    if not any(item.get("kind") in accepted for item in row.evidence):
        raise FulfillmentError(
            f"Cannot mark {stage} complete without accepted evidence kinds",
            status_code=409,
        )
    row.status = "COMPLETE"
    row.updated_at = _now_iso()
    workflow.updated_at = row.updated_at
    workflow.complete = all(s.status == "COMPLETE" for s in workflow.stages.values())
    return workflow


def escalate_unsupported_work(
    workflow: FulfillmentWorkflow,
    *,
    reason: str,
    capability_id: str | None = None,
    stage: str | None = None,
) -> FulfillmentWorkflow:
    """Escalate work that capability_registry marks unsupported/prohibited."""
    detail = str(reason or "").strip() or "Unsupported work requested"
    capability = str(capability_id or "").strip() or None
    if capability:
        matching = [item for item in list_capabilities() if item.get("capability_id") == capability]
        if matching and matching[0].get("availability") not in {NOT_SUPPORTED, PROHIBITED}:
            # Still allow escalation, but annotate that registry does not mark it prohibited.
            detail = f"{detail} (capability {capability} is not marked prohibited/unsupported)"
        elif matching:
            detail = (
                f"{detail} | registry={matching[0]['availability']}: "
                f"{matching[0].get('notes') or matching[0].get('evidence')}"
            )
    entry = {
        "reason": detail,
        "capability_id": capability,
        "stage": stage,
        "escalated_at": _now_iso(),
        "requires_owner": True,
    }
    workflow.unsupported_escalations.append(entry)
    if stage:
        row = _require_stage(workflow, stage)
        if row.status in STAGE_TRANSITIONS and "ESCALATED" in STAGE_TRANSITIONS[row.status]:
            row.status = "ESCALATED"
            row.escalations.append(entry)
            row.updated_at = entry["escalated_at"]
    workflow.updated_at = entry["escalated_at"]
    workflow.complete = False
    return workflow


def workflow_progress(workflow: FulfillmentWorkflow) -> dict[str, Any]:
    completed = sum(1 for stage in workflow.stages.values() if stage.status == "COMPLETE")
    total = len(FULFILLMENT_STAGES)
    return {
        "fulfillment_id": workflow.fulfillment_id,
        "completed_stages": completed,
        "total_stages": total,
        "percent_complete": int(round((completed / total) * 100)) if total else 0,
        "complete": workflow.complete,
        "blocked_or_escalated": [
            stage.stage
            for stage in workflow.stages.values()
            if stage.status in {"BLOCKED", "ESCALATED"}
        ],
        "unsupported_escalation_count": len(workflow.unsupported_escalations),
        "next_stage": next(
            (name for name in FULFILLMENT_STAGES if workflow.stages[name].status != "COMPLETE"),
            None,
        ),
    }


def scaffold_post_award(
    *,
    organization_id: str,
    opportunity_id: str | None = None,
    engagement_id: str | None = None,
    award_reference: str | None = None,
    requested_capabilities: list[str] | None = None,
) -> dict[str, Any]:
    """Create a fulfillment workflow and pre-escalate unsupported requested capabilities."""
    workflow = create_fulfillment_workflow(
        organization_id=organization_id,
        opportunity_id=opportunity_id,
        engagement_id=engagement_id,
        award_reference=award_reference,
    )
    registry = {item["capability_id"]: item for item in list_capabilities()}
    for capability_id in requested_capabilities or []:
        token = str(capability_id or "").strip()
        item = registry.get(token)
        if item is None:
            escalate_unsupported_work(
                workflow,
                reason=f"Unknown capability requested: {token}",
                capability_id=token or None,
                stage="scope_confirmation",
            )
            continue
        if item["availability"] in {NOT_SUPPORTED, PROHIBITED}:
            escalate_unsupported_work(
                workflow,
                reason=f"Requested capability is {item['availability']}",
                capability_id=token,
                stage="scope_confirmation",
            )
    return {
        "workflow": workflow.as_dict(),
        "progress": workflow_progress(workflow),
        "policy": {
            "complete_without_evidence": False,
            "invoice_execution": False,
            "payment_collection": False,
            "nova_contract_signing": False,
        },
    }
