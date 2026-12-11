"""Reusable Genova 30s fal/Kling commercial production engine.

Customer-facing Studio path for photoreal presenter commercials:
  prepare → quote → authorize → generate scenes → lipsync → assemble → export.

Does not enable LIVE Stripe. Does not spend on movie/cartoon/drama templates.
Hard spend ceilings are enforced by the caller ledger before each paid POST.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.nova.creative_studio.cinematic_engine import pronunciation_lexicon
from app.core.nova.creative_studio.fal_diagnostic import fal_first_shot_diagnostic
from app.core.nova.creative_studio.kling import LIPSYNC_MODEL, MODEL
from app.core.nova.creative_studio.studio_checkout import RENDER_COST_CEILING_USD

GENOVA_30S_MAX_COST_USD = Decimal(str(RENDER_COST_CEILING_USD))  # $8.00
SHOT_COUNT = 6
SHOT_SECONDS = 5
I2V_USD_PER_SECOND = Decimal("0.07")
LIPSYNC_USD_PER_UNIT = Decimal("0.014")
FLUX_USD_PER_MP = Decimal("0.003")

GENOVA_IDENTITY_LOCK = (
    "Same young adult African-American woman as the approved Genova plate: late twenties, "
    "warm brown complexion, natural coily dark hair at shoulder length, oval face, "
    "professional navy blazer and matching trousers with a light blouse and dark closed-toe "
    "heels, consistent facial features hair and skin across every frame"
)

FULL_BODY_STILL_PROMPT = (
    f"Photorealistic full-body standing portrait, {GENOVA_IDENTITY_LOCK}, "
    "head-to-toe framing with both shoes fully visible, standing in a modern executive office "
    "with glass walls wood floor and soft daylight, confident welcoming expression, "
    "realistic skin texture, cinematic professional lighting, shallow depth of field, "
    "vertical 9:16 composition, no text, no logos, no watermarks, no illustration"
)

COMMERCIAL_SCRIPT_LINES: tuple[str, ...] = (
    "Meet AMICOR Nova — your AI workspace for everyday business work.",
    "Bring freight, creative, and growth into one trusted place.",
    "Plan the work with clarity across every team.",
    "Prove the quality before you ship.",
    "Deliver with owner control at every step.",
    "Start with Nova today at getamicor.com.",
)

COMMERCIAL_CAPTION_LINES: tuple[str, ...] = (
    "Meet AMICOR Nova — your AI workspace for everyday business work.",
    "Bring freight, creative, and growth into one trusted place.",
    "Plan the work with clarity across every team.",
    "Prove the quality before you ship.",
    "Deliver with owner control at every step.",
    "Start with Nova today at getamicor.com.",
)

SHOT_MOTION_PROMPTS: tuple[str, ...] = (
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, walks naturally toward the "
        "camera in a modern executive office, full-body framing including shoes, natural gait "
        "and arm swing, welcoming facial expression while speaking, smooth follow shot, "
        "professional lighting, 5 seconds, no text, no logos"
    ),
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, stands then takes a short "
        "step while gesturing with open hands presenting the workspace concept, full-body "
        "including shoes, natural facial movement while speaking, modern glass office, "
        "5 seconds, no text, no logos"
    ),
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, walks parallel to glass "
        "office walls with natural gestures, full-body framing including shoes, calm "
        "professional expression while speaking, subtle dolly, 5 seconds, no text, no logos"
    ),
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, faces camera with confident "
        "professional expression, slight step forward, natural mouth and facial movement "
        "while speaking, full-body including shoes, executive office, 5 seconds, no text, no logos"
    ),
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, walks toward camera with "
        "purposeful gestures emphasizing control and delivery, full-body including shoes, "
        "natural facial movement, cinematic lighting, 5 seconds, no text, no logos"
    ),
    (
        f"Photoreal cinematic commercial, {GENOVA_IDENTITY_LOCK}, approaches camera with a "
        "warm professional smile and inviting hand gesture, full-body including shoes, "
        "natural facial movement while speaking the call to action, soft office light, "
        "5 seconds, no text, no logos"
    ),
)


def commercial_shot_plan() -> list[dict[str, Any]]:
    return [
        {
            "index": index,
            "duration_seconds": SHOT_SECONDS,
            "voiceover_text": line,
            "caption_text": caption,
            "motion_prompt": motion,
            "lip_sync_required": True,
            "identity_lock": GENOVA_IDENTITY_LOCK,
            "full_body_required": True,
        }
        for index, (line, caption, motion) in enumerate(
            zip(COMMERCIAL_SCRIPT_LINES, COMMERCIAL_CAPTION_LINES, SHOT_MOTION_PROMPTS),
            start=1,
        )
    ]


def quote_genova_commercial_30s(*, probe_pricing: bool = True) -> dict[str, Any]:
    """Prepare-only quote for the reusable 30s Genova commercial path."""
    pricing = fal_first_shot_diagnostic() if probe_pricing else {
        "price_usd_five_seconds": None,
        "endpoint_id": MODEL,
        "blockers": ["PRICING_NOT_PROBED"],
        "key_present": False,
    }
    try:
        i2v_5s = Decimal(str(pricing.get("price_usd_five_seconds"))) if pricing.get("price_usd_five_seconds") is not None else None
    except Exception:
        i2v_5s = None
    if i2v_5s is None:
        i2v_5s = I2V_USD_PER_SECOND * SHOT_SECONDS

    still_mp = Decimal(str((768 * 1344) / 1_000_000))
    still_est = (still_mp * FLUX_USD_PER_MP).quantize(Decimal("0.0001"))
    # Book lipsync conservatively as duration-seconds units per shot.
    lipsync_per_shot = (LIPSYNC_USD_PER_UNIT * SHOT_SECONDS).quantize(Decimal("0.0001"))
    motion_total = (i2v_5s * SHOT_COUNT).quantize(Decimal("0.01"))
    lipsync_total = (lipsync_per_shot * SHOT_COUNT).quantize(Decimal("0.01"))
    still_total = still_est  # one identity plate; retry reserved separately
    estimated = (motion_total + lipsync_total + still_total).quantize(Decimal("0.01"))
    retry_reserve = (i2v_5s + lipsync_per_shot + still_est).quantize(Decimal("0.01"))
    planned_ceiling = (estimated + retry_reserve).quantize(Decimal("0.01"))

    hard_blockers: list[str] = []
    soft_blockers: list[str] = []
    if not pricing.get("key_present"):
        hard_blockers.append("FAL_KEY_MISSING")
    # Diagnostic may flag unverified balance/permission without blocking a
    # controlled per-shot POST that re-checks five-second USD pricing.
    soft_only = {
        "MODEL_SUBMISSION_PERMISSION_UNVERIFIED",
        "ACCOUNT_BALANCE_UNVERIFIED",
        "PRIVATE_OBJECT_STORAGE_NOT_CONFIGURED",
    }
    for item in list(pricing.get("blockers") or []):
        if item in soft_only:
            soft_blockers.append(item)
        else:
            hard_blockers.append(item)
    if estimated > GENOVA_30S_MAX_COST_USD:
        hard_blockers.append("ESTIMATE_EXCEEDS_AUTHORIZED_MAXIMUM")
    if planned_ceiling > GENOVA_30S_MAX_COST_USD:
        hard_blockers.append("PLANNED_CEILING_EXCEEDS_AUTHORIZED_MAXIMUM")

    return {
        "schema": "nova_genova_commercial_30s_prepare_v1",
        "status": "READY_FOR_OWNER_AUTHORIZED_PRODUCTION" if not hard_blockers else "BLOCKED",
        "provider_request_submitted": False,
        "live_customer_payments": False,
        "procedural_animation_allowed": False,
        "movie_cartoon_drama_spend_allowed": False,
        "provider": {
            "vendor": "fal",
            "motion_model": MODEL,
            "lipsync_model": LIPSYNC_MODEL,
            "still_model": "fal-ai/flux/schnell",
            "shot_count": SHOT_COUNT,
            "shot_seconds": SHOT_SECONDS,
        },
        "identity": {
            "lock": GENOVA_IDENTITY_LOCK,
            "full_body_still_prompt": FULL_BODY_STILL_PROMPT,
            "preserve_approved_5s_proof": True,
        },
        "script": {
            "lines": list(COMMERCIAL_SCRIPT_LINES),
            "captions": list(COMMERCIAL_CAPTION_LINES),
            "pronunciation": pronunciation_lexicon(),
            "ending": "getamicor.com",
        },
        "shots": commercial_shot_plan(),
        "cost": {
            "currency": "USD",
            "i2v_usd_per_5s_shot": str(i2v_5s),
            "i2v_total_usd": str(motion_total),
            "lipsync_unit_price_usd": str(LIPSYNC_USD_PER_UNIT),
            "lipsync_booked_per_shot_usd": str(lipsync_per_shot),
            "lipsync_total_usd": str(lipsync_total),
            "still_est_usd": str(still_total),
            "estimated_total_usd": str(estimated),
            "retry_reserve_usd": str(retry_reserve),
            "planned_ceiling_usd": str(planned_ceiling),
            "authorized_maximum_usd": str(GENOVA_30S_MAX_COST_USD),
            "within_authorized_maximum": estimated <= GENOVA_30S_MAX_COST_USD,
            "horizontal_from_vertical_reencode_only": True,
            "provider_billing_guaranteed": False,
            "pricing_probe": {
                "checked_at": pricing.get("checked_at"),
                "price_status": pricing.get("price_status"),
                "endpoint_id": pricing.get("endpoint_id"),
            },
        },
        "workflow_steps": [
            "create_or_load_project",
            "lock_genova_identity_plate",
            "synthesize_narration_with_pronunciation",
            "authorize_spend_ledger",
            "generate_six_kling_i2v_shots",
            "apply_kling_lipsync_per_shot",
            "assemble_vertical_commercial",
            "derive_horizontal_without_regeneration",
            "burn_captions_and_end_card",
            "export_playback_download",
        ],
        "blockers": hard_blockers,
        "soft_blockers": soft_blockers,
    }
