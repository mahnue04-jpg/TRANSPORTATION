"""Isolated Director V2 library: imported media is rendered, missing files remedy, owners stay apart."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError
from app.core.nova.creative_studio.director_acceptance import render_category_preview
from app.core.nova.creative_studio.director_library import (
    encode_imported_footage,
    write_fictional_footage,
    write_fictional_product_still,
)
from app.core.nova.creative_studio.store import reset_store_for_tests


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", "2")
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_store_for_tests()
    yield
    reset_store_for_tests()


def _ready(director: CreativeDirector, *, category: str, title: str, mode: str = "guided"):
    session = director.create_session("owner-a", prompt=title, category=category, mode=mode)
    director.apply_action(
        "owner-a",
        session["id"],
        "update_plan",
        {"title": title, "category": category},
    )
    director.apply_action("owner-a", session["id"], "create_project", {"title": title})
    director.apply_action(
        "owner-a",
        session["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    presented = director.get_session("owner-a", session["id"])
    approved = director.approve(
        "owner-a",
        session["id"],
        action="start_local_preview",
        plan_version=presented["plan_version"],
        effect="local_illustrated_preview",
    )
    return session, approved


def _kettle_pixels(path: Path) -> int:
    image = Image.open(path).convert("RGB")
    return sum(
        1
        for red, green, blue in image.getdata()
        if abs(red - 168) < 36 and abs(green - 176) < 36 and abs(blue - 184) < 36
    )


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for local illustrated encodes")
def test_imported_product_still_is_composited_into_preview(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(
        director,
        category="business_commercial",
        title="Northwind Kettle — morning boil",
    )
    kettle = tmp_path / "northwind-kettle.png"
    write_fictional_product_still(kettle, kind="kettle", title="Northwind Kettle")
    imported = director.ingest_library(
        "owner-a",
        session["id"],
        data=kettle.read_bytes(),
        filename="northwind-kettle.png",
        role="product",
        authorized=True,
    )
    assert imported["quality_class"] == "user_imported"
    assert imported["library"][0]["role"] == "product"
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    result = render_category_preview(raw, tmp_path / "imported-commercial")
    assert result["quality"]["quality_class"] == "user_imported"
    assert result["quality"]["render_mode"] == "imported_still_composite"
    assert "User-imported" in result["message"]
    posters = list((tmp_path / "imported-commercial").rglob("imported-poster.png"))
    assert posters, "imported poster was not written"
    poster = posters[0]
    assert _kettle_pixels(poster) > 80
    draft = render_category_preview(
        {
            **raw,
            "library": [],
            "plan": {**(raw.get("plan") or {}), "brand_assets": []},
        },
        tmp_path / "draft-commercial",
    )
    assert draft["quality"]["quality_class"] == "draft_placeholder"
    assert draft["quality"]["render_mode"] == "illustrated_puppet_keyframes"
    assert "Draft placeholder" in draft["message"]


def test_professional_preview_requires_imported_media():
    director = CreativeDirector()
    session, approved = _ready(
        director,
        category="business_commercial",
        title="Northwind Kettle — morning boil",
        mode="professional",
    )
    checked = director.apply_action("owner-a", session["id"], "validate_missing", {})
    assert checked["action_result"]["ready"] is False
    assert checked["next_action"] == "assign_media"
    with pytest.raises(DirectorError) as exc:
        director.apply_action(
            "owner-a",
            session["id"],
            "start_local_preview",
            {},
            approval_id=approved["approval"]["id"],
        )
    assert exc.value.code == "MEDIA_REQUIRED"


def test_professional_import_unlocks_local_preview(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(
        director,
        category="business_commercial",
        title="Northwind Kettle — morning boil",
        mode="professional",
    )
    blocked = director.apply_action("owner-a", session["id"], "validate_missing", {})
    assert blocked["next_action"] == "assign_media"
    kettle = tmp_path / "northwind-kettle.png"
    write_fictional_product_still(kettle, kind="kettle", title="Northwind Kettle")
    imported = director.ingest_library(
        "owner-a",
        session["id"],
        data=kettle.read_bytes(),
        filename="northwind-kettle.png",
        role="product",
        authorized=True,
    )
    assert imported["next_action"] == "start_local_preview"
    assert imported["stage"] == "approved_render"
    current = next(row for row in imported["stage_board"] if row.get("status") == "in_progress")
    assert current["id"] == "approved_render"
    reassigned = director.apply_action(
        "owner-a",
        session["id"],
        "assign_media",
        {"asset_id": imported["imported"]["id"], "role": "background"},
    )
    assert reassigned["next_action"] == "assign_media"
    assert reassigned["stage"] == "preflight"


def test_unusable_imported_still_surfaces_a_remedy(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(
        director,
        category="social_media_video",
        title="Harbor Lamp Co evening",
    )
    lamp = tmp_path / "harbor-lamp.png"
    write_fictional_product_still(lamp, kind="lamp", title="Harbor Lamp Co")
    director.ingest_library(
        "owner-a",
        session["id"],
        data=lamp.read_bytes(),
        filename="harbor-lamp.png",
        role="product",
        authorized=True,
    )
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    stored = Path(str(raw["library"][0]["path"]))
    stored.unlink()
    with pytest.raises(DirectorError) as exc:
        render_category_preview(raw, tmp_path / "broken")
    assert exc.value.code == "MEDIA_UNUSABLE"
    assert "replacement" in exc.value.message.lower()


def test_library_files_are_owner_scoped(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(director, category="image_production", title="Willow stills")
    still = tmp_path / "storefront.png"
    write_fictional_product_still(still, kind="storefront", title="Willow & Pine")
    imported = director.ingest_library(
        "owner-a",
        session["id"],
        data=still.read_bytes(),
        filename="storefront.png",
        role="background",
        authorized=True,
    )
    asset_id = imported["imported"]["id"]
    path = director.library_file("owner-a", session["id"], asset_id)
    assert path.is_file()
    assert "owner-a" in path.parts
    other = CreativeDirector()
    with pytest.raises(DirectorError) as missing:
        other.get_session("owner-b", session["id"])
    assert missing.value.code == "NOT_FOUND"
    with pytest.raises(DirectorError) as forbidden:
        other.library_file("owner-b", session["id"], asset_id)
    assert forbidden.value.code == "NOT_FOUND"


def test_guided_draft_still_renders_without_import():
    director = CreativeDirector()
    session, _approved = _ready(director, category="social_media_video", title="Harbor Lamp Co evening")
    checked = director.apply_action("owner-a", session["id"], "validate_missing", {})
    assert checked["action_result"]["ready"] is True
    assert checked["next_action"] == "start_local_preview"
    assert checked["quality_class"] == "draft_placeholder"


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for imported audio pad")
def test_imported_soundtrack_skips_synthetic_score(tmp_path: Path):
    from app.core.nova.creative_studio.director_media import write_score_wav

    director = CreativeDirector()
    session, _approved = _ready(director, category="original_soundtrack", title="Copper Rail score")
    wav = tmp_path / "track.wav"
    write_score_wav(wav, seconds=1.0, mood="warm", genre="cinematic")
    director.ingest_library(
        "owner-a",
        session["id"],
        data=wav.read_bytes(),
        filename="track.wav",
        role="soundtrack",
        authorized=True,
    )
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    result = render_category_preview(raw, tmp_path / "score")
    assert result["quality"]["quality_class"] == "user_imported"
    assert "Imported original" in result["message"]


def test_safe_name_keeps_extension_on_long_filenames():
    from app.core.nova.creative_studio.director_library import _safe_name

    name = _safe_name(("harbor-lamp-product-still-" * 8) + ".png")
    assert name.endswith(".png")
    assert len(name) <= 80


def test_role_reassignment_rejects_kind_mismatch(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(director, category="business_commercial", title="Northwind Kettle — morning boil")
    kettle = tmp_path / "northwind-kettle.png"
    write_fictional_product_still(kettle, kind="kettle", title="Northwind Kettle")
    imported = director.ingest_library(
        "owner-a",
        session["id"],
        data=kettle.read_bytes(),
        filename="northwind-kettle.png",
        role="product",
        authorized=True,
    )
    with pytest.raises(DirectorError) as exc:
        director.apply_action(
            "owner-a",
            session["id"],
            "assign_media",
            {"asset_id": imported["imported"]["id"], "role": "soundtrack"},
        )
    assert exc.value.code == "INVALID_ROLE"


def test_validate_missing_clears_stale_library_hint(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(director, category="social_media_video", title="Harbor Lamp Co evening")
    first = director.apply_action("owner-a", session["id"], "validate_missing", {})
    assert first["action_result"]["recommended_media"]
    lamp = tmp_path / "harbor-lamp.png"
    write_fictional_product_still(lamp, kind="lamp", title="Harbor Lamp Co")
    director.ingest_library(
        "owner-a",
        session["id"],
        data=lamp.read_bytes(),
        filename="harbor-lamp.png",
        role="product",
        authorized=True,
    )
    later = director.apply_action("owner-a", session["id"], "validate_missing", {})
    assert later["action_result"]["recommended_media"] == []
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    assert not raw.get("library_hint")


def test_clip_kwargs_do_not_skip_speech_for_commercial(monkeypatch, tmp_path: Path):
    from app.core.nova.creative_studio import director_acceptance
    from app.core.nova.creative_studio import director_library

    score = tmp_path / "score.wav"
    voice = tmp_path / "voice.wav"
    score.write_bytes(b"RIFF")
    voice.write_bytes(b"RIFF")
    monkeypatch.setattr(director_library, "imported_bundle", lambda session: {"soundtrack": score, "narration": voice})
    kwargs = director_acceptance._clip_imported_kwargs({"category": "business_commercial"})
    assert kwargs["skip_speech"] is False
    assert kwargs["imported_audio"] == score
    assert kwargs["imported_narration"] == voice
    music = director_acceptance._clip_imported_kwargs({"category": "music_video"})
    assert music["skip_speech"] is True


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for imported track duration")
def test_imported_track_controls_music_and_score_duration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.core.nova.creative_studio.director_media import probe_media, write_score_wav

    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", raising=False)
    director = CreativeDirector()
    session, _approved = _ready(director, category="music_video", title="Copper Rail Trio — Last Platform Waltz")
    wav = tmp_path / "copper-rail-original.wav"
    write_score_wav(wav, seconds=3.0, mood="bright", genre="hiphop")
    director.ingest_library(
        "owner-a",
        session["id"],
        data=wav.read_bytes(),
        filename="copper-rail-original.wav",
        role="soundtrack",
        authorized=True,
    )
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    result = render_category_preview(raw, tmp_path / "music-duration")
    videos = [Path(row["path"]) for row in result["artifacts"] if row.get("kind") == "video"]
    assert videos
    duration = float(probe_media(videos[0]).get("duration_seconds") or 0)
    assert 2.6 <= duration <= 3.4

    score_session, _approved = _ready(director, category="original_soundtrack", title="Copper Rail Trio — platform score")
    director.ingest_library(
        "owner-a",
        score_session["id"],
        data=wav.read_bytes(),
        filename="copper-rail-original.wav",
        role="soundtrack",
        authorized=True,
    )
    score_raw = director.store.get("owner-a", score_session["id"])
    assert score_raw is not None
    scored = render_category_preview(score_raw, tmp_path / "score-duration")
    waves = [Path(row["path"]) for row in scored["artifacts"] if row.get("kind") == "audio"]
    assert waves
    score_dur = float(probe_media(waves[0]).get("duration_seconds") or 0)
    assert 2.6 <= score_dur <= 3.4


def test_imported_audio_seconds_respects_plan_and_category_cap(monkeypatch, tmp_path: Path):
    from app.core.nova.creative_studio import director_acceptance
    from app.core.nova.creative_studio import director_library
    from app.core.nova.creative_studio import director_media

    wav = tmp_path / "long-authorized.wav"
    wav.write_bytes(b"RIFF")
    monkeypatch.setattr(director_library, "imported_bundle", lambda session: {"soundtrack": wav})
    monkeypatch.setattr(director_media, "probe_media", lambda path: {"duration_seconds": 600.0})
    music = director_acceptance._imported_audio_seconds({"category": "music_video"}, 180)
    assert music == 180.0
    soundtrack = director_acceptance._imported_audio_seconds({"category": "original_soundtrack"}, 150)
    assert soundtrack == 150.0
    within_cap = director_acceptance._imported_audio_seconds({"category": "music_video"}, 210)
    assert within_cap == 210.0
    monkeypatch.setattr(director_media, "probe_media", lambda path: {"duration_seconds": 3.0})
    short_track = director_acceptance._imported_audio_seconds({"category": "music_video"}, 180)
    assert short_track == 3.0


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for imported footage duration")
def test_imported_footage_encode_and_six_chapter_join_honor_plan(tmp_path: Path):
    from app.core.nova.creative_studio.director_longform import render_or_resume_longform
    from app.core.nova.creative_studio.director_media import probe_media, write_score_wav

    still = tmp_path / "lantern-map.png"
    write_fictional_product_still(still, kind="lamp", title="Lantern Cartographers")
    footage = tmp_path / "lantern-walk.mp4"
    write_fictional_footage(footage, still=still, seconds=1.2)
    bed = tmp_path / "bed.wav"
    write_score_wav(bed, seconds=2.0, mood="warm", genre="cinematic")
    encoded = encode_imported_footage(
        footage=footage,
        audio_path=bed,
        output=tmp_path / "chapter.mp4",
        seconds=2.0,
        width=640,
        height=360,
    )
    assert abs(float(encoded.get("duration_seconds") or 0) - 2.0) <= 0.35
    assert encoded.get("video")
    assert encoded.get("audio")

    joined = render_or_resume_longform(
        tmp_path / "movie",
        title="The Lantern Cartographers",
        total_seconds=12.0,
        chapter_count=6,
        width=640,
        height=360,
        imported_still=still,
        imported_footage=footage,
        quality_class="user_imported",
    )
    duration = float(joined["output"]["duration_seconds"] or 0)
    assert abs(duration - 12.0) <= 2.0
    probe = probe_media(Path(joined["output"]["path"]))
    assert probe.get("video")
    assert probe.get("audio")
    assert joined["manifest"]["status"] == "joined"
    assert len(joined["manifest"]["chapters"]) == 6


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for imported score continuity")
def test_short_imported_movie_score_stays_audible_across_chapter(tmp_path: Path):
    import subprocess

    from app.core.nova.creative_studio.director_longform import render_or_resume_longform
    from app.core.nova.creative_studio.director_media import write_score_wav

    still = tmp_path / "lantern-map.png"
    write_fictional_product_still(still, kind="lamp", title="Lantern Cartographers")
    footage = tmp_path / "lantern-walk.mp4"
    write_fictional_footage(footage, still=still, seconds=1.2)
    bed = tmp_path / "bed.wav"
    write_score_wav(bed, seconds=2.0, mood="warm", genre="cinematic")
    joined = render_or_resume_longform(
        tmp_path / "movie-audio",
        title="The Lantern Cartographers",
        total_seconds=12.0,
        chapter_count=6,
        width=640,
        height=360,
        imported_still=still,
        imported_footage=footage,
        imported_audio=bed,
        quality_class="user_imported",
    )
    output = Path(joined["output"]["path"])
    assert output.is_file()
    for stamp in ("0.4", "3.2", "7.4", "10.6"):
        measured = subprocess.run(
            ["ffmpeg", "-ss", stamp, "-t", "0.6", "-i", str(output), "-af", "volumedetect", "-f", "null", "-"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        mean = next(
            (line for line in (measured.stderr or "").splitlines() if "mean_volume" in line),
            "",
        )
        assert mean, measured.stderr[-400:]
        value = float(mean.split("mean_volume:")[1].split("dB")[0].strip())
        assert value > -60.0, f"movie audio dropped out at {stamp}s: {mean}"


def test_import_after_review_does_not_rewind_stage(tmp_path: Path):
    director = CreativeDirector()
    session, _approved = _ready(director, category="business_commercial", title="Northwind Kettle — morning boil")
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    raw["stage"] = "review_revise"
    raw["next_action"] = "export_deliverable"
    raw["status"] = "in_progress"
    director.store.save(raw)
    kettle = tmp_path / "northwind-kettle.png"
    write_fictional_product_still(kettle, kind="kettle", title="Northwind Kettle")
    imported = director.ingest_library(
        "owner-a",
        session["id"],
        data=kettle.read_bytes(),
        filename="northwind-kettle.png",
        role="product",
        authorized=True,
    )
    assert imported["stage"] == "review_revise"
    assert imported["next_action"] == "export_deliverable"


def test_draft_preview_media_error_keeps_encode_code(monkeypatch):
    from app.core.nova.creative_studio.director_media import DirectorMediaError

    director = CreativeDirector()
    session, approved = _ready(director, category="social_media_video", title="Harbor Lamp Co evening")

    def _boom(*_args, **_kwargs):
        raise DirectorMediaError("JOIN_FAILED", "ffmpeg concat failed")

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        _boom,
    )
    with pytest.raises(DirectorError) as exc:
        director.apply_action(
            "owner-a",
            session["id"],
            "start_local_preview",
            {},
            approval_id=approved["approval"]["id"],
        )
    assert exc.value.code == "JOIN_FAILED"
    assert exc.value.code != "MEDIA_UNUSABLE"


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required to decode imported mp3")
def test_ensure_pcm_wav_decodes_mp3(tmp_path: Path):
    import subprocess

    from app.core.nova.creative_studio.director_media import ensure_pcm_wav, write_score_wav, wav_duration_seconds

    wav = tmp_path / "score.wav"
    write_score_wav(wav, seconds=0.4, mood="warm", genre="cinematic")
    mp3 = tmp_path / "score.mp3"
    encoded = subprocess.run(
        ["ffmpeg", "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "7", str(mp3)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if encoded.returncode != 0 or not mp3.is_file():
        pytest.skip("ffmpeg could not write a test mp3")
    decoded = ensure_pcm_wav(mp3, tmp_path / "decoded.wav")
    assert decoded.suffix == ".wav"
    assert wav_duration_seconds(decoded) > 0.2


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required to convert non-PCM WAV")
def test_ensure_pcm_wav_converts_32bit_wav(tmp_path: Path):
    import wave

    from app.core.nova.creative_studio.director_media import ensure_pcm_wav

    wide = tmp_path / "wide.wav"
    with wave.open(str(wide), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(4)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x00\x00\x40" * 4800)
    decoded = ensure_pcm_wav(wide, tmp_path / "pcm.wav")
    assert decoded != wide
    with wave.open(str(decoded), "rb") as handle:
        assert handle.getsampwidth() == 2
        assert handle.getnframes() > 0
