"""Grok Voice shared module + Creative Studio bridge (no paid API calls)."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.nova.creative_studio.voice_engine import PROVIDER_EVALUATION, VOICE_CATALOG, list_voices
from app.core.nova.voice.flags import grok_voice_live_enabled
from app.core.nova.voice.grok.tts import GrokTTSProvider, brand_replace_map_for_amicor
from app.core.nova.voice.pricing import estimate_cost_usd, pricing_report
from app.core.nova.voice.studio_bridge import prepare_jenny_vs_grok_comparison


def test_grok_not_live_by_default(monkeypatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("NOVA_GROK_VOICE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_GROK_VOICE_SPEND_AUTHORIZED", raising=False)
    assert grok_voice_live_enabled() is False
    st = GrokTTSProvider().status()
    assert st["can_synthesize"] is False


def test_grok_voices_catalogued_but_gated() -> None:
    ids = {v["id"] for v in VOICE_CATALOG}
    assert "grok_eve" in ids
    assert "edge_jenny" in ids
    jenny = next(v for v in VOICE_CATALOG if v["id"] == "edge_jenny")
    assert jenny["authorized_default"] is True
    grok = next(v for v in VOICE_CATALOG if v["id"] == "grok_eve")
    assert grok["live_gated"] is True
    assert grok.get("does_not_replace_jenny_default") is True
    assert PROVIDER_EVALUATION["grok_voice"]["authorized_now"] is False


def test_pricing_estimate_tts() -> None:
    est = estimate_cost_usd(mode="tts", characters=1000)
    assert float(est["estimated_usd"]) == 0.015  # $15 / 1M * 1000
    report = pricing_report()
    assert report["plugin_is_not_free_api_access"] is True


def test_prepare_does_not_submit(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("NOVA_GROK_VOICE_SPEND_AUTHORIZED", raising=False)
    prep = GrokTTSProvider().prepare_request(
        text="Meet AMICOR Nova. Visit getamicor.com today.",
        voice_id="eve",
        replace=brand_replace_map_for_amicor(),
        with_timestamps=True,
    )
    assert prep["submitted"] is False
    assert "AMICOR" in prep["body"]["replace"]
    blocked = GrokTTSProvider().synthesize(
        text="Meet AMICOR Nova.",
        voice_id="eve",
        out_dir=tmp_path,
    )
    assert blocked["status"] == "BLOCKED"
    assert blocked.get("asset_generated") is False


def test_jenny_comparison_harness_zero_cost(tmp_path: Path) -> None:
    report = prepare_jenny_vs_grok_comparison(out_dir=tmp_path)
    assert Path(report["jenny_sample"]["audio_path"]).is_file()
    assert report["jenny_sample"]["cost_usd"] == 0.0
    assert report["paid_grok_audio_generated"] is False
    assert all(v["live_result_status"] == "BLOCKED" for v in report["grok_prepared_auditions"])
    assert report["integration"]["default_preserved"]["catalog_id"] == "edge_jenny"
    # list_voices should expose grok as unavailable by default
    rows = list_voices(include_gated=True)
    grok_row = next(r for r in rows if r["id"] == "grok_eve")
    assert grok_row["available_now"] is False
