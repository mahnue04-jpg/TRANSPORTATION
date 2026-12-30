"""Movie Studio import, Character Library, persistence, and fail-closed production."""

from __future__ import annotations

import io
import json
import wave
from pathlib import Path

from PIL import Image

from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE, creative_guardrails
from app.core.nova.creative_studio.movie_studio import parse_script, parse_storyboard, public_formats
from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


ROOT = Path(__file__).resolve().parents[1]


def _service() -> CreativeStudioService:
    return CreativeStudioService(CreativeStudioStore())


def _project(svc: CreativeStudioService, owner: str = "owner-movie") -> dict:
    return svc.create_project(
        owner,
        {"title": "Imported movie", "project_type": "animated_movie", "platform": "YouTube", "duration_target": 90},
    )


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (32, 64, 96)).save(buffer, format="PNG")
    return buffer.getvalue()


def _wav_bytes() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 800)
    return buffer.getvalue()


def test_supported_formats_and_interface_location():
    formats = public_formats()
    assert formats["interface"]["anchor"] == "/nova/creative#movie-studio"
    assert formats["interface"]["section_title"] == "Movie Studio"
    assert ".json" in formats["supported_formats"]["storyboard"]["extensions"]
    assert ".fountain" in formats["supported_formats"]["script"]["extensions"]
    assert ".webp" in formats["supported_formats"]["character_reference_image"]["extensions"]
    html = (ROOT / "static/nova-creative/index.html").read_text(encoding="utf-8")
    js = (ROOT / "static/nova-creative/movie-studio.js").read_text(encoding="utf-8")
    creative = (ROOT / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    assert 'id="movie-studio"' in html
    assert "Import storyboard" in html
    assert "Character Library" in html
    assert "Supported import formats" in html
    assert "restoreMovieStudio" in creative
    assert "/movie-studio/storyboard" in js
    assert "libraryBelongsToActiveProject" in js
    assert "roleToSend" in js
    assert "Make talking cartoon" in html
    assert "Approved 60-second full-body AMICOR Nova demo" in html
    assert 'data-workspace-link="dashboard"' in html
    assert 'data-workspace-link="commercial"' in html
    assert 'data-workspace-link="music"' in html
    assert 'data-workspace-link="image"' in html
    assert 'data-workspace-link="media"' in html
    assert 'data-workspace-link="production"' in html
    assert "Six-character forest friends" in html


def test_storyboard_parsers_accept_json_csv_and_text():
    json_board = parse_storyboard(
        json.dumps(
            {
                "title": "Harbor",
                "scenes": [
                    {"heading": "Dock", "description": "Mara waits", "character": "Mara", "environment": "Harbor", "duration_seconds": 6}
                ],
            }
        ).encode(),
        "board.json",
    )
    assert json_board["scenes"][0]["character"] == "Mara"
    csv_board = parse_storyboard(
        b"heading,description,character,environment,duration_seconds\nDock,Mara waits,Mara,Harbor,6\n",
        "board.csv",
    )
    assert csv_board["scenes"][0]["environment"] == "Harbor"
    text_board = parse_storyboard(
        b"Scene 1: Dock\nDescription: Mara waits\nCharacter: Mara\nEnvironment: Harbor\nDuration: 6\n",
        "board.txt",
    )
    assert text_board["scenes"][0]["heading"] == "Dock"
    split_board = parse_storyboard(
        json.dumps({"scenes": [{"heading": "Dock", "characters": "Mara And Jon", "duration_seconds": 6}]}).encode(),
        "board.json",
    )
    assert split_board["scenes"][0]["characters"] == ["Mara", "Jon"]
    combined = parse_storyboard(
        json.dumps({"scenes": [{"heading": "Dock", "character": "Mara And Jon", "duration_seconds": 6}]}).encode(),
        "board.json",
    )
    assert combined["scenes"][0]["characters"] == ["Mara", "Jon"]
    assert combined["scenes"][0]["character"] == "Mara"
    merged = parse_storyboard(
        json.dumps({"scenes": [{"heading": "Dock", "character": "Mara And Jon", "characters": ["Yeawon"], "duration_seconds": 6}]}).encode(),
        "board.json",
    )
    assert merged["scenes"][0]["characters"] == ["Yeawon", "Mara", "Jon"]
    long_cast = parse_storyboard(
        json.dumps(
            {
                "scenes": [
                    {
                        "heading": "Dock",
                        "character": "Mahyen and Issa and Yeawon and Extra Name",
                        "characters": ["Mahyen", "Issa", "Yeawon", "Extra Name"],
                        "duration_seconds": 6,
                    }
                ]
            }
        ).encode(),
        "board.json",
    )
    assert long_cast["scenes"][0]["characters"] == ["Mahyen", "Issa", "Yeawon", "Extra Name"]
    cased = parse_storyboard(
        json.dumps({"scenes": [{"heading": "Dock", "character": "mara and jon", "characters": ["Mara"], "duration_seconds": 6}]}).encode(),
        "board.json",
    )
    assert cased["scenes"][0]["characters"] == ["Mara", "jon"]


def test_script_parser_reads_named_and_fountain_dialogue():
    named = parse_script(b"Mara: The tide is late.\nJon: Then we wait.\n", "script.txt")
    assert [row["character"] for row in named["dialogue"]] == ["Mara", "Jon"]
    fountain = parse_script(b"MARA\nThe tide is late.\n\nJON\nThen we wait.\n", "script.fountain")
    assert fountain["dialogue"][0]["line"] == "The tide is late."
    continued = parse_script(
        b"Title: Harbor\n\nINT. DOCK - NIGHT\n\nMARA\nThe tide is late.\nWe should wait.\n\nJON\nThen we wait.\n",
        "script.fountain",
    )
    assert [row["character"] for row in continued["dialogue"]] == ["Mara", "Jon"]
    assert continued["dialogue"][0]["line"] == "The tide is late. We should wait."


def test_movie_studio_import_library_assignment_persistence_and_missing_assets(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc)
    owner = "owner-movie"
    project_id = project["id"]

    empty = svc.movie_studio_state(owner, project_id)
    assert empty["missing_assets"]
    assert any(row["kind"] == "storyboard" for row in empty["missing_assets"])
    assert empty["package"]["characters"] == []

    board = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Harbor",
                "scenes": [
                    {
                        "heading": "Dock",
                        "description": "Mara waits at the harbor.",
                        "character": "Mara",
                        "environment": "Harbor",
                        "movement": "Walk",
                        "voice": "Mara",
                        "soundtrack": "Tide",
                        "dialogue": "The tide is late.",
                        "duration_seconds": 8,
                    }
                ],
            }
        ).encode(),
        filename="harbor.json",
    )
    assert board["package"]["storyboard"]["imported"] is True
    assert board["package"]["characters"] == []
    assert any(row["kind"] == "artwork" and row["name"] == "Mara" for row in board["missing_assets"])
    assert any(row["kind"] == "rigging" and row["name"] == "Mara" for row in board["missing_assets"])
    assert any(row["kind"] == "voice" and row["name"] == "Mara" for row in board["missing_assets"])

    try:
        svc.import_movie_character_image(
            owner,
            project_id,
            data=_png_bytes(),
            filename="mara.png",
            name="Mara",
            authorized=False,
        )
        raise AssertionError("unauthorized character image must fail closed")
    except CreativeStudioError as exc:
        assert exc.code == "CHARACTER_IMAGE_NOT_AUTHORIZED"

    imported = svc.import_movie_character_image(
        owner,
        project_id,
        data=_png_bytes(),
        filename="mara.png",
        name="Mara",
        authorized=True,
    )
    assert imported["character"]["name"] == "Mara"
    assert imported["character"]["substitute"] is False
    assert imported["package"]["characters"][0]["image_asset_id"]

    scripted = svc.import_movie_script(
        owner,
        project_id,
        data=b"Mara: The tide is late.\nJon: Then we wait.\n",
        filename="harbor.txt",
    )
    dialogue = {row["character"]: row for row in scripted["package"]["dialogue"]}
    assert dialogue["Mara"]["character_id"] == imported["character"]["id"]
    assert dialogue["Mara"]["scene"] == 1
    assert dialogue["Jon"]["character_id"] == ""
    assert dialogue["Jon"]["scene"] == 1
    assert any(row["kind"] == "artwork" and row["name"] == "Jon" for row in scripted["missing_assets"])
    assert all(row.get("name") != "Stand-in" for row in scripted["package"]["characters"])

    svc.import_movie_environment(
        owner,
        project_id,
        data=_png_bytes(),
        filename="harbor.png",
        name="Harbor",
        authorized=True,
    )
    svc.import_movie_manifest(
        owner,
        project_id,
        data=json.dumps({"name": "Walk", "notes": "Imported walk cycle"}).encode(),
        filename="walk.json",
        kind="movement",
        name="Walk",
    )
    svc.import_movie_audio(
        owner,
        project_id,
        data=_wav_bytes(),
        filename="mara.wav",
        name="Mara",
        kind="voice",
        authorized=True,
    )
    svc.import_movie_audio(
        owner,
        project_id,
        data=_wav_bytes(),
        filename="tide.wav",
        name="Tide",
        kind="soundtrack",
        authorized=True,
    )
    svc.import_movie_manifest(
        owner,
        project_id,
        data=json.dumps({"name": "Mara", "joints": ["root"]}).encode(),
        filename="mara-rig.json",
        kind="rig",
        name="Mara",
    )

    state = svc.movie_studio_state(owner, project_id)
    scene = state["package"]["scenes"][0]
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {
                "index": 1,
                "character_id": state["package"]["characters"][0]["id"],
                "environment_id": state["package"]["environments"][0]["id"],
                "movement_id": state["package"]["movements"][0]["id"],
                "voice_id": state["package"]["voices"][0]["id"],
                "soundtrack_id": state["package"]["soundtracks"][0]["id"],
            }
        ],
        dialogue=[
            {"character": "Mara", "line": "The tide is late.", "scene": 1, "character_id": state["package"]["characters"][0]["id"]},
            {"character": "Jon", "line": "Then we wait.", "scene": 1, "character_id": ""},
        ],
    )
    assert assigned["package"]["scenes"][0]["character_id"]
    saved = svc.save_movie_studio(owner, project_id)
    reopened = svc.get_project(owner, project_id)
    restored = reopened["movie_studio"]["package"]
    assert restored["storyboard"]["title"] == "Harbor"
    assert restored["characters"][0]["name"] == "Mara"
    assert restored["characters"][0]["image_asset_id"]
    assert restored["script"]["imported"] is True
    assert restored["scenes"][0]["soundtrack_id"]
    assert saved["package"]["environments"][0]["name"] == "Harbor"
    image_assets = [row for row in reopened["assets"] if (row.get("metadata") or {}).get("character_reference_image")]
    assert image_assets and image_assets[0]["url"]

    reset = svc.reset_project_media(owner, project_id)
    assert "movie_studio_imports" in reset["preserved"]
    after_reset = svc.get_project(owner, project_id)
    assert any((row.get("metadata") or {}).get("character_reference_image") for row in after_reset["assets"])

    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["status"] == "BLOCKED"
    assert blocked["code"] == "RELEASE_STOP"
    assert blocked["render_started"] is False
    assert blocked["production_allowed"] is False
    assert RELEASE_STOP_ACTIVE is True
    guards = creative_guardrails()
    assert guards["RELEASE_STOP_ACTIVE"] is True
    assert guards["EXTERNAL_PUBLISHING_ENABLED"] is False
    assert guards["IMAGE_PROVIDER_LIVE_ENABLED"] is False
    assert guards["VIDEO_PROVIDER_LIVE_ENABLED"] is False
    jobs = svc.store.list_jobs(project_id, owner)
    assert jobs == []


def test_unsupported_storyboard_format_is_rejected():
    svc = _service()
    project = _project(svc, "owner-format")
    try:
        svc.import_movie_storyboard("owner-format", project["id"], data=b"not a board", filename="board.pdf")
        raise AssertionError("unsupported storyboard format must fail closed")
    except CreativeStudioError as exc:
        assert exc.code == "UNSUPPORTED_FORMAT"


def test_required_cast_stays_missing_until_owner_imports_actual_art(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-cast")
    owner = "owner-cast"
    project_id = project["id"]
    empty = svc.movie_studio_state(owner, project_id)
    for name in ("Mahyen", "Issa", "Yeawon"):
        assert any(row["kind"] == "artwork" and row["name"] == name for row in empty["missing_assets"])
    assert empty["package"]["characters"] == []

    imported = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Shared scene",
                "scenes": [
                    {
                        "heading": "Table",
                        "description": "Three characters meet.",
                        "characters": ["Mahyen", "Issa", "Yeawon"],
                        "interaction": "Mahyen speaks while Issa and Yeawon answer.",
                        "duration_seconds": 8,
                    }
                ],
            }
        ).encode(),
        filename="cast.json",
    )
    assert imported["package"]["characters"] == []
    assert imported["package"]["scenes"][0]["characters"] == ["Mahyen", "Issa", "Yeawon"]
    for name in ("Mahyen", "Issa", "Yeawon"):
        assert any(row["kind"] == "artwork" and row["name"] == name for row in imported["missing_assets"])
    handoff = imported["animation_engine"]
    assert handoff["compatible"] is False
    assert handoff["imported_reference_images_used_by_engine"] is True
    assert handoff["preset_substitution"] is False
    assert handoff["staging_engine_capacity"] == 6
    assert handoff["branch_job_capacity"] >= 500
    assert handoff["preset_cartoon_capacity"] == 6
    assert handoff["render_started"] is False
    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["render_started"] is False
    assert svc.store.list_jobs(project_id, owner) == []


def test_three_imported_library_entries_can_share_one_scene(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-share")
    owner = "owner-share"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Shared scene",
                "scenes": [{"heading": "Table", "description": "Three library entries meet.", "duration_seconds": 8}],
            }
        ).encode(),
        filename="share.json",
    )
    ids = []
    for name in ("Library A", "Library B", "Library C"):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png_bytes(),
            filename=f"{name[-1].lower()}.png",
            name=name,
            authorized=True,
        )
        ids.append(imported["character"]["id"])
        assert imported["character"]["substitute"] is False

    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {
                "index": 1,
                "character_ids": ids,
                "speaker_id": ids[0],
                "interaction": "Library A speaks while Library B and Library C answer.",
            }
        ],
    )
    scene = assigned["package"]["scenes"][0]
    assert scene["character_ids"] == ids
    saved = svc.save_movie_studio(owner, project_id)
    reopened = svc.get_project(owner, project_id)["movie_studio"]
    assert reopened["package"]["scenes"][0]["character_ids"] == ids
    handoff = reopened["animation_engine"]
    assert handoff["scenes"][0]["characters"] == ["Library A", "Library B", "Library C"]
    assert handoff["scenes"][0]["same_scene"] is True
    assert handoff["scenes"][0]["within_staging_capacity"] is True
    assert handoff["scenes"][0]["within_branch_job_capacity"] is True
    assert handoff["scenes"][0]["preset_substituted"] is False
    assert reopened["render_plan"]["preset_substituted"] is False
    assert reopened["render_plan"]["scenes"][0]["character_names"] == ["Library A", "Library B", "Library C"]
    assert saved["production_allowed"] is False
    assert svc.store.list_jobs(project_id, owner) == []


def test_failed_storyboard_replace_keeps_existing_scenes(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-board")
    owner = "owner-board"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "First", "scenes": [{"heading": "Dock", "description": "Keep this scene."}]}).encode(),
        filename="first.json",
    )
    before = [scene.id for scene in svc.store.list_scenes(project_id, owner)]
    assert len(before) == 1

    calls = {"count": 0}
    original = svc.store.save_scene

    def fail_second(scene):
        calls["count"] += 1
        if calls["count"] > 1:
            raise RuntimeError("scene write failed")
        return original(scene)

    monkeypatch.setattr(svc.store, "save_scene", fail_second)
    try:
        svc.import_movie_storyboard(
            owner,
            project_id,
            data=json.dumps(
                {
                    "title": "Second",
                    "scenes": [
                        {"heading": "One", "description": "Replacement one."},
                        {"heading": "Two", "description": "Replacement two."},
                    ],
                }
            ).encode(),
            filename="second.json",
        )
        raise AssertionError("failed storyboard replace must not succeed")
    except RuntimeError:
        pass
    remaining = svc.store.list_scenes(project_id, owner)
    assert [scene.id for scene in remaining] == before
    assert svc.movie_studio_state(owner, project_id)["package"]["storyboard"]["title"] == "First"


def test_voice_import_does_not_create_a_substitute_character(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-voice")
    try:
        svc.import_movie_audio(
            "owner-voice",
            project["id"],
            data=_wav_bytes(),
            filename="ghost.wav",
            name="Ghost",
            kind="voice",
            authorized=True,
        )
        raise AssertionError("voice import without a library character must fail closed")
    except CreativeStudioError as exc:
        assert exc.code == "CHARACTER_REQUIRED"
    state = svc.movie_studio_state("owner-voice", project["id"])
    assert state["package"]["characters"] == []
    assert state["package"]["voices"] == []


def test_later_cast_imports_fill_the_named_scene(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-later")
    owner = "owner-later"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Shared scene",
                "scenes": [{"heading": "Table", "characters": ["Library A", "Library B", "Library C"], "duration_seconds": 8}],
            }
        ).encode(),
        filename="cast.json",
    )
    ids = []
    for name in ("Library A", "Library B", "Library C"):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png_bytes(),
            filename=f"{name[-1].lower()}.png",
            name=name,
            authorized=True,
        )
        ids.append(imported["character"]["id"])
        assert imported["package"]["scenes"][0]["character_ids"] == ids


def test_partial_script_keeps_unmatched_scene_dialogue(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-script")
    owner = "owner-script"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Two scenes",
                "scenes": [
                    {"heading": "Dock", "dialogue": "Storyboard dock line.", "duration_seconds": 6},
                    {"heading": "Road", "dialogue": "Storyboard road line.", "character": "Jon", "duration_seconds": 6},
                ],
            }
        ).encode(),
        filename="two.json",
    )
    scripted = svc.import_movie_script(
        owner,
        project_id,
        data=b"Scene 1\nMara: The tide is late.\n",
        filename="partial.txt",
    )
    scenes = {int(row["index"]): row for row in scripted["package"]["scenes"]}
    assert scenes[1]["dialogue"] == "The tide is late."
    assert scenes[1]["character"] == "Mara"
    assert scenes[2]["dialogue"] == "Storyboard road line."


def test_storyboard_status_failure_restores_previous_package(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-rollback")
    owner = "owner-rollback"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "First", "scenes": [{"heading": "Dock", "description": "Keep this scene."}]}).encode(),
        filename="first.json",
    )
    before = [scene.id for scene in svc.store.list_scenes(project_id, owner)]
    original = svc.store.save_project

    def fail_status(row):
        if row.status == "storyboarded" and ((row.metadata or {}).get("movie_studio") or {}).get("storyboard", {}).get("title") == "Second":
            raise RuntimeError("status write failed")
        return original(row)

    monkeypatch.setattr(svc.store, "save_project", fail_status)
    try:
        svc.import_movie_storyboard(
            owner,
            project_id,
            data=json.dumps({"title": "Second", "scenes": [{"heading": "Road", "description": "Replacement."}]}).encode(),
            filename="second.json",
        )
        raise AssertionError("failed storyboard status write must not succeed")
    except RuntimeError:
        pass
    monkeypatch.setattr(svc.store, "save_project", original)
    assert [scene.id for scene in svc.store.list_scenes(project_id, owner)] == before
    assert svc.movie_studio_state(owner, project_id)["package"]["storyboard"]["title"] == "First"
    leftover = [
        row
        for row in svc.store.list_assets(project_id, owner)
        if row.kind == "storyboard" and "Second" in (row.title or "")
    ]
    assert leftover == []


def test_script_import_does_not_rename_a_locked_empty_cast(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    project = _project(svc, "owner-locked")
    owner = "owner-locked"
    project_id = project["id"]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Locked", "scenes": [{"heading": "Dock", "description": "Empty cast.", "duration_seconds": 6}]}).encode(),
        filename="locked.json",
    )
    svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": [], "speaker_id": ""}])
    scripted = svc.import_movie_script(owner, project_id, data=b"Scene 1\nMara: The tide is late.\n", filename="locked.txt")
    scene = scripted["package"]["scenes"][0]
    assert scene["assignment_locked"] is True
    assert scene["character_ids"] == []
    assert scene.get("character") in {"", None}
    assert scene.get("characters") in ([], None)


def test_private_movie_assets_are_owner_and_project_scoped(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.movie_private_media import PRIVATE_MOVIE_PREFIX, private_movie_root

    media = tmp_path / "public"
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(media))
    svc = _service()
    owner = "owner-movie-private"
    first = _project(svc, owner)["id"]
    second = _project(svc, "different-owner")["id"]
    uploaded = svc.import_movie_character_image(
        owner, first, data=_png_bytes(), filename="test.png", name="Privacy fixture", authorized=True
    )
    asset = uploaded["asset"]
    assert asset["url"].startswith(PRIVATE_MOVIE_PREFIX + "/")
    private_file, mime, _ = svc.open_asset_file(owner, first, asset["id"])
    assert private_file.parent == private_movie_root(media)
    assert not list(media.glob("*.png"))
    assert mime == "image/png" and private_file.read_bytes() == _png_bytes()
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url
    assert _resolve_creative_media_url(asset["url"]) is None
    assert _resolve_creative_media_url(asset["url"], allow_private_movie=True) == private_file
    assert _resolve_creative_media_url("/media/nova-creative/owner-cproj_123456789abc-character-imp_123456789abc.png") is None
    assert next(row for row in svc.get_project(owner, first)["assets"] if row["id"] == asset["id"])["media_available"]

    for caller, project_id, allow in (
        ("different-owner", first, True), ("different-owner", second, True),
        (owner, first, False),
    ):
        try:
            svc.open_asset_file(caller, project_id, asset["id"], allow_private_movie=allow)
        except CreativeStudioError as err:
            assert err.http_status in {403, 404}
        else:
            raise AssertionError("Private Movie Studio media escaped its owner scope")
    try:
        svc.create_owner_preview_link(owner, first, asset["id"])
    except CreativeStudioError as err:
        assert err.http_status == 403
    else:
        raise AssertionError("Private Movie Studio media minted an unauthenticated preview link")

    other = svc.import_movie_character_image(
        "different-owner", second, data=_png_bytes(), filename="other.png",
        name="Other fixture", authorized=True,
    )
    svc.import_movie_manifest(
        "different-owner", second,
        data=json.dumps({"name": "Other fixture", "parts": [
            {"name": "left_arm", "image_url": asset["url"]},
            {"name": "right_arm", "image_url": other["asset"]["url"]},
        ]}).encode(),
        filename="rig.json", kind="rig", name="Other fixture",
    )
    parts = svc.movie_studio_render_plan("different-owner", second)["identities"][0]["rig"]["parts"]
    assert not parts[0]["resolved"]
    assert parts[1]["resolved"]

    # Exercise the actual asset-file HTTP route, with isolated fixture identities
    # and no production DB/credentials. The owner role is checked by the router.
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from importlib import import_module
    studio_router = import_module("app.core.nova.creative_studio.router")

    def fixture_identity(request: Request):
        who = request.headers.get("X-Privacy-Test-User")
        if not who:
            raise HTTPException(status_code=401, detail="Fixture sign-in required")
        return SimpleNamespace(user_id=who, email=who + "@fixture.invalid")

    fixture_identity.__annotations__["request"] = Request
    app = FastAPI()
    app.include_router(studio_router.router)
    app.dependency_overrides[studio_router.get_current_user_context] = fixture_identity
    app.dependency_overrides[studio_router.require_nova_access] = lambda: None
    app.dependency_overrides[studio_router.get_db] = lambda: None
    monkeypatch.setattr(studio_router, "get_service", lambda db: svc)
    monkeypatch.setattr(studio_router, "_owner_emails", lambda: {
        owner + "@fixture.invalid", "different-owner@fixture.invalid"
    })
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    url = f"/api/nova/creative/projects/{first}/assets/{asset['id']}/file"
    with TestClient(app) as client:
        assert client.get(url).status_code == 401
        assert client.get(url, headers={"X-Privacy-Test-User": "regular-user"}).status_code == 403
        assert client.get(url, headers={"X-Privacy-Test-User": "different-owner"}).status_code == 404
        response = client.get(url, headers={"X-Privacy-Test-User": owner})
        assert response.status_code == 200 and response.content == _png_bytes()
        assert response.headers["cache-control"] == "private, no-store"
