"""Growth→Creative director import — prepare-only, no paid providers.

Service-level tests only (avoids optional provider SDK imports on this VM).
"""

from __future__ import annotations

import pytest

from app.core.nova.creative_studio.growth_director_import import (
    GrowthDirectorImportError,
    validate_growth_bridge_package,
)
from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore, reset_store_for_tests


@pytest.fixture(autouse=True)
def _reset_store():
    reset_store_for_tests()
    yield
    reset_store_for_tests()


def _package(**overrides):
    base = {
        "schema_version": 1,
        "package_type": "growth_to_creative_commercial_brief_request",
        "mode": "PREPARE_ONLY",
        "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
        "destination": "creative_studio",
        "owner_approved": True,
        "stripe_mode": "TEST",
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
        "customer_outreach_authorized": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "requires_creative_owner_acceptance": True,
        "creative_brief_request": {
            "topic": "UMN purchasing outreach commercial",
            "audience": "university purchasing",
            "objective": "book a discovery call",
            "tone": "professional",
            "cta": "Schedule a review",
            "style": "clean social",
            "key_points": ["verified buyer", "prepare-only"],
            "duration_target": 30,
            "platform": "LinkedIn",
            "brand_name": "AMICOR",
        },
        "storyboard_hints": [
            {
                "index": 1,
                "heading": "Hook",
                "description": "Open on verified buyer need",
                "visual_prompt": "Campus purchasing desk",
                "voiceover_text": "Purchasing teams need faster vendor review.",
                "subtitle_text": "Faster vendor review",
                "duration_seconds": 8,
            },
            {
                "index": 2,
                "heading": "Offer",
                "description": "Show AMICOR Growth assist",
                "visual_prompt": "AMICOR dashboard",
                "voiceover_text": "AMICOR Growth prepares a supervised commercial plan.",
                "subtitle_text": "Supervised commercial plan",
                "duration_seconds": 10,
            },
        ],
        "captions": {"short": "Book a review", "long": "Book a supervised AMICOR review", "subtitle_lines": []},
        "source": {"offer_id": "growth_website_audit_49", "site_url": "https://example.org"},
        "director_import": {
            "compatible_with": "nova_ai_creative_director",
            "import_endpoint": "/api/nova/creative/director/growth-plan",
            "recommended_mode": "guided_studio",
            "paid_generation_authorized": False,
            "publication_authorized": False,
        },
    }
    base.update(overrides)
    return base


def test_validate_accepts_prepare_only_package():
    assert validate_growth_bridge_package(_package())["status"] == "READY_FOR_CREATIVE_OWNER_REVIEW"


def test_validate_rejects_live_and_paid_flags():
    with pytest.raises(GrowthDirectorImportError) as live_exc:
        validate_growth_bridge_package(_package(stripe_mode="LIVE"))
    assert live_exc.value.code == "LIVE_STRIPE_BLOCKED"

    with pytest.raises(GrowthDirectorImportError) as paid_exc:
        validate_growth_bridge_package(_package(paid_generation_authorized=True))
    assert paid_exc.value.code == "AUTHORIZATION_BLOCKED"


def test_service_imports_prepare_only_package_without_jobs():
    svc = CreativeStudioService(CreativeStudioStore())
    result = svc.import_growth_director_plan("owner-growth", _package())
    assert result["status"] == "IMPORTED_PREPARE_ONLY"
    assert result["paid_generation_authorized"] is False
    assert result["jobs"] == []
    assert result["project"]["status"] == "growth_imported"
    assert len(result["scenes"]) == 2
    assert all(s["status"] == "PLANNING_ONLY" for s in result["scenes"])
    assert all(a["status"] == "PLANNING_ONLY" for a in result["assets"])
    detail = svc.get_project("owner-growth", result["project"]["id"])
    assert detail["jobs"] == []


def test_service_rejects_paid_generation_via_studio_error():
    svc = CreativeStudioService(CreativeStudioStore())
    with pytest.raises(CreativeStudioError) as exc:
        svc.import_growth_director_plan("owner-growth", _package(provider_submission_authorized=True))
    assert exc.value.code == "AUTHORIZATION_BLOCKED"
    assert exc.value.http_status == 422


def test_validate_rejects_nested_director_import_authorization():
    nested = _package()
    nested["director_import"] = {
        **nested["director_import"],
        "paid_generation_authorized": True,
    }
    with pytest.raises(GrowthDirectorImportError) as exc:
        validate_growth_bridge_package(nested)
    assert exc.value.code == "AUTHORIZATION_BLOCKED"
    assert "director_import.paid_generation_authorized" in exc.value.message


def test_validate_rejects_auto_create_without_owner_acceptance():
    with pytest.raises(GrowthDirectorImportError) as exc:
        validate_growth_bridge_package(
            _package(
                requires_creative_owner_acceptance=False,
                handoff={"create_brief_authorized": True},
            )
        )
    assert exc.value.code == "AUTO_CREATE_BLOCKED"


def test_map_storyboard_rejects_non_numeric_duration():
    from app.core.nova.creative_studio.growth_director_import import map_storyboard_hints

    bad = _package(
        storyboard_hints=[
            {
                "index": 1,
                "heading": "Hook",
                "description": "x",
                "visual_prompt": "y",
                "voiceover_text": "z",
                "subtitle_text": "z",
                "duration_seconds": "not-a-number",
            }
        ]
    )
    with pytest.raises(GrowthDirectorImportError) as exc:
        map_storyboard_hints(bad)
    assert exc.value.code == "INVALID_SCENE_DURATION"


def test_reimport_refreshes_project_fields_without_duplicate_planning_assets():
    svc = CreativeStudioService(CreativeStudioStore())
    first = svc.import_growth_director_plan("owner-growth", _package())
    project_id = first["project"]["id"]
    second = svc.import_growth_director_plan(
        "owner-growth",
        _package(
            creative_brief_request={
                **_package()["creative_brief_request"],
                "topic": "Refreshed purchasing commercial",
                "objective": "book a follow-up",
                "platform": "Instagram",
            }
        ),
        project_id=project_id,
    )
    assert second["project"]["id"] == project_id
    assert "Refreshed purchasing commercial" in second["project"]["title"]
    assert second["project"]["platform"] == "Instagram"
    planning = [
        a
        for a in second["assets"]
        if a["kind"] in {"storyboard", "script", "caption"}
        and (a.get("metadata") or {}).get("source") == "growth_bridge"
    ]
    assert len(planning) == 3
