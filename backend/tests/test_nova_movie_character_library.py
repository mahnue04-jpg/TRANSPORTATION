"""Character Library edit, replace, preview access, and recoverable removal."""

from __future__ import annotations

import io
import json

from PIL import Image

from app.core.nova.creative_studio.movie_private_media import PRIVATE_MOVIE_PREFIX
from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


def _service() -> CreativeStudioService:
    return CreativeStudioService(CreativeStudioStore())


def _project(svc: CreativeStudioService, owner: str, title: str = "Library project") -> str:
    return svc.create_project(
        owner,
        {"title": title, "project_type": "animated_movie", "platform": "YouTube", "duration_target": 30},
    )["id"]


def _png(color: tuple[int, int, int] = (32, 64, 96)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (80, 120), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _import(svc, owner, project_id, name, color, **extra):
    return svc.import_movie_character_image(
        owner,
        project_id,
        data=_png(color),
        filename=f"{name}.png",
        name=name,
        authorized=True,
        **extra,
    )


def test_character_card_fields_can_be_edited_without_losing_bindings(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-library-edit"
    project_id = _project(svc, owner)
    imported = _import(svc, owner, project_id, "Library Lead", (180, 40, 40), role="main", clothing="red coat", profile="Adventure leader")
    character_id = imported["character"]["id"]
    image_id = imported["character"]["image_asset_id"]
    svc.import_movie_audio(
        owner, project_id, data=_wav(), filename="lead.wav", name="Library Lead", kind="voice", authorized=True
    )
    svc.import_movie_manifest(
        owner,
        project_id,
        data=json.dumps({"name": "Library Lead", "parts": []}).encode(),
        filename="lead.json",
        kind="rig",
        name="Library Lead",
    )
    before = dict(svc.movie_studio_state(owner, project_id)["package"]["characters"][0])
    updated = svc.update_movie_character(
        owner,
        project_id,
        character_id,
        name="Library Captain",
        role="supporting",
        clothing="blue coat",
        profile="Problem solver",
    )
    character = updated["character"]
    assert character["name"] == "Library Captain"
    assert character["role"] == "supporting"
    assert character["clothing"] == "blue coat"
    assert character["profile"] == "Problem solver"
    assert character["image_asset_id"] == image_id
    assert character["voice_id"] == before["voice_id"]
    assert character["rig_id"] == before["rig_id"]
    voices = updated["package"]["voices"]
    rigs = updated["package"]["rigs"]
    assert voices[0]["name"] == "Library Captain"
    assert rigs[0]["name"] == "Library Captain"


def test_replacing_reference_image_keeps_assignments_rig_and_voice(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-library-replace"
    project_id = _project(svc, owner)
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"scenes": [{"heading": "Gate", "characters": ["Library Lead"], "duration_seconds": 2}]}).encode(),
        filename="board.json",
    )
    imported = _import(svc, owner, project_id, "Library Lead", (20, 80, 140), role="main", clothing="travel cloak")
    character_id = imported["character"]["id"]
    svc.import_movie_audio(owner, project_id, data=_wav(), filename="lead.wav", name="Library Lead", kind="voice", authorized=True)
    svc.import_movie_manifest(
        owner, project_id, data=json.dumps({"name": "Library Lead"}).encode(), filename="rig.json", kind="rig", name="Library Lead"
    )
    assigned = svc.assign_movie_studio(
        owner, project_id, scenes=[{"index": 1, "character_ids": [character_id], "speaker_id": character_id}]
    )
    before = dict(assigned["package"]["characters"][0])
    replaced = svc.replace_movie_character_image(
        owner, project_id, character_id, data=_png((10, 160, 40)), filename="replacement.png", authorized=True
    )
    character = replaced["character"]
    assert character["id"] == character_id
    assert character["image_asset_id"] != before["image_asset_id"]
    assert character["image_url"].startswith(PRIVATE_MOVIE_PREFIX + "/")
    assert character["image_url"] != before["image_url"]
    assert character["voice_id"] == before["voice_id"]
    assert character["rig_id"] == before["rig_id"]
    assert character["clothing"] == "travel cloak"
    assert replaced["package"]["scenes"][0]["character_ids"] == [character_id]
    path, mime, _ = svc.open_asset_file(owner, project_id, character["image_asset_id"])
    assert mime == "image/png" and path.is_file()
    try:
        svc.open_asset_file("different-owner", project_id, character["image_asset_id"])
    except CreativeStudioError as err:
        assert err.http_status == 404
    else:
        raise AssertionError("Replacement image escaped owner scope")


def test_remove_requires_confirmation_and_scene_usage_then_restores(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-library-remove"
    project_id = _project(svc, owner, "Magical Forest Adventure — owner acceptance")
    other_id = _project(svc, owner, "Other project")
    ids = {}
    for name, color in (
        ("Mahyen", (180, 30, 30)),
        ("Issa", (30, 60, 180)),
        ("Yeawon", (200, 80, 140)),
        ("Privacy fixture", (20, 20, 20)),
    ):
        ids[name] = _import(svc, owner, project_id, name, color)["character"]["id"]
    other = _import(svc, owner, other_id, "Privacy fixture", (90, 90, 90))
    svc.import_movie_storyboard(
        owner,
        project_id,
        data=json.dumps({"scenes": [{"heading": "Forest", "characters": ["Mahyen", "Issa", "Yeawon", "Privacy fixture"], "duration_seconds": 2}]}).encode(),
        filename="forest.json",
    )
    svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[{"index": 1, "character_ids": list(ids.values()), "speaker_id": ids["Mahyen"]}],
    )
    fixture_id = ids["Privacy fixture"]
    usage = svc.movie_character_usage(owner, project_id, fixture_id)
    assert usage["in_use"] is True
    assert usage["scenes"][0]["index"] == 1
    try:
        svc.remove_movie_character(owner, project_id, fixture_id, confirm=False, acknowledge_scene_usage=True)
    except CreativeStudioError as err:
        assert err.code == "CONFIRMATION_REQUIRED"
    else:
        raise AssertionError("Removal proceeded without confirmation")
    try:
        svc.remove_movie_character(owner, project_id, fixture_id, confirm=True, acknowledge_scene_usage=False)
    except CreativeStudioError as err:
        assert err.code == "CHARACTER_IN_USE"
    else:
        raise AssertionError("Assigned character was removed without a scene-usage check")
    removed = svc.remove_movie_character(owner, project_id, fixture_id, confirm=True, acknowledge_scene_usage=True)
    names = [row["name"] for row in removed["package"]["characters"]]
    assert names == ["Mahyen", "Issa", "Yeawon"]
    assert [row["name"] for row in removed["package"]["removed_characters"]] == ["Privacy fixture"]
    assert fixture_id not in removed["package"]["scenes"][0]["character_ids"]
    assert set(removed["package"]["scenes"][0]["character_ids"]) == {ids["Mahyen"], ids["Issa"], ids["Yeawon"]}
    other_names = [row["name"] for row in svc.movie_studio_state(owner, other_id)["package"]["characters"]]
    assert other_names == ["Privacy fixture"]
    assert other["character"]["id"]
    restored = svc.restore_movie_character(owner, project_id, fixture_id)
    assert [row["name"] for row in restored["package"]["characters"]] == ["Mahyen", "Issa", "Yeawon", "Privacy fixture"]
    assert fixture_id in restored["package"]["scenes"][0]["character_ids"]
    assert restored["package"]["removed_characters"] == []


def test_character_library_routes_stay_owner_only(tmp_path, monkeypatch):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from importlib import import_module

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = _service()
    owner = "owner-library-http"
    project_id = _project(svc, owner)
    character_id = _import(svc, owner, project_id, "Library Lead", (40, 40, 40))["character"]["id"]
    studio_router = import_module("app.core.nova.creative_studio.router")

    def fixture_identity(request: Request):
        who = request.headers.get("X-Library-Test-User")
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
    monkeypatch.setattr(studio_router, "_owner_emails", lambda: {owner + "@fixture.invalid", "other-owner@fixture.invalid"})
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    base = f"/api/nova/creative/projects/{project_id}/movie-studio/characters/{character_id}"
    with TestClient(app) as client:
        assert client.get(base + "/usage").status_code == 401
        assert client.post(base, json={"name": "Nope", "role": "main", "clothing": "", "profile": ""}, headers={"X-Library-Test-User": "other-owner"}).status_code == 404
        saved = client.post(
            base,
            json={"name": "Library Lead", "role": "main", "clothing": "cloak", "profile": "Owner profile"},
            headers={"X-Library-Test-User": owner},
        )
        assert saved.status_code == 200
        assert saved.json()["character"]["profile"] == "Owner profile"
        blocked = client.post(base + "/remove", json={"confirm": False, "acknowledge_scene_usage": False}, headers={"X-Library-Test-User": owner})
        assert blocked.status_code == 422


def _cast(tmp_path, monkeypatch, scenes, script=None, names=("A", "B", "C")):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc, owner = _service(), "owner-library-review"
    project_id = _project(svc, owner)
    ids = {n: _import(svc, owner, project_id, n, (40 * i + 20, 60, 90))["character"]["id"] for i, n in enumerate(names)}
    _board(svc, owner, project_id, scenes)
    if script:
        svc.import_movie_script(
            owner, project_id, data=json.dumps({"dialogue": script}).encode(), filename="script.json"
        )
    return svc, owner, project_id, ids


def _board(svc, owner, project_id, scenes):
    svc.import_movie_storyboard(
        owner, project_id, data=json.dumps({"scenes": scenes}).encode(), filename="board.json"
    )


def _package(svc, owner, project_id):
    return svc.movie_studio_state(owner, project_id)["package"]


def _remove(svc, owner, project_id, character_id):
    return svc.remove_movie_character(owner, project_id, character_id, confirm=True, acknowledge_scene_usage=True)


SCENE = {"heading": "Gate", "characters": ["A", "B", "C"], "duration_seconds": 2}


def test_rename_and_removal_leave_lines_assigned_to_someone_else(tmp_path, monkeypatch):
    script = [{"character": "A", "line": line, "scene": 1} for line in ("Mine.", "Given to B.", "Cleared.")]
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [SCENE], script)
    rows = _package(svc, owner, project_id)["dialogue"]
    wanted = [ids["A"], ids["B"], ""]
    svc.assign_movie_studio(
        owner, project_id, dialogue=[{**row, "character_id": value} for row, value in zip(rows, wanted)]
    )
    svc.update_movie_character(owner, project_id, ids["A"], name="Ada", role="main", clothing="", profile="")
    rows = _package(svc, owner, project_id)["dialogue"]
    assert [row["character_id"] for row in rows] == wanted
    assert [row["character"] for row in rows] == ["Ada", "A", "A"]

    svc.update_movie_character(owner, project_id, ids["A"], name="A", role="main", clothing="", profile="")
    assert [row["line"] for row in svc.movie_character_usage(owner, project_id, ids["A"])["dialogue"]] == ["Mine."]
    _remove(svc, owner, project_id, ids["A"])
    assert [row["character_id"] for row in _package(svc, owner, project_id)["dialogue"]] == ["", ids["B"], ""]
    svc.restore_movie_character(owner, project_id, ids["A"])
    assert [row["character_id"] for row in _package(svc, owner, project_id)["dialogue"]] == wanted


def test_restore_handles_repeated_lines_even_after_a_save(tmp_path, monkeypatch):
    script = [{"character": name, "line": "Go!", "scene": 1} for name in ("B", "A", "A")]
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [SCENE], script)
    before = [row["character_id"] for row in _package(svc, owner, project_id)["dialogue"]]
    assert before == [ids["B"], ids["A"], ids["A"]]
    _remove(svc, owner, project_id, ids["A"])
    rows = _package(svc, owner, project_id)["dialogue"]
    assert [row["character_id"] for row in rows] == [ids["B"], "", ""]
    # The page posts only these fields; the last line is handed to C meanwhile.
    posted = [{key: row[key] for key in ("character", "line", "scene", "character_id")} for row in rows]
    posted[2]["character_id"] = ids["C"]
    svc.assign_movie_studio(owner, project_id, dialogue=posted)
    svc.restore_movie_character(owner, project_id, ids["A"])
    after = [row["character_id"] for row in _package(svc, owner, project_id)["dialogue"]]
    assert after == [ids["B"], ids["A"], ids["C"]]


def test_removal_leaves_the_speaker_open_and_restore_returns_it(tmp_path, monkeypatch):
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [{**SCENE, "character": "A", "dialogue": "Hello."}])
    svc.import_movie_audio(owner, project_id, data=_wav(), filename="a.wav", name="A", kind="voice", authorized=True)
    before = _package(svc, owner, project_id)["scenes"][0]
    assert before["speaker_id"] == ids["A"] and before["voice_id"]
    _remove(svc, owner, project_id, ids["A"])
    svc.save_movie_studio(owner, project_id)
    scene = _package(svc, owner, project_id)["scenes"][0]
    assert scene["character_ids"] == [ids["B"], ids["C"]]
    assert scene["speaker_id"] == "" and scene["voice_id"] == ""
    svc.restore_movie_character(owner, project_id, ids["A"])
    after = _package(svc, owner, project_id)["scenes"][0]
    assert {key: after.get(key) for key in before} == before
    assert "removed_cast" not in after and "locked_by_removal" not in after


def test_restore_keeps_later_scene_edits(tmp_path, monkeypatch):
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [{**SCENE, "characters": ["A", "B"]}])
    _remove(svc, owner, project_id, ids["A"])
    svc.assign_movie_studio(
        owner, project_id, scenes=[{"index": 1, "character_ids": [ids["B"], ids["C"]], "speaker_id": ids["C"]}]
    )
    svc.restore_movie_character(owner, project_id, ids["A"])
    scene = _package(svc, owner, project_id)["scenes"][0]
    assert scene["character_ids"] == [ids["A"], ids["B"], ids["C"]]
    assert scene["characters"] == ["A", "B", "C"]
    assert scene["speaker_id"] == ids["C"]
    assert scene["assignment_locked"] is True


def test_removals_restore_the_original_scene_in_any_order(tmp_path, monkeypatch):
    from itertools import permutations

    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [SCENE, SCENE, {**SCENE, "dialogue": "Hello."}])
    svc.import_movie_audio(owner, project_id, data=_wav(), filename="a.wav", name="A", kind="voice", authorized=True)
    voice_id = _package(svc, owner, project_id)["voices"][0]["id"]
    recast = [ids["B"], ids["A"], ids["C"]]
    # Scene 2 is led by B but still labelled A. Scene 3 also uses A's voice while B speaks.
    svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[
            {"index": 2, "character_ids": recast, "speaker_id": ids["C"]},
            {"index": 3, "character_ids": recast, "speaker_id": ids["B"], "voice_id": voice_id},
        ],
    )
    before = _package(svc, owner, project_id)["scenes"]
    assert [scene["character"] for scene in before] == ["A", "A", "A"]
    assert [scene["character_id"] for scene in before] == [ids["A"], ids["B"], ids["B"]]
    for count in (1, 2, 3):
        for removed in permutations("ABC", count):
            for restored in permutations(removed):
                for name in removed:
                    _remove(svc, owner, project_id, ids[name])
                for name in restored:
                    svc.restore_movie_character(owner, project_id, ids[name])
                    for scene in _package(svc, owner, project_id)["scenes"]:
                        assert scene["character_id"] in scene["character_ids"]
                        assert scene["character"] in scene["characters"]
                after = _package(svc, owner, project_id)["scenes"]
                changed = [
                    (new["index"], key, old.get(key), new.get(key))
                    for old, new in zip(before, after)
                    for key in {*old, *new}
                    if old.get(key) != new.get(key)
                ]
                assert changed == [], (removed, restored)


def test_restore_does_not_return_a_voice_after_a_new_speaker_was_chosen(tmp_path, monkeypatch):
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [{**SCENE, "character": "A", "dialogue": "Hello."}])
    svc.import_movie_audio(owner, project_id, data=_wav(), filename="a.wav", name="A", kind="voice", authorized=True)
    _remove(svc, owner, project_id, ids["A"])
    svc.assign_movie_studio(
        owner,
        project_id,
        scenes=[{"index": 1, "character_ids": [ids["B"], ids["C"]], "speaker_id": ids["C"], "voice_id": ""}],
    )
    svc.restore_movie_character(owner, project_id, ids["A"])
    scene = _package(svc, owner, project_id)["scenes"][0]
    assert scene["speaker_id"] == ids["C"] and scene["voice_id"] == ""


def test_restore_does_not_replay_onto_a_reimported_storyboard(tmp_path, monkeypatch):
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [SCENE])
    _remove(svc, owner, project_id, ids["A"])
    _board(svc, owner, project_id, [{**SCENE, "characters": ["C"]}, {**SCENE, "characters": ["A", "B"]}])
    svc.restore_movie_character(owner, project_id, ids["A"])
    scenes = _package(svc, owner, project_id)["scenes"]
    assert [scene["character_ids"] for scene in scenes] == [[ids["C"]], [ids["B"], ids["A"]]]


def test_rejected_reimport_writes_no_file_or_asset(tmp_path, monkeypatch):
    svc, owner, project_id, ids = _cast(tmp_path / "media", monkeypatch, [SCENE])
    _remove(svc, owner, project_id, ids["A"])

    def stored():
        return sorted(tmp_path.rglob("imp_*")), len(svc.store.list_assets(project_id, owner))

    before = stored()
    try:
        _import(svc, owner, project_id, "A", (1, 2, 3))
    except CreativeStudioError as err:
        assert err.code == "CHARACTER_REMOVED"
    else:
        raise AssertionError("A removed name was reimported")
    assert before[0] and stored() == before


def test_rename_keeps_line_recordings_and_a_restore_recovers_them(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.movie_dialogue import binding_matches

    script = [{"character": name, "line": f"Line {name}.", "scene": 1} for name in ("A", "B")]
    svc, owner, project_id, ids = _cast(tmp_path, monkeypatch, [SCENE], script)
    for number, name in enumerate(("A", "B"), 1):
        svc.import_movie_audio(
            owner, project_id, data=_wav(), filename="v.wav", name=name, kind="voice", authorized=True,
            dialogue_line=number, duration_seconds=1,
        )

    def recorded():
        package = _package(svc, owner, project_id)
        return [
            [voice["name"] for voice in package["voices"] if binding_matches(row, voice["line_binding"], number)]
            for number, row in enumerate(package["dialogue"], 1)
        ]

    assert recorded() == [["A · line 1"], ["B · line 2"]]
    svc.update_movie_character(owner, project_id, ids["A"], name="Ada", role="main", clothing="", profile="")
    assert recorded() == [["Ada · line 1"], ["B · line 2"]]
    _remove(svc, owner, project_id, ids["A"])
    assert recorded() == [[], ["B · line 2"]]
    svc.restore_movie_character(owner, project_id, ids["A"])
    assert recorded() == [["Ada · line 1"], ["B · line 2"]]


def _wav() -> bytes:
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 800)
    return buffer.getvalue()
