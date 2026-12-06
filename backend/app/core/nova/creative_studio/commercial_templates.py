"""Commercial templates for AMICOR product lines.

Prepare-only storyboard/narration starters. Not paid renders.
"""
from __future__ import annotations

from typing import Any


TEMPLATES: dict[str, dict[str, Any]] = {
    "operations_agent": {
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
}


def list_commercial_templates() -> dict[str, Any]:
    return {
        "template_kind": "amicor_commercial_templates",
        "count": len(TEMPLATES),
        "templates": {
            key: {
                "product": value["product"],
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
    scenes = []
    for index, title in enumerate(template["scenes"], start=1):
        scenes.append({
            "index": index,
            "title": title,
            "duration_seconds": 5,
            "voiceover_hint": template["narration"] if index == 1 else "",
            "lip_sync_required": template["lip_sync_required"] and index < 6,
            "motion": template["motion"],
        })
    return {
        "status": "READY_FOR_OWNER_REVIEW",
        "template_id": template_id,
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
        },
        "paid_generation_authorized": False,
        "generation_submitted": False,
        "auto_publish": False,
        "note": "Prepare-only template package. AV quality gate required before commercial approval.",
    }
