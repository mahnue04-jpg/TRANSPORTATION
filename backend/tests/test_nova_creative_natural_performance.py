"""Natural performance workflow stays offline, consented, and unapproved."""

from __future__ import annotations

import importlib
import subprocess
import wave
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import UserContext, get_current_user_context
from app.core.nova.creative_studio.natural_performance import (
    FIVE_SECOND_SCRIPT,
    PRODUCTION_SEQUENCE,
    current_acceptance_record,
    dialogue_turn_plan,
    five_second_acceptance_quote,
    five_second_billable_gate,
    inspect_reference_image,
    narration_pace_plan,
    prepare_five_second_acceptance,
    thirty_second_generation_allowed,
    verify_narration_audio,
    word_count,
    words_per_minute,
)
from app.core.nova.creative_studio.router import router
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.router import require_nova_access
from app.db.session import get_db

ROOT = Path(__file__).resolve().parents[1]


def _write_wav(path: Path, seconds: float = 2.0, freq: int = 220) -> None:
    rate = 24000
    frames = int(rate * seconds)
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        samples = bytearray()
        for index in range(frames):
            value = int(12000 * __import__("math").sin(2 * 3.14159265 * freq * index / rate))
            samples.extend(int(value).to_bytes(2, "little", signed=True))
        handle.writeframes(bytes(samples))


def test_sequence_blocks_thirty_second_commercial_until_five_second_acceptance():
    record = current_acceptance_record()
    assert record["sequence"] == list(PRODUCTION_SEQUENCE)
    assert record["sequence"][0] == "script"
    assert record["sequence"][1] == "narration"
    assert record["sequence"][-1] == "owner_approval"
    assert record["owner_visual_review"] == "failed"
    assert record["commercial_approved"] is False
    assert record["five_second_walking_talking_accepted"] is True
    assert record["five_second_checksum_sha256"] == "f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192"
    assert record["full_length_commercial_accepted"] is False
    assert thirty_second_generation_allowed(record) is False
    plan = narration_pace_plan("Welcome to AMICOR. Business work stays clear.")
    assert plan["prepare_before_video"] is True
    assert plan["target_wpm_min"] == 130
    assert words_per_minute("one two three four five", 2.0) == 150.0


def test_five_second_acceptance_stays_blocked_without_narration_and_owner_spend_authorization():
    package = prepare_five_second_acceptance(
        probe={
            "balance_confirmed": True,
            "credits": {"current_balance": 3.1173685},
            "prices": [
                {"endpoint_id": "fal-ai/flux/schnell", "unit_price": 0.003, "unit": "megapixels", "source": "test"},
                {"endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video", "unit_price": 0.14, "unit": "seconds", "source": "test"},
                {"endpoint_id": "fal-ai/kling-video/lipsync/audio-to-video", "unit_price": 0.014, "unit": "units", "source": "test"},
            ],
        }
    )
    assert package["generation_invoked"] is False
    assert package["actual_expenditure_usd"] == 0.0
    assert package["iphone_preview_ready"] is False
    assert package["thirty_second_commercial"] is False
    assert package["gate"]["allowed"] is False
    assert word_count(FIVE_SECOND_SCRIPT) == 12
    assert 4.5 <= package["narration_plan"]["target_duration_seconds"] <= 6.0
    cleared = {
        "narration": {"engine": "owner_recorded", "license": "owner-recorded-consent", "consent": True},
        "owner_narration_consent": True,
    }
    still_blocked = five_second_billable_gate(
        narration_metadata=cleared,
        owner_spending_authorized=False,
        quote=package["gate"]["quote"],
    )
    assert still_blocked["allowed"] is False
    authorized = five_second_billable_gate(
        narration_metadata=cleared,
        owner_spending_authorized=True,
        voice_sample_approved=False,
        quote=package["gate"]["quote"],
    )
    assert authorized["allowed"] is False
    approved = five_second_billable_gate(
        narration_metadata=cleared,
        owner_spending_authorized=True,
        voice_sample_approved=True,
        quote=package["gate"]["quote"],
    )
    assert approved["allowed"] is False
    verified = five_second_billable_gate(
        narration_metadata=cleared,
        owner_spending_authorized=True,
        voice_sample_approved=True,
        full_body_reference={
            "checksum_sha256": "corrected-reference",
            "source_reference_sha256": "6e3df8034c834b25ea8e3a4b6823360c176cbaad12afe46dbecb6ee30d3d8876",
            "model": "blackforestlabs/flux-3/klein/edit-image",
            "feet_visible": True,
            "full_body_visible": True,
            "walking_space": True,
            "identity_matches_approved_presenter": True,
            "owner_visual_review_approved": True,
        },
        quote=package["gate"]["quote"],
    )
    assert verified["allowed"] is True
    assert authorized["generation_invoked"] is False


def test_quote_uses_authenticated_rates_and_does_not_generate():
    quote = five_second_acceptance_quote(
        probe={
            "balance_confirmed": True,
            "credits": {"current_balance": 3.1173685},
            "prices": [
                {"endpoint_id": "fal-ai/flux/schnell", "unit_price": 0.003, "unit": "megapixels", "source": "test"},
                {"endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video", "unit_price": 0.14, "unit": "seconds", "source": "test"},
                {"endpoint_id": "fal-ai/kling-video/lipsync/audio-to-video", "unit_price": 0.014, "unit": "units", "source": "test"},
            ],
        }
    )
    assert quote["total_usd"] == pytest.approx(0.773)
    assert quote["fits_confirmed_balance"] is True
    assert quote["commercial_30s_fits_balance"] is False
    assert quote["generation_invoked"] is False
    assert quote["owner_recorded_narration_usd"] == 0.0


def test_dialogue_plan_requires_separate_voices_and_turns():
    ok = dialogue_turn_plan(
        {
            "characters": [
                {"name": "Maya", "description": "teal jacket", "voice": "nova"},
                {"name": "Eli", "description": "black coat", "voice": "onyx"},
            ],
            "timeline": [
                {"speaker": "Eli", "start": 0, "end": 2, "text": "Hello"},
                {"speaker": "Maya", "start": 2, "end": 4, "text": "Welcome"},
            ],
        }
    )
    assert ok["turns_ok"] is True
    assert ok["separate_voices"] is True
    bad = dialogue_turn_plan(
        {
            "characters": [
                {"name": "Maya", "description": "teal jacket", "voice": "nova"},
                {"name": "Eli", "description": "black coat", "voice": "nova"},
            ],
            "timeline": [
                {"speaker": "Maya", "start": 0, "end": 3, "text": "Hello"},
                {"speaker": "Eli", "start": 2, "end": 4, "text": "Hi"},
            ],
        }
    )
    assert bad["turns_ok"] is False


def test_chest_up_still_is_rejected_as_full_body_reference():
    still = Path("/opt/cursor/artifacts/creative-studio-acceptance-stills/photoreal_still_1.png")
    if not still.is_file():
        pytest.skip("approved chest-up still is not on this machine")
    inspected = inspect_reference_image(still.read_bytes(), still.name)
    assert inspected["ok"] is False
    assert inspected["chest_up_still_rejected"] is True


def test_narration_audio_check_detects_presence_and_loudness(tmp_path):
    wav = tmp_path / "narration.wav"
    _write_wav(wav, seconds=2.0)
    checks = verify_narration_audio(wav, "Welcome to AMICOR today")
    assert checks["audio_present"] is True
    assert checks["loud_enough"] is True
    assert checks["audible_narration"] is True


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(tmp_path / "ops.json"))
    service = CreativeStudioService(CreativeStudioStore())
    routes = importlib.import_module("app.core.nova.creative_studio.router")
    monkeypatch.setattr(routes, "get_service", lambda db=None: service)
    monkeypatch.setattr(
        "app.core.nova.creative_studio.natural_performance.five_second_acceptance_quote",
        lambda probe=None: {"total_usd": 0.773, "balance_usd": 3.12, "generation_invoked": False},
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: UserContext(
        user_id="owner-perf",
        email="owner-perf@example.invalid",
        role="staff",
        organization_id="org-perf",
    )
    client = TestClient(app)
    project = client.post(
        "/api/nova/creative/projects",
        json={"title": "Performance", "project_type": "promo_video", "duration_target": 30, "platform": "TikTok"},
    )
    assert project.status_code == 200, project.text
    return client, project.json()["id"], tmp_path


def test_narration_upload_requires_consent_and_stays_private(studio, tmp_path):
    client, project_id, media = studio
    wav = tmp_path / "owner.wav"
    _write_wav(wav)
    denied = client.post(
        f"/api/nova/creative/projects/{project_id}/natural-performance/narration",
        files={"file": ("owner.wav", wav.read_bytes(), "audio/wav")},
        data={"script": "Welcome to AMICOR.", "consent": "false"},
    )
    assert denied.status_code == 422
    saved = client.post(
        f"/api/nova/creative/projects/{project_id}/natural-performance/narration",
        files={"file": ("owner.wav", wav.read_bytes(), "audio/wav")},
        data={"script": "Welcome to AMICOR.", "consent": "true"},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["narration_rights"]["status"] == "GREEN"
    assert body["commercial_approved"] is False
    assert body["audio_checks"]["audio_present"] is True
    public = client.get(body["asset"]["url"])
    assert public.status_code in {401, 403, 404}


def test_performance_status_and_ui_controls_are_present(studio):
    client, _project_id, _media = studio
    status = client.get("/api/nova/creative/natural-performance/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["commercial_approved"] is False
    assert body["thirty_second_commercial_blocked"] is True
    enterprise = client.get("/api/nova/creative/enterprise-status")
    assert enterprise.status_code == 200
    record = enterprise.json()["natural_performance_acceptance"]
    assert record["owner_visual_review"] == "failed"
    assert record["commercial_approved"] is False
    html = (ROOT / "static" / "nova-creative" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "static" / "nova-creative" / "creative.js").read_text(encoding="utf-8")
    assert 'id="record-owner-narration"' in html
    assert 'id="owner-narration-consent"' in html
    assert 'id="save-full-body-reference"' in html
    assert "getUserMedia" in js
    assert "/natural-performance/narration" in js
