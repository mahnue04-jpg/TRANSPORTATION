"""Commercial templates for AMICOR product lines.

Prepare-only storyboard/narration starters. Not paid renders.
"""
from __future__ import annotations

from typing import Any


TEMPLATES: dict[str, dict[str, Any]] = {
    "operations_agent": {
        "catalog_product_id": "nova-operations-agent",
        "product": "Operations Agent",
        "duration_seconds": 30,
        "headline": "Run operations with AMICOR Nova",
        "narration": (
            "AMICOR Operations Agent keeps freight and fieldwork organized. "
            "Assign work, track status, and keep owners in control. "
            "See Operations in Nova today."
        ),
        "caption_hook": "Operations with owner control",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Dispatch board clarity",
            "Field assignment confirmation",
            "Owner approval checkpoint",
            "Status without guesswork",
            "Secure team handoff",
            "Call to action",
        ],
        "motion": "walking_presenter_with_gesture",
        "lip_sync_required": True,
    },
    "voiceledger_pro": {
        "catalog_product_id": "voiceledger-pro",
        "product": "VoiceLedger Pro",
        "duration_seconds": 30,
        "headline": "Capture every approved conversation",
        "narration": (
            "VoiceLedger Pro records and organizes approved business conversations. "
            "Search what mattered, protect what is private, and keep an audit-ready trail. "
            "Start with AMICOR Nova."
        ),
        "caption_hook": "Audit-ready voice records",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Consent-aware capture",
            "Clear transcript moments",
            "Private vault indicator",
            "Search and retrieve",
            "Owner review",
            "Call to action",
        ],
        "motion": "presenter_desk_gestures",
        "lip_sync_required": True,
    },
    "growth_agent": {
        "catalog_product_id": "growth-agent",
        "product": "Growth Agent",
        "duration_seconds": 30,
        "headline": "Turn website insight into action",
        "narration": (
            "AMICOR Growth Agent audits sites, prioritizes SEO fixes, and drafts calendars "
            "owners can approve. Strategies stay supervised — never auto-published. "
            "Grow with Nova."
        ),
        "caption_hook": "Supervised growth intelligence",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Website audit snapshot",
            "SEO priority list",
            "Article brief cards",
            "30-day calendar",
            "Owner approval gate",
            "Call to action",
        ],
        "motion": "screen_plus_presenter",
        "lip_sync_required": True,
    },
    "ai_receptionist": {
        "catalog_product_id": "ai-receptionist",
        "product": "AI Receptionist",
        "duration_seconds": 30,
        "headline": "Answer every call with AMICOR care",
        "narration": (
            "AMICOR AI Receptionist greets callers, captures intent, and routes work to people. "
            "Customers feel heard. Teams stay focused. "
            "Meet the receptionist in Nova."
        ),
        "caption_hook": "Calls handled with care",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Incoming call greeting",
            "Intent capture",
            "Human handoff",
            "Appointment note",
            "Owner oversight",
            "Call to action",
        ],
        "motion": "headset_presenter_natural",
        "lip_sync_required": True,
    },
    "work_and_revenue": {
        "catalog_product_id": "work-revenue",
        "product": "Work & Revenue",
        "duration_seconds": 30,
        "headline": "See work become revenue",
        "narration": (
            "Work and Revenue in AMICOR Nova connects opportunities, tasks, and verified outcomes. "
            "No inflated live claims — only clear, owner-reviewed progress. "
            "Open Work and Revenue today."
        ),
        "caption_hook": "Work to verified outcomes",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Opportunity board",
            "Task assignment",
            "Delivery checkpoint",
            "Verified outcome",
            "Owner dashboard",
            "Call to action",
        ],
        "motion": "presenter_with_dashboard_gesture",
        "lip_sync_required": True,
    },
    "nova_today": {
        "catalog_product_id": "nova-today",
        "product": "AMICOR Nova Today",
        "duration_seconds": 30,
        "headline": "AMICOR Nova — owner-controlled AI for work",
        "narration": (
            "AMICOR Nova brings Operations, Growth, VoiceLedger, Reception, and Revenue "
            "into one owner-controlled workspace. Live actions stay off until you approve. "
            "Start with Nova Today."
        ),
        "caption_hook": "Owner-controlled AI workspace",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Brand open",
            "Product family overview",
            "Owner approval gate",
            "Secure workspace",
            "Verified outcomes",
            "Call to action",
        ],
        "motion": "walking_presenter_with_gesture",
        "lip_sync_required": True,
    },
    "amicor_delivery": {
        "catalog_product_id": "amicor-delivery",
        "product": "AMICOR Delivery",
        "duration_seconds": 30,
        "headline": "Local B2B delivery with clear ownership",
        "narration": (
            "AMICOR Delivery moves local business shipments with clear status and owner oversight. "
            "Coverage and pricing stay confirmed for each market. "
            "Ask about Delivery in Nova."
        ),
        "caption_hook": "Local B2B delivery clarity",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Pickup confirmation",
            "Route clarity",
            "Status update",
            "Proof of delivery",
            "Owner review",
            "Call to action",
        ],
        "motion": "presenter_desk_gestures",
        "lip_sync_required": True,
    },
    "amicor_health": {
        "catalog_product_id": "amicor-health",
        "product": "AMICOR Health Transport",
        "duration_seconds": 30,
        "headline": "Non-emergency transport, owner controlled",
        "narration": (
            "AMICOR Health supports non-emergency transportation workflows with careful eligibility checks. "
            "Nova never invents pricing or medical claims. "
            "Review Health Transport in Nova."
        ),
        "caption_hook": "Careful transport workflows",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Eligibility checkpoint",
            "Scheduled trip",
            "Driver confirmation",
            "Safe arrival",
            "Owner oversight",
            "Call to action",
        ],
        "motion": "headset_presenter_natural",
        "lip_sync_required": True,
    },

    "nova_creative_studio": {
        "catalog_product_id": "nova-creative-studio",
        "product": "Nova Creative Studio",
        "duration_seconds": 30,
        "headline": "Create owner-approved AMICOR commercials",
        "narration": (
            "Nova Creative Studio builds professional commercials with verified lip sync and captions. "
            "Owners approve every paid render and every publish. "
            "Open Creative Studio in AMICOR Nova."
        ),
        "caption_hook": "Owner-approved commercial production",
        "cta": "https://getamicor.com/nova-create/",
        "scenes": [
            "Studio open",
            "Storyboard approval",
            "Narration and lip sync",
            "Caption timing check",
            "Secure playback",
            "Call to action",
        ],
        "motion": "walking_presenter_with_gesture",
        "lip_sync_required": True,
    },
    "nova_casting": {
        "catalog_product_id": "nova-casting",
        "product": "Nova Casting & Auditions",
        "duration_seconds": 30,
        "headline": "Casting with clear owner oversight",
        "narration": (
            "Nova Casting keeps auditions organized with private media and owner review. "
            "No public exposure without approval. "
            "Review Casting in AMICOR Nova."
        ),
        "caption_hook": "Private casting with owner control",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Intake welcome",
            "Private media vault",
            "Review shortlist",
            "Owner decision",
            "Secure handoff",
            "Call to action",
        ],
        "motion": "presenter_desk_gestures",
        "lip_sync_required": True,
    },
    "ask_nova": {
        "catalog_product_id": "ask-nova",
        "product": "Ask Nova",
        "duration_seconds": 30,
        "headline": "Ask Nova — answers with owner guardrails",
        "narration": (
            "Ask Nova helps teams find clear answers inside an owner-controlled workspace. "
            "Sensitive actions stay gated until you approve. "
            "Try Ask Nova today."
        ),
        "caption_hook": "Answers with owner guardrails",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Question intake",
            "Trusted sources",
            "Clear answer",
            "Owner review",
            "Team share",
            "Call to action",
        ],
        "motion": "headset_presenter_natural",
        "lip_sync_required": True,
    },
    "nova_snap": {
        "catalog_product_id": "nova-snap",
        "product": "Nova Snap",
        "duration_seconds": 30,
        "headline": "Nova Snap communications, owner supervised",
        "narration": (
            "Nova Snap organizes business communications with clear consent and review. "
            "AMICOR never blasts customers without approval. "
            "Open Nova Snap in Nova."
        ),
        "caption_hook": "Supervised business communications",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Inbox clarity",
            "Consent checkpoint",
            "Draft review",
            "Owner approve",
            "Secure send path",
            "Call to action",
        ],
        "motion": "presenter_with_dashboard_gesture",
        "lip_sync_required": True,
    },
    "lifesaver": {
        "catalog_product_id": "lifesaver",
        "product": "Lifesaver AI Care Cloud",
        "duration_seconds": 30,
        "headline": "Care workflows with careful eligibility checks",
        "narration": (
            "Lifesaver AI Care Cloud supports care coordination workflows with careful eligibility checks. "
            "Nova does not invent medical claims or live pricing. "
            "Review Lifesaver in AMICOR Nova."
        ),
        "caption_hook": "Careful care coordination",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Eligibility check",
            "Schedule clarity",
            "Coordinator review",
            "Safe handoff",
            "Owner oversight",
            "Call to action",
        ],
        "motion": "headset_presenter_natural",
        "lip_sync_required": True,
    },
    "home_hub": {
        "catalog_product_id": "home-hub",
        "product": "Home Hub",
        "duration_seconds": 30,
        "headline": "Home Hub — household work, owner controlled",
        "narration": (
            "Home Hub helps households organize tasks and reminders with clear ownership. "
            "Sensitive actions stay off until you approve. "
            "Explore Home Hub in Nova."
        ),
        "caption_hook": "Household work with clear ownership",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Household board",
            "Task assignment",
            "Reminder check",
            "Shared status",
            "Owner control",
            "Call to action",
        ],
        "motion": "presenter_desk_gestures",
        "lip_sync_required": True,
    },
    "farm_app": {
        "catalog_product_id": "farm-app",
        "product": "AMICOR Farm App",
        "duration_seconds": 30,
        "headline": "Farm operations with verified field progress",
        "narration": (
            "The AMICOR Farm App tracks field work with clear status and owner review. "
            "No inflated live claims — only verified progress. "
            "See Farm App in Nova."
        ),
        "caption_hook": "Verified field progress",
        "cta": "https://getamicor.com/nova-today",
        "scenes": [
            "Field overview",
            "Task assignment",
            "Progress checkpoint",
            "Weather and readiness",
            "Owner review",
            "Call to action",
        ],
        "motion": "walking_presenter_with_gesture",
        "lip_sync_required": True,
    },

}


def list_commercial_templates() -> dict[str, Any]:
    return {
        "template_kind": "amicor_commercial_templates",
        "count": len(TEMPLATES),
        "catalog_product_ids": sorted(
            {
                str(value.get("catalog_product_id"))
                for value in TEMPLATES.values()
                if value.get("catalog_product_id")
            }
        ),
        "templates": {
            key: {
                "product": value["product"],
                "catalog_product_id": value.get("catalog_product_id"),
                "duration_seconds": value["duration_seconds"],
                "headline": value["headline"],
                "lip_sync_required": value["lip_sync_required"],
            }
            for key, value in TEMPLATES.items()
        },
        "paid_generation_authorized": False,
        "note": "Templates are creative briefs only. They are not rendered commercials.",
    }


def prepare_commercial_template(template_id: str) -> dict[str, Any]:
    if template_id not in TEMPLATES:
        return {
            "status": "BLOCKED",
            "blockers": ["UNKNOWN_TEMPLATE"],
            "paid_generation_authorized": False,
        }
    template = TEMPLATES[template_id]
    narration = str(template["narration"] or "").strip()
    sentences = [s.strip() for s in narration.replace("? ", "?. ").replace("! ", "!. ").split(". ") if s.strip()]
    # Normalize sentence endings.
    cleaned = []
    for sentence in sentences:
        piece = sentence.rstrip(".")
        cleaned.append(piece + ("." if not piece.endswith((".", "!", "?")) else ""))
    if not cleaned:
        cleaned = [narration]
    while len(cleaned) < 6:
        cleaned.append(cleaned[-1])
    scenes = []
    for index, title in enumerate(template["scenes"], start=1):
        scenes.append({
            "index": index,
            "title": title,
            "duration_seconds": 5,
            "voiceover_hint": cleaned[index - 1],
            "transition": "fade" if index == 6 else ("dissolve" if index == 4 else "cut"),
            "lip_sync_required": template["lip_sync_required"] and index < 6,
            "motion": template["motion"],
        })
    return {
        "status": "READY_FOR_OWNER_REVIEW",
        "template_id": template_id,
        "catalog_product_id": template.get("catalog_product_id"),
        "product": template["product"],
        "headline": template["headline"],
        "narration": template["narration"],
        "caption_hook": template["caption_hook"],
        "cta": template["cta"],
        "scenes": scenes,
        "duration_seconds": template["duration_seconds"],
        "av_requirements": {
            "lip_sync": True,
            "natural_narration": True,
            "facial_expression": True,
            "gestures_body_movement": True,
            "character_consistency": True,
            "caption_alignment": True,
            "scene_wide_sync": True,
            "quality_score_threshold": 75,
        },
        "paid_generation_authorized": False,
        "generation_submitted": False,
        "auto_publish": False,
        "nci_summary": {
            "lane": "creative_studio_commercial_template",
            "template_id": template_id,
            "catalog_product_id": template.get("catalog_product_id"),
            "paid_generation_authorized": False,
            "verification": "unverified",
        },
        "note": "Prepare-only template package. AV quality gate required before commercial approval.",
    }


def prepare_commercial_template_for_catalog(catalog_product_id: str) -> dict[str, Any]:
    for key, value in TEMPLATES.items():
        if value.get("catalog_product_id") == catalog_product_id:
            return prepare_commercial_template(key)
    return {
        "status": "BLOCKED",
        "blockers": ["UNKNOWN_CATALOG_PRODUCT"],
        "catalog_product_id": catalog_product_id,
        "paid_generation_authorized": False,
    }
