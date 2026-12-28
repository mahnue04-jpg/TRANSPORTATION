"""V3 review-only partner readiness contract; no network or patient data."""
from dataclasses import dataclass

RELEASE_STOP = True

@dataclass(frozen=True)
class LaboratoryReadiness:
    partner_authorized: bool = False
    sandbox_verified: bool = False
    privacy_agreement_verified: bool = False
    clinical_workflow_accepted: bool = False
    identity_matching_verified: bool = False
    result_delivery_verified: bool = False

    def blockers(self) -> tuple[str, ...]:
        return tuple(name for name in (
            "partner_authorized", "sandbox_verified",
            "privacy_agreement_verified", "clinical_workflow_accepted",
            "identity_matching_verified", "result_delivery_verified",
        ) if getattr(self, name) is not True)

    def live_enabled(self) -> bool:
        return False  # Review branch: release requires separate owner-approved implementation.

HOME_COLLECTION_CANDIDATES = (
    "urine", "oral_swab", "saliva", "approved_fingerstick_blood",
    "provider_arranged_blood_collection", "other_approved_specimen",
)
# Candidate categories are not approved kits or active clinical services.
