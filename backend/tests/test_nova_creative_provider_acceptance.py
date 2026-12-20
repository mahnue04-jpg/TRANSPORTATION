"""Provider acceptance inventory stays read-only and fail-closed."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import UserContext, get_current_user_context
from app.core.nova.creative_studio.provider_acceptance import (
    acceptance_sequence,
    billed_megapixels,
    credential_inventory,
)
from app.core.nova.creative_studio.router import router
from app.core.nova.router import require_nova_access
from app.db.session import get_db


def test_acceptance_sequence_quotes_steps_and_never_claims_free_generation(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_IMAGE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", raising=False)
    sequence = acceptance_sequence(
        {
            "prices": [
                {"endpoint_id": "fal-ai/flux/schnell", "unit_price": 0.003, "unit": "megapixels"},
                {"endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video", "unit_price": 0.14, "unit": "seconds"},
                {"endpoint_id": "fal-ai/kling-video/lipsync/audio-to-video", "unit_price": 0.014, "unit": "units"},
            ],
            "balance_confirmed": False,
        }
    )
    assert billed_megapixels() == 1
    assert [step["id"] for step in sequence["steps"]] == [
        "photoreal_still_1",
        "photoreal_still_2",
        "cartoon_still_1",
        "cartoon_still_2",
        "cartoon_motion_5s",
        "human_motion_5s",
        "commercial_30s",
    ]
    assert sequence["steps"][0]["cost_ceiling_usd"] == 0.003
    assert sequence["steps"][4]["cost_ceiling_usd"] == 0.7
    assert sequence["steps"][5]["cost_ceiling_usd"] == 0.77
    assert sequence["steps"][6]["cost_ceiling_usd"] == 4.62
    assert sequence["dry_run"] is True
    assert sequence["generation_invoked"] is False
    assert sequence["inventory"]["free_generation_route_verified"] is False
    assert sequence["inventory"]["fal_still_image_adapter_wired"] is True
    assert sequence["quoted_total_usd"] > 5
    assert any("free" in reason.lower() for reason in sequence["blocked_reasons"])


def test_credential_inventory_reports_presence_only(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "present-but-not-a-real-secret-value")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    inventory = credential_inventory()
    assert inventory["fal_key_present"] is True
    assert inventory["openai_key_present"] is False
    dumped = str(inventory)
    assert "present-but-not-a-real-secret-value" not in dumped


def test_provider_acceptance_http_is_owner_gated_and_dry_run(monkeypatch):
    holder = {
        "user": UserContext(
            user_id="owner-accept",
            email="owner-accept@example.invalid",
            role="owner",
            organization_id="org-accept",
        )
    }
    monkeypatch.setattr(
        "app.core.nova.creative_studio.provider_acceptance.provider_acceptance_report",
        lambda probe_live=True: {
            "execute_still_acceptance": False,
            "probe": {"generation_invoked": False, "fal_key_present": True},
            "sequence": {"dry_run": True, "generation_invoked": False, "quoted_total_usd": 5.72},
        },
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: holder["user"]
    app.dependency_overrides[get_db] = lambda: None
    client = TestClient(app)
    response = client.get("/api/nova/creative/provider-acceptance")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["execute_still_acceptance"] is False
    assert body["sequence"]["generation_invoked"] is False
    assert "FAL_KEY" not in response.text


def test_unverified_balance_stops_still_generation(monkeypatch):
    from app.core.nova.creative_studio import fal_flux_schnell
    from app.core.nova.creative_studio.provider_acceptance import execute_still_acceptance

    monkeypatch.setattr(
        "app.core.nova.creative_studio.provider_acceptance.probe_fal_readonly",
        lambda: {
            "balance_confirmed": False,
            "billing_http": 403,
            "generation_invoked": False,
            "prices": [],
            "credits": None,
        },
    )
    called = {"generate": False}

    def _blocked_generate(self, **kwargs):
        called["generate"] = True
        raise AssertionError("billable generate must not run")

    monkeypatch.setattr(fal_flux_schnell.FalFluxSchnellImageProvider, "generate", _blocked_generate)
    result = execute_still_acceptance(owner_id="owner-accept", project_id="proj-accept")
    assert result["generation_invoked"] is False
    assert result["actual_charges_usd"] == 0.0
    assert result["billing_http"] == 403
    assert "STOP" in result["blocker"]
    assert called["generate"] is False


def test_flux_adapter_stays_off_without_acceptance_live_flag(monkeypatch):
    from app.core.nova.creative_studio.fal_flux_schnell import FalFluxSchnellImageProvider

    monkeypatch.setenv("FAL_KEY", "present-but-not-a-real-secret-value")
    monkeypatch.delenv("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED", raising=False)
    result = FalFluxSchnellImageProvider().generate(prompt="photoreal portrait", aspect_ratio="9:16")
    assert result["asset_generated"] is False
    assert result["status"] == "DISABLED"
    assert "present-but-not-a-real-secret-value" not in str(result)
