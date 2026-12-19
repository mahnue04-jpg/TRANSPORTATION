"""Cartoon correction stays reference-conditioned and inside the allowance."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.character_correction import (
    CARTOON_CORRECTION_PROMPT,
    CORRECTION_ALLOWANCE_USD,
    _trusted_https_host,
    correct_cartoon_still,
    prepare_motion_jobs,
    quote_correction_usd,
)


def test_correction_quote_stays_within_five_cents():
    quote = quote_correction_usd(width=576, height=1024)
    assert quote == 0.009
    assert quote <= CORRECTION_ALLOWANCE_USD
    jobs = prepare_motion_jobs(cartoon_reference="cartoon", photoreal_reference="photo")
    assert all(job["execute"] is False for job in jobs)
    assert all(job["blocked_until"] == "owner_visual_approval" for job in jobs)
    assert {job["id"] for job in jobs} == {"cartoon_motion_5s", "human_motion_5s"}
    assert "single character" in CARTOON_CORRECTION_PROMPT
    assert "Do not add a second person" in CARTOON_CORRECTION_PROMPT
    assert _trusted_https_host("https://v3.fal.media/files/example.png", ("fal.media",))
    assert not _trusted_https_host("https://evil.example/upload", ("fal.media", "fal.ai"))


def test_correction_stops_when_quote_exceeds_allowance(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.character_correction.quote_correction_usd",
        lambda **kwargs: 0.06,
    )
    called = {"upload": False}

    def _no_upload(path):
        called["upload"] = True
        raise AssertionError("upload must not run")

    monkeypatch.setattr(
        "app.core.nova.creative_studio.character_correction._upload_reference",
        _no_upload,
    )
    reference = tmp_path / "cartoon.png"
    reference.write_bytes(b"png-bytes-not-used")
    result = correct_cartoon_still(reference_path=reference, spent_usd=0.012)
    assert result["ok"] is False
    assert result["generation_invoked"] is False
    assert called["upload"] is False
    assert "allowance" in result["blocker"]


def test_correction_stops_when_ceiling_would_be_exceeded(monkeypatch, tmp_path):
    called = {"upload": False}

    def _no_upload(path):
        called["upload"] = True
        raise AssertionError("upload must not run")

    monkeypatch.setattr(
        "app.core.nova.creative_studio.character_correction._upload_reference",
        _no_upload,
    )
    reference = tmp_path / "cartoon.png"
    reference.write_bytes(b"png-bytes-not-used")
    result = correct_cartoon_still(reference_path=reference, spent_usd=5.995)
    assert result["ok"] is False
    assert result["generation_invoked"] is False
    assert called["upload"] is False
    assert "ceiling" in result["blocker"]
