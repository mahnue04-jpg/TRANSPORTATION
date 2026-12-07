"""Growth → Creative Studio bridge (prepare-only).

Converts an owner-approved Growth marketing strategy (SEO briefs + calendar)
into a Creative Studio commercial brief *request* package with storyboard
hints, caption drafts, and CTA copy.

Never submits paid generation, never calls Creative providers, never
outreaches customers, and never activates Stripe.
"""
from datetime import timezone
from urllib.parse import urlsplit

from .commerce_growth_service_offers import (
    AUDIT_ONE_TIME_MINOR,
    MONTHLY_MARKETING_MINOR,
)

_ALLOWED_OFFERS = frozenset(
    {"growth_website_audit_49", "growth_monthly_marketing_99"}
)
_DURATION_SECONDS = {15: True, 30: True, 60: True}
_HEADINGS_30 = ("Hook", "Problem", "Capabilities", "Process", "Progress", "CTA")
_WEIGHTS_30 = (5.0, 5.0, 6.0, 5.0, 5.0, 4.0)


def _require_aware(now):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")


def _clean_site(site_url):
    if not isinstance(site_url, str) or not site_url.strip():
        raise ValueError("Site URL required")
    parsed = urlsplit(site_url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("HTTPS site URL required")
    return site_url.strip()


def _strategy_fields(approved_strategy):
    if not isinstance(approved_strategy, dict):
        raise ValueError("Approved growth strategy required")
    # Accept owner-review packages, customer exports, or explicit approved wrappers.
    status = approved_strategy.get("status")
    if status not in {
        "OWNER_REVIEW",
        "OWNER_APPROVED",
        "CUSTOMER_EXPORT_READY",
        "STRATEGY_APPROVED",
    }:
        raise ValueError("Strategy must be owner-approved or export-ready")

    audit = approved_strategy.get("audit") if isinstance(approved_strategy.get("audit"), dict) else {}
    briefs = (
        approved_strategy.get("article_briefs")
        or audit.get("article_briefs")
        or ()
    )
    calendar = (
        approved_strategy.get("calendar")
        or audit.get("calendar")
        or ()
    )
    seo_report = approved_strategy.get("seo_report")
    site_url = approved_strategy.get("site_url") or audit.get("site_url")
    offer_id = approved_strategy.get("offer_id") or audit.get("offer_id")
    if not site_url:
        raise ValueError("Site URL required")
    if not offer_id:
        raise ValueError("Offer identifier required")
    if not isinstance(briefs, (tuple, list)) or not 1 <= len(briefs) <= 10:
        raise ValueError("One to ten article briefs required")
    if not isinstance(calendar, (tuple, list)) or not 1 <= len(calendar) <= 40:
        raise ValueError("Bounded marketing calendar required")
    cleaned_briefs = []
    for brief in briefs:
        if not isinstance(brief, dict) or "topic" not in brief:
            raise ValueError("Invalid article brief")
        topic = " ".join(str(brief["topic"]).split())
        if not 10 <= len(topic) <= 250:
            raise ValueError("Brief topic out of bounds")
        outline = brief.get("outline") or []
        if outline is not None and not isinstance(outline, (tuple, list)):
            raise ValueError("Invalid brief outline")
        cleaned_briefs.append(
            {
                "topic": topic,
                "evidence_url": brief.get("evidence_url"),
                "outline": [str(item)[:180] for item in list(outline)[:6]],
                "status": brief.get("status", "DRAFT_REQUIRES_REVIEW"),
            }
        )
    cleaned_calendar = []
    for row in calendar:
        if not isinstance(row, dict) or "day" not in row or "task" not in row:
            raise ValueError("Invalid calendar row")
        day = row["day"]
        if type(day) is not int or not 1 <= day <= 31:
            raise ValueError("Invalid calendar day")
        task = " ".join(str(row["task"]).split())
        if not task or len(task) > 250:
            raise ValueError("Invalid calendar task")
        cleaned_calendar.append({"day": day, "task": task})
    prioritized = (
        approved_strategy.get("prioritized_fixes")
        or audit.get("prioritized_fixes")
        or ()
    )
    seo_recommendations = (
        approved_strategy.get("seo_recommendations")
        or audit.get("seo_recommendations")
        or (seo_report or {}).get("recommendations")
        or ()
    )
    cleaned_fixes = []
    for item in list(prioritized)[:12]:
        if isinstance(item, dict):
            title = str(item.get("title") or item.get("fix") or item.get("issue") or "").strip()
            if title:
                cleaned_fixes.append({"title": title[:200], **{k: item.get(k) for k in ("page", "priority") if k in item}})
        elif isinstance(item, str) and item.strip():
            cleaned_fixes.append({"title": item.strip()[:200]})
    cleaned_recs = []
    for item in list(seo_recommendations)[:12]:
        if isinstance(item, dict):
            title = str(item.get("title") or item.get("recommendation") or item.get("issue") or "").strip()
            if title:
                cleaned_recs.append({"title": title[:200]})
        elif isinstance(item, str) and item.strip():
            cleaned_recs.append({"title": item.strip()[:200]})
    if not cleaned_recs and cleaned_fixes:
        cleaned_recs = list(cleaned_fixes)
    return {
        "briefs": cleaned_briefs,
        "calendar": cleaned_calendar,
        "seo_report": seo_report if isinstance(seo_report, dict) else None,
        "site_url": site_url,
        "offer_id": offer_id,
        "status": status,
        "prioritized_fixes": cleaned_fixes,
        "seo_recommendations": cleaned_recs,
    }


def _cta_for(site_url, offer_id):
    host = urlsplit(site_url).hostname or "getamicor.com"
    if offer_id == "growth_monthly_marketing_99":
        primary = f"Visit https://{host}/ to start a supervised monthly marketing pilot."
    else:
        primary = f"Visit https://{host}/ to request a supervised website growth audit."
    return {
        "primary": primary,
        "on_screen": host if host != "example.org" else "getamicor.com",
        "preferred_cta": primary,
    }


def _storyboard_hints(*, topic, briefs, calendar, cta, duration_target):
    key_points = [b["topic"] for b in briefs[:3]]
    first_tasks = [row["task"] for row in calendar[:3]]
    vo = {
        "Hook": f"Customers keep asking: {topic}",
        "Problem": (
            "Scattered website gaps and unanswered questions slow trust "
            "before a buyer ever reaches out."
        ),
        "Capabilities": (
            "Supervised SEO briefs, prioritized fixes, and a 30-day calendar "
            "turn observed evidence into clear next steps."
        ),
        "Process": (
            first_tasks[0]
            if first_tasks
            else "Owner review gates every customer-facing recommendation."
        ),
        "Progress": (
            f"Next focus: {key_points[1]}"
            if len(key_points) > 1
            else "Track approved website changes without ranking guarantees."
        ),
        "CTA": cta["primary"],
    }
    if duration_target == 15:
        headings = ("Hook", "Value", "CTA")
        weights = (3.0, 7.0, 5.0)
        vo["Value"] = vo["Capabilities"]
    elif duration_target == 60:
        headings = ("Hook", "Problem", "Capabilities", "Process", "Progress", "CTA")
        weights = (8.0, 12.0, 12.0, 12.0, 8.0, 8.0)
    else:
        headings = _HEADINGS_30
        weights = _WEIGHTS_30
    total = sum(weights)
    scenes = []
    elapsed = 0.0
    for index, (heading, weight) in enumerate(zip(headings, weights), start=1):
        seconds = round(duration_target * weight / total, 3)
        if index == len(headings):
            seconds = round(duration_target - elapsed, 3)
        elapsed += seconds
        line = vo[heading]
        scenes.append(
            {
                "index": index,
                "heading": heading,
                "description": line,
                "visual_prompt": (
                    f"Scene {index}/{len(headings)} — {heading}. "
                    f"Professional commercial still for topic: {topic}. "
                    f"Depict: {line}"
                ),
                "voiceover_text": line,
                "subtitle_text": line,
                "duration_seconds": seconds,
                "transition_note": "Gentle cut",
                "music_mood_note": "Optional low underscore; speech stays clear",
            }
        )
    return scenes


def bridge_nci_summary(package):
    """Thin NCI-facing bridge status via existing central interfaces."""
    return {
        "lane": "growth_to_creative_bridge",
        "mode": "PREPARE_ONLY",
        "bridge_status": package.get("status"),
        "offer_id": package.get("source", {}).get("offer_id"),
        "brief_ready": package.get("status") == "READY_FOR_CREATIVE_OWNER_REVIEW",
        "storyboard_hint_count": len(package.get("storyboard_hints") or ()),
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "customer_outreach_authorized": False,
        "publication_authorized": False,
        "verification": "unverified",
        "note": (
            "Read-only Growth→Creative bridge summary. Prepare-state only; "
            "not paid generation or outreach proof."
        ),
    }


def prepare_creative_commercial_brief_request(
    *,
    approved_strategy,
    now,
    owner_approved,
    brand_name="AMICOR",
    audience="local service buyers",
    objective="Convert website trust into supervised commercial inquiries",
    tone="clear and professional",
    style="modern commercial",
    duration_target=30,
    platform="generic",
    include_nci_summary=True,
):
    """Build a Creative Studio commercial brief request package (prepare-only)."""
    _require_aware(now)
    if owner_approved is not True:
        raise ValueError("Owner approval required before Creative bridge")
    if duration_target not in _DURATION_SECONDS:
        raise ValueError("Duration must be 15, 30, or 60 seconds")
    if not isinstance(brand_name, str) or not 2 <= len(brand_name.strip()) <= 80:
        raise ValueError("Brand name required")
    if not isinstance(audience, str) or not audience.strip() or len(audience) > 200:
        raise ValueError("Audience required")
    if not isinstance(objective, str) or not objective.strip() or len(objective) > 250:
        raise ValueError("Objective required")
    if not isinstance(platform, str) or not platform.strip() or len(platform) > 40:
        raise ValueError("Platform required")

    fields = _strategy_fields(approved_strategy)
    site_url = _clean_site(fields["site_url"] or "")
    offer_id = fields["offer_id"]
    if offer_id not in _ALLOWED_OFFERS:
        raise ValueError("Supported $49/$99 growth offer required")

    primary_topic = fields["briefs"][0]["topic"]
    key_points = [brief["topic"] for brief in fields["briefs"][:3]]
    for row in fields["calendar"][:2]:
        key_points.append(f"Day {row['day']}: {row['task']}")
    key_points = key_points[:6]

    cta = _cta_for(site_url, offer_id)
    storyboard_hints = _storyboard_hints(
        topic=primary_topic,
        briefs=fields["briefs"],
        calendar=fields["calendar"],
        cta=cta,
        duration_target=duration_target,
    )
    short_caption = (
        f"{brand_name.strip()}: supervised website growth next steps for {audience.strip()}. "
        f"{cta['on_screen']}"
    )
    long_caption = (
        f"{brand_name.strip()} prepares a supervised commercial from approved SEO briefs "
        f"and calendar work for {site_url}. Focus: {primary_topic}. "
        f"{cta['primary']}"
    )
    subtitle_lines = [scene["subtitle_text"] for scene in storyboard_hints]

    proposed_price = (
        AUDIT_ONE_TIME_MINOR
        if offer_id == "growth_website_audit_49"
        else MONTHLY_MARKETING_MINOR
    )
    seo_pages = None
    if fields["seo_report"] is not None:
        seo_pages = fields["seo_report"].get("pages_reviewed")

    package = {
        "schema_version": 1,
        "mode": "PREPARE_ONLY",
        "package_type": "growth_to_creative_commercial_brief_request",
        "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
        "destination": "creative_studio",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "creative_brief_request": {
            # Shape matches Creative Studio ContentBrief create payload fields.
            "topic": primary_topic,
            "audience": audience.strip(),
            "objective": objective.strip(),
            "tone": tone.strip() if isinstance(tone, str) else "clear and professional",
            "cta": cta["primary"],
            "style": style.strip() if isinstance(style, str) else "modern commercial",
            "key_points": key_points,
            "duration_target": duration_target,
            "platform": platform.strip(),
            "brand_name": brand_name.strip(),
        },
        "storyboard_hints": storyboard_hints,
        "captions": {
            "short_caption": short_caption[:500],
            "long_caption": long_caption[:1200],
            "subtitle_lines": subtitle_lines,
            "burn_in_authorized": False,
        },
        "cta": cta,
        "prioritized_fixes": list(fields.get("prioritized_fixes") or [])[:8],
        "seo_recommendations": list(fields.get("seo_recommendations") or [])[:8],
        "source": {
            "offer_id": offer_id,
            "proposed_price_minor": proposed_price,
            "site_url": site_url,
            "strategy_status": fields["status"],
            "brief_count": len(fields["briefs"]),
            "calendar_day_count": len(fields["calendar"]),
            "seo_pages_reviewed": seo_pages,
            "article_briefs": fields["briefs"],
            "calendar": fields["calendar"],
            "prioritized_fixes": list(fields.get("prioritized_fixes") or [])[:8],
            "seo_recommendations": list(fields.get("seo_recommendations") or [])[:8],
        },
        "handoff": {
            "create_brief_authorized": False,
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "requires_creative_owner_acceptance": True,
            "note": (
                "Package is a request for Creative Studio owner review. "
                "Growth does not create Studio projects or spend."
            ),
        },
        "owner_approved": True,
        "site_url": site_url,
        "article_briefs": fields["briefs"],
        "marketing_calendar": fields["calendar"],
        "director_import": {
            "compatible_with": "nova_ai_creative_director",
            "import_endpoint": "/api/nova/creative/director/growth-plan",
            "recommended_mode": "guided_studio",
            "duration_seconds": duration_target,
            "paid_generation_authorized": False,
            "publication_authorized": False,
            "note": (
                "Paste this package into Creative Studio → Nova AI Creative Director "
                "→ Import approved Growth strategy. Prepare-only; no auto spend."
            ),
        },
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "customer_outreach_authorized": False,
        "email_blast_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
        "stripe_live_authorized": False,
        "stripe_mode": "TEST",
        "production_ready": False,
        "independently_verified": False,
        "note": (
            "Prepare-only Growth→Creative commercial brief request. "
            "No paid generation, outreach, or LIVE Stripe."
        ),
    }
    if include_nci_summary:
        package["nci_summary"] = bridge_nci_summary(package)
    return package


def commercial_readiness_summary(
    *,
    now,
    intake_status=None,
    delivery_status=None,
    review_status=None,
    bridge_status=None,
    hosted_delivery_status=None,
    acceptance_status=None,
    stripe_mode="TEST",
):
    """Honest commercial-readiness block for NCI central summary."""
    _require_aware(now)
    if stripe_mode != "TEST":
        raise ValueError("Only TEST-mode commercial readiness is authorized")
    labels = {
        "intake": intake_status or "UNAVAILABLE",
        "delivery": delivery_status or "UNAVAILABLE",
        "review": review_status or "UNAVAILABLE",
        "creative_bridge": bridge_status or "UNAVAILABLE",
        "hosted_delivery": hosted_delivery_status or "UNAVAILABLE",
        "acceptance": acceptance_status or "UNAVAILABLE",
        "creative_director": (
            "RECORDED_UNVERIFIED"
            if (bridge_status or "") == "RECORDED_UNVERIFIED"
            else (bridge_status or "UNAVAILABLE")
        ),
    }
    recorded = any(v == "RECORDED_UNVERIFIED" for v in labels.values())
    return {
        "status": "STAGING_PREPARE_ONLY",
        "offers": {
            "growth_website_audit_49": {
                "proposed_price_minor": AUDIT_ONE_TIME_MINOR,
                "activation_status": "OWNER_REVIEW_REQUIRED",
            },
            "growth_monthly_marketing_99": {
                "proposed_price_minor": MONTHLY_MARKETING_MINOR,
                "activation_status": "OWNER_REVIEW_REQUIRED",
            },
        },
        "creative_director_integration": {
            "import_endpoint": "/api/nova/creative/director/growth-plan",
            "compatible_with": "nova_ai_creative_director",
            "status": labels["creative_director"],
            "paid_generation_authorized": False,
            "publication_authorized": False,
            "note": (
                "Approved Growth strategies import into Creative Director as editable "
                "commercial plans only. No auto spend or outreach."
            ),
        },
        "pipeline_labels": labels,
        "stripe_mode": "TEST",
        "stripe_live_authorized": False,
        "catalog_activation_authorized": False,
        "billing_authorized": False,
        "customer_outreach_authorized": False,
        "email_blast_authorized": False,
        "paid_generation_authorized": False,
        "production_ready": False,
        "customer_facing_launch_authorized": False,
        "independently_verified": False,
        "has_recorded_unverified_activity": recorded,
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "note": (
            "Commercial readiness is staging/prepare-only. "
            "$49/$99 remain TEST-only proposed offers."
        ),
    }
