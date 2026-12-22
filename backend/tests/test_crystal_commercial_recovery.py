"""Recovered Crystal commercial assets and review delivery stay intact."""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.nova.creative_studio.customer_commercial import resolve_asset_root

REPO = Path(__file__).resolve().parents[2]
MASTER = REPO / "commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4"
REVIEW = REPO / "commercial/review/owner-review.html"
SCREENS = REPO / "commercial/production/assets/screens"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_approved_30s_master_hash_is_unchanged():
    assert MASTER.is_file()
    assert _sha256(MASTER) == "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"


def test_recovered_asset_root_finds_crystal_motion():
    root = resolve_asset_root()
    motion = root / "recovered" / "motion-raw.mp4"
    assert motion.is_file()
    assert _sha256(motion) == "130d0eaad23bcc81df51a3ac6c7566825bfb2152185e79a5a2ac681c40b876e5"
    assert (root / "screens" / "voiceledger-personal.png").is_file()
    assert (root / "screens" / "voiceledger-business.png").read_bytes() != (
        root / "screens" / "voiceledger-personal.png"
    ).read_bytes()


def test_review_player_exposes_mobile_playback_and_downloads():
    html = REVIEW.read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert "crystal-product-commercial-30s.mp4" in html
    assert "crystal-product-commercial-60s.mp4" in html
    assert "download=" in html
    assert "https://getamicor.com" in html
    assert "playsinline" in html


def test_six_product_screens_remain_distinct():
    hashes = {_sha256(path) for path in SCREENS.glob("*.png")}
    assert len(hashes) == 6
