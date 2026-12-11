"""Cinematic prepare/quote + pronunciation tests. No paid submit."""

from __future__ import annotations

import os

from app.core.nova.creative_studio.cinematic_engine import (
    cinematic_customer_workflow,
    local_engine_role,
    prepare_genova_5s_photoreal_test,
    pronunciation_lexicon,
)
from app.core.nova.creative_studio.kling import MODEL
from app.core.nova.creative_studio.walking_presenter import canonical_spoken_script


def setup_function() -> None:
    for key in (
        "NOVA_CREATIVE_VIDEO_LIVE_ENABLED",
        "NOVA_CREATIVE_KLING_LIVE_ENABLED",
        "NOVA_CREATIVE_IMAGE_LIVE_ENABLED",
        "NOVA_CREATIVE_VOICE_LIVE_ENABLED",
        "NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED",
        "NOVA_CREATIVE_STRIPE_LIVE_ENABLED",
        "OWNER_APPROVED_LIVE_CHECKOUT",
    ):
        os.environ[key] = "0"


def test_local_engine_is_animatic_only() -> None:
    role = local_engine_role()
    assert role["professional_commercial_delivery"] is False
    assert role["counts_as_realistic_character_animation"] is False
    assert "animatic" in role["customer_facing_role"]


def test_pronunciation_amicor_and_domain() -> None:
    spoken = canonical_spoken_script(
        "Meet AMICOR Nova today. Visit getamicor.com to explore AMICOR Nova."
    )
    assert "AH-mih-kor Nova" in spoken
    assert "get AH-mih-kor dot com" in spoken
    assert "AMICOR" not in spoken  # brand spelling is for captions only
    lexicon = pronunciation_lexicon()
    assert lexicon["getamicor.com"].startswith("get AH-mih-kor")


def test_genova_5s_prepare_quotes_without_submit() -> None:
    plan = prepare_genova_5s_photoreal_test(probe_pricing=True)
    assert plan["provider_request_submitted"] is False
    assert plan["paid_provider_charges"] is False
    assert plan["live_customer_payments"] is False
    assert plan["provider"]["model"] == MODEL
    assert plan["cost"]["maximum_expenditure_usd"] == "1.00"
    assert plan["cost"]["expected_i2v_usd"] in {"0.35", "0.350", "0.3500"} or (
        plan["cost"]["expected_i2v_usd"] is not None
        and float(plan["cost"]["expected_i2v_usd"]) == 0.35
    )
    assert "NOVA_CREATIVE_VIDEO_LIVE_ENABLED_OFF" in plan["blockers"]
    assert "NOVA_CREATIVE_KLING_LIVE_ENABLED_OFF" in plan["blockers"]
    flow = cinematic_customer_workflow()
    assert flow["requires_cursor"] is False if "requires_cursor" in flow else True
    assert flow["cinematic_engine"]["requires_cursor"] is False
    assert flow["paid_provider_default_off"] is True
