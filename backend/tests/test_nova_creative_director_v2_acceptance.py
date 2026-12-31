"""Isolated original fixtures for Director V2 acceptance categories."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError, _cancel_flag
from app.core.nova.creative_studio.director_acceptance import (
    FIXTURES,
    _session_fixture,
    movie_preview_seconds,
    movie_production_seconds,
    render_category_preview,
    run_acceptance_suite,
)
from app.core.nova.creative_studio.director_longform import (
    cancel_longform,
    load_manifest,
    render_or_resume_longform,
    save_manifest,
)
from app.core.nova.creative_studio.director_protect import ProtectedProjectError


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", "2")
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    yield


def _session(owner: str, category: str, title: str) -> dict:
    director = CreativeDirector()
    presented = director.create_session(owner, prompt=title, category=category, mode="guided")
    director.apply_action(owner, presented["id"], "update_plan", {"category": category, "title": title})
    director.apply_action(owner, presented["id"], "acknowledge_rights", {"original_or_cleared": True, "consent_acknowledged": True})
    raw = director.store.get(owner, presented["id"])
    assert raw is not None
    return raw


def test_session_fixture_falls_back_on_invalid_character_colors():
    session = {
        "title": "Pip and the Paper Moon",
        "plan": {
            "title": "Pip and the Paper Moon",
            "characters": [{"name": "Pip Quill", "color": ["navy", None, 12]}],
            "duration_seconds": 10,
        },
    }
    fx = _session_fixture("childrens_story", session)
    assert fx["characters"][0]["name"] == "Pip Quill"
    assert fx["characters"][0]["color"] == FIXTURES["childrens_story"]["characters"][0]["color"]


def test_session_fixture_keeps_default_plan_duration():
    session = {
        "title": "Pip and the Paper Moon",
        "plan": {"title": "Pip and the Paper Moon", "duration_seconds": 180},
    }
    fx = _session_fixture("childrens_story", session)
    assert fx["seconds"] == 180
    music = {
        "title": "Copper Rail Trio — Last Platform Waltz",
        "plan": {"title": "Copper Rail Trio — Last Platform Waltz", "duration_seconds": 210},
    }
    music_fx = _session_fixture("music_video", music)
    assert music_fx["seconds"] == 210


def test_fixtures_are_original_and_not_protected():
    blob = str(FIXTURES)
    assert "Magical Forest" not in blob
    assert "Mahyen" not in blob
    assert "Issa" not in blob
    assert "Yeawon" not in blob
    assert "Kids Letters" not in blob
    for key in (
        "social_media_video",
        "business_commercial",
        "childrens_story",
        "music_video",
        "original_soundtrack",
        "movie",
        "business_production_package",
        "image_production",
        "educational_cartoon",
    ):
        assert key in FIXTURES


def test_image_and_soundtrack_artifacts(tmp_path):
    root = tmp_path / "accept"
    images = render_category_preview(_session("owner-a", "image_production", "Willow stills"), root)
    assert images["acceptance_id"] == "A08"
    for row in images["artifacts"]:
        if row["kind"] == "image":
            assert Path(row["path"]).is_file()
            assert Path(row["path"]).stat().st_size > 100
    score = render_category_preview(_session("owner-a", "original_soundtrack", "Copper Rail score"), root)
    assert score["acceptance_id"] == "A05"
    audio = next(row for row in score["artifacts"] if row["kind"] == "audio")
    assert Path(audio["path"]).is_file()
    assert score["quality"]["clipping"] is False


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for local illustrated encodes")
def test_social_and_commercial_local_mp4(tmp_path):
    root = tmp_path / "accept"
    social = render_category_preview(_session("owner-a", "social_media_video", "Harbor Lamp social"), root)
    video = next(row for row in social["artifacts"] if row["kind"] == "video")
    assert Path(video["path"]).is_file()
    assert social["quality"]["genuine_photoreal_motion"] is False
    assert social["quality"]["render_mode"] == "illustrated_puppet_keyframes"
    assert social["quality"]["motion_probe"]["stuck_frame"] is False
    assert social["quality"]["motion_probe"]["black_frame"] is False
    assert social["quality"]["motion_probe"]["unique_frames"] >= 2
    assert "harborlamp.example" in social["quality"]["cta"]
    commercial = render_category_preview(_session("owner-a", "business_commercial", "Northwind Kettle"), root)
    videos = [row for row in commercial["artifacts"] if row["kind"] == "video"]
    assert len(videos) == 3
    assert all(Path(row["path"]).is_file() for row in videos)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_resume_does_not_redo_verified_chapters(tmp_path):
    work = tmp_path / "longform"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=6,
        chapter_count=2,
        resume=True,
    )
    assert first["ok"] is True
    chapter = Path(first["manifest"]["chapters"][0]["path"])
    stamp = chapter.stat().st_mtime
    second = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=6,
        chapter_count=2,
        resume=True,
    )
    assert second["resumed"] is True or Path(second["output"]["path"]).is_file()
    assert chapter.stat().st_mtime == stamp
    joined = Path(second["output"]["path"])
    assert joined.is_file()
    duration = float(second["output"]["duration_seconds"])
    assert abs(duration - 6) <= 2.0
    assert second["output"]["genuine_photoreal_motion"] is False


def test_chapter_spoken_cues_match_cast_and_exclude_title_only_srt():
    from app.core.nova.creative_studio.director_longform import chapter_spoken_cues, plan_chapters

    chapters = plan_chapters(title="The Lantern Cartographers", total_seconds=8, chapter_count=2)
    characters = [
        {"name": "Wren Solace", "color": (200, 148, 84)},
        {"name": "Bram Kite", "color": (96, 132, 176)},
        {"name": "Nim Harbor", "color": (168, 96, 140)},
    ]
    dialogue, timed = chapter_spoken_cues(chapters[0], 4.0, characters)
    assert dialogue[0].startswith("Wren Solace:")
    assert dialogue[1].startswith("Bram Kite:")
    texts = [row[2] for row in timed]
    assert any("Wren Solace:" in text and "traces the lantern map" in text for text in texts)
    assert any("Bram Kite:" in text and "counts the next harbor mark" in text for text in texts)
    assert all("The Lantern Cartographers — Chapter" not in text for text in texts)
    assert timed[0][0] == 0.0
    assert timed[-1][1] == 4.0


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_chapter_srt_matches_spoken_dialogue(tmp_path):
    characters = [
        {"name": "Wren Solace", "color": (200, 148, 84)},
        {"name": "Bram Kite", "color": (96, 132, 176)},
        {"name": "Nim Harbor", "color": (168, 96, 140)},
    ]
    result = render_or_resume_longform(
        tmp_path / "longform-srt",
        title="The Lantern Cartographers",
        total_seconds=8,
        chapter_count=2,
        characters=characters,
        resume=False,
    )
    assert result["ok"] is True
    chapter = Path(result["manifest"]["chapters"][0]["path"])
    srt = chapter.with_suffix(".srt")
    text = srt.read_text(encoding="utf-8")
    assert "Wren Solace:" in text
    assert "Bram Kite:" in text
    assert "traces the lantern map" in text
    assert "The Lantern Cartographers — Chapter 1" not in text.split("\n\n")[0].split("\n", 2)[-1]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_rebuilds_when_caption_schema_is_stale(tmp_path):
    import json

    work = tmp_path / "longform-schema"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    chapter = Path(first["manifest"]["chapters"][0]["path"])
    srt = chapter.with_suffix(".srt")
    stamp = chapter.stat().st_mtime
    manifest_path = work / "longform-manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_key = dict(payload["plan_key"])
    old_key.pop("caption_schema", None)
    payload["plan_key"] = old_key
    for row in payload.get("chapters") or []:
        if isinstance(row.get("plan_key"), dict):
            row["plan_key"] = dict(row["plan_key"])
            row["plan_key"].pop("caption_schema", None)
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nThe Lantern Cartographers — Chapter 1\n",
        encoding="utf-8",
    )
    rebuilt = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    assert rebuilt["ok"] is True
    assert chapter.stat().st_mtime != stamp
    text = srt.read_text(encoding="utf-8")
    assert "traces the lantern map" in text
    assert "The Lantern Cartographers — Chapter 1" not in text.split("\n\n")[0].split("\n", 2)[-1]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_rebuilds_when_title_changes(tmp_path):
    work = tmp_path / "longform-title"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    chapter = Path(first["manifest"]["chapters"][0]["path"])
    stamp = chapter.stat().st_mtime
    changed = render_or_resume_longform(
        work,
        title="The Lantern Cartographers revised",
        total_seconds=4,
        chapter_count=2,
        resume=True,
        characters=[{"name": "Wren Solace"}],
    )
    rebuilt = Path(changed["manifest"]["chapters"][0]["path"])
    assert rebuilt.is_file()
    assert rebuilt.stat().st_mtime >= stamp
    assert changed.get("resumed") is not True


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_rebuilds_when_character_color_changes(tmp_path):
    work = tmp_path / "longform-color"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
        characters=[{"name": "Wren Solace", "color": [200, 148, 84]}],
    )
    first_sha = first["output"]["sha256"]
    changed = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
        characters=[{"name": "Wren Solace", "color": [84, 116, 148]}],
    )
    assert changed.get("resumed") is not True
    assert changed["output"]["sha256"] != first_sha


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_stale_joined_output_is_not_resumed_after_plan_key_rewrite(tmp_path):
    work = tmp_path / "longform-stale-join"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    old_sha = first["output"]["sha256"]
    manifest = load_manifest(work)
    rewritten = dict(manifest.get("plan_key") or {})
    rewritten["title"] = "The Lantern Cartographers rewritten"
    manifest["plan_key"] = rewritten
    save_manifest(work, manifest)
    resumed = render_or_resume_longform(
        work,
        title="The Lantern Cartographers rewritten",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    assert resumed.get("resumed") is not True
    assert resumed["output"]["sha256"] != old_sha


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_stale_chapters_are_not_resumed_after_plan_key_rewrite(tmp_path):
    work = tmp_path / "longform-stale-chapters"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
        characters=[{"name": "Wren Solace", "color": [200, 148, 84]}],
    )
    old_sha = first["manifest"]["chapters"][0]["sha256"]
    manifest = load_manifest(work)
    rewritten = dict(manifest.get("plan_key") or {})
    rewritten["characters"] = [{"name": "Wren Solace", "color": [84, 116, 148]}]
    manifest["plan_key"] = rewritten
    save_manifest(work, manifest)
    retried = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
        characters=[{"name": "Wren Solace", "color": [84, 116, 148]}],
    )
    assert retried["manifest"]["chapters"][0]["sha256"] != old_sha
    assert retried["manifest"]["chapters"][0].get("plan_key") == rewritten


def test_movie_preview_defaults_to_short_not_1800():
    assert movie_preview_seconds() <= 30
    assert movie_preview_seconds() < 1800
    assert movie_production_seconds() == 1800
    assert movie_production_seconds({"plan": {"duration_seconds": 120}}) == 120
    assert movie_preview_seconds() < movie_production_seconds()


def test_movie_full_length_export_is_opt_in(monkeypatch):
    director = CreativeDirector()
    presented = director.create_session(
        "owner-a",
        prompt="The Lantern Cartographers",
        category="movie",
        mode="guided",
    )
    director.apply_action("owner-a", presented["id"], "update_plan", {"category": "movie", "title": "The Lantern Cartographers"})
    director.apply_action("owner-a", presented["id"], "create_project", {"title": "The Lantern Cartographers"})
    director.apply_action(
        "owner-a",
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    raw = director.store.get("owner-a", presented["id"])
    assert raw is not None
    raw["artifacts"] = [{"name": "preview.mp4", "kind": "video", "path": "preview.mp4"}]
    raw["stage"] = "review_revise"
    raw["next_action"] = "export_deliverable"
    director.store.save(raw)
    calls: list[dict] = []

    def fake_render(session, root, **kwargs):
        calls.append(kwargs)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    current = director.get_session("owner-a", presented["id"])
    approval = director.approve(
        "owner-a",
        presented["id"],
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    preview_export = director.apply_action(
        "owner-a",
        presented["id"],
        "export_deliverable",
        {},
        approval_id=approval["approval"]["id"],
    )
    assert calls == []
    assert preview_export["action_result"].get("full_length") is not True
    current = director.get_session("owner-a", presented["id"])
    approval = director.approve(
        "owner-a",
        presented["id"],
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    production = director.apply_action(
        "owner-a",
        presented["id"],
        "export_deliverable",
        {"full_length": True},
        approval_id=approval["approval"]["id"],
    )
    assert calls and calls[0].get("longform_seconds") == 1800
    assert production["action_result"].get("full_length") is True


def test_movie_full_length_export_requires_preview_and_project():
    director = CreativeDirector()
    presented = director.create_session(
        "owner-a",
        prompt="The Lantern Cartographers",
        category="movie",
        mode="guided",
    )
    director.apply_action("owner-a", presented["id"], "update_plan", {"category": "movie", "title": "The Lantern Cartographers"})
    director.apply_action(
        "owner-a",
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    current = director.get_session("owner-a", presented["id"])
    approval = director.approve(
        "owner-a",
        presented["id"],
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    with pytest.raises(DirectorError) as missing_project:
        director.apply_action(
            "owner-a",
            presented["id"],
            "export_deliverable",
            {"full_length": True},
            approval_id=approval["approval"]["id"],
        )
    assert missing_project.value.code == "NOT_READY"
    director.apply_action("owner-a", presented["id"], "create_project", {"title": "The Lantern Cartographers"})
    current = director.get_session("owner-a", presented["id"])
    approval = director.approve(
        "owner-a",
        presented["id"],
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    with pytest.raises(DirectorError) as missing_preview:
        director.apply_action(
            "owner-a",
            presented["id"],
            "export_deliverable",
            {"full_length": True},
            approval_id=approval["approval"]["id"],
        )
    assert missing_preview.value.code == "NOT_READY"


def test_cancel_during_full_length_export_does_not_mark_delivered(monkeypatch):
    import threading

    started = threading.Event()
    release = threading.Event()

    def fake_render(session, root, **kwargs):
        started.set()
        assert release.wait(5)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    presented = director.create_session(
        "owner-a",
        prompt="The Lantern Cartographers",
        category="movie",
        mode="guided",
    )
    director.apply_action("owner-a", presented["id"], "update_plan", {"category": "movie", "title": "The Lantern Cartographers"})
    director.apply_action("owner-a", presented["id"], "create_project", {"title": "The Lantern Cartographers"})
    director.apply_action(
        "owner-a",
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    raw = director.store.get("owner-a", presented["id"])
    assert raw is not None
    raw["artifacts"] = [{"name": "preview.mp4", "kind": "video", "path": "preview.mp4"}]
    raw["stage"] = "review_revise"
    raw["next_action"] = "export_deliverable"
    director.store.save(raw)
    current = director.get_session("owner-a", presented["id"])
    approval = director.approve(
        "owner-a",
        presented["id"],
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    errors: list[BaseException] = []

    def run_export() -> None:
        try:
            director.apply_action(
                "owner-a",
                presented["id"],
                "export_deliverable",
                {"full_length": True},
                approval_id=approval["approval"]["id"],
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=run_export)
    worker.start()
    assert started.wait(5)
    cancelled = director.apply_action("owner-a", presented["id"], "cancel", {})
    assert cancelled["status"] == "cancelled"
    release.set()
    worker.join(10)
    assert errors == []
    final = director.get_session("owner-a", presented["id"])
    assert final["status"] == "cancelled"
    assert final["stage"] != "delivered"
    assert final.get("pending_full_length") is not True


def _movie_ready_for_export(director: CreativeDirector) -> str:
    presented = director.create_session(
        "owner-a",
        prompt="The Lantern Cartographers",
        category="movie",
        mode="guided",
    )
    director.apply_action("owner-a", presented["id"], "update_plan", {"category": "movie", "title": "The Lantern Cartographers"})
    director.apply_action("owner-a", presented["id"], "create_project", {"title": "The Lantern Cartographers"})
    director.apply_action(
        "owner-a",
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    raw = director.store.get("owner-a", presented["id"])
    assert raw is not None
    raw["artifacts"] = [{"name": "preview.mp4", "kind": "video", "path": "preview.mp4"}]
    raw["stage"] = "review_revise"
    raw["next_action"] = "export_deliverable"
    director.store.save(raw)
    return presented["id"]


def _approve_export(director: CreativeDirector, session_id: str) -> str:
    current = director.get_session("owner-a", session_id)
    approval = director.approve(
        "owner-a",
        session_id,
        action="export_deliverable",
        plan_version=current["plan_version"],
        effect="private_download",
    )
    return approval["approval"]["id"]


def test_cancelled_session_does_not_rearm_full_length(monkeypatch):
    calls: list[dict] = []

    def fake_render(session, root, **kwargs):
        calls.append(kwargs)
        return {"ok": True, "artifacts": [], "rendered_seconds": 1}

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    director.apply_action("owner-a", session_id, "cancel", {})
    presented = director.apply_action(
        "owner-a",
        session_id,
        "export_deliverable",
        {"full_length": True},
        approval_id=_approve_export(director, session_id),
    )
    assert calls == []
    assert presented.get("status") == "cancelled"
    assert presented.get("pending_full_length") is not True


def test_back_after_cancel_allows_full_length(monkeypatch):
    calls: list[dict] = []

    def fake_render(session, root, **kwargs):
        calls.append(kwargs)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    director.apply_action("owner-a", session_id, "cancel", {})
    director.apply_action("owner-a", session_id, "back", {})
    raw = director.store.get("owner-a", session_id)
    assert raw is not None
    raw["stage"] = "review_revise"
    raw["next_action"] = "export_deliverable"
    raw["status"] = "active"
    director.store.save(raw)
    presented = director.apply_action(
        "owner-a",
        session_id,
        "export_deliverable",
        {"full_length": True},
        approval_id=_approve_export(director, session_id),
    )
    assert calls and calls[0].get("longform_seconds") == 1800
    assert presented["action_result"].get("full_length") is True


def test_ordinary_export_after_cancel_allows_later_full_length(monkeypatch):
    calls: list[dict] = []

    def fake_render(session, root, **kwargs):
        calls.append(kwargs)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    director.apply_action("owner-a", session_id, "cancel", {})
    downloaded = director.apply_action(
        "owner-a",
        session_id,
        "export_deliverable",
        {},
        approval_id=_approve_export(director, session_id),
    )
    assert downloaded["stage"] == "delivered"
    assert calls == []
    presented = director.apply_action(
        "owner-a",
        session_id,
        "export_deliverable",
        {"full_length": True},
        approval_id=_approve_export(director, session_id),
    )
    assert calls and calls[0].get("longform_seconds") == 1800
    assert presented["action_result"].get("full_length") is True


def test_retry_does_not_clear_in_flight_cancel_during_full_length(monkeypatch):
    import threading

    started = threading.Event()
    release = threading.Event()

    def fake_render(session, root, **kwargs):
        started.set()
        assert release.wait(5)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    raw = director.store.get("owner-a", session_id)
    assert raw is not None
    raw.setdefault("jobs", []).append({"kind": "generate_script", "status": "ERROR", "request_id": "job-retry"})
    director.store.save(raw)
    errors: list[BaseException] = []

    def run_export() -> None:
        try:
            director.apply_action(
                "owner-a",
                session_id,
                "export_deliverable",
                {"full_length": True},
                approval_id=_approve_export(director, session_id),
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=run_export)
    worker.start()
    assert started.wait(5)
    _cancel_flag("owner-a", session_id).set()
    director.apply_action("owner-a", session_id, "retry", {})
    release.set()
    worker.join(10)
    assert errors == []
    final = director.get_session("owner-a", session_id)
    assert final["status"] == "cancelled"
    assert final["stage"] != "delivered"
    assert final.get("pending_full_length") is not True


def test_retry_after_cancel_and_update_plan_retries_safe_step():
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    raw = director.store.get("owner-a", session_id)
    assert raw is not None
    raw.setdefault("jobs", []).append({"kind": "generate_script", "status": "ERROR", "request_id": "job-retry"})
    director.store.save(raw)
    director.apply_action("owner-a", session_id, "cancel", {})
    director.apply_action(
        "owner-a",
        session_id,
        "update_plan",
        {"category": "movie", "title": "The Lantern Cartographers"},
    )
    presented = director.apply_action("owner-a", session_id, "retry", {})
    assert presented["action_result"].get("message") != "Cancelled. Accepted files were kept."
    assert presented["status"] != "cancelled"
    assert _cancel_flag("owner-a", session_id).is_set() is False


def test_failed_full_length_export_stays_reviewable_for_retry(monkeypatch):
    def fail_render(session, root, **kwargs):
        raise RuntimeError("encode failed")

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fail_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    approval_id = _approve_export(director, session_id)
    with pytest.raises(DirectorError):
        director.apply_action(
            "owner-a",
            session_id,
            "export_deliverable",
            {"full_length": True},
            approval_id=approval_id,
        )
    failed = director.get_session("owner-a", session_id)
    assert failed["status"] == "failed"
    assert failed["stage"] == "review_revise"
    assert failed["next_action"] == "export_deliverable"
    assert failed.get("pending_full_length") is True

    calls: list[dict] = []

    def ok_render(session, root, **kwargs):
        calls.append(kwargs)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        ok_render,
    )
    retried = director.apply_action(
        "owner-a",
        session_id,
        "export_deliverable",
        {"full_length": True},
        approval_id=_approve_export(director, session_id),
    )
    assert calls and calls[0].get("longform_seconds") == 1800
    assert retried["action_result"].get("full_length") is True
    assert retried.get("pending_full_length") is not True


def test_full_length_export_refuses_lift_release_stop(monkeypatch):
    calls: list[dict] = []

    def fake_render(session, root, **kwargs):
        calls.append(kwargs)
        return {"ok": True, "artifacts": [], "rendered_seconds": 1}

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    with pytest.raises(DirectorError) as exc:
        director.apply_action(
            "owner-a",
            session_id,
            "export_deliverable",
            {"full_length": True, "lift_release_stop": True},
            approval_id=_approve_export(director, session_id),
        )
    assert exc.value.code == "RELEASE_STOP"
    assert calls == []


def test_non_movie_full_length_flag_uses_private_download():
    director = CreativeDirector()
    presented = director.create_session(
        "owner-a",
        prompt="Northwind Kettle",
        category="business_commercial",
        mode="guided",
    )
    director.apply_action(
        "owner-a",
        presented["id"],
        "update_plan",
        {"category": "business_commercial", "title": "Northwind Kettle"},
    )
    director.apply_action("owner-a", presented["id"], "create_project", {"title": "Northwind Kettle"})
    director.apply_action(
        "owner-a",
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    raw = director.store.get("owner-a", presented["id"])
    assert raw is not None
    raw["artifacts"] = [{"name": "commercial.mp4", "kind": "video", "path": "commercial.mp4"}]
    raw["stage"] = "review_revise"
    director.store.save(raw)
    exported = director.apply_action(
        "owner-a",
        presented["id"],
        "export_deliverable",
        {"full_length": True},
        approval_id=_approve_export(director, presented["id"]),
    )
    assert exported["stage"] == "delivered"
    assert exported["action_result"].get("full_length") is not True


def test_import_during_full_length_export_leaves_review(monkeypatch, tmp_path):
    import threading

    from app.core.nova.creative_studio.director_library import write_fictional_product_still

    started = threading.Event()
    release = threading.Event()

    def fake_render(session, root, **kwargs):
        started.set()
        assert release.wait(5)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    still = tmp_path / "lamp.png"
    write_fictional_product_still(still, kind="lamp", title="Harbor Lamp Co")
    errors: list[BaseException] = []

    def run_export() -> None:
        try:
            director.apply_action(
                "owner-a",
                session_id,
                "export_deliverable",
                {"full_length": True},
                approval_id=_approve_export(director, session_id),
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=run_export)
    worker.start()
    assert started.wait(5)
    imported = director.ingest_library(
        "owner-a",
        session_id,
        data=still.read_bytes(),
        filename="harbor-lamp.png",
        role="product",
        authorized=True,
    )
    assert imported["stage"] != "rendering"
    release.set()
    worker.join(10)
    assert errors == []
    final = director.get_session("owner-a", session_id)
    assert final["stage"] != "rendering"
    assert final["status"] != "delivered"
    assert final["stage"] != "delivered"


def test_pause_during_full_length_export_does_not_mark_delivered(monkeypatch):
    import threading

    started = threading.Event()
    release = threading.Event()

    def fake_render(session, root, **kwargs):
        started.set()
        assert release.wait(5)
        return {
            "ok": True,
            "artifacts": [{"name": "movie-full.mp4", "kind": "video", "path": "movie-full.mp4"}],
            "rendered_seconds": kwargs.get("longform_seconds"),
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.director_acceptance.render_category_preview",
        fake_render,
    )
    director = CreativeDirector()
    session_id = _movie_ready_for_export(director)
    errors: list[BaseException] = []

    def run_export() -> None:
        try:
            director.apply_action(
                "owner-a",
                session_id,
                "export_deliverable",
                {"full_length": True},
                approval_id=_approve_export(director, session_id),
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    worker = threading.Thread(target=run_export)
    worker.start()
    assert started.wait(5)
    paused = director.apply_action("owner-a", session_id, "pause", {})
    assert paused["status"] == "paused"
    assert paused["stage"] != "delivered"
    release.set()
    worker.join(10)
    assert errors == []
    final = director.get_session("owner-a", session_id)
    assert final["status"] == "paused"
    assert final["stage"] != "delivered"


def test_second_image_preview_replaces_isolated_output(tmp_path):
    root = tmp_path / "accept"
    session = _session("owner-a", "image_production", "Willow stills")
    first = render_category_preview(session, root)
    character = next(Path(row["path"]) for row in first["artifacts"] if row["kind"] == "image" and "character" in row["name"])
    stamp = character.stat().st_mtime
    session["title"] = "Willow stills revised"
    session["plan"]["title"] = "Willow stills revised"
    second = render_category_preview(session, root)
    again = next(Path(row["path"]) for row in second["artifacts"] if row["kind"] == "image" and "character" in row["name"])
    assert again == character
    assert again.is_file()
    assert again.stat().st_mtime >= stamp


def test_preview_uses_session_title(tmp_path):
    root = tmp_path / "accept"
    session = _session("owner-a", "image_production", "Maren Willow custom stills")
    result = render_category_preview(session, root)
    assert result["ok"] is True
    assert session["title"] == "Maren Willow custom stills"


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required for segmented long-form")
def test_longform_interrupt_rebuilds_only_missing_chapter(tmp_path):
    work = tmp_path / "longform-interrupt"
    first = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    chapter_one = Path(first["manifest"]["chapters"][0]["path"])
    chapter_two = Path(first["manifest"]["chapters"][1]["path"])
    stamp = chapter_one.stat().st_mtime
    chapter_two.unlink()
    manifest = load_manifest(work)
    manifest["chapters"][1]["status"] = "pending"
    manifest["joined"] = None
    save_manifest(work, manifest)
    resumed = render_or_resume_longform(
        work,
        title="The Lantern Cartographers",
        total_seconds=4,
        chapter_count=2,
        resume=True,
    )
    assert Path(resumed["manifest"]["chapters"][0]["path"]).stat().st_mtime == stamp
    assert Path(resumed["manifest"]["chapters"][1]["path"]).is_file()
    cancelled = cancel_longform(work)
    assert cancelled["status"] == "cancelled"


def test_longform_refuses_protected_title(tmp_path):
    with pytest.raises(ProtectedProjectError):
        render_or_resume_longform(
            tmp_path / "blocked",
            title="Magical Forest Adventure",
            total_seconds=4,
            chapter_count=2,
        )


def test_educational_cartoon_is_a_registered_director_category():
    director = CreativeDirector()
    session = director.create_session(
        "owner-a",
        prompt="Harbor Tide Lesson six friends count the buoys",
        category="educational_cartoon",
        mode="guided",
    )
    assert session["category"] == "educational_cartoon"
    aliased = director.create_session(
        "owner-a",
        prompt="Harbor Tide Lesson six friends count the buoys",
        category="educational-cartoon",
        mode="guided",
    )
    assert aliased["category"] == "educational_cartoon"
    story = director.create_session(
        "owner-a",
        prompt="Pip and the Paper Moon",
        category="childrens_story",
        mode="guided",
    )
    assert story["category"] == "childrens_story"
    from app.core.nova.creative_studio.director import DIRECTOR_CATEGORIES, public_categories

    assert "educational_cartoon" in DIRECTOR_CATEGORIES
    assert "childrens_story" in DIRECTOR_CATEGORIES
    ids = {row["id"] for row in public_categories()}
    assert "educational_cartoon" in ids
    assert "childrens_story" in ids
    with pytest.raises(DirectorError) as exc:
        director.create_session("owner-a", prompt="Harbor Tide Lesson", category="not_a_type")
    assert exc.value.code == "INVALID_CATEGORY"


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required")
def test_run_acceptance_suite_includes_educational_cartoon(tmp_path):
    from app.core.nova.creative_studio.store import reset_store_for_tests

    reset_store_for_tests()
    try:
        result = run_acceptance_suite(tmp_path / "suite", "owner-a")
    finally:
        reset_store_for_tests()
    assert result["ok"] is True
    assert "educational_cartoon" in result["categories"]
    assert "childrens_story" in result["categories"]
    lesson = result["categories"]["educational_cartoon"]
    assert lesson["acceptance_id"] == "B01"
    assert lesson["quality"]["cast_count"] == 6
    srt = next(row for row in lesson["artifacts"] if row["kind"] == "caption")
    text = Path(srt["path"]).read_text(encoding="utf-8")
    assert "Mira Quill:" in text
    assert "Lina Reed:" in text
    story = result["categories"]["childrens_story"]
    assert story["acceptance_id"] == "A03"
