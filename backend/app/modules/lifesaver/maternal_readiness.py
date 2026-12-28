"""Maternal care V3 review contract. No clinical decisions or live device access."""
from dataclasses import dataclass

RELEASE_STOP = True

ROUTINE_CARE_CANDIDATES = (
    "pregnancy_timeline", "maternal_readings", "symptom_journal",
    "fetal_movement_journal", "prenatal_lab_coordination",
    "prenatal_appointments", "postpartum_followup",
    "newborn_feeding_records", "pediatric_appointments",
)

@dataclass(frozen=True)
class FetalDeviceReadiness:
    regulatory_authorization_verified: bool = False
    manufacturer_interface_verified: bool = False
    clinician_protocol_accepted: bool = False
    operator_training_verified: bool = False
    secure_delivery_verified: bool = False
    clinical_review_verified: bool = False

    def blockers(self) -> tuple[str, ...]:
        return tuple(name for name in (
            "regulatory_authorization_verified", "manufacturer_interface_verified",
            "clinician_protocol_accepted", "operator_training_verified",
            "secure_delivery_verified", "clinical_review_verified",
        ) if getattr(self, name) is not True)

    def live_enabled(self) -> bool:
        return False  # No live fetal monitoring on this review branch.
