"""One compact imported-media customer pass per Director V2 category.

Does not regenerate accepted A01/A06 geometric evidence. Fictional fixtures only.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError
from app.core.nova.creative_studio.director_library import write_fictional_footage, write_fictional_product_still
from app.core.nova.creative_studio.director_media import probe_media, sha256_file, write_score_wav
from app.core.nova.creative_studio.store import reset_store_for_tests

CATEGORIES = (
    "social_media_video",
    "business_commercial",
    "childrens_story",
    "music_video",
    "original_soundtrack",
    "movie",
    "business_production_package",
)


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", "12")
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_MOVIE_PREVIEW_SECONDS", "12")
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_store_for_tests()
    yield
    reset_store_for_tests()


def _walk(director: CreativeDirector, *, owner: str, category: str, title: str) -> dict:
    session = director.create_session(owner, prompt=title, category=category, mode="guided")
    sid = session["id"]
    director.apply_action(owner, sid, "update_plan", {"title": title, "category": category})
    director.apply_action(owner, sid, "create_project", {"title": title})
    director.apply_action(owner, sid, "generate_script", {})
    director.apply_action(owner, sid, "generate_storyboard", {})
    director.apply_action(owner, sid, "acknowledge_rights", {"original_or_cleared": True, "consent_acknowledged": True})
    return director.get_session(owner, sid)


def _ingest(director: CreativeDirector, session: dict, tmp_path: Path) -> dict:
    category = session["category"]
    sid = session["id"]
    owner = session["owner_id"]
    stills = tmp_path / sid
    stills.mkdir(parents=True, exist_ok=True)
    if category == "social_media_video":
        lamp = stills / "harbor-lamp.png"
        write_fictional_product_still(lamp, kind="lamp", title="Harbor Lamp Co")
        director.ingest_library(owner, sid, data=lamp.read_bytes(), filename="harbor-lamp.png", role="product", authorized=True)
    elif category == "business_commercial":
        kettle = stills / "northwind-kettle.png"
        write_fictional_product_still(kettle, kind="kettle", title="Northwind Kettle")
        director.ingest_library(owner, sid, data=kettle.read_bytes(), filename="northwind-kettle.png", role="product", authorized=True)
        raw = director.store.get(owner, sid)
        assert raw is not None
        raw["customer_brief"] = {"seconds_variants": (4,), "seconds": 4}
        director.store.save(raw)
    elif category == "childrens_story":
        character = stills / "pip.png"
        background = stills / "hill.png"
        write_fictional_product_still(character, kind="character", title="Pip Quill")
        write_fictional_product_still(background, kind="storefront", title="Paper Moon hill")
        director.ingest_library(owner, sid, data=character.read_bytes(), filename="pip.png", role="character", authorized=True)
        director.ingest_library(owner, sid, data=background.read_bytes(), filename="hill.png", role="background", authorized=True)
        director.ingest_library(
            owner,
            sid,
            data=json.dumps({"name": "Pip Quill", "joints": ["head", "torso"], "applied": False}).encode(),
            filename="pip-rig.json",
            role="character_rig",
            authorized=True,
        )
    elif category == "music_video":
        wav = stills / "copper-rail.wav"
        write_score_wav(wav, seconds=3.5, mood="bright", genre="hiphop")
        still = stills / "platform.png"
        write_fictional_product_still(still, kind="storefront", title="Copper Rail platform")
        director.ingest_library(owner, sid, data=wav.read_bytes(), filename="copper-rail.wav", role="soundtrack", authorized=True)
        director.ingest_library(owner, sid, data=still.read_bytes(), filename="platform.png", role="product", authorized=True)
    elif category == "original_soundtrack":
        wav = stills / "platform-score.wav"
        write_score_wav(wav, seconds=3.5, mood="warm", genre="cinematic")
        director.ingest_library(owner, sid, data=wav.read_bytes(), filename="platform-score.wav", role="soundtrack", authorized=True)
    elif category == "movie":
        still = stills / "lantern-map.png"
        write_fictional_product_still(still, kind="lamp", title="Lantern Cartographers")
        footage = stills / "lantern-walk.mp4"
        write_fictional_footage(footage, still=still, seconds=1.2)
        score = stills / "lantern-theme.wav"
        write_score_wav(score, seconds=3.0, mood="warm", genre="cinematic")
        director.ingest_library(owner, sid, data=still.read_bytes(), filename="lantern-map.png", role="product", authorized=True)
        director.ingest_library(owner, sid, data=footage.read_bytes(), filename="lantern-walk.mp4", role="footage", authorized=True)
        director.ingest_library(owner, sid, data=score.read_bytes(), filename="lantern-theme.wav", role="soundtrack", authorized=True)
    elif category == "business_production_package":
        store = stills / "willow-store.png"
        write_fictional_product_still(store, kind="storefront", title="Willow & Pine Provisions")
        director.ingest_library(owner, sid, data=store.read_bytes(), filename="willow-store.png", role="product", authorized=True)
        raw = director.store.get(owner, sid)
        assert raw is not None
        raw["customer_brief"] = {"seconds_variants": (4,), "seconds": 4, "social_seconds": 4}
        director.store.save(raw)
    return director.get_session(owner, sid)


def _preview(director: CreativeDirector, session: dict) -> dict:
    owner = session["owner_id"]
    sid = session["id"]
    presented = director.get_session(owner, sid)
    approved = director.approve(
        owner,
        sid,
        action="start_local_preview",
        plan_version=presented["plan_version"],
        effect="local_illustrated_preview",
    )
    return director.apply_action(
        owner,
        sid,
        "start_local_preview",
        {},
        approval_id=approved["approval"]["id"],
    )


def _copy_evidence(label: str, presented: dict, dest: Path) -> list[dict]:
    dest.mkdir(parents=True, exist_ok=True)
    rows = []
    for artifact in presented.get("artifacts") or []:
        src = Path(str(artifact.get("path") or ""))
        if not src.is_file():
            continue
        if artifact.get("kind") not in {"video", "audio", "zip", "image", "caption", "rights", "manifest"}:
            continue
        target = dest / f"{label}-{src.name}"
        shutil.copy2(src, target)
        probe = probe_media(target) if target.suffix.lower() in {".mp4", ".wav", ".mov"} else {}
        rows.append(
            {
                "kind": artifact.get("kind"),
                "name": target.name,
                "path": str(target),
                "sha256": sha256_file(target),
                "size_bytes": target.stat().st_size,
                "duration_seconds": probe.get("duration_seconds"),
                "quality_class": presented.get("quality_class"),
            }
        )
    return rows


def _kettle_pixels(path: Path) -> int:
    image = Image.open(path).convert("RGB")
    return sum(
        1
        for red, green, blue in image.getdata()
        if abs(red - 168) < 36 and abs(green - 176) < 36 and abs(blue - 184) < 36
    )


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required for imported category batch")
def test_imported_customer_flow_all_categories(tmp_path: Path):
    director = CreativeDirector()
    evidence_root = Path(os.environ.get("NOVA_CREATIVE_DIRECTOR_EVIDENCE_DIR") or tmp_path / "evidence")
    report = {"categories": {}, "unsupported": [], "human_av": "NOT TESTED"}
    titles = {
        "social_media_video": "Harbor Lamp Co — evening glow",
        "business_commercial": "Northwind Kettle — morning boil",
        "childrens_story": "Pip and the Paper Moon",
        "music_video": "Copper Rail Trio — Last Platform Waltz",
        "original_soundtrack": "Copper Rail Trio — platform score",
        "movie": "The Lantern Cartographers",
        "business_production_package": "Willow & Pine Provisions kit",
    }
    for category in CATEGORIES:
        session = _walk(director, owner="owner-a", category=category, title=titles[category])
        imported = _ingest(director, session, tmp_path)
        assert imported["quality_class"] == "user_imported"
        preview = _preview(director, imported)
        assert preview["stage"] in {"review_revise", "approved_render", "delivered"}
        if category == "business_commercial":
            edited = director.apply_action(
                "owner-a",
                imported["id"],
                "revise_scene",
                {"index": 1, "heading": "Kettle on the stove", "dialogue": "Northwind keeps the morning calm."},
            )
            assert edited["action_result"]["diff"]["unrelated_scenes_preserved"] is True
            preview = _preview(director, director.get_session("owner-a", imported["id"]))
        current = director.get_session("owner-a", imported["id"])
        export_approval = director.approve(
            "owner-a",
            imported["id"],
            action="export_deliverable",
            plan_version=current["plan_version"],
            effect="private_download",
        )
        exported = director.apply_action(
            "owner-a",
            imported["id"],
            "export_deliverable",
            {},
            approval_id=export_approval["approval"]["id"],
        )
        assert exported["stage"] == "delivered"
        assert exported["action_result"]["publishing"] is False
        reconnected = director.get_session("owner-a", imported["id"])
        assert reconnected["stage"] == "delivered"
        assert reconnected["library"]
        assert reconnected["artifacts"]
        files = _copy_evidence(category, exported, evidence_root / category)
        report["categories"][category] = {
            "session_id": imported["id"],
            "stage": exported["stage"],
            "quality_class": exported.get("quality_class"),
            "next_action": exported.get("next_action"),
            "files": files,
        }
        with pytest.raises(DirectorError) as missing:
            CreativeDirector().get_session("owner-b", imported["id"])
        assert missing.value.code == "NOT_FOUND"

    posters = list(Path(os.environ.get("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT") or tmp_path / "director").rglob("imported-poster.png"))
    assert posters, "imported poster missing"
    assert any(_kettle_pixels(path) > 80 for path in posters)

    movie_videos = [row for row in report["categories"]["movie"]["files"] if row["kind"] == "video"]
    assert movie_videos
    duration = float(movie_videos[0].get("duration_seconds") or 0)
    assert abs(duration - 12.0) <= 2.0
    movie_lib = director.get_session("owner-a", report["categories"]["movie"]["session_id"])["library"]
    assert any(row.get("role") == "footage" for row in movie_lib)
    assert any(row.get("role") == "soundtrack" for row in movie_lib)

    story_lib = director.get_session("owner-a", report["categories"]["childrens_story"]["session_id"])["library"]
    assert any(row.get("role") == "character_rig" for row in story_lib)
    report["unsupported"] = [
        "character_rig JSON drives illustrated puppet overlay in imported shots; not photoreal skeletal animation",
        "phoneme lip-sync is not implemented; mouth uses timed caption windows (approximate)",
        "cinematic photoreal motion is not implemented",
        "full 30-minute customer-quality movie is pending unless a later $0-capacity pass is confirmed",
        "composition-quality soundtrack generation is unavailable at $0 incremental; WAV/MP3 export uses imported or local synthetic audio",
    ]
    (evidence_root / "imported-batch-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["categories"]["original_soundtrack"]["files"]
    assert report["categories"]["business_production_package"]["files"]
