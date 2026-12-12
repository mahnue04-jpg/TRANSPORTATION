"""Presenter engine correction — framing, facial QC, comparison (zero-cost)."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.facial_qc import analyze_mouth_motion_from_frames, inspect_presenter_video
from app.core.nova.creative_studio.genova_framing import build_framing_pack, crop_framing
from app.core.nova.creative_studio.presenter_engine import (
    engine_comparison_report,
    proposed_short_speaking_proof,
    remaining_sync_budget_usd,
)
from app.core.nova.creative_studio.production_acceptance import enterprise_dashboard_payload
from PIL import Image


def test_remaining_budget_after_option_c() -> None:
    assert float(remaining_sync_budget_usd()) == 0.2546


def test_proposed_proof_not_authorized() -> None:
    prop = proposed_short_speaking_proof()
    assert prop["authorized_to_submit"] is False
    assert prop["option_c_submitted"] is True
    assert prop["voice"]["catalog_id"] == "edge_jenny"
    assert prop["recommended_first"] == "C_kling_avatar_5s_closeup"
    assert prop["integrated_default_speech_engine"] == "kling_avatar_v2"
    assert "Repeat Test A" in " ".join(prop["do_not"]) or any("Test A" in x for x in prop["do_not"])


def test_engine_comparison_forbids_open_smile_method() -> None:
    report = engine_comparison_report()
    assert report["paid_submit"] is False
    assert report["architecture"]["shot_types"]["speech_performance"]["lipsync"] is True
    lipsync = next(e for e in report["engines"] if e["id"] == "kling_lipsync_speech_length")
    assert lipsync.get("test_a_result") == "FAIL"
    avatar = next(e for e in report["engines"] if e["id"] == "kling_avatar_v2")
    assert avatar.get("route_activated") is True
    assert avatar.get("default_speech_engine") is True


def test_framing_pack(tmp_path: Path) -> None:
    src = tmp_path / "still.png"
    Image.new("RGB", (768, 1344), color=(40, 60, 90)).save(src)
    pack = build_framing_pack(still_path=src, out_dir=tmp_path / "pack")
    assert len(pack["crops"]) == 3
    assert Path(pack["crops"][0]["output_path"]).is_file()
    assert pack["crops"][0]["mouth_pose_approved"] is False


def test_static_mouth_detection(tmp_path: Path) -> None:
    frames = []
    for i in range(4):
        p = tmp_path / f"f{i}.jpg"
        # Nearly identical frames → static
        Image.new("RGB", (200, 200), color=(120, 120, 120)).save(p, quality=90)
        frames.append(p)
    result = analyze_mouth_motion_from_frames(frames)
    assert result["static_mouth_suspected"] is True
    assert "STATIC_MOUTH_SHAPES" in result["blockers"]


def test_enterprise_bridge_has_completion_records() -> None:
    payload = enterprise_dashboard_payload([])
    assert payload["completion_records"]
    assert float(payload["costs"]["held_sync_budget_usd"]) == 0.2546
    assert payload["live_payments_enabled"] is False


def test_crop_close_up(tmp_path: Path) -> None:
    src = tmp_path / "full.png"
    Image.new("RGB", (720, 1280), color=(10, 20, 30)).save(src)
    meta = crop_framing(src, framing="close_up_face", out_path=tmp_path / "close.png")
    assert meta["framing"] == "close_up_face"
    assert Path(meta["output_path"]).is_file()
