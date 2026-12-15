"""Interactive commercial engine — overlays, validation, consent tracking."""

from __future__ import annotations

import os
from pathlib import Path

from app.core.nova.creative_studio.click_destinations import classify_destination
from app.core.nova.creative_studio.conversion_tracking import (
    conversion_summary,
    record_conversion_event,
)
from app.core.nova.creative_studio.interactive_commercial import (
    CTA_INTENTS,
    DEFAULT_WEBSITE,
    build_cta_overlays,
    interactive_commercial_pack,
    validate_destination_url,
)
from app.core.nova.creative_studio.walking_presenter import (
    canonical_spoken_script,
    caption_script,
)


def test_default_website_is_getamicor() -> None:
    assert DEFAULT_WEBSITE.startswith("https://getamicor.com")


def test_cta_intents_and_overlays() -> None:
    overlays = build_cta_overlays()
    intents = [row["intent"] for row in overlays]
    assert intents == list(CTA_INTENTS)
    assert all(row["destination"].startswith("https://") for row in overlays)
    assert all(row["opens_new_tab"] is True for row in overlays)
    buy = next(row for row in overlays if row["intent"] == "buy_now")
    assert buy["authorized_checkout"] is False
    assert "getamicor.com" in buy["destination"]


def test_reject_bad_destination_urls() -> None:
    assert validate_destination_url("tiktok.com")["valid"] is False
    assert validate_destination_url("https://tiktok.com/")["valid"] is False
    assert validate_destination_url("https://linktr.ee/amicor")["valid"] is False
    assert validate_destination_url("http://evil.example/")["valid"] is False
    assert validate_destination_url("not a url")["valid"] is False
    ok = validate_destination_url("https://getamicor.com/")
    assert ok["valid"] is True
    assert ok["classification"] == "first_party_other"
    assert classify_destination("https://getamicor.com/nova-today/") == "first_party_nova"


def test_interactive_pack_marks_burned_text_non_clickable() -> None:
    pack = interactive_commercial_pack("TikTok", verify=False)
    assert pack["burned_mp4_text_clickable"] is False
    assert pack["publish"] is False
    assert pack["paid_advertising"] is False
    assert pack["unauthorized_checkout"] is False
    assert pack["qr"]["destination"].startswith("https://getamicor.com")
    assert "overlays" in pack and len(pack["overlays"]) == 4


def test_consent_gate_blocks_conversion_without_consent(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "clicks.json"
    monkeypatch.setenv("NOVA_CREATIVE_CLICK_EVENTS_PATH", str(path))
    denied = record_conversion_event(
        organization_id="ORG-TEST",
        project_id="cproj_test",
        asset_id=None,
        cta_intent="visit_website",
        destination="https://getamicor.com/",
        consent_granted=False,
    )
    assert denied["recorded"] is False
    assert denied["reason"] == "consent_required"
    allowed = record_conversion_event(
        organization_id="ORG-TEST",
        project_id="cproj_test",
        asset_id="casset_1",
        cta_intent="learn_more",
        destination="https://getamicor.com/nova-today/",
        consent_granted=True,
    )
    assert allowed["recorded"] is True
    summary = conversion_summary(organization_id="ORG-TEST", project_id="cproj_test")
    assert summary["total_clicks"] == 1
    assert summary["by_intent"]["learn_more"] == 1
    assert summary["consent_aware"] is True


def test_getamicor_pronunciation_for_tts_and_captions() -> None:
    spoken = canonical_spoken_script("Visit getamicor.com to explore AMICOR today.")
    assert "get AH-mih-kor dot com" in spoken
    assert "AH-mih-kor" in spoken
    assert "AMICOR" not in spoken or "AH-mih-kor" in spoken
    captions = caption_script(spoken)
    assert "getamicor.com" in captions
    assert "AMICOR" in captions
    assert "AH-mih-kor" not in captions
