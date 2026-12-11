"""Cross-agent handoff contracts for Work & Revenue.

Defines assignment payloads that Work & Revenue may emit toward:
- Growth Agent
- Operations Agent
- Creative Studio
- Central Intelligence
- VoiceLedger (accounting export only; offline privacy)

This module does NOT call into those products or rebuild them. It only
validates and serializes handoff contracts so a later integration layer
can deliver assignments safely.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

HANDOFF_TARGETS = (
    "growth_agent",
    "operations_agent",
    "creative_studio",
    "central_intelligence",
    "voiceledger",
)

HANDOFF_STATUSES = (
    "queued",
    "assigned",
    "accepted",
    "in_progress",
    "blocked",
    "completed",
    "failed",
    "escalated",
    "cancelled",
)

STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"assigned", "cancelled", "escalated"}),
    "assigned": frozenset({"accepted", "blocked", "cancelled", "escalated", "failed"}),
    "accepted": frozenset({"in_progress", "blocked", "cancelled", "escalated", "failed"}),
    "in_progress": frozenset({"completed", "blocked", "failed", "escalated", "cancelled"}),
    "blocked": frozenset({"in_progress", "escalated", "cancelled", "failed"}),
    "completed": frozenset(),
    "failed": frozenset({"escalated", "queued"}),
    "escalated": frozenset({"queued", "cancelled"}),
    "cancelled": frozenset(),
}

# Intent vocabulary per target — contracts only; no product implementation.
TARGET_INTENTS: dict[str, frozenset[str]] = {
    "growth_agent": frozenset(
        {
            "lead_nurture_draft",
            "inquiry_routing",
            "campaign_brief_request",
            "quote_follow_up_draft",
        }
    ),
    "operations_agent": frozenset(
        {
            "engagement_task_create",
            "owner_action_queue",
            "delivery_checkpoint",
            "escalation_triage",
        }
    ),
    "creative_studio": frozenset(
        {
            "asset_brief",
            "script_outline_request",
            "work_sample_visual_brief",
            "proposal_packaging_brief",
        }
    ),
    "central_intelligence": frozenset(
        {
            "opportunity_context_summary",
            "risk_signal_review",
            "cross_system_status_query",
            "owner_briefing_request",
        }
    ),
    "voiceledger": frozenset(
        {
            "accounting_export",
            "invoice_support_export",
            "payment_status_export",
        }
    ),
}

VOICELEDGER_PRIVACY_MODE = "offline_accounting_export_only"

FAILURE_ESCALATION_LEVELS = ("owner", "operations_agent", "central_intelligence")


class HandoffContractError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_assignment_id() -> str:
    return f"WR-HO-{uuid4().hex[:12]}"


@dataclass
class CompletionEvidence:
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
class FailureEscalation:
    level: str
    reason: str
    escalated_at: str | None = None
    requires_owner: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "reason": self.reason,
            "escalated_at": self.escalated_at or _now_iso(),
            "requires_owner": bool(self.requires_owner),
        }


@dataclass
class AgentHandoff:
    """Serializable handoff assignment contract."""

    assignment_id: str
    target: str
    intent: str
    status: str
    organization_id: str
    opportunity_id: str | None = None
    application_id: str | None = None
    engagement_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    status_updates: list[dict[str, Any]] = field(default_factory=list)
    completion_evidence: list[dict[str, Any]] = field(default_factory=list)
    failure_escalation: dict[str, Any] | None = None
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    # VoiceLedger-only privacy marker; ignored for other targets.
    privacy_mode: str | None = None
    rebuild_forbidden: bool = True
    executed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment_id,
            "target": self.target,
            "intent": self.intent,
            "status": self.status,
            "organization_id": self.organization_id,
            "opportunity_id": self.opportunity_id,
            "application_id": self.application_id,
            "engagement_id": self.engagement_id,
            "payload": dict(self.payload),
            "status_updates": list(self.status_updates),
            "completion_evidence": list(self.completion_evidence),
            "failure_escalation": dict(self.failure_escalation) if self.failure_escalation else None,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "privacy_mode": self.privacy_mode,
            "rebuild_forbidden": True,
            "executed": False,
            "contract_only": True,
        }


def validate_target(target: str) -> str:
    token = str(target or "").strip().lower()
    if token not in HANDOFF_TARGETS:
        raise HandoffContractError(f"Unknown handoff target: {target}")
    return token


def validate_intent(target: str, intent: str) -> str:
    target_token = validate_target(target)
    intent_token = str(intent or "").strip().lower()
    allowed = TARGET_INTENTS[target_token]
    if intent_token not in allowed:
        raise HandoffContractError(
            f"Intent {intent!r} is not valid for target {target_token}",
        )
    if target_token == "voiceledger" and intent_token not in TARGET_INTENTS["voiceledger"]:
        raise HandoffContractError("VoiceLedger handoffs are limited to accounting export intents")
    return intent_token


def validate_status(status: str) -> str:
    token = str(status or "").strip().lower()
    if token not in HANDOFF_STATUSES:
        raise HandoffContractError(f"Unknown handoff status: {status}")
    return token


def validate_completion_evidence(evidence: CompletionEvidence | dict[str, Any] | None) -> dict[str, Any]:
    if evidence is None:
        raise HandoffContractError("Completion evidence is required")
    payload = evidence.as_dict() if isinstance(evidence, CompletionEvidence) else dict(evidence)
    kind = str(payload.get("kind") or "").strip()
    reference = str(payload.get("reference") or "").strip()
    if not kind or not reference:
        raise HandoffContractError("Completion evidence requires kind and reference")
    return {
        "kind": kind,
        "reference": reference,
        "summary": str(payload.get("summary") or "").strip(),
        "captured_at": str(payload.get("captured_at") or _now_iso()),
    }


def validate_failure_escalation(escalation: FailureEscalation | dict[str, Any] | None) -> dict[str, Any]:
    if escalation is None:
        raise HandoffContractError("Failure escalation payload is required")
    payload = escalation.as_dict() if isinstance(escalation, FailureEscalation) else dict(escalation)
    level = str(payload.get("level") or "").strip().lower()
    reason = str(payload.get("reason") or "").strip()
    if level not in FAILURE_ESCALATION_LEVELS:
        raise HandoffContractError(f"Unknown escalation level: {level}")
    if not reason:
        raise HandoffContractError("Failure escalation requires a reason")
    return {
        "level": level,
        "reason": reason,
        "escalated_at": str(payload.get("escalated_at") or _now_iso()),
        "requires_owner": bool(payload.get("requires_owner", True)),
    }


def create_handoff(
    *,
    target: str,
    intent: str,
    organization_id: str,
    opportunity_id: str | None = None,
    application_id: str | None = None,
    engagement_id: str | None = None,
    payload: dict[str, Any] | None = None,
    assignment_id: str | None = None,
) -> AgentHandoff:
    """Create a queued handoff contract. Does not invoke the target agent."""
    org = str(organization_id or "").strip()
    if not org:
        raise HandoffContractError("organization_id is required")
    target_token = validate_target(target)
    intent_token = validate_intent(target_token, intent)
    privacy = VOICELEDGER_PRIVACY_MODE if target_token == "voiceledger" else None
    if target_token == "voiceledger":
        # Hard boundary: accounting export only, offline privacy, no live money movement.
        safe_payload = dict(payload or {})
        if safe_payload.get("live_payment") or safe_payload.get("stripe_charge"):
            raise HandoffContractError(
                "VoiceLedger handoff refuses live payment or Stripe charge payloads",
                status_code=403,
            )
        safe_payload.setdefault("privacy_mode", VOICELEDGER_PRIVACY_MODE)
        safe_payload.setdefault("online_sync", False)
        safe_payload.setdefault("export_only", True)
    else:
        safe_payload = dict(payload or {})
        # Contracts must not embed rebuild instructions for sibling products.
        safe_payload.pop("rebuild_product", None)
        safe_payload.pop("implement_target", None)

    handoff = AgentHandoff(
        assignment_id=str(assignment_id or _new_assignment_id()),
        target=target_token,
        intent=intent_token,
        status="queued",
        organization_id=org,
        opportunity_id=opportunity_id,
        application_id=application_id,
        engagement_id=engagement_id,
        payload=safe_payload,
        status_updates=[
            {
                "status": "queued",
                "at": _now_iso(),
                "note": "Handoff contract created; target product not invoked.",
            }
        ],
        privacy_mode=privacy,
        rebuild_forbidden=True,
        executed=False,
    )
    return handoff


def record_status_update(
    handoff: AgentHandoff | dict[str, Any],
    *,
    status: str,
    note: str | None = None,
) -> AgentHandoff:
    current = handoff if isinstance(handoff, AgentHandoff) else _from_dict(handoff)
    next_status = validate_status(status)
    allowed = STATUS_TRANSITIONS[current.status]
    if next_status not in allowed:
        raise HandoffContractError(
            f"Cannot move handoff from {current.status} to {next_status}",
            status_code=409,
        )
    current.status = next_status
    current.updated_at = _now_iso()
    current.status_updates.append(
        {
            "status": next_status,
            "at": current.updated_at,
            "note": str(note or "").strip(),
        }
    )
    current.executed = False
    return current


def attach_completion_evidence(
    handoff: AgentHandoff | dict[str, Any],
    evidence: CompletionEvidence | dict[str, Any],
) -> AgentHandoff:
    current = handoff if isinstance(handoff, AgentHandoff) else _from_dict(handoff)
    row = validate_completion_evidence(evidence)
    current.completion_evidence.append(row)
    current.updated_at = _now_iso()
    if current.status == "in_progress":
        return record_status_update(current, status="completed", note="Completion evidence attached")
    if current.status != "completed":
        # Evidence may be attached before the formal status flip when already completed.
        if current.status in {"queued", "assigned", "accepted"}:
            raise HandoffContractError(
                "Completion evidence requires in_progress (or completed) status",
                status_code=409,
            )
    return current


def escalate_failure(
    handoff: AgentHandoff | dict[str, Any],
    *,
    reason: str,
    level: str = "owner",
) -> AgentHandoff:
    current = handoff if isinstance(handoff, AgentHandoff) else _from_dict(handoff)
    escalation = validate_failure_escalation(
        FailureEscalation(level=level, reason=reason, requires_owner=level == "owner")
    )
    current.failure_escalation = escalation
    if current.status not in {"escalated", "cancelled", "completed"}:
        if current.status in STATUS_TRANSITIONS and "escalated" in STATUS_TRANSITIONS[current.status]:
            current = record_status_update(current, status="escalated", note=reason)
        else:
            raise HandoffContractError(
                f"Cannot escalate handoff from status {current.status}",
                status_code=409,
            )
    else:
        current.updated_at = _now_iso()
    return current


def validate_handoff_schema(payload: dict[str, Any] | AgentHandoff) -> dict[str, Any]:
    """Validate a handoff dict/schema and return a normalized contract copy."""
    data = payload.as_dict() if isinstance(payload, AgentHandoff) else dict(payload)
    required = ("assignment_id", "target", "intent", "status", "organization_id")
    missing = [key for key in required if not str(data.get(key) or "").strip()]
    if missing:
        raise HandoffContractError(f"Handoff missing required fields: {', '.join(missing)}")
    target = validate_target(str(data["target"]))
    intent = validate_intent(target, str(data["intent"]))
    status = validate_status(str(data["status"]))
    assignment_id = str(data["assignment_id"]).strip()
    if not assignment_id:
        raise HandoffContractError("assignment_id is required")

    status_updates = data.get("status_updates") or []
    if not isinstance(status_updates, list):
        raise HandoffContractError("status_updates must be a list")
    for item in status_updates:
        if not isinstance(item, dict) or "status" not in item:
            raise HandoffContractError("Each status update requires a status field")
        validate_status(str(item["status"]))

    completion_evidence = data.get("completion_evidence") or []
    if not isinstance(completion_evidence, list):
        raise HandoffContractError("completion_evidence must be a list")
    normalized_evidence = []
    for item in completion_evidence:
        if not isinstance(item, dict):
            raise HandoffContractError("completion_evidence entries must be objects")
        normalized_evidence.append(validate_completion_evidence(item))

    failure = data.get("failure_escalation")
    normalized_failure = None
    if failure is not None:
        if not isinstance(failure, dict):
            raise HandoffContractError("failure_escalation must be an object")
        normalized_failure = validate_failure_escalation(failure)

    privacy_mode = data.get("privacy_mode")
    if target == "voiceledger":
        if privacy_mode not in {None, VOICELEDGER_PRIVACY_MODE}:
            raise HandoffContractError("VoiceLedger privacy_mode must be offline accounting export only")
        privacy_mode = VOICELEDGER_PRIVACY_MODE

    normalized = AgentHandoff(
        assignment_id=assignment_id,
        target=target,
        intent=intent,
        status=status,
        organization_id=str(data["organization_id"]).strip(),
        opportunity_id=data.get("opportunity_id"),
        application_id=data.get("application_id"),
        engagement_id=data.get("engagement_id"),
        payload=dict(data.get("payload") or {}),
        status_updates=list(status_updates),
        completion_evidence=normalized_evidence,
        failure_escalation=normalized_failure,
        created_at=str(data.get("created_at") or _now_iso()),
        updated_at=str(data.get("updated_at") or _now_iso()),
        privacy_mode=privacy_mode,
        rebuild_forbidden=True,
        executed=False,
    )
    return normalized.as_dict()


def handoff_contract_catalog() -> dict[str, Any]:
    return {
        "targets": list(HANDOFF_TARGETS),
        "statuses": list(HANDOFF_STATUSES),
        "intents_by_target": {key: sorted(values) for key, values in TARGET_INTENTS.items()},
        "failure_escalation_levels": list(FAILURE_ESCALATION_LEVELS),
        "voiceledger_privacy_mode": VOICELEDGER_PRIVACY_MODE,
        "rebuild_forbidden": True,
        "note": (
            "Contracts only. Growth, Operations, Creative Studio, Central Intelligence, "
            "and VoiceLedger implementations are not invoked or rebuilt here."
        ),
    }


def _from_dict(data: dict[str, Any]) -> AgentHandoff:
    validated = validate_handoff_schema(data)
    return AgentHandoff(
        assignment_id=validated["assignment_id"],
        target=validated["target"],
        intent=validated["intent"],
        status=validated["status"],
        organization_id=validated["organization_id"],
        opportunity_id=validated.get("opportunity_id"),
        application_id=validated.get("application_id"),
        engagement_id=validated.get("engagement_id"),
        payload=dict(validated.get("payload") or {}),
        status_updates=list(validated.get("status_updates") or []),
        completion_evidence=list(validated.get("completion_evidence") or []),
        failure_escalation=validated.get("failure_escalation"),
        created_at=validated.get("created_at") or _now_iso(),
        updated_at=validated.get("updated_at") or _now_iso(),
        privacy_mode=validated.get("privacy_mode"),
        rebuild_forbidden=True,
        executed=False,
    )


# Convenience constructors kept explicit so call sites stay readable.
def growth_handoff(**kwargs: Any) -> AgentHandoff:
    return create_handoff(target="growth_agent", **kwargs)


def operations_handoff(**kwargs: Any) -> AgentHandoff:
    return create_handoff(target="operations_agent", **kwargs)


def creative_studio_handoff(**kwargs: Any) -> AgentHandoff:
    return create_handoff(target="creative_studio", **kwargs)


def central_intelligence_handoff(**kwargs: Any) -> AgentHandoff:
    return create_handoff(target="central_intelligence", **kwargs)


def voiceledger_accounting_export(**kwargs: Any) -> AgentHandoff:
    intent = kwargs.pop("intent", "accounting_export")
    return create_handoff(target="voiceledger", intent=intent, **kwargs)
