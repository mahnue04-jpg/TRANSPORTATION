"""Canonical Work & Revenue submission state machine.

States (display labels preserved for owner-facing clarity):
  Draft prepared
  Qualification completed
  Owner approval required
  Approved for submission
  Submission attempted
  Submission confirmed
  Submission rejected
  Buyer response received
  Awarded
  Not selected
  Withdrawn
  Expired

Fail-closed rules:
- Transport / portal evidence is required before any submitted/confirmed claim.
- No mass submissions.
- No contract signing without explicit owner authorization.
- Unknown transitions are rejected.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Machine tokens (stable) mapped from owner-facing labels.
DRAFT_PREPARED = "DRAFT_PREPARED"
QUALIFICATION_COMPLETED = "QUALIFICATION_COMPLETED"
OWNER_APPROVAL_REQUIRED = "OWNER_APPROVAL_REQUIRED"
APPROVED_FOR_SUBMISSION = "APPROVED_FOR_SUBMISSION"
SUBMISSION_ATTEMPTED = "SUBMISSION_ATTEMPTED"
SUBMISSION_CONFIRMED = "SUBMISSION_CONFIRMED"
SUBMISSION_REJECTED = "SUBMISSION_REJECTED"
BUYER_RESPONSE_RECEIVED = "BUYER_RESPONSE_RECEIVED"
AWARDED = "AWARDED"
NOT_SELECTED = "NOT_SELECTED"
WITHDRAWN = "WITHDRAWN"
EXPIRED = "EXPIRED"

SUBMISSION_STATES: tuple[str, ...] = (
    DRAFT_PREPARED,
    QUALIFICATION_COMPLETED,
    OWNER_APPROVAL_REQUIRED,
    APPROVED_FOR_SUBMISSION,
    SUBMISSION_ATTEMPTED,
    SUBMISSION_CONFIRMED,
    SUBMISSION_REJECTED,
    BUYER_RESPONSE_RECEIVED,
    AWARDED,
    NOT_SELECTED,
    WITHDRAWN,
    EXPIRED,
)

STATE_LABELS: dict[str, str] = {
    DRAFT_PREPARED: "Draft prepared",
    QUALIFICATION_COMPLETED: "Qualification completed",
    OWNER_APPROVAL_REQUIRED: "Owner approval required",
    APPROVED_FOR_SUBMISSION: "Approved for submission",
    SUBMISSION_ATTEMPTED: "Submission attempted",
    SUBMISSION_CONFIRMED: "Submission confirmed",
    SUBMISSION_REJECTED: "Submission rejected",
    BUYER_RESPONSE_RECEIVED: "Buyer response received",
    AWARDED: "Awarded",
    NOT_SELECTED: "Not selected",
    WITHDRAWN: "Withdrawn",
    EXPIRED: "Expired",
}

LABEL_TO_STATE: dict[str, str] = {label.lower(): token for token, label in STATE_LABELS.items()}
LABEL_TO_STATE.update({token.lower(): token for token in SUBMISSION_STATES})

# Terminal / non-progressing outcomes still allow withdraw/expire where sensible.
SUBMISSION_TRANSITIONS: dict[str, frozenset[str]] = {
    DRAFT_PREPARED: frozenset({QUALIFICATION_COMPLETED, OWNER_APPROVAL_REQUIRED, WITHDRAWN, EXPIRED}),
    QUALIFICATION_COMPLETED: frozenset({OWNER_APPROVAL_REQUIRED, WITHDRAWN, EXPIRED, DRAFT_PREPARED}),
    OWNER_APPROVAL_REQUIRED: frozenset({APPROVED_FOR_SUBMISSION, DRAFT_PREPARED, WITHDRAWN, EXPIRED}),
    APPROVED_FOR_SUBMISSION: frozenset({SUBMISSION_ATTEMPTED, OWNER_APPROVAL_REQUIRED, WITHDRAWN, EXPIRED}),
    SUBMISSION_ATTEMPTED: frozenset(
        {
            SUBMISSION_CONFIRMED,
            SUBMISSION_REJECTED,
            OWNER_APPROVAL_REQUIRED,
            WITHDRAWN,
            EXPIRED,
        }
    ),
    SUBMISSION_CONFIRMED: frozenset(
        {
            BUYER_RESPONSE_RECEIVED,
            AWARDED,
            NOT_SELECTED,
            WITHDRAWN,
            EXPIRED,
        }
    ),
    SUBMISSION_REJECTED: frozenset({DRAFT_PREPARED, OWNER_APPROVAL_REQUIRED, WITHDRAWN, EXPIRED}),
    BUYER_RESPONSE_RECEIVED: frozenset({AWARDED, NOT_SELECTED, WITHDRAWN, EXPIRED}),
    AWARDED: frozenset({WITHDRAWN, EXPIRED}),
    NOT_SELECTED: frozenset({WITHDRAWN, EXPIRED, DRAFT_PREPARED}),
    WITHDRAWN: frozenset(),
    EXPIRED: frozenset(),
}

# States that claim an external submission occurred.
SUBMITTED_CLAIM_STATES = frozenset({SUBMISSION_CONFIRMED, BUYER_RESPONSE_RECEIVED, AWARDED, NOT_SELECTED})

EVIDENCE_KINDS = frozenset(
    {
        "portal_receipt",
        "portal_confirmation_id",
        "transport_receipt",
        "email_transport_receipt",
        "http_adapter_receipt",
        "provider_confirmation",
    }
)

MAX_SUBMISSION_BATCH = 1  # Fail closed: never mass-submit.


class SubmissionStateError(ValueError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class SubmissionEvidence:
    kind: str
    reference: str
    captured_at: str | None = None
    provider_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "reference": self.reference,
            "captured_at": self.captured_at,
            "provider_id": self.provider_id,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class TransitionResult:
    ok: bool
    from_state: str
    to_state: str
    label: str
    reason: str
    evidence_required: bool = False
    evidence_present: bool = False
    owner_auth_required: bool = False
    mass_submission_blocked: bool = False
    contract_signing_blocked: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["details"] = dict(self.details)
        return payload


def normalize_submission_state(value: str | None) -> str:
    token = str(value or "").strip()
    if not token:
        raise SubmissionStateError("Submission state is required", status_code=400)
    upper = token.upper().replace(" ", "_")
    if upper in SUBMISSION_STATES:
        return upper
    mapped = LABEL_TO_STATE.get(token.lower())
    if mapped:
        return mapped
    raise SubmissionStateError(f"Unknown submission state: {value}", status_code=400)


def label_for(state: str) -> str:
    return STATE_LABELS[normalize_submission_state(state)]


def allowed_transitions(state: str) -> frozenset[str]:
    return SUBMISSION_TRANSITIONS[normalize_submission_state(state)]


def evidence_is_valid(evidence: SubmissionEvidence | dict[str, Any] | None) -> bool:
    if evidence is None:
        return False
    payload = evidence.as_dict() if isinstance(evidence, SubmissionEvidence) else dict(evidence)
    kind = str(payload.get("kind") or "").strip().lower()
    reference = str(payload.get("reference") or "").strip()
    if kind not in EVIDENCE_KINDS:
        return False
    if not reference or reference.upper() in {"UNKNOWN", "NONE", "N/A"}:
        return False
    return True


def requires_transport_evidence(target_state: str) -> bool:
    return normalize_submission_state(target_state) in SUBMITTED_CLAIM_STATES | {SUBMISSION_ATTEMPTED}


def _reject(
    *,
    from_state: str,
    to_state: str,
    reason: str,
    evidence_required: bool = False,
    evidence_present: bool = False,
    owner_auth_required: bool = False,
    mass_submission_blocked: bool = False,
    contract_signing_blocked: bool = False,
    details: dict[str, Any] | None = None,
) -> TransitionResult:
    return TransitionResult(
        ok=False,
        from_state=from_state,
        to_state=to_state,
        label=STATE_LABELS.get(to_state, to_state),
        reason=reason,
        evidence_required=evidence_required,
        evidence_present=evidence_present,
        owner_auth_required=owner_auth_required,
        mass_submission_blocked=mass_submission_blocked,
        contract_signing_blocked=contract_signing_blocked,
        details=dict(details or {}),
    )


def can_transition(
    from_state: str,
    to_state: str,
    *,
    evidence: SubmissionEvidence | dict[str, Any] | None = None,
    owner_authorized: bool = False,
    batch_size: int = 1,
    signing_contract: bool = False,
) -> TransitionResult:
    """Evaluate a transition without mutating storage. Fail closed on policy violations."""
    current = normalize_submission_state(from_state)
    target = normalize_submission_state(to_state)
    evidence_ok = evidence_is_valid(evidence)
    needs_evidence = requires_transport_evidence(target)

    if batch_size > MAX_SUBMISSION_BATCH:
        return _reject(
            from_state=current,
            to_state=target,
            reason="Mass submissions are prohibited; only one submission may be attempted at a time.",
            evidence_required=needs_evidence,
            evidence_present=evidence_ok,
            mass_submission_blocked=True,
            details={"batch_size": batch_size, "max_batch": MAX_SUBMISSION_BATCH},
        )

    if signing_contract and not owner_authorized:
        return _reject(
            from_state=current,
            to_state=target,
            reason="Contract signing requires explicit owner authorization.",
            owner_auth_required=True,
            contract_signing_blocked=True,
            evidence_required=needs_evidence,
            evidence_present=evidence_ok,
        )

    if target not in allowed_transitions(current):
        return _reject(
            from_state=current,
            to_state=target,
            reason=f"Transition from {STATE_LABELS[current]} to {STATE_LABELS[target]} is not allowed.",
            evidence_required=needs_evidence,
            evidence_present=evidence_ok,
        )

    if target == APPROVED_FOR_SUBMISSION and not owner_authorized:
        return _reject(
            from_state=current,
            to_state=target,
            reason="Owner authorization is required before Approved for submission.",
            owner_auth_required=True,
            evidence_required=False,
            evidence_present=evidence_ok,
        )

    if needs_evidence and not evidence_ok:
        return _reject(
            from_state=current,
            to_state=target,
            reason=(
                "Transport/portal evidence is required before claiming "
                f"{STATE_LABELS[target]}."
            ),
            evidence_required=True,
            evidence_present=False,
            details={"accepted_evidence_kinds": sorted(EVIDENCE_KINDS)},
        )

    return TransitionResult(
        ok=True,
        from_state=current,
        to_state=target,
        label=STATE_LABELS[target],
        reason="Transition allowed.",
        evidence_required=needs_evidence,
        evidence_present=evidence_ok,
        owner_auth_required=target == APPROVED_FOR_SUBMISSION,
        details={},
    )


def transition(
    from_state: str,
    to_state: str,
    *,
    evidence: SubmissionEvidence | dict[str, Any] | None = None,
    owner_authorized: bool = False,
    batch_size: int = 1,
    signing_contract: bool = False,
) -> TransitionResult:
    """Apply policy checks and return the result; raises on failure."""
    result = can_transition(
        from_state,
        to_state,
        evidence=evidence,
        owner_authorized=owner_authorized,
        batch_size=batch_size,
        signing_contract=signing_contract,
    )
    if not result.ok:
        raise SubmissionStateError(result.reason, status_code=409)
    return result


def initial_state() -> str:
    return DRAFT_PREPARED


def state_catalog() -> list[dict[str, Any]]:
    return [
        {
            "state": state,
            "label": STATE_LABELS[state],
            "allowed_next": sorted(SUBMISSION_TRANSITIONS[state]),
            "requires_transport_evidence": requires_transport_evidence(state)
            if state != SUBMISSION_ATTEMPTED
            else True,
            "terminal": not SUBMISSION_TRANSITIONS[state],
        }
        for state in SUBMISSION_STATES
    ]


def guard_no_mass_submission(application_ids: list[str] | tuple[str, ...] | None) -> None:
    ids = [str(item).strip() for item in (application_ids or []) if str(item).strip()]
    if len(ids) > MAX_SUBMISSION_BATCH:
        raise SubmissionStateError(
            "Mass submissions are prohibited; submit one application at a time.",
            status_code=409,
        )


def guard_no_unsigned_contract(*, owner_authorized: bool, signing_contract: bool) -> None:
    if signing_contract and not owner_authorized:
        raise SubmissionStateError(
            "Contract signing requires explicit owner authorization.",
            status_code=403,
        )
