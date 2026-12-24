"""Motion stays blocked until a verified head-to-toe identity reference exists."""

from __future__ import annotations

from app.core.nova.creative_studio.natural_performance import (
    APPROVED_PRESENTER_REFERENCE_SHA256,
    FULL_BODY_EDIT_MODEL,
    REJECTED_CROPPED_REFERENCE_SHA256,
    prepare_full_body_reference_edit,
    verify_full_body_identity_reference,
)


def test_corrected_reference_plan_uses_klein_and_does_not_submit():
    plan = prepare_full_body_reference_edit()
    assert plan["model"] == FULL_BODY_EDIT_MODEL
    assert plan["conditioning"] == "reference_image"
    assert plan["source_reference_sha256"] == APPROVED_PRESENTER_REFERENCE_SHA256
    assert plan["quoted_usd"] == 0.009
    assert plan["execute"] is False
    assert plan["generation_invoked"] is False
    prompt = plan["prompt"].lower()
    assert "both shoes" in prompt
    assert "head to toe" in prompt
    assert "arm movement" in prompt
    assert "white blouse" in prompt


def test_cropped_and_unapproved_references_cannot_start_motion():
    cropped = verify_full_body_identity_reference({
        "checksum_sha256": REJECTED_CROPPED_REFERENCE_SHA256,
        "source_reference_sha256": APPROVED_PRESENTER_REFERENCE_SHA256,
        "model": FULL_BODY_EDIT_MODEL,
        "feet_visible": False,
        "full_body_visible": False,
        "walking_space": False,
        "identity_matches_approved_presenter": False,
        "owner_visual_review_approved": False,
    })
    assert cropped["verified"] is False
    assert cropped["motion_allowed"] is False
    chest_up = verify_full_body_identity_reference({
        "checksum_sha256": APPROVED_PRESENTER_REFERENCE_SHA256,
    })
    assert chest_up["motion_allowed"] is False
