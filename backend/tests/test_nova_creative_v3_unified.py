"""Unified Movie Studio binding to the six-character V3 renderer."""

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


def test_unified_capacity_is_six_and_release_stop_stays_active():
    assert UNIFIED_JOB_CAPACITY == 6
    assert BRANCH_JOB_CAPACITY == 6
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
    assert plan["capacity"] == 6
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


def test_seventh_character_assignment_is_rejected(tmp_path, monkeypatch):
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
    try:
        svc.assign_movie_studio(owner, project_id, scenes=[{"index": 1, "character_ids": ids, "speaker_id": ids[0]}])
        raise AssertionError("seven characters must be rejected")
    except CreativeStudioError as exc:
        assert exc.code == "INVALID_INPUT"
