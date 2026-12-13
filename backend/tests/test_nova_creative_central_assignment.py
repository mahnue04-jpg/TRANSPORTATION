"""Central→Creative prepare-only assignment import — no paid providers."""

from __future__ import annotations

import pytest

from app.core.nova.creative_studio.central_assignment_import import (
    CentralAssignmentImportError,
    validate_central_assignment_package,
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
        "assignment_id": "ca-umn-001",
        "mode": "PREPARE_ONLY",
        "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
        "owner_approved": True,
        "stripe_mode": "TEST",
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
        "customer_outreach_authorized": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "creative_brief_request": {
            "topic": "Campus purchasing commercial",
            "audience": "university purchasing",
            "objective": "book a discovery call",
            "tone": "professional",
            "cta": "Schedule a review",
            "platform": "LinkedIn",
            "duration_target": 30,
            "brand_name": "AMICOR",
        },
        "storyboard_hints": [
            {
                "index": 1,
                "heading": "Hook",
                "description": "Open on buyer need",
                "visual_prompt": "Campus desk",
                "voiceover_text": "Purchasing teams need faster review.",
                "subtitle_text": "Faster review",
                "duration_seconds": 8,
            }
        ],
        "captions": {"short": "Book a review"},
        "source": {"offer_id": "central_assign_1"},
    }
    base.update(overrides)
    return base


def test_validate_accepts_prepare_only_statuses():
    assert validate_central_assignment_package(_package())["assignment_id"] == "ca-umn-001"
    assigned = _package(status="ASSIGNED_PREPARE_ONLY")
    assert validate_central_assignment_package(assigned)["status"] == "ASSIGNED_PREPARE_ONLY"


def test_validate_rejects_live_and_paid_flags():
    with pytest.raises(CentralAssignmentImportError) as live_exc:
        validate_central_assignment_package(_package(stripe_mode="LIVE"))
    assert live_exc.value.code == "LIVE_STRIPE_BLOCKED"

    with pytest.raises(CentralAssignmentImportError) as paid_exc:
        validate_central_assignment_package(_package(paid_generation_authorized=True))
    assert paid_exc.value.code == "AUTHORIZATION_BLOCKED"

    with pytest.raises(CentralAssignmentImportError) as pub_exc:
        validate_central_assignment_package(_package(publication_authorized=True))
    assert pub_exc.value.code == "AUTHORIZATION_BLOCKED"


def test_validate_rejects_missing_topic_and_assignment_id():
    with pytest.raises(CentralAssignmentImportError) as topic_exc:
        validate_central_assignment_package(
            _package(creative_brief_request={"audience": "x"})
        )
    assert topic_exc.value.code == "BRIEF_REQUIRED"

    with pytest.raises(CentralAssignmentImportError) as id_exc:
        validate_central_assignment_package(_package(assignment_id=""))
    assert id_exc.value.code == "ASSIGNMENT_ID_REQUIRED"


def test_service_imports_prepare_only_without_jobs():
    svc = CreativeStudioService(CreativeStudioStore())
    result = svc.import_central_assignment("owner-central", _package())
    assert result["status"] == "IMPORTED_PREPARE_ONLY"
    assert result["assignment_id"] == "ca-umn-001"
    assert result["jobs"] == []
    assert result["paid_generation_authorized"] is False
    assert result["publication_authorized"] is False
    project = result["project"]
    assert project["metadata"]["central_assignment_id"] == "ca-umn-001"
    assert project["metadata"]["central_assignment"]["assignment_id"] == "ca-umn-001"
    detail = svc.get_project("owner-central", project["id"])
    assert detail["jobs"] == []


def test_service_rejects_live_via_studio_error():
    svc = CreativeStudioService(CreativeStudioStore())
    with pytest.raises(CreativeStudioError) as exc:
        svc.import_central_assignment("owner-central", _package(stripe_live_authorized=True))
    assert exc.value.code == "AUTHORIZATION_BLOCKED"
    assert exc.value.http_status == 422
