"""Review-only interoperability adapter; no native SDK or device connection."""
from dataclasses import dataclass
from datetime import datetime
from app.modules.lifesaver.observation_quality import assess

CANDIDATE_CHANNELS = frozenset({
    "apple_healthkit", "android_health_connect", "bluetooth_health",
    "amicor_watch", "amicor_glasses", "amicor_home_hub", "authorized_vendor_api",
})
UNITS = {
    "blood_pressure": {"mmHg"}, "glucose": {"mg/dL"},
    "oxygen_saturation": {"%"}, "heart_rate": {"bpm"},
    "temperature": {"C", "F"}, "weight": {"lb"}, "activity": {"steps"},
}

@dataclass(frozen=True)
class SyntheticDevice:
    organization_id: str
    profile_id: str
    device_id: str
    channel: str

def preview_observation(device, *, organization_id, profile_id, device_id,
                        synthetic_consent, measurement_type, value, unit,
                        captured_at, received_at, value_secondary=None,
                        prior_fingerprints=(), latest_captured_at=None):
    expected = (device.organization_id, device.profile_id, device.device_id)
    if any(not isinstance(x, str) or not x.strip() for x in expected):
        raise ValueError("Missing device identity")
    if expected != (organization_id, profile_id, device_id):
        raise PermissionError("Device scope mismatch")
    if synthetic_consent is not True:
        raise PermissionError("Synthetic consent required")
    if device.channel not in CANDIDATE_CHANNELS:
        raise ValueError("Unsupported candidate channel")
    if measurement_type not in UNITS or unit not in UNITS[measurement_type]:
        raise ValueError("Unsupported measurement or unit")
    if any(not isinstance(t, datetime) or t.utcoffset() is None
           for t in (captured_at, received_at)):
        raise ValueError("Explicit timezone-aware timestamps required")
    assessment = assess(measurement_type=measurement_type, value=value,
                        value_secondary=value_secondary, unit=unit,
                        source="connected_simulated", captured_at=captured_at,
                        received_at=received_at, prior_fingerprints=prior_fingerprints,
                        latest_captured_at=latest_captured_at)
    result = assessment.as_dict()
    result.update(simulation=True, simulated=True, trusted=False,
                  would_alert=False, external_connected=False,
                  clinician_delivered=False, candidate_channel=device.channel)
    return result

# Real adapters require native SDK permissions, verified device provenance,
# subject binding, revocation, durable replay protection, validated units,
# clinical safety review and authorized delivery. No fetal measurements enabled.
