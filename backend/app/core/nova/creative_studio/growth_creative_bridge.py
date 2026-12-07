"""Bridge approved Growth strategies into Creative commercial briefs.

Prepare-only. Does not fetch live sites, charge Stripe, render video, or publish.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.core.nova.creative_studio.commercial_templates import prepare_commercial_template


def build_commercial_brief_from_growth(
    *,
    growth_package: Mapping[str, Any] | None,
    owner_approved: bool = False,
) -> dict[str, Any]:
    package = dict(growth_package or {})
    blockers: list[str] = []
    approved = owner_approved is True or package.get("owner_approved") is True
    if not approved:
        blockers.append("GROWTH_OWNER_APPROVAL_REQUIRED")
    if package.get("auto_publish") is True or package.get("publication_authorized") is True:
        blockers.append("GROWTH_AUTO_PUBLISH_FORBIDDEN")
    if package.get("paid_generation_authorized") is True:
        blockers.append("GROWTH_PAID_GENERATION_FORBIDDEN_IN_BRIDGE")

    source = package.get("source") if isinstance(package.get("source"), Mapping) else {}
    creative_req = (
        package.get("creative_brief_request")
        if isinstance(package.get("creative_brief_request"), Mapping)
        else {}
    )
    storyboard_hints = package.get("storyboard_hints") or []
    seo = (
        package.get("seo_recommendations")
        or package.get("prioritized_fixes")
        or (source.get("seo_recommendations") if isinstance(source, Mapping) else None)
        or []
    )
    articles = (
        package.get("article_briefs")
        or package.get("content_briefs")
        or (source.get("article_briefs") if isinstance(source, Mapping) else None)
        or []
    )
    calendar = (
        package.get("marketing_calendar")
        or package.get("calendar")
        or (source.get("calendar") if isinstance(source, Mapping) else None)
        or []
    )
    site = (
        package.get("site_url")
        or package.get("customer_site")
        or (source.get("site_url") if isinstance(source, Mapping) else None)
        or ""
    )

    if not isinstance(seo, list):
        blockers.append("SEO_RECOMMENDATIONS_INVALID")
        seo = []
    if not isinstance(articles, list):
        blockers.append("ARTICLE_BRIEFS_INVALID")
        articles = []

    template = prepare_commercial_template("growth_agent")
    hooks = []
    for row in seo[:3]:
        if isinstance(row, Mapping):
            hooks.append(str(row.get("title") or row.get("summary") or row.get("fix") or "").strip())
        else:
            hooks.append(str(row).strip())
    hooks = [h for h in hooks if h]

    article_titles = []
    for row in articles[:3]:
        if isinstance(row, Mapping):
            article_titles.append(
                str(row.get("title") or row.get("headline") or row.get("topic") or "").strip()
            )
        else:
            article_titles.append(str(row).strip())
    article_titles = [t for t in article_titles if t]

    if creative_req.get("topic"):
        article_titles = [str(creative_req["topic"]), *article_titles][:3]

    narration_bits = [
        "AMICOR Growth Agent turns website findings into owner-approved action.",
    ]
    if hooks:
        narration_bits.append("Priority fixes include " + "; ".join(hooks[:2]) + ".")
    if article_titles:
        narration_bits.append("Content starts with " + ", ".join(article_titles[:2]) + ".")
    narration_bits.append("Strategies stay supervised. Grow with Nova.")

    scenes = template.get("scenes")
    if isinstance(storyboard_hints, list) and storyboard_hints:
        scenes = []
        for index, hint in enumerate(storyboard_hints[:6], start=1):
            if isinstance(hint, Mapping):
                scenes.append({
                    "index": index,
                    "title": hint.get("heading") or hint.get("title") or f"Scene {index}",
                    "duration_seconds": hint.get("duration_seconds") or 5,
                    "voiceover_hint": hint.get("voiceover_text") or hint.get("voiceover_hint") or "",
                    "visual_prompt": hint.get("visual_prompt") or hint.get("visual") or "",
                    "subtitle_text": hint.get("subtitle_text") or hint.get("caption") or "",
                    "transition": hint.get("transition") or ("dissolve" if index < 6 else "fade"),
                    "lip_sync_required": index < 6,
                    "motion": hint.get("motion") or "screen_plus_presenter",
                })

    cta = template.get("cta")
    if isinstance(package.get("cta"), Mapping) and package["cta"].get("primary"):
        cta = package["cta"]["primary"]
    elif creative_req.get("cta"):
        cta = creative_req.get("cta")

    brief = {
        "source": "growth_intelligence",
        "site_url": site,
        "template_id": "growth_agent",
        "headline": creative_req.get("objective") or template.get("headline"),
        "topic": creative_req.get("topic") or (article_titles[0] if article_titles else None),
        "narration": " ".join(narration_bits),
        "caption_hooks": hooks or [template.get("caption_hook")],
        "article_titles": article_titles,
        "calendar_entries_observed": len(calendar) if isinstance(calendar, Sequence) else 0,
        "cta": cta,
        "scenes": scenes,
        "av_requirements": template.get("av_requirements"),
        "duration_target": creative_req.get("duration_target") or 30,
        "platform": creative_req.get("platform") or "generic",
        "paid_generation_authorized": False,
        "generation_submitted": False,
        "auto_publish": False,
    }
    nci = {
        "lane": "growth_creative_bridge",
        "mode": "PREPARE_ONLY",
        "owner_approved": approved,
        "brief_ready": not blockers,
        "offer_id": source.get("offer_id") if isinstance(source, Mapping) else None,
        "paid_execution_authorized": False,
        "verification": "unverified",
        "note": "Growth→Creative bridge summary for Central Intelligence. Not a rendered commercial.",
    }
    # Honor Growth package statuses while keeping Creative-facing alias stable.
    growth_status = str(package.get("status") or "").strip()
    ready_status = (
        "READY_FOR_CREATIVE_OWNER_REVIEW"
        if growth_status == "READY_FOR_CREATIVE_OWNER_REVIEW"
        else "READY_FOR_CREATIVE_REVIEW"
    )
    return {
        "mode": "GROWTH_TO_CREATIVE_BRIEF",
        "status": ready_status if not blockers else "BLOCKED",
        "blockers": blockers,
        "brief": brief,
        "owner_approved": approved,
        "nci_summary": nci,
        "stripe_live": False,
        "stripe_mode": "TEST",
        "note": "Approved marketing strategies become Creative briefs only after owner gates pass.",
    }
