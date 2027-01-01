"""Unified Movie Studio binding to the imported-character V3 renderer."""

from __future__ import annotations

import io
import json
import wave
from pathlib import Path

from PIL import Image

from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE
from app.core.nova.creative_studio.movie_render import mix_scene_audio, render_imported_frame
from app.core.nova.creative_studio.movie_studio import BRANCH_JOB_CAPACITY, UNIFIED_JOB_CAPACITY
from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.talking_cartoon import resolve_cast


def _service() -> CreativeStudioService:
    return CreativeStudioService(CreativeStudioStore())


def _png(color: tuple[int, int, int], size: tuple[int, int] = (80, 160)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _wav(path: Path, frames: int = 2400, sample: int = 1200) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(int(sample).to_bytes(2, "little", signed=True) * frames)
    return path


def _project(svc: CreativeStudioService, owner: str) -> str:
    return svc.create_project(
        owner,
        {"title": "Unified movie", "project_type": "animated_movie", "platform": "YouTube", "duration_target": 90},
    )["id"]


def test_imported_capacity_preserves_six_preset_cast_and_release_stop():
    assert UNIFIED_JOB_CAPACITY >= 500
    assert BRANCH_JOB_CAPACITY >= 500
    assert RELEASE_STOP_ACTIVE is True
    cast = resolve_cast(
        {
            "characters": [
                {"preset": "leo", "name": "Leo"},
                {"preset": "bella", "name": "Bella"},
                {"preset": "ellie", "name": "Ellie"},
                {"preset": "oliver", "name": "Oliver"},
                {"preset": "milo", "name": "Milo"},
                {"preset": "luna", "name": "Luna"},
            ]
        }
    )
    assert len(cast) == 6


def test_movie_studio_binds_imported_identities_not_presets(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-unified"
    project_id = _project(svc, owner)
    names = ["Library A", "Library B", "Library C", "Library D", "Library E", "Library F"]
    colors = [(200, 20, 20), (20, 180, 40), (20, 40, 200), (200, 180, 20), (180, 20, 180), (20, 180, 180)]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Six",
                "scenes": [
                    {
                        "heading": "Room",
                        "characters": names,
                        "interaction": "Library A speaks while the others answer.",
                        "environment": "Room",
                        "camera": "pan",
                        "duration_seconds": 6,
                    },
                    {
                        "heading": "Hall",
                        "characters": names[:3],
                        "interaction": "Library B speaks.",
                        "environment": "Room",
                        "duration_seconds": 6,
                    },
                ],
            }
        ).encode(),
        filename="six.json",
    )
    ids = []
    for name, color in zip(names, colors):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png(color),
            filename=f"{name[-1].lower()}.png",
            name=name,
            authorized=True,
        )
        ids.append(imported["character"]["id"])
    svc.import_movie_environment(owner, project_id, data=_png((30, 60, 90), (320, 180)), filename="room.png", name="Room", authorized=True)
    for index, name in enumerate(names):
        svc.import_movie_manifest(
            owner,
            project_id,
            data=json.dumps(
                {
                    "name": name,
                    "relative_height": 1.0 if index == 0 else 0.7,
                    "joints": {"root": {"x": 0.5, "y": 0.9}},
                    "face": {
                        "left_eye": {"x": 0.38, "y": 0.22, "w": 0.08, "h": 0.04},
                        "right_eye": {"x": 0.62, "y": 0.22, "w": 0.08, "h": 0.04},
                        "mouth": {"x": 0.5, "y": 0.34, "w": 0.16, "h": 0.08},
                    },
                }
            ).encode(),
            filename=f"{name[-1].lower()}-rig.json",
            kind="rig",
            name=name,
        )
    state = svc.movie_studio_state(owner, project_id)
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {
                "index": 1,
                "character_ids": ids,
                "speaker_id": ids[0],
                "interaction": "Library A speaks while the others answer.",
                "environment_id": state["package"]["environments"][0]["id"],
            },
            {
                "index": 2,
                "character_ids": ids[:3],
                "speaker_id": ids[1],
                "interaction": "Library B speaks.",
                "environment_id": state["package"]["environments"][0]["id"],
            },
        ],
    )
    plan = assigned["render_plan"]
    assert plan["capacity"] >= 500
    assert plan["preset_substituted"] is False
    assert plan["render_started"] is False
    assert plan["scenes"][0]["character_names"] == names
    assert plan["scenes"][0]["image_asset_ids"] == [
        row["image_asset_id"] for row in assigned["package"]["characters"]
    ]
    assert all(row["image_path"] and Path(row["image_path"]).is_file() for row in plan["scenes"][0]["cast"])
    assert all(row["source"] == "imported_character_library" for row in plan["scenes"][0]["cast"])
    assert all(row["preset"] is False and row["substitute"] is False for row in plan["identities"])
    first = {row["id"]: row for row in plan["scenes"][0]["cast"]}
    second = {row["id"]: row for row in plan["scenes"][1]["cast"]}
    for character_id in ids[:3]:
        assert first[character_id]["name"] == second[character_id]["name"]
        assert first[character_id]["image_asset_id"] == second[character_id]["image_asset_id"]
        assert first[character_id]["relative_height"] == second[character_id]["relative_height"]
    assert first[ids[0]]["relative_height"] == 1.0
    assert first[ids[1]]["relative_height"] == 0.7
    assert plan["scenes"][0]["interaction_enabled"] is True
    assert assigned["animation_engine"]["compatible"] is True

    frame = render_imported_frame(plan["scenes"][0], width=640, height=360, frame_index=4, viseme="open", blink=False)
    later = render_imported_frame(plan["scenes"][0], width=640, height=360, frame_index=20, viseme="rest", blink=True)
    assert frame.size == (640, 360)
    pixels = list(frame.get_flattened_data()) if hasattr(frame, "get_flattened_data") else list(frame.getdata())
    if pixels and isinstance(pixels[0], int):
        pixels = list(zip(pixels[0::3], pixels[1::3], pixels[2::3]))
    assert any(pixel[0] > 150 and pixel[1] < 80 and pixel[2] < 80 for pixel in pixels)
    assert frame.tobytes() != later.tobytes()

    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["code"] == "RELEASE_STOP"
    assert blocked["render_started"] is False
    assert blocked["preset_substituted"] is False
    assert set(blocked["imported_character_ids"]) == set(ids)
    assert svc.store.list_jobs(project_id, owner) == []


def test_missing_imported_artwork_is_not_replaced_with_a_preset(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-missing"
    project_id = _project(svc, owner)
    imported = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Cast",
                "scenes": [{"heading": "Table", "characters": ["Mahyen", "Issa", "Yeawon"], "duration_seconds": 6}],
            }
        ).encode(),
        filename="cast.json",
    )
    plan = imported["render_plan"]
    assert plan["ready"] is False
    assert plan["preset_substituted"] is False
    assert imported["package"]["characters"] == []
    assert plan["scenes"][0]["cast"] == []
    for name in ("Mahyen", "Issa", "Yeawon"):
        assert any(row["kind"] == "artwork" and row["name"] == name for row in imported["missing_assets"])


def test_renderer_refuses_a_missing_image_file(tmp_path):
    scene = {
        "cast": [
            {
                "id": "mlib-1",
                "name": "Library A",
                "image_path": str(tmp_path / "missing.png"),
                "relative_height": 1.0,
                "source": "imported_character_library",
                "substitute": False,
                "preset": False,
                "rig": {},
            }
        ],
        "speaker_id": "mlib-1",
        "camera": "static",
    }
    try:
        render_imported_frame(scene, width=320, height=180)
        raise AssertionError("missing imported artwork must fail closed")
    except Exception as exc:
        assert "substitute" in str(exc).lower() or "missing" in str(exc).lower()


def test_scene_audio_mix_includes_soundtrack_and_sound_effect(tmp_path):
    dialogue = _wav(tmp_path / "dialogue.wav", sample=1800)
    soundtrack = _wav(tmp_path / "bed.wav", sample=400)
    sfx = _wav(tmp_path / "sfx.wav", frames=800, sample=900)
    mixed = mix_scene_audio(
        dialogue_wav=dialogue,
        soundtrack_path=soundtrack,
        sfx_path=sfx,
        output_wav=tmp_path / "mix.wav",
    )
    assert mixed["dialogue_mixed"] is True
    assert mixed["soundtrack_mixed"] is True
    assert mixed["sfx_mixed"] is True
    assert mixed["paid_provider_charges"] is False
    assert Path(mixed["output_wav"]).is_file()


def test_seventh_imported_character_assignment_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-seven"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Seven", "scenes": [{"heading": "Room", "duration_seconds": 4}]}).encode(),
        filename="seven.json",
    )
    ids = []
    for index in range(7):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png((10 * index, 40, 80)),
            filename=f"c{index}.png",
            name=f"Library {index}",
            authorized=True,
        )
        ids.append(imported["character"]["id"])
    assigned = svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": ids, "speaker_id": ids[0]}])
    assert assigned["package"]["scenes"][0]["character_ids"] == ids
    assert len(assigned["render_plan"]["scenes"][0]["cast"]) == 7


def test_progressive_imported_scenes_render_without_presets(tmp_path, monkeypatch):
    import time

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-scale"
    project_id = _project(svc, owner)
    count = 12
    names = [f"Library {index:02d}" for index in range(count)]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Scale", "scenes": [{"heading": "Stage", "characters": names, "interaction": "The lead speaks.", "duration_seconds": 4}]}).encode(),
        filename="scale.json",
    )
    ids = []
    for index, name in enumerate(names):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png((20 + index * 8, 40, 160 - index * 4)),
            filename=f"c{index}.png",
            name=name,
            authorized=True,
            role="main" if index == 0 else ("dancer" if index < 4 else "crowd"),
        )
        ids.append(imported["character"]["id"])
        assert imported["character"]["substitute"] is False
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[{"index": 1, "character_ids": ids, "speaker_id": ids[0], "interaction": "The lead speaks."}],
    )
    plan = assigned["render_plan"]
    assert len(plan["scenes"][0]["cast"]) == 12
    assert plan["preset_substituted"] is False
    assert all(row["source"] == "imported_character_library" for row in plan["scenes"][0]["cast"])
    started = time.perf_counter()
    frame = render_imported_frame(plan["scenes"][0], width=640, height=360, frame_index=3, viseme="open")
    elapsed = time.perf_counter() - started
    assert frame.size == (640, 360)
    assert elapsed < 8
    preview = svc.preview_movie_studio_frame(owner, project_id)
    assert preview["character_count"] == 12
    assert preview["movie_encoded"] is False
    assert preview["png"][:8] == b"\x89PNG\r\n\x1a\n"
    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["render_started"] is False
    assert svc.store.list_jobs(project_id, owner) == []


def test_identity_and_production_kind_persist_across_scenes(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.movie_capacity import resource_budget, segment_cast

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-identity"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Identity",
                "scenes": [
                    {"heading": "One", "characters": ["Library Lead"], "duration_seconds": 4},
                    {"heading": "Two", "characters": ["Library Lead"], "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="identity.json",
    )
    imported = svc.import_movie_character_image(
        owner,
        project_id,
        data=_png((30, 80, 140)),
        filename="lead.png",
        name="Library Lead",
        authorized=True,
        role="main",
        clothing="Blue wrap",
    )
    character_id = imported["character"]["id"]
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {"index": 1, "character_ids": [character_id], "speaker_id": character_id},
            {"index": 2, "character_ids": [character_id], "speaker_id": character_id},
        ],
        production_kind="african_movie",
    )
    reopened = svc.movie_studio_state(owner, project_id)
    assert reopened["package"]["production_kind"] == "african_movie"
    first = assigned["render_plan"]["scenes"][0]["cast"][0]
    second = assigned["render_plan"]["scenes"][1]["cast"][0]
    assert first["id"] == second["id"] == character_id
    assert first["clothing"] == second["clothing"] == "Blue wrap"
    assert first["image_asset_id"] == second["image_asset_id"]
    assert first["role"] == second["role"] == "main"
    budget = resource_budget(25, available_mb=2048)
    assert budget["detail"] == "medium"
    assert segment_cast([str(index) for index in range(10)], 4) == [["0", "1", "2", "3"], ["4", "5", "6", "7"], ["8", "9"]]


def test_character_reimport_keeps_saved_role_unless_role_is_sent(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-reimport"
    project_id = _project(svc, owner)
    first = svc.import_movie_character_image(
        owner,
        project_id,
        data=_png((20, 90, 140)),
        filename="crowd.png",
        name="Library Crowd",
        authorized=True,
        role="crowd",
    )
    assert first["character"]["role"] == "crowd"
    again = svc.import_movie_character_image(
        owner,
        project_id,
        data=_png((40, 90, 140)),
        filename="crowd-again.png",
        name="Library Crowd",
        authorized=True,
    )
    assert again["character"]["id"] == first["character"]["id"]
    assert again["character"]["role"] == "crowd"
    changed = svc.import_movie_character_image(
        owner,
        project_id,
        data=_png((60, 90, 140)),
        filename="crowd-main.png",
        name="Library Crowd",
        authorized=True,
        role="main",
    )
    assert changed["character"]["role"] == "main"


def test_group_fit_preserves_relative_height():
    from PIL import Image

    from app.core.nova.creative_studio.movie_render import _fit_group_height

    members = [
        {"sprite": Image.new("RGBA", (40, 100), (20, 40, 80, 255))},
        {"sprite": Image.new("RGBA", (28, 70), (80, 40, 20, 255))},
    ]
    _fit_group_height(members, 50)
    assert members[0]["sprite"].height == 50
    assert members[1]["sprite"].height == 35


def test_wrapped_role_rows_keep_separate_vertical_slots():
    from app.core.nova.creative_studio.movie_render import _grid_row_y

    first = _grid_row_y(100, 200, 60, 0, 3)
    second = _grid_row_y(100, 200, 60, 1, 3)
    third = _grid_row_y(100, 200, 60, 2, 3)
    assert second - first >= 40
    assert third - second >= 40


def test_twenty_five_imported_characters_render_without_presets(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-twenty-five"
    project_id = _project(svc, owner)
    names = [f"Cast {index:02d}" for index in range(25)]
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Twenty five", "scenes": [{"heading": "Hall", "characters": names, "duration_seconds": 4}]}).encode(),
        filename="twenty-five.json",
    )
    ids = []
    for index, name in enumerate(names):
        imported = svc.import_movie_character_image(
            owner,
            project_id,
            data=_png((40 + index, 70, 120)),
            filename=f"c{index}.png",
            name=name,
            authorized=True,
            role="supporting" if index < 5 else "crowd",
        )
        ids.append(imported["character"]["id"])
    assigned = svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": ids, "speaker_id": ids[0]}])
    plan = assigned["render_plan"]
    assert len(plan["scenes"][0]["cast"]) == 25
    assert plan["preset_substituted"] is False
    frame = render_imported_frame(plan["scenes"][0], width=640, height=360, frame_index=2)
    assert frame.size == (640, 360)


def test_storyboard_import_keeps_non_movie_project_scenes(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.models import CreativeScene

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-keep-scenes"
    project_id = _project(svc, owner)
    kept = svc.store.save_scene(
        CreativeScene(
            id="scene-drama-keep",
            project_id=project_id,
            owner_id=owner,
            index=1,
            heading="Drama scene",
            description="Keep this scene.",
            visual_prompt="Keep this scene.",
            voiceover_text="",
            subtitle_text="",
            duration_seconds=4,
            transition_note="drama",
        )
    )
    project = svc.store.get_project(project_id, owner)
    project.status = "drama_planned"
    svc.store.save_project(project)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Movie", "scenes": [{"heading": "Dock", "duration_seconds": 4}]}).encode(),
        filename="movie.json",
    )
    remaining = {scene.id: scene for scene in svc.store.list_scenes(project_id, owner)}
    assert kept.id in remaining
    assert remaining[kept.id].heading == "Drama scene"
    assert svc.store.get_project(project_id, owner).status == "drama_planned"


def test_storyboard_after_script_binds_mapped_dialogue_voice(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-script-first"
    project_id = _project(svc, owner)
    svc.import_movie_script(owner, project_id, data=b"Fixture A: We start together.\n", filename="line.txt")
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Board", "scenes": [{"heading": "Meet", "character": "Fixture A", "duration_seconds": 1}]}).encode(),
        filename="board.json",
    )
    imported = svc.import_movie_character_image(owner, project_id, data=_png((30, 90, 160)), filename="a.png", name="Fixture A", authorized=True)
    voice = _wav(tmp_path / "fixture-a.wav", frames=12000, sample=4000)
    svc.import_movie_audio(owner, project_id, data=voice.read_bytes(), filename="fixture-a.wav", name="Fixture A", kind="voice", authorized=True)
    state = svc.movie_studio_state(owner, project_id)
    scene = state["package"]["scenes"][0]
    assert "We start together." in str(scene.get("dialogue") or "")
    plan = state["render_plan"]
    assert plan["scenes"][0]["dialogue_path"]
    assert plan["scenes"][0]["speaker_id"] == imported["character"]["id"]


def test_script_scene_numbers_follow_storyboard_source_indexes(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-source-index"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Gapped",
                "scenes": [
                    {"index": 2, "heading": "Dock", "character": "Mara", "dialogue": "Old dock.", "duration_seconds": 4},
                    {"index": 4, "heading": "Road", "character": "Mara", "dialogue": "Old road.", "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="gapped.json",
    )
    scripted = svc.import_movie_script(
        owner,
        project_id,
        data=b"Scene 2\nMara: Dock line.\nScene 4\nMara: Road line.\n",
        filename="gapped.txt",
    )
    scenes = {int(row["index"]): row for row in scripted["package"]["scenes"]}
    assert scenes[1]["source_index"] == 2
    assert scenes[1]["dialogue"] == "Dock line."
    assert scenes[2]["dialogue"] == "Road line."


def test_unnumbered_dialogue_follows_later_scenes_for_the_same_speaker(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-unnumbered"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Two Mara scenes",
                "scenes": [
                    {"heading": "Dock", "character": "Mara", "dialogue": "Old dock.", "duration_seconds": 4},
                    {"heading": "Road", "character": "Mara", "dialogue": "Old road.", "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="mara.json",
    )
    scripted = svc.import_movie_script(owner, project_id, data=b"Mara: First line.\nMara: Second line.\n", filename="mara.txt")
    scenes = {int(row["index"]): row for row in scripted["package"]["scenes"]}
    assert scenes[1]["dialogue"] == "First line."
    assert scenes[2]["dialogue"] == "Second line."


def test_explicit_dialogue_unassignment_stays_unassigned(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-unassign"
    project_id = _project(svc, owner)
    imported = svc.import_movie_character_image(
        owner, project_id, data=_png((20, 40, 60)), filename="mara.png", name="Mara", authorized=True
    )
    svc.import_movie_script(owner, project_id, data=b"Mara: The tide is late.\n", filename="mara.txt")
    cleared = svc.assign_movie_studio(
        owner,
        project_id,
        dialogue=[{"character": "Mara", "line": "The tide is late.", "scene": 0, "character_id": ""}],
    )
    assert cleared["package"]["dialogue"][0]["character_id"] == ""
    assert imported["character"]["id"]
    assert any(row["kind"] == "dialogue_assignment" for row in cleared["missing_assets"])


def test_missing_environment_file_keeps_render_plan_unready(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-env"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Room", "scenes": [{"heading": "Room", "character": "Library A", "duration_seconds": 4}]}).encode(),
        filename="room.json",
    )
    character = svc.import_movie_character_image(
        owner, project_id, data=_png((12, 24, 36)), filename="a.png", name="Library A", authorized=True
    )
    environment = svc.import_movie_environment(
        owner, project_id, data=_png((30, 60, 90), (160, 90)), filename="room.png", name="Room", authorized=True
    )
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {
                "index": 1,
                "character_ids": [character["character"]["id"]],
                "speaker_id": character["character"]["id"],
                "environment_id": environment["environment"]["id"],
            }
        ],
    )
    assert assigned["render_plan"]["ready"] is True
    env_path = Path(assigned["render_plan"]["scenes"][0]["environment_path"])
    env_path.unlink()
    plan = svc.movie_studio_render_plan(owner, project_id)
    assert plan["ready"] is False
    assert any("environment" in item.lower() for item in plan["blockers"])


def test_rig_part_urls_resolve_and_outside_paths_are_ignored(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.movie_render import render_imported_frame
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-rig-parts"
    project_id = _project(svc, owner)
    character = svc.import_movie_character_image(
        owner, project_id, data=_png((200, 30, 30), (80, 160)), filename="body.png", name="Library A", authorized=True
    )
    part = svc.import_movie_character_image(
        owner, project_id, data=_png((20, 180, 40), (64, 96)), filename="arm.png", name="Library Arm", authorized=True
    )
    outside = tmp_path / "outside.png"
    Image.new("RGB", (64, 96), (10, 10, 220)).save(outside)
    svc.import_movie_manifest(
        owner,
        project_id,
        data=json.dumps(
            {
                "name": "Library A",
                "parts": [
                    {"name": "right_arm", "image_url": part["character"]["image_url"], "pivot_x": 0.2, "pivot_y": 0.1},
                    {"name": "left_arm", "image_path": str(outside), "pivot_x": 0.8, "pivot_y": 0.1},
                ],
            }
        ).encode(),
        filename="parts.json",
        kind="rig",
        name="Library A",
    )
    package = svc.movie_studio_state(owner, project_id)["package"]
    # Private Movie Studio files resolve only through the owned render plan.
    assert _resolve_creative_media_url(part["character"]["image_url"]) is None
    plan = svc.movie_studio_render_plan(owner, project_id)
    assert plan["identities"][0]["image_path"]
    assert package["characters"][0]["image_url"] == character["character"]["image_url"]
    rig_parts = plan["identities"][0]["rig"]["parts"]
    resolved = [row for row in rig_parts if row.get("resolved")]
    rejected = [row for row in rig_parts if not row.get("resolved")]
    assert len(resolved) == 1
    assert Path(resolved[0]["image_path"]).is_file()
    assert rejected and rejected[0]["image_path"] == ""
    scene = {
        "cast": [{**plan["identities"][0], "image_path": plan["identities"][0]["image_path"]}],
        "speaker_id": character["character"]["id"],
        "camera": "static",
        "movement": {"gesture": "wave"},
    }
    frame = render_imported_frame(scene, width=320, height=180, frame_index=3)
    pixels = frame.get_flattened_data() if hasattr(frame, "get_flattened_data") else frame.getdata()
    flat = list(pixels)
    if flat and isinstance(flat[0], int):
        triples = list(zip(flat[0::3], flat[1::3], flat[2::3]))
    else:
        triples = flat
    assert any(pixel[1] > 140 and pixel[0] < 80 for pixel in triples)
    assert not any(pixel[2] > 180 and pixel[0] < 40 and pixel[1] < 40 for pixel in triples)


def test_storyboard_reimport_keeps_dialogue_on_source_scenes(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-reimport"
    project_id = _project(svc, owner)
    board = {
        "title": "Gapped",
        "scenes": [
            {"index": 2, "heading": "Dock", "character": "Mara", "duration_seconds": 4},
            {"index": 4, "heading": "Road", "character": "Mara", "duration_seconds": 4},
        ],
    }
    svc.import_movie_storyboard(owner, project_id, data=json.dumps(board).encode(), filename="gapped.json")
    svc.import_movie_script(
        owner,
        project_id,
        data=b"Scene 2\nMara: Dock line.\nScene 4\nMara: Road line.\n",
        filename="gapped.txt",
    )
    reimported = svc.import_movie_storyboard(owner, project_id, data=json.dumps(board).encode(), filename="gapped-again.json")
    dialogue = {int(row.get("source_scene") or 0): row for row in reimported["package"]["dialogue"]}
    assert dialogue[2]["scene"] == 1
    assert dialogue[2]["line"] == "Dock line."
    assert dialogue[4]["scene"] == 2
    assert dialogue[4]["line"] == "Road line."


def test_saved_blank_dialogue_assigns_after_character_import(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-later-assign"
    project_id = _project(svc, owner)
    svc.import_movie_script(owner, project_id, data=b"Mara: The tide is late.\n", filename="mara.txt")
    saved = svc.assign_movie_studio(
        owner,
        project_id,
        dialogue=[{"character": "Mara", "line": "The tide is late.", "scene": 0, "character_id": ""}],
    )
    assert saved["package"]["dialogue"][0]["character_id"] == ""
    assert saved["package"]["dialogue"][0]["assignment_locked"] is False
    imported = svc.import_movie_character_image(
        owner, project_id, data=_png((20, 40, 60)), filename="mara.png", name="Mara", authorized=True
    )
    assert imported["package"]["dialogue"][0]["character_id"] == imported["character"]["id"]


def test_unnumbered_dialogue_is_replaced_from_the_new_storyboard(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-unnumbered-reimport"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "First board",
                "scenes": [
                    {"index": 2, "heading": "Dock", "character": "Mara", "duration_seconds": 4},
                    {"index": 4, "heading": "Road", "character": "Jon", "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="first.json",
    )
    svc.import_movie_script(owner, project_id, data=b"Mara: Dock line.\n", filename="mara.txt")
    assert svc.movie_studio_state(owner, project_id)["package"]["dialogue"][0]["source_scene"] == 0
    reimported = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Second board",
                "scenes": [
                    {"index": 8, "heading": "Road", "character": "Jon", "duration_seconds": 4},
                    {"index": 9, "heading": "Dock", "character": "Mara", "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="second.json",
    )
    line = reimported["package"]["dialogue"][0]
    assert line["source_scene"] == 0
    assert line["scene"] == 2


def test_cleared_dialogue_stays_clear_after_speaker_import(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-clear-later"
    project_id = _project(svc, owner)
    other = svc.import_movie_character_image(
        owner, project_id, data=_png((20, 40, 60)), filename="other.png", name="Library A", authorized=True
    )
    svc.import_movie_script(owner, project_id, data=b"Mara: The tide is late.\n", filename="mara.txt")
    assigned = svc.assign_movie_studio(
        owner,
        project_id,
        dialogue=[{"character": "Mara", "line": "The tide is late.", "scene": 0, "character_id": other["character"]["id"]}],
    )
    assert assigned["package"]["dialogue"][0]["character_id"] == other["character"]["id"]
    cleared = svc.assign_movie_studio(
        owner,
        project_id,
        dialogue=[{"character": "Mara", "line": "The tide is late.", "scene": 0, "character_id": ""}],
    )
    assert cleared["package"]["dialogue"][0]["character_id"] == ""
    assert cleared["package"]["dialogue"][0]["assignment_locked"] is True
    imported = svc.import_movie_character_image(
        owner, project_id, data=_png((30, 50, 70)), filename="mara.png", name="Mara", authorized=True
    )
    assert imported["package"]["dialogue"][0]["character_id"] == ""


def test_numbered_script_saved_before_storyboard_keeps_scene_mapping(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-script-first"
    project_id = _project(svc, owner)
    scripted = svc.import_movie_script(
        owner,
        project_id,
        data=b"Scene 2\nMara: Dock line.\nScene 4\nJon: Road line.\n",
        filename="first.txt",
    )
    assert [row["source_scene"] for row in scripted["package"]["dialogue"]] == [2, 4]
    svc.assign_movie_studio(
        owner,
        project_id,
        dialogue=[
            {"character": "Mara", "line": "Dock line.", "scene": 2, "character_id": ""},
            {"character": "Jon", "line": "Road line.", "scene": 4, "character_id": ""},
        ],
    )
    boarded = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Gapped",
                "scenes": [
                    {"index": 2, "heading": "Dock", "character": "Jon", "duration_seconds": 4},
                    {"index": 4, "heading": "Road", "character": "Mara", "duration_seconds": 4},
                ],
            }
        ).encode(),
        filename="gapped.json",
    )
    dialogue = {row["line"]: row for row in boarded["package"]["dialogue"]}
    assert dialogue["Dock line."]["source_scene"] == 2
    assert dialogue["Dock line."]["scene"] == 1
    assert dialogue["Road line."]["source_scene"] == 4
    assert dialogue["Road line."]["scene"] == 2


def test_owner_validation_encode_writes_mp4_and_keeps_release_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-encode"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Encode",
                "scenes": [
                    {"heading": "Dock", "character": "Mara", "duration_seconds": 1, "camera": "pan"},
                    {"heading": "Road", "character": "Jon", "duration_seconds": 1, "camera": "push"},
                ],
            }
        ).encode(),
        filename="encode.json",
    )
    mara = svc.import_movie_character_image(owner, project_id, data=_png((20, 80, 140)), filename="mara.png", name="Mara", authorized=True, role="main")
    jon = svc.import_movie_character_image(owner, project_id, data=_png((140, 80, 20)), filename="jon.png", name="Jon", authorized=True, role="supporting")
    bed = tmp_path / "encode-bed.wav"
    from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
    write_synthetic_tone_wav(bed, seconds=2.0, frequency=180, amplitude=0.22)
    soundtrack = svc.import_movie_audio(owner, project_id, data=bed.read_bytes(), filename="encode-bed.wav", name="Encode bed", kind="soundtrack", authorized=True)
    svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {"index": 1, "character_ids": [mara["character"]["id"]], "speaker_id": mara["character"]["id"], "soundtrack_id": soundtrack["soundtrack"]["id"]},
            {"index": 2, "character_ids": [jon["character"]["id"]], "speaker_id": jon["character"]["id"], "soundtrack_id": soundtrack["soundtrack"]["id"]},
        ],
    )
    state = svc.validation_encode_movie_studio(owner, project_id)
    encoded = state["validation_encode"]
    assert encoded["movie_encoded"] is True
    assert encoded["release_stop"] is True
    assert encoded["production_allowed"] is False
    assert encoded["preset_substituted"] is False
    assert encoded["scene_count"] == 2
    assert encoded["frame_count"] >= 12
    output = Path(encoded["output"])
    assert output.is_file() and output.stat().st_size > 1024
    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["code"] == "RELEASE_STOP"
    assert blocked["render_started"] is False


def test_imported_movie_job_uses_character_library_not_presets(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-imported-job"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Imported", "scenes": [{"heading": "Hall", "character": "Mara", "duration_seconds": 1}]}).encode(),
        filename="imported.json",
    )
    imported = svc.import_movie_character_image(owner, project_id, data=_png((30, 90, 50)), filename="mara.png", name="Mara", authorized=True)
    from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
    bed = tmp_path / "job-bed.wav"
    write_synthetic_tone_wav(bed, seconds=1.0, frequency=180, amplitude=0.22)
    soundtrack = svc.import_movie_audio(owner, project_id, data=bed.read_bytes(), filename="job-bed.wav", name="Job bed", kind="soundtrack", authorized=True)
    svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": [imported["character"]["id"]], "speaker_id": imported["character"]["id"], "soundtrack_id": soundtrack["soundtrack"]["id"]}])
    started = svc.start_studio_production_job(owner, project_id, mode="movie", options={})
    binding = next(row for row in svc.store.list_assets(project_id, owner) if row.kind == "presenter_job_binding")
    assert binding.metadata["engine"] == "imported_character_library"
    assert started["job"]["kind"] == "animated_movie"
    finished = svc.run_studio_production_job(owner, project_id, started["job"]["id"])
    assert finished["job"]["status"] == "GENERATED"
    assert finished["download_asset_id"]


def test_drama_plan_accepts_more_than_two_characters():
    from copy import deepcopy

    from app.core.nova.creative_studio.drama import SAMPLE, parse_plan

    payload = deepcopy(SAMPLE)
    payload["characters"].append({"name": "Nia", "description": "Adult neighbor in a green coat", "voice": "sage"})
    payload["dialogue"] += "\nNia: The driver never came upstairs."
    plan = parse_plan(payload)
    assert [row["name"] for row in plan["characters"]] == ["Maya", "Eli", "Nia"]


def test_render_plan_keeps_fractional_scene_duration(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-fraction"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Fraction", "scenes": [{"heading": "Dock", "character": "Mara", "duration_seconds": 2.5}]}).encode(),
        filename="fraction.json",
    )
    imported = svc.import_movie_character_image(owner, project_id, data=_png((20, 40, 80)), filename="mara.png", name="Mara", authorized=True)
    assigned = svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": [imported["character"]["id"]], "speaker_id": imported["character"]["id"]}])
    assert assigned["render_plan"]["scenes"][0]["duration_seconds"] == 2.5


def test_validation_encode_draws_later_segments_and_keeps_scene_audio(tmp_path, monkeypatch):
    import wave

    from app.core.nova.creative_studio.movie_encode import encode_imported_movie

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    first = tmp_path / "one.png"
    second = tmp_path / "two.png"
    Image.new("RGB", (64, 96), (20, 80, 140)).save(first)
    Image.new("RGB", (64, 96), (180, 40, 20)).save(second)
    stereo = tmp_path / "stereo.wav"
    with wave.open(str(stereo), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(48000)
        handle.writeframes(b"\x00\x10\x00\x10" * 48000)
    sfx = tmp_path / "hit.wav"
    with wave.open(str(sfx), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x20" * 2400)
    plan = {
        "preset_substituted": False,
        "scenes": [
            {
                "index": 1,
                "duration_seconds": 1.0,
                "transition": "cut",
                "camera": "static",
                "speaker_id": "a",
                "cast": [
                    {"id": "a", "name": "A", "image_path": str(first), "source": "imported_character_library", "role": "main", "production_role": "main", "relative_height": 1.0, "rig": {}},
                    {"id": "b", "name": "B", "image_path": str(second), "source": "imported_character_library", "role": "supporting", "production_role": "supporting", "relative_height": 1.0, "rig": {}},
                ],
                "segments": [["a"], ["b"]],
                "soundtrack_path": str(stereo),
            },
            {
                "index": 2,
                "duration_seconds": 1.0,
                "transition": "cut",
                "camera": "static",
                "cast": [
                    {"id": "a", "name": "A", "image_path": str(first), "source": "imported_character_library", "role": "main", "production_role": "main", "relative_height": 1.0, "rig": {}},
                ],
                "segments": [["a"]],
                "sfx_path": str(sfx),
            },
        ],
    }
    output = tmp_path / "segmented.mp4"
    encoded = encode_imported_movie(plan, output, width=320, height=180, max_seconds=4)
    assert encoded["character_count"] == 2
    assert encoded["frame_count"] >= 24
    assert output.is_file() and output.stat().st_size > 1024


def test_drama_plan_can_change_after_validation_video(tmp_path, monkeypatch):
    from copy import deepcopy

    from app.core.nova.creative_studio.drama import SAMPLE

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-drama-validation"
    project = svc.create_project(owner, {"title": "Drama validation", "project_type": "short_drama", "platform": "TikTok", "duration_target": 30})
    project_id = project["id"]
    svc.save_drama_plan(owner, project_id, deepcopy(SAMPLE))
    svc._save_text_asset(
        owner_id=owner,
        project_id=project_id,
        kind="video",
        title="Movie Studio validation encode",
        content="",
        status="GENERATED",
        metadata={"movie_studio_validation": True},
    )
    changed = deepcopy(SAMPLE)
    changed["setting"] = "A quieter lobby after the validation preview."
    saved = svc.save_drama_plan(owner, project_id, changed)
    assert saved["project"]["metadata"]["short_drama"]["setting"] == changed["setting"]


def test_short_scene_audio_matches_rendered_duration(tmp_path):
    from app.core.nova.creative_studio.movie_encode import encode_imported_movie

    image = tmp_path / "short.png"
    Image.new("RGB", (48, 72), (30, 70, 110)).save(image)
    from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
    bed = tmp_path / "short-bed.wav"
    write_synthetic_tone_wav(bed, seconds=0.4, frequency=180, amplitude=0.22)
    plan = {
        "preset_substituted": False,
        "scenes": [
            {
                "index": 1,
                "duration_seconds": 0.1,
                "transition": "cut",
                "camera": "static",
                "soundtrack_path": str(bed),
                "cast": [{"id": "a", "name": "A", "image_path": str(image), "source": "imported_character_library", "role": "main", "production_role": "main", "relative_height": 1.0, "rig": {}}],
            },
            {
                "index": 2,
                "duration_seconds": 0.1,
                "transition": "cut",
                "camera": "static",
                "soundtrack_path": str(bed),
                "cast": [{"id": "a", "name": "A", "image_path": str(image), "source": "imported_character_library", "role": "main", "production_role": "main", "relative_height": 1.0, "rig": {}}],
            },
        ],
    }
    output = tmp_path / "short.mp4"
    encoded = encode_imported_movie(plan, output, width=160, height=90, fps=12, max_seconds=2)
    assert encoded["duration_seconds"] < 0.4
    probe = __import__("subprocess").run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(output)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert abs(float(probe.stdout.strip()) - encoded["duration_seconds"]) < 0.15


def test_segment_budget_still_draws_every_segment(tmp_path):
    from app.core.nova.creative_studio.movie_encode import encode_imported_movie

    images = []
    cast = []
    for index, color in enumerate(((20, 40, 80), (80, 40, 20), (20, 120, 40))):
        path = tmp_path / f"seg{index}.png"
        Image.new("RGB", (40, 60), color).save(path)
        images.append(path)
        cast.append({"id": f"c{index}", "name": f"C{index}", "image_path": str(path), "source": "imported_character_library", "role": "crowd", "production_role": "crowd", "relative_height": 1.0, "rig": {}})
    from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
    bed = tmp_path / "segment-bed.wav"
    write_synthetic_tone_wav(bed, seconds=0.4, frequency=180, amplitude=0.22)
    plan = {
        "preset_substituted": False,
        "scenes": [{
            "index": 1,
            "duration_seconds": 0.1,
            "transition": "cut",
            "camera": "static",
            "soundtrack_path": str(bed),
            "cast": cast,
            "segments": [["c0"], ["c1"], ["c2"]],
        }],
    }
    from app.core.nova.creative_studio.movie_render import MovieRenderError
    import pytest
    with pytest.raises(MovieRenderError, match="cannot fit"):
        encode_imported_movie(plan, tmp_path / "segments.mp4", width=160, height=90, fps=12, max_seconds=0.1)
    plan["scenes"][0]["duration_seconds"] = 0.25
    encoded = encode_imported_movie(plan, tmp_path / "segments.mp4", width=160, height=90, fps=12, max_seconds=0.25)
    assert encoded["character_count"] == 3
    assert encoded["frame_count"] == 3
    assert encoded["duration_seconds"] <= 0.25


def test_drama_plan_change_keeps_movie_studio_scenes(tmp_path, monkeypatch):
    from copy import deepcopy

    from app.core.nova.creative_studio.drama import SAMPLE

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-drama-scenes"
    project_id = svc.create_project(owner, {"title": "Drama scenes", "project_type": "short_drama", "platform": "TikTok", "duration_target": 30})["id"]
    svc.save_drama_plan(owner, project_id, deepcopy(SAMPLE))
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Board", "scenes": [{"heading": "Dock", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="board.json",
    )
    drama_scenes = [scene for scene in svc.store.list_scenes(project_id, owner) if scene.transition_note != "movie_studio_import"]
    imported = [scene for scene in svc.store.list_scenes(project_id, owner) if scene.transition_note == "movie_studio_import"]
    before = [scene.id for scene in imported]
    assert before
    assert [scene.index for scene in drama_scenes] == list(range(1, len(drama_scenes) + 1))
    assert [scene.index for scene in imported] == list(range(len(drama_scenes) + 1, len(drama_scenes) + 1 + len(imported)))
    changed = deepcopy(SAMPLE)
    changed["setting"] = "The lobby after the storyboard import."
    svc.save_drama_plan(owner, project_id, changed)
    after_scenes = svc.store.list_scenes(project_id, owner)
    after = [scene.id for scene in after_scenes if scene.transition_note == "movie_studio_import"]
    drama_after = [scene for scene in after_scenes if scene.transition_note != "movie_studio_import"]
    imported_after = [scene for scene in after_scenes if scene.transition_note == "movie_studio_import"]
    assert after == before
    assert [scene.index for scene in drama_after] == list(range(1, len(drama_after) + 1))
    assert [scene.index for scene in imported_after] == list(range(len(drama_after) + 1, len(drama_after) + 1 + len(imported_after)))
    assert len({scene.index for scene in after_scenes}) == len(after_scenes)


def test_movie_storyboard_reimport_keeps_drama_shot_indexes(tmp_path, monkeypatch):
    from copy import deepcopy

    from app.core.nova.creative_studio.drama import SAMPLE

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-drama-reimport"
    project_id = svc.create_project(owner, {"title": "Drama reimport", "project_type": "short_drama", "platform": "TikTok", "duration_target": 30})["id"]
    svc.save_drama_plan(owner, project_id, deepcopy(SAMPLE))
    drama_count = len([scene for scene in svc.store.list_scenes(project_id, owner) if scene.transition_note != "movie_studio_import"])
    first = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Board", "scenes": [{"heading": "Dock", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="board.json",
    )
    second = svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Board 2", "scenes": [{"heading": "Hall", "character": "Eli", "duration_seconds": 2}, {"heading": "Door", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="board2.json",
    )
    scenes = svc.store.list_scenes(project_id, owner)
    drama_scenes = [scene for scene in scenes if scene.transition_note != "movie_studio_import"]
    imported = [scene for scene in scenes if scene.transition_note == "movie_studio_import"]
    assert [scene.index for scene in drama_scenes] == list(range(1, drama_count + 1))
    assert [scene.index for scene in imported] == [drama_count + 1, drama_count + 2]
    assert first["package"]["scenes"][0]["index"] == 1
    assert [row["index"] for row in second["package"]["scenes"]] == [1, 2]
    movie_only = svc.create_project(owner, {"title": "Movie only", "project_type": "animated_movie", "platform": "YouTube", "duration_target": 30})["id"]
    imported_only = svc.import_movie_storyboard(
        owner,
        movie_only,
        data=json.dumps({"title": "Solo", "scenes": [{"heading": "Open", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="solo.json",
    )
    assert [scene.index for scene in svc.store.list_scenes(movie_only, owner)] == [1]
    assert imported_only["package"]["scenes"][0]["index"] == 1
    assert [scene.transition_note for scene in svc._production_scenes(owner, movie_only, "animated_movie")] == ["movie_studio_import"]


def test_imported_storyboard_stays_out_of_existing_promo_production(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-promo-import"
    project_id = svc.create_project(owner, {"title": "Promo import", "project_type": "promo_video", "platform": "YouTube", "duration_target": 30})["id"]
    board = svc.generate_storyboard(owner, project_id)
    storyboard_indexes = [int(scene["index"]) for scene in board["scenes"]]
    assert storyboard_indexes
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"title": "Board", "scenes": [{"heading": "Dock", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="board.json",
    )
    production = svc._production_scenes(owner, project_id, "promo_video")
    assert [scene.index for scene in production] == storyboard_indexes
    assert all(scene.transition_note != "movie_studio_import" for scene in production)
    imported = [scene for scene in svc.store.list_scenes(project_id, owner) if scene.transition_note == "movie_studio_import"]
    assert imported and imported[0].index > max(storyboard_indexes)

    for index in storyboard_indexes:
        svc._save_text_asset(
            owner_id=owner,
            project_id=project_id,
            kind="video",
            title=f"Scene {index}",
            content="",
            url=f"/media/scene-{index}.mp4",
            metadata={"provider_result": {"brief": {"scene_index": index}}},
        )
    video = svc.request_video_generation(owner, project_id)
    assert video["provider"]["all_scenes_generated"] is True
    assert video["provider"]["completed_scene_indexes"] == storyboard_indexes

    pending = svc.create_project(owner, {"title": "Pending import", "project_type": "promo_video", "platform": "YouTube", "duration_target": 30})["id"]
    pending_board = svc.generate_storyboard(owner, pending)
    svc.import_movie_storyboard(
        owner,
        pending,
        data=json.dumps({"title": "Board", "scenes": [{"heading": "Dock", "character": "Maya", "duration_seconds": 2}]}).encode(),
        filename="board.json",
    )
    imported_index = next(scene.index for scene in svc.store.list_scenes(pending, owner) if scene.transition_note == "movie_studio_import")
    svc._save_text_asset(
        owner_id=owner,
        project_id=pending,
        kind="video",
        title="Pending import scene",
        content="",
        status="PROCESSING",
        url=None,
        metadata={"provider_result": {"status": "PROCESSING", "task_id": "import-task", "brief": {"scene_index": imported_index}}},
    )
    source = tmp_path / "source.png"
    Image.new("RGB", (32, 32), (20, 40, 80)).save(source)
    resumed = []

    def video_generate(*, brief):
        resumed.append((brief.get("resume_task_id"), brief.get("scene_index")))
        return {"status": "ERROR", "message": "provider stopped", "brief": brief, "asset_generated": False}

    monkeypatch.setattr(
        "app.core.nova.creative_studio.service.video_provider",
        lambda: type("Provider", (), {"provider_id": "mock", "status": staticmethod(lambda: type("State", (), {"status": "AVAILABLE", "message": ""})()), "generate": staticmethod(video_generate)})(),
    )
    monkeypatch.setattr(
        svc,
        "request_image_generation",
        lambda *args, **kwargs: {"url": "/media/nova-creative/source.png"},
    )
    svc.request_video_generation(owner, pending)
    assert resumed == [(None, int(pending_board["scenes"][0]["index"]))]
    source = Path(__file__).resolve().parents[1].joinpath("app/core/nova/creative_studio/service.py").read_text(encoding="utf-8")
    assemble = source.split("def assemble_final_promo", 1)[1].split("\n    def ", 1)[0]
    assert "scenes = self._production_scenes(owner_id, project_id, project.project_type)" in assemble


def test_creative_page_keeps_branded_fallback_and_imported_workflow_controls():
    root = Path(__file__).resolve().parents[1] / "static" / "nova-creative"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "creative.js").read_text(encoding="utf-8")
    assert "local branded image-animation fallback" in html
    assert "drama-imported-encode" in html
    assert "Encode imported-character drama validation" in html
    assert 'draft.cast_source === "imported"' in js
    assert "playMovieValidation" in js
    assert "ensureShortDramaProject" in js
    assert "await refreshProjects();" in js
    assert "button.disabled = true;" in js
    assert "if (activeProjectId !== projectId) return;" in js
    assert "function isPrivateMovieAsset(row)" in js
    assert "!isPrivateMovieAsset(row)" in js
    movie_js = (root / "movie-studio.js").read_text(encoding="utf-8")
    assert "nextProject !== activeProjectId()" in movie_js
    assert "playToken !== validationPlayToken" in movie_js


def _imported_pair(svc, owner, project_id, tmp_path):
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps(
            {
                "title": "Acceptance",
                "scenes": [
                    {"heading": "Meet", "character": "Fixture A", "duration_seconds": 1, "camera": "pan", "transition": "fade", "dialogue": "We start together."},
                    {"heading": "Turn", "character": "Fixture B", "duration_seconds": 1, "camera": "push", "transition": "fade", "dialogue": "Then we answer."},
                ],
            }
        ).encode(),
        filename="acceptance.json",
    )
    first = svc.import_movie_character_image(owner, project_id, data=_png((30, 90, 160)), filename="a.png", name="Fixture A", authorized=True, role="main")
    second = svc.import_movie_character_image(owner, project_id, data=_png((160, 80, 30)), filename="b.png", name="Fixture B", authorized=True, role="supporting")
    arm = svc.import_movie_character_image(owner, project_id, data=_png((20, 180, 40), (64, 96)), filename="arm.png", name="Fixture Arm", authorized=True)
    svc.import_movie_manifest(
        owner,
        project_id,
        data=json.dumps({"name": "Fixture A", "parts": [{"name": "right_arm", "image_url": arm["character"]["image_url"], "pivot_x": 0.7, "pivot_y": 0.2}]}).encode(),
        filename="rig.json",
        kind="rig",
        name="Fixture A",
    )
    voice = tmp_path / "fixture-a.wav"
    from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
    write_synthetic_tone_wav(voice, seconds=0.5, frequency=220, amplitude=0.25)
    svc.import_movie_audio(owner, project_id, data=voice.read_bytes(), filename="fixture-a.wav", name="Fixture A", kind="voice", authorized=True)
    reply = tmp_path / "fixture-b.wav"
    write_synthetic_tone_wav(reply, seconds=0.5, frequency=330, amplitude=0.25)
    svc.import_movie_audio(owner, project_id, data=reply.read_bytes(), filename="fixture-b.wav", name="Fixture B", kind="voice", authorized=True)
    svc.assign_movie_studio(
        owner,
        project_id,
        production_kind="african_movie",
        scenes=[
            {
                "index": 1,
                "character_ids": [first["character"]["id"], second["character"]["id"]],
                "speaker_id": first["character"]["id"],
                "interaction": "Fixture A turns toward Fixture B",
                "transition": "fade",
            },
            {
                "index": 2,
                "character_ids": [first["character"]["id"], second["character"]["id"]],
                "speaker_id": second["character"]["id"],
                "interaction": "Fixture B answers",
                "transition": "fade",
            },
        ],
    )
    return first, second


def test_imported_workflows_use_character_library_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-workflows"
    cartoon = svc.create_project(owner, {"title": "Cartoon", "project_type": "animated_movie", "platform": "YouTube", "duration_target": 15})["id"]
    _imported_pair(svc, owner, cartoon, tmp_path)
    started = svc.start_studio_production_job(owner, cartoon, mode="cartoon", options={"cast_source": "imported"})
    binding = next(row for row in svc.store.list_assets(cartoon, owner) if row.kind == "presenter_job_binding")
    assert binding.metadata["engine"] == "imported_character_library"
    assert started["job"]["kind"] == "talking_cartoon"

    music = svc.create_project(owner, {"title": "Music", "project_type": "music_video", "platform": "YouTube", "duration_target": 90})["id"]
    _imported_pair(svc, owner, music, tmp_path)
    music_job = svc.start_studio_production_job(owner, music, mode="music_video", options={})
    music_binding = next(row for row in svc.store.list_assets(music, owner) if row.kind == "presenter_job_binding")
    assert music_binding.metadata["engine"] == "imported_character_library"
    assert music_job["job"]["kind"] == "music_video"

    drama = svc.create_project(owner, {"title": "Drama", "project_type": "short_drama", "platform": "TikTok", "duration_target": 30})["id"]
    _imported_pair(svc, owner, drama, tmp_path)
    encoded = svc.validation_encode_movie_studio(owner, drama)["validation_encode"]
    assert encoded["movie_encoded"] is True
    assert encoded["preset_substituted"] is False
    assert encoded["release_stop"] is True
    plan = svc.movie_studio_render_plan(owner, drama)
    assert plan["production_kind"] == "african_movie"


def test_continuous_imported_encode_keeps_dialogue_rig_and_transitions(tmp_path, monkeypatch):
    import array
    import subprocess

    from app.core.nova.creative_studio.soundtrack import _ffmpeg

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-continuous"
    project_id = _project(svc, owner)
    _imported_pair(svc, owner, project_id, tmp_path)
    plan = svc.movie_studio_render_plan(owner, project_id)
    assert plan["ready"] is True
    assert plan["scenes"][0]["interaction_enabled"] is True
    assert any(part.get("resolved") for part in (plan["scenes"][0]["cast"][0].get("rig") or {}).get("parts") or [])
    assert plan["scenes"][0]["dialogue_path"]
    encoded = svc.validation_encode_movie_studio(owner, project_id)["validation_encode"]
    output = Path(encoded["output"])
    assert encoded["scene_count"] == 2
    assert encoded["timed_dialogue_scenes"] == 2
    assert encoded["audio_timing"] in {"waveform_activity", "speech_text_aligned"}
    assert encoded["speech_driven_lip_sync"] is True
    assert encoded["articulated_character_animation"] is True
    assert encoded["frame_count"] >= 20
    raw = subprocess.check_output([_ffmpeg(), "-v", "error", "-i", str(output), "-vn", "-f", "s16le", "-ac", "1", "-ar", "24000", "-"])
    samples = array.array("h")
    samples.frombytes(raw)
    assert max(abs(sample) for sample in samples) > 500
    blocked = svc.produce_movie_studio(owner, project_id)
    assert blocked["code"] == "RELEASE_STOP"
    assert blocked["render_started"] is False


def test_progressive_group_casts_encode_within_resource_limits(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.movie_capacity import resource_budget
    from app.core.nova.creative_studio.movie_encode import encode_imported_movie

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-groups"
    for count in (12, 25, 50):
        budget = resource_budget(count)
        assert budget["within_safe_capacity"] is True
        project_id = svc.create_project(owner, {"title": f"Group {count}", "project_type": "music_video", "platform": "YouTube", "duration_target": 90})["id"]
        ids = []
        for index in range(count):
            imported = svc.import_movie_character_image(
                owner,
                project_id,
                data=_png((20 + index, 40, 80 + (index % 50)), (64, 96)),
                filename=f"g{index}.png",
                name=f"Group {index}",
                authorized=True,
                role="dancer" if index else "main",
            )
            ids.append(imported["character"]["id"])
        svc.import_movie_storyboard(
            owner,
            project_id,
            data=json.dumps({"title": "Group", "scenes": [{"heading": "Stage", "duration_seconds": 0.5, "camera": "static"}]}).encode(),
            filename="group.json",
        )
        svc.import_movie_manifest(
            owner,
            project_id,
            data=json.dumps({"name": "Group dance", "gesture": "dance", "choreography": "synchronized", "tempo": 100}).encode(),
            filename="dance.json",
            kind="movement",
            name="Group dance",
        )
        movement_id = svc.movie_studio_state(owner, project_id)["package"]["movements"][0]["id"]
        svc.assign_movie_studio(
            owner,
            project_id,
            production_kind="music_video",
            scenes=[{"index": 1, "character_ids": ids, "speaker_id": ids[0], "movement_id": movement_id}],
        )
        plan = svc.movie_studio_render_plan(owner, project_id)
        assert plan["ready"] is True
        assert len(plan["scenes"][0]["cast"]) == count
        from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
        bed = tmp_path / f"group-{count}.wav"
        write_synthetic_tone_wav(bed, seconds=0.5, frequency=180, amplitude=0.22)
        plan["scenes"][0]["soundtrack_path"] = str(bed)
        output = tmp_path / f"group-{count}.mp4"
        encoded = encode_imported_movie(plan, output, width=320, height=180, fps=12, max_seconds=0.5)
        assert encoded["character_count"] == count
        assert encoded["preset_substituted"] is False
        assert output.is_file() and output.stat().st_size > 1024


def test_narration_smoke_builds_from_repository_root():
    workflow = (Path(__file__).resolve().parents[2] / ".github/workflows/studio-native-narration-smoke.yml").read_text(encoding="utf-8")
    assert "docker build --progress=plain -f backend/Dockerfile -t nova-studio-narration-smoke ." in workflow
    assert "docker build --progress=plain -t nova-studio-narration-smoke ./backend" not in workflow
