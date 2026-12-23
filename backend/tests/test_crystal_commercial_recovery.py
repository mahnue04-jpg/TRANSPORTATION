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


def test_review_commercial_requires_matching_script_and_rate():
    from app.core.nova.creative_studio.customer_commercial import (
        review_commercial_matches_request,
        review_commercial_script,
    )

    script_30 = review_commercial_script(30)
    script_60 = review_commercial_script(60)
    assert "Growth Agent plans your marketing." in script_30
    assert "Growth Agent plans website audits and monthly marketing." in script_60
    assert review_commercial_matches_request(30, script_30, "natural")
    assert review_commercial_matches_request(30, script_30.replace("\n", " "), "+0%")
    assert not review_commercial_matches_request(30, script_60, "natural")
    assert not review_commercial_matches_request(60, script_30, "natural")
    assert review_commercial_matches_request(60, script_60, "natural")
    assert not review_commercial_matches_request(30, script_30, "brisk")
    assert not review_commercial_matches_request(30, "A different customer script.", "natural")


def test_customer_order_closes_on_the_last_line_unless_marked_open(tmp_path, monkeypatch):
    import importlib.util
    import json

    module_path = REPO / "commercial/crystal-30s/compose_commercial.py"
    spec = importlib.util.spec_from_file_location("compose_commercial_close", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    order = tmp_path / "order.json"
    order.write_text(
        json.dumps(
            {
                "lines": [
                    {"name": "line1", "start": 0.12, "text": "Meet AMICOR."},
                    {"name": "line2", "start": 8.4, "text": "Book a walkthrough with the owner."},
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "ORDER_PATH", order)
    module.apply_customer_order()
    assert module.close_start() == 8.4
    order.write_text(
        json.dumps(
            {
                "close": False,
                "lines": [
                    {"name": "growth", "start": 18.4, "text": "Growth Agent plans website audits and monthly marketing."},
                ],
            }
        ),
        encoding="utf-8",
    )
    module.apply_customer_order()
    assert module.close_start() == 10_000.0
    module.DURATIONS = {"growth": 2.0}
    assert module.caption_for_time(18.5).startswith("Growth Agent")
    assert module.caption_for_time(26.0).startswith("Growth Agent")


def test_sixty_second_asset_root_skips_a_pack_without_screens(tmp_path, monkeypatch):
    import importlib.util

    incomplete = tmp_path / "incomplete"
    (incomplete / "recovered").mkdir(parents=True)
    (incomplete / "recovered" / "motion-raw.mp4").write_bytes(b"motion")
    complete = REPO / "commercial" / "crystal-assets"
    module_path = REPO / "commercial/crystal-60s/produce_60s.py"
    spec = importlib.util.spec_from_file_location("produce_60s_assets", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "SOURCE_CANDIDATES", [incomplete, complete])
    assert module.asset_root() == complete


def test_review_server_honors_suffix_and_rejects_bad_ranges():
    import importlib.util

    module_path = REPO / "commercial/review/serve_review.py"
    spec = importlib.util.spec_from_file_location("serve_review_ranges", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert module.parse_byte_range("bytes=-500", 2000) == (1500, 1999)
    assert module.parse_byte_range("bytes=100-", 2000) == (100, 1999)
    assert module.parse_byte_range("bytes=10-20", 2000) == (10, 20)
    assert module.parse_byte_range("bytes=0-1,4-5", 2000) == "unsatisfiable"
    assert module.parse_byte_range("bytes=abc-def", 2000) == "unsatisfiable"
    assert module.parse_byte_range("bytes=-0", 2000) == "unsatisfiable"
