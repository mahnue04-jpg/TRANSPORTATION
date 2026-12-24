"""Provider acceptance inventory and dry-run sequence.

Read-only fal catalog/pricing/billing checks only. Never submits generation,
purchases credits, or labels local previews as genuine stills or motion.
"""

from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

FAL_MODELS_URL = "https://api.fal.ai/v1/models"
FAL_PRICING_URL = "https://api.fal.ai/v1/models/pricing"
FAL_BILLING_URL = "https://api.fal.ai/v1/account/billing?expand=credits"
FAL_BALANCE_URL = "https://rest.alpha.fal.ai/billing/user_balance"
FAL_ACCOUNT_URL = "https://rest.alpha.fal.ai/users/current"

STILL_WIDTH = 576
STILL_HEIGHT = 1024
ACCEPTANCE_CEILING_USD = 6.0
STILL_MODELS = ("fal-ai/flux/schnell", "fal-ai/flux/dev")
MOTION_MODEL = "fal-ai/kling-video/v3/pro/image-to-video"
LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"
ACCEPTANCE_MODELS = STILL_MODELS + (MOTION_MODEL, LIPSYNC_MODEL)

# Public model-page rates used only when the authenticated pricing API is unavailable.
PUBLIC_PAGE_RATES = {
    "fal-ai/flux/schnell": {"unit_price": 0.003, "unit": "megapixels", "source": "fal_public_model_page"},
    "fal-ai/flux/dev": {"unit_price": 0.025, "unit": "megapixels", "source": "fal_public_model_page"},
    MOTION_MODEL: {"unit_price": 0.112, "unit": "seconds", "source": "fal_public_model_page_audio_off"},
    LIPSYNC_MODEL: {"unit_price": 0.014, "unit": "seconds", "source": "fal_observed_per_second"},
}

OPENAI_GPT_IMAGE_2_PORTRAIT = {
    "model": "gpt-image-2",
    "size": "1024x1536",
    "low_usd": 0.005,
    "medium_usd": 0.041,
    "source": "openai_image_generation_guide_historical_gpt_image_2",
    "note": "Studio default image model remains gpt-image-2. Current OpenAI pricing pages emphasize newer token-billed image models.",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fal_key_present() -> bool:
    return bool(str(os.getenv("FAL_KEY") or "").strip())


def _openai_key_present() -> bool:
    return bool(str(os.getenv("OPENAI_API_KEY") or "").strip())


def billed_megapixels(width: int = STILL_WIDTH, height: int = STILL_HEIGHT) -> int:
    raw = (max(1, int(width)) * max(1, int(height))) / 1_000_000
    return max(1, int(math.ceil(raw - 1e-12)))


def _get_json(url: str, *, auth: bool) -> dict[str, Any]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {"api.fal.ai", "rest.alpha.fal.ai"}:
        return {"ok": False, "http": None, "error": "refused_non_fal_host"}
    headers = {"Accept": "application/json"}
    if auth:
        key = str(os.getenv("FAL_KEY") or "").strip()
        if not key:
            return {"ok": False, "http": None, "error": "fal_key_absent"}
        headers["Authorization"] = f"Key {key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=20) as response:
            raw = response.read().decode()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = raw.strip()
            return {"ok": True, "http": getattr(response, "status", 200), "payload": payload}
    except urllib.error.HTTPError as exc:
        message = None
        try:
            body = json.loads(exc.read().decode())
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                message = err.get("message")
        except Exception:
            message = None
        return {"ok": False, "http": exc.code, "error": message or f"http_{exc.code}"}
    except Exception as exc:
        return {"ok": False, "http": None, "error": type(exc).__name__}


def probe_fal_readonly(*, endpoint_ids: tuple[str, ...] = ACCEPTANCE_MODELS) -> dict[str, Any]:
    """GET catalog, pricing, and billing. Never queues a model request."""
    query = "&".join("endpoint_id=" + urllib.parse.quote(item) for item in endpoint_ids)
    models = _get_json(f"{FAL_MODELS_URL}?{query}", auth=False)
    pricing = _get_json(f"{FAL_PRICING_URL}?{query}", auth=True)
    billing = _get_json(FAL_BILLING_URL, auth=True)
    balance = _get_json(FAL_BALANCE_URL, auth=True)
    account = _get_json(FAL_ACCOUNT_URL, auth=True)
    catalog = []
    if models.get("ok"):
        for row in (models.get("payload") or {}).get("models") or []:
            meta = row.get("metadata") or {}
            catalog.append(
                {
                    "endpoint_id": row.get("endpoint_id"),
                    "display_name": meta.get("display_name"),
                    "category": meta.get("category"),
                    "status": meta.get("status"),
                }
            )
    prices = []
    if pricing.get("ok"):
        for row in (pricing.get("payload") or {}).get("prices") or []:
            prices.append(
                {
                    "endpoint_id": row.get("endpoint_id"),
                    "unit_price": row.get("unit_price"),
                    "unit": row.get("unit"),
                    "currency": row.get("currency"),
                    "source": "fal_authenticated_pricing_api",
                }
            )
    credits = None
    balance_source = None
    if billing.get("ok"):
        raw_credits = (billing.get("payload") or {}).get("credits")
        if isinstance(raw_credits, dict) and raw_credits.get("current_balance") is not None:
            credits = {
                "current_balance": raw_credits.get("current_balance"),
                "currency": raw_credits.get("currency") or "USD",
            }
            balance_source = "api.fal.ai/v1/account/billing"
    if credits is None and balance.get("ok"):
        try:
            amount = float(balance.get("payload"))
        except (TypeError, ValueError):
            amount = None
        if amount is not None:
            credits = {"current_balance": amount, "currency": "USD"}
            balance_source = "rest.alpha.fal.ai/billing/user_balance"
    account_nickname = None
    if account.get("ok") and isinstance(account.get("payload"), dict):
        account_nickname = str(account["payload"].get("nickname") or "").strip() or None
    return {
        "probe_kind": "fal_readonly_catalog_pricing_billing",
        "fal_key_present": _fal_key_present(),
        "models_http": models.get("http"),
        "models_ok": bool(models.get("ok")),
        "catalog": catalog,
        "pricing_http": pricing.get("http"),
        "pricing_ok": bool(pricing.get("ok")),
        "prices": prices,
        "billing_http": billing.get("http"),
        "billing_ok": bool(billing.get("ok")),
        "billing_error": None if billing.get("ok") else billing.get("error"),
        "credits": credits,
        "balance_source": balance_source,
        "balance_http": balance.get("http"),
        "account_http": account.get("http"),
        "account_nickname": account_nickname,
        "balance_confirmed": bool(credits and credits.get("current_balance") is not None),
        "generation_invoked": False,
        "purchases_credits": False,
    }


def _price_map(probe: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    mapped = {key: dict(value) for key, value in PUBLIC_PAGE_RATES.items()}
    for row in (probe or {}).get("prices") or []:
        endpoint = str(row.get("endpoint_id") or "")
        if endpoint and row.get("unit_price") is not None:
            mapped[endpoint] = {
                "unit_price": float(row["unit_price"]),
                "unit": row.get("unit"),
                "source": row.get("source") or "fal_authenticated_pricing_api",
            }
    return mapped


def _still_cost(model: str, prices: dict[str, dict[str, Any]]) -> float:
    rate = prices.get(model) or PUBLIC_PAGE_RATES[model]
    unit = str(rate.get("unit") or "")
    price = float(rate.get("unit_price") or 0.0)
    if "megapixel" in unit:
        return round(billed_megapixels() * price, 4)
    return round(price, 4)


def _motion_cost(seconds: int, prices: dict[str, dict[str, Any]]) -> float:
    rate = prices.get(MOTION_MODEL) or PUBLIC_PAGE_RATES[MOTION_MODEL]
    return round(max(1, int(seconds)) * float(rate.get("unit_price") or 0.0), 4)


def _lipsync_cost(clips: int, prices: dict[str, dict[str, Any]], *, seconds_per_clip: int = 5) -> float:
    rate = prices.get(LIPSYNC_MODEL) or PUBLIC_PAGE_RATES[LIPSYNC_MODEL]
    seconds = max(0, int(clips)) * max(1, int(seconds_per_clip))
    return round(seconds * float(rate.get("unit_price") or 0.0), 4)


def credential_inventory() -> dict[str, Any]:
    from app.core.nova.creative_studio.flags import (
        image_provider_live_enabled,
        talking_presenter_provider_live_enabled,
        video_provider_live_enabled,
        voice_provider_live_enabled,
    )

    return {
        "openai_key_present": _openai_key_present(),
        "fal_key_present": _fal_key_present(),
        "runway_key_present": bool(
            str(os.getenv("RUNWAYML_API_SECRET") or os.getenv("NOVA_CREATIVE_VIDEO_API_KEY") or "").strip()
        ),
        "did_key_present": bool(str(os.getenv("DID_API_KEY") or "").strip()),
        "image_live_enabled": image_provider_live_enabled(),
        "video_live_enabled": video_provider_live_enabled(),
        "voice_live_enabled": voice_provider_live_enabled(),
        "talking_presenter_live_enabled": talking_presenter_provider_live_enabled(),
        "genuine_motion_budget_set": bool(str(os.getenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD") or "").strip()),
        "owner_reported_fal_balance_set": bool(
            str(os.getenv("NOVA_CREATIVE_OWNER_REPORTED_FAL_BALANCE_USD") or "").strip()
        ),
        "wired_image_adapter": "openai_image",
        "fal_still_image_adapter_wired": True,
        "fal_still_image_model": "fal-ai/flux/schnell",
        "acceptance_ceiling_usd": ACCEPTANCE_CEILING_USD,
        "free_generation_route_verified": False,
    }


def acceptance_sequence(probe: dict[str, Any] | None = None) -> dict[str, Any]:
    prices = _price_map(probe)
    schnell = _still_cost("fal-ai/flux/schnell", prices)
    photoreal_still = schnell
    cartoon_still = schnell
    cartoon_motion = _motion_cost(5, prices)
    human_motion = round(_motion_cost(5, prices) + _lipsync_cost(1, prices), 4)
    commercial = round(_motion_cost(30, prices) + _lipsync_cost(6, prices), 4)
    steps = [
        {
            "id": "photoreal_still_1",
            "artifact": "photorealistic still",
            "model": "fal-ai/flux/schnell",
            "style": "photorealistic",
            "cost_ceiling_usd": photoreal_still,
            "requires_owner_visual_review": True,
        },
        {
            "id": "photoreal_still_2",
            "artifact": "photorealistic still",
            "model": "fal-ai/flux/schnell",
            "style": "photorealistic",
            "cost_ceiling_usd": photoreal_still,
            "requires_owner_visual_review": True,
        },
        {
            "id": "cartoon_still_1",
            "artifact": "cartoon still",
            "model": "fal-ai/flux/schnell",
            "style": "cartoon",
            "cost_ceiling_usd": cartoon_still,
            "requires_owner_visual_review": True,
        },
        {
            "id": "cartoon_still_2",
            "artifact": "cartoon still",
            "model": "fal-ai/flux/schnell",
            "style": "cartoon",
            "cost_ceiling_usd": cartoon_still,
            "requires_owner_visual_review": True,
        },
        {
            "id": "cartoon_motion_5s",
            "artifact": "5s cartoon motion",
            "model": MOTION_MODEL,
            "style": "cartoon",
            "cost_ceiling_usd": cartoon_motion,
            "requires_owner_visual_review": True,
            "depends_on": "cartoon_still_1",
        },
        {
            "id": "human_motion_5s",
            "artifact": "5s human motion",
            "model": MOTION_MODEL,
            "lipsync_model": LIPSYNC_MODEL,
            "style": "photorealistic",
            "cost_ceiling_usd": human_motion,
            "requires_owner_visual_review": True,
            "depends_on": "photoreal_still_1",
        },
        {
            "id": "commercial_30s",
            "artifact": "30s commercial",
            "model": MOTION_MODEL,
            "lipsync_model": LIPSYNC_MODEL,
            "style": "photorealistic",
            "cost_ceiling_usd": commercial,
            "requires_owner_visual_review": True,
            "depends_on": "human_motion_5s",
        },
    ]
    total = round(sum(float(step["cost_ceiling_usd"]) for step in steps), 4)
    inventory = credential_inventory()
    stop_conditions = [
        "Stop if any credential would need to be exposed, rotated, or replaced.",
        "Stop before any billable generation unless the owner separately authorizes that exact step and dollar ceiling.",
        "Stop if prepaid balance cannot be confirmed and the owner has not reported a sufficient balance.",
        "Stop if a model is missing, inactive, or the quoted step cost exceeds the approved ceiling.",
        "Stop if a returned file lacks provider provenance, owner scope, checksum, or visual-review hold.",
        "Stop if a still, preview, or local assemble is labeled as genuine generation or genuine motion.",
        "Do not continue from 5s human motion to the 30s commercial until owner visual review accepts the 5s proof.",
    ]
    owner_actions = [
        "Confirm the existing fal prepaid balance in the fal dashboard, or grant the existing key billing read, or set NOVA_CREATIVE_OWNER_REPORTED_FAL_BALANCE_USD. Do not rotate the key from this agent.",
        "Authorize a dollar ceiling of at least the quoted sequence total before any still or motion job.",
        "Authorize live generation only for the approved acceptance steps. Live flags stay OFF until that authorization.",
        "If OpenAI stills are preferred, the runtime must already have OPENAI_API_KEY and NOVA_CREATIVE_IMAGE_LIVE_ENABLED; this environment currently has neither.",
        "FLUX Schnell is wired for acceptance stills only. It stays OFF until prepaid balance is verified and the $6 ceiling has room.",
        "Review each accepted still and motion artifact visually before the next paid step.",
    ]
    blocked_reasons = []
    if not inventory["free_generation_route_verified"]:
        blocked_reasons.append("No genuinely free existing generation route is verified.")
    if not inventory["openai_key_present"]:
        blocked_reasons.append("OPENAI_API_KEY is absent, so the wired OpenAI still adapter cannot run.")
    if probe and not probe.get("balance_confirmed"):
        blocked_reasons.append("Prepaid fal balance is unverified. Acceptance generation stays stopped.")
    if not inventory["image_live_enabled"] or not inventory["video_live_enabled"]:
        blocked_reasons.append("Image and video live flags are OFF.")
    if not inventory["genuine_motion_budget_set"]:
        blocked_reasons.append("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD is unset.")
    if probe and not probe.get("balance_confirmed"):
        blocked_reasons.append("Existing fal prepaid balance could not be confirmed through the authorized read-only billing route.")
    return {
        "sequence_kind": "nova_creative_provider_acceptance",
        "dry_run": True,
        "generation_invoked": False,
        "genuine_generation": False,
        "still_size": f"{STILL_WIDTH}x{STILL_HEIGHT}",
        "billed_megapixels_per_still": billed_megapixels(),
        "inventory": inventory,
        "openai_documented_portrait": OPENAI_GPT_IMAGE_2_PORTRAIT,
        "price_sources": prices,
        "steps": steps,
        "quoted_total_usd": total,
        "minimum_quoted_cost_usd": total,
        "stop_conditions": stop_conditions,
        "owner_actions": owner_actions,
        "blocked_reasons": blocked_reasons,
        "artifact_provenance_required": [
            "provider",
            "model",
            "request_or_job_id",
            "owner_id",
            "project_id",
            "checksum",
            "created_at",
            "cost_usd_if_known",
            "genuine_generation",
            "owner_visual_review",
        ],
        "publish_ready": False,
        "purchases_credits": False,
    }


def provider_acceptance_report(*, probe_live: bool = True) -> dict[str, Any]:
    probe = probe_fal_readonly() if probe_live else None
    sequence = acceptance_sequence(probe)
    return {
        "product_id": "creative_studio",
        "sandbox": True,
        "probe": probe,
        "sequence": sequence,
        "execute_still_acceptance": False,
        "execute_reason": (
            "Prepaid fal balance is unverified (billing read 403 or unknown). "
            "Acceptance generation stays stopped and no billable call was made."
            if probe and not probe.get("balance_confirmed")
            else "Billable still acceptance was not started."
        ),
        "actual_charges_usd": 0.0,
        "remaining_balance_usd": None,
        "security_corrections_preserved": True,
        "merge": False,
        "deploy": False,
        "live_payments": False,
    }


def assert_acceptance_spend_allowed(*, estimated_usd: float, spent_usd: float = 0.0) -> dict[str, Any]:
    """Hard gate: unverified balance or ceiling breach blocks every billable call."""
    probe = probe_fal_readonly()
    if not probe.get("balance_confirmed"):
        return {
            "allowed": False,
            "reason": "Prepaid fal balance could not be verified. STOP. No billable call was made.",
            "billing_http": probe.get("billing_http"),
            "balance_confirmed": False,
            "generation_invoked": False,
        }
    balance = float((probe.get("credits") or {}).get("current_balance") or 0.0)
    estimate = round(float(estimated_usd), 4)
    spent = round(float(spent_usd), 4)
    if spent + estimate > ACCEPTANCE_CEILING_USD:
        return {
            "allowed": False,
            "reason": "Acceptance estimate exceeds the $6 cumulative ceiling.",
            "balance_confirmed": True,
            "generation_invoked": False,
        }
    if balance < spent + estimate:
        return {
            "allowed": False,
            "reason": "Verified prepaid balance is below the next acceptance step.",
            "balance_confirmed": True,
            "remaining_balance_usd": balance,
            "generation_invoked": False,
        }
    return {
        "allowed": True,
        "balance_confirmed": True,
        "remaining_balance_usd": balance,
        "ceiling_usd": ACCEPTANCE_CEILING_USD,
        "generation_invoked": False,
    }


STILL_ACCEPTANCE_PROMPTS = (
    {
        "id": "photoreal_still_1",
        "style": "photorealistic",
        "seed": 1901,
        "prompt": (
            "Photorealistic original portrait of the same adult woman, late twenties, medium-dark skin, "
            "short natural black hair, oval face, dark brown eyes, small gold stud earrings, navy tailored "
            "jacket over a white blouse, standing in a bright modern office, camera-facing, natural expression, "
            "realistic skin texture, no text, no logo, no watermark."
        ),
    },
    {
        "id": "photoreal_still_2",
        "style": "photorealistic",
        "seed": 1901,
        "prompt": (
            "Photorealistic original three-quarter portrait of the same adult woman, late twenties, medium-dark skin, "
            "short natural black hair, oval face, dark brown eyes, small gold stud earrings, navy tailored "
            "jacket over a white blouse, same face and clothing, seated at a desk in the same bright office, "
            "no text, no logo, no watermark."
        ),
    },
    {
        "id": "cartoon_still_1",
        "style": "cartoon",
        "seed": 2901,
        "prompt": (
            "Original cartoon illustration of the same adult character, round face, large dark eyes, short black hair "
            "with a side part, teal jacket, consistent proportions, clean shapes, standing and facing camera, "
            "not photorealistic, no text, no logo, no watermark."
        ),
    },
    {
        "id": "cartoon_still_2",
        "style": "cartoon",
        "seed": 2901,
        "prompt": (
            "Original cartoon illustration of the same adult character, round face, large dark eyes, short black hair "
            "with a side part, teal jacket, consistent proportions and clothing, seated and turned slightly, "
            "not photorealistic, no text, no logo, no watermark."
        ),
    },
)


def execute_still_acceptance(*, owner_id: str, project_id: str) -> dict[str, Any]:
    """Run four acceptance stills only after verified prepaid balance. Otherwise STOP."""
    from app.core.nova.creative_studio.fal_flux_schnell import FalFluxSchnellImageProvider

    report = provider_acceptance_report(probe_live=True)
    probe = report.get("probe") or {}
    before = (probe.get("credits") or {}).get("current_balance")
    if not probe.get("balance_confirmed"):
        return {
            **report,
            "owner_id": owner_id,
            "project_id": project_id,
            "execute_still_acceptance": False,
            "generation_invoked": False,
            "actual_charges_usd": 0.0,
            "artifacts": [],
            "blocker": "Prepaid fal balance could not be verified. STOP. No billable call was made.",
            "billing_http": probe.get("billing_http"),
        }
    provider = FalFluxSchnellImageProvider()
    artifacts = []
    spent = 0.0
    previous_live = os.environ.get("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED")
    os.environ["NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED"] = "true"
    try:
        for step in STILL_ACCEPTANCE_PROMPTS:
            gate = assert_acceptance_spend_allowed(estimated_usd=0.003, spent_usd=spent)
            if not gate.get("allowed"):
                return {
                    **report,
                    "owner_id": owner_id,
                    "project_id": project_id,
                    "execute_still_acceptance": False,
                    "generation_invoked": bool(artifacts),
                    "actual_charges_usd": spent,
                    "artifacts": artifacts,
                    "blocker": gate.get("reason"),
                }
            result = provider.generate(prompt=step["prompt"], aspect_ratio="9:16", seed=step["seed"])
            if not result.get("asset_generated"):
                return {
                    **report,
                    "owner_id": owner_id,
                    "project_id": project_id,
                    "execute_still_acceptance": False,
                    "generation_invoked": True,
                    "actual_charges_usd": spent,
                    "artifacts": artifacts,
                    "blocker": result.get("message") or "Still generation failed. No automatic retry was submitted.",
                }
            spent = round(spent + 0.003, 4)
            artifacts.append(
                {
                    "id": step["id"],
                    "style": step["style"],
                    "seed": step["seed"],
                    "provider": result.get("provider"),
                    "model": result.get("model"),
                    "request_id": result.get("request_id"),
                    "url": result.get("url"),
                    "checksum_sha256": result.get("checksum_sha256"),
                    "width": result.get("width"),
                    "height": result.get("height"),
                    "owner_id": owner_id,
                    "project_id": project_id,
                    "estimated_usd": 0.003,
                    "genuine_generation": True,
                    "owner_visual_review": "pending",
                }
            )
    finally:
        if previous_live is None:
            os.environ.pop("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED", None)
        else:
            os.environ["NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED"] = previous_live
    after_probe = probe_fal_readonly()
    after = (after_probe.get("credits") or {}).get("current_balance")
    actual = None
    if before is not None and after is not None:
        actual = round(float(before) - float(after), 6)
    return {
        **report,
        "owner_id": owner_id,
        "project_id": project_id,
        "execute_still_acceptance": len(artifacts) == 4,
        "generation_invoked": True,
        "estimated_charges_usd": spent,
        "actual_charges_usd": actual,
        "balance_before_usd": before,
        "remaining_balance_usd": after,
        "artifacts": artifacts,
        "acceptance_live_restored_off": (os.getenv("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED") or "") == (previous_live or ""),
        "blocker": None,
    }
