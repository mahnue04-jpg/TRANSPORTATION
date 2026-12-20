"""Release security and licensing gates for Creative Studio media."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.nova.creative_studio.commercial_rights import (
    commercial_release_cost_quote,
    customer_delivery_rights,
)
from app.core.nova.creative_studio.export import export_project_package
from app.core.nova.creative_studio.media_durability import relocate_legacy_public_media, resolve_creative_media_root
from app.core.nova.creative_studio.providers import _resolve_creative_media_url
from app.core.nova.creative_studio.studio_checkout import (
    complete_test_checkout,
    create_studio_checkout_order,
    refund_test_order,
    reset_studio_orders_for_tests,
)
from app.main import app


def test_public_generated_media_urls_are_not_served():
    client = TestClient(app)
    for path in (
        "/static/generated/nova-creative/nova-amicor-commercial-30s.mp4",
        "/assets/generated/nova-creative/nova-amicor-commercial-30s.mp4",
        "/media/nova-creative/nova-amicor-commercial-30s.mp4",
        "/media/nova-creative/%2e%2e/etc/passwd",
    ):
        response = client.get(path)
        assert response.status_code == 404


def test_media_resolver_rejects_traversal(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    secret = tmp_path / "clip.mp4"
    secret.write_bytes(b"mp4")
    assert _resolve_creative_media_url("/media/nova-creative/clip.mp4") == (tmp_path / "clip.mp4").resolve()
    assert _resolve_creative_media_url("/media/nova-creative/../clip.mp4") is None
    assert _resolve_creative_media_url("/static/generated/nova-creative/../../secret.mp4") is None


def test_legacy_public_files_relocate_out_of_static(monkeypatch, tmp_path):
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    legacy = Path(__file__).resolve().parents[1] / "static" / "generated" / "nova-creative"
    legacy.mkdir(parents=True, exist_ok=True)
    sample = legacy / "release-security-probe.mp4"
    sample.write_bytes(b"probe-bytes")
    result = relocate_legacy_public_media()
    private = resolve_creative_media_root() / "release-security-probe.mp4"
    assert result["moved"] >= 1
    assert private.is_file()
    assert not sample.exists()
    private.unlink()


def test_edge_tts_and_synthetic_bed_block_customer_delivery():
    blocked = customer_delivery_rights(
        {
            "narration": {"engine": "edge-tts", "license": "AMBER"},
            "bed_source": "synthetic_test",
        }
    )
    assert blocked["allowed"] is False
    cleared = customer_delivery_rights(
        {
            "narration": {
                "engine": "owner_recorded",
                "consent": True,
                "license": "owner-recorded-consent",
            },
            "soundtrack_source": "amicor_original",
            "soundtrack_provenance": "amicor-original-instrumental",
            "soundtrack_commercial_use": True,
        }
    )
    assert cleared["allowed"] is True
    quote = commercial_release_cost_quote()
    assert quote["lipsync_usd"] == 0.42
    assert quote["customer_price_usd"] == 49.0
    assert quote["estimated_total_usd"] == 4.67


def test_unverified_rights_block_production_ready_export():
    payload = {
        "project": {"title": "Rights", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
        "brief": {},
        "brand": {},
        "scenes": [],
        "assets": [
            {
                "id": "vid",
                "kind": "video",
                "title": "Final",
                "status": "GENERATED",
                "url": "/media/final.mp4",
                "metadata": {
                    "final_promo": True,
                    "render_mode": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
                    "true_ai_motion_synthesis": True,
                    "preview_only": False,
                    "lip_sync": True,
                    "captions_burned_in": True,
                    "audio_present": True,
                    "duration_seconds": 30,
                    "license_status": "GREEN",
                    "narration": {"engine": "edge-tts"},
                    "bed_source": "synthetic_test",
                    "click_destination": {
                        "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial",
                        "http_status": 200,
                        "verified": True,
                    },
                },
            }
        ],
    }
    social = export_project_package(payload, fmt="json")["package"]["social_media_package"]
    assert social["production_ready"] is False


def test_test_refund_is_idempotent_and_not_actual_revenue():
    reset_studio_orders_for_tests()
    started = create_studio_checkout_order(
        owner_id="owner-release",
        project_id="project-release",
        success_url="https://example.invalid/success",
        cancel_url="https://example.invalid/cancel",
    )
    order_id = started["order"]["id"]
    paid = complete_test_checkout(order_id, owner_id="owner-release")
    assert paid["payment_mode"] in {"test", "test_fake"}
    refunded = refund_test_order(order_id, owner_id="owner-release")
    assert refunded["status"] == "refunded"
    assert refunded["refund"]["live_refund"] is False
    assert refunded["refund"]["actual_revenue"] is False
    again = refund_test_order(order_id, owner_id="owner-release")
    assert again["duplicate"] is True
