"""Owner-only isolated rehearsal copies. Fictional mock projects only."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError
from app.core.nova.creative_studio.director_protect import ProtectedProjectError
from app.core.nova.creative_studio.director_rehearsal import (
    create_rehearsal_copy,
    rehearsal_folder,
    rehearsal_root,
    rollback_rehearsal_copy,
    verify_rehearsal_checksums,
)
from app.core.nova.creative_studio.store import reset_store_for_tests


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_store_for_tests()
    yield
    reset_store_for_tests()


def _harbor_session(director: CreativeDirector) -> dict:
    session = director.create_session(
        "owner-a",
        prompt="Harbor Lamp Co vertical video",
        category="social_media_video",
        mode="guided",
    )
    director.apply_action("owner-a", session["id"], "update_plan", {"title": "Harbor Lamp Co evening", "category": "social_media_video"})
    raw = director.store.get("owner-a", session["id"])
    assert raw is not None
    return raw


def test_rehearsal_copy_requires_authorization(monkeypatch):
    director = CreativeDirector()
    raw = _harbor_session(director)
    with pytest.raises(DirectorError) as exc:
        director.apply_action(
            "owner-a",
            raw["id"],
            "rehearsal_copy",
            {"authorize_owner_rehearsal": True, "confirm_fictional_only": True},
        )
    assert exc.value.code == "REHEARSAL_UNAUTHORIZED"


def test_rehearsal_copy_checksum_isolation_and_rollback(monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    director = CreativeDirector()
    raw = _harbor_session(director)
    source_id = raw["id"]
    source_title = raw["title"]
    presented = director.apply_action(
        "owner-a",
        source_id,
        "rehearsal_copy",
        {"authorize_owner_rehearsal": True, "confirm_fictional_only": True},
    )
    copied = presented["action_result"]
    assert copied["ok"] is True
    assert copied["source_session_id"] == source_id
    assert copied["rehearsal_id"] != source_id
    assert copied["family_media"] is False
    assert copied["immutable_original"] is True
    verified = verify_rehearsal_checksums("owner-a", copied["rehearsal_id"])
    assert verified["ok"] is True
    original = director.store.get("owner-a", source_id)
    assert original is not None
    assert original["id"] == source_id
    assert original["title"] == source_title
    folder = Path(copied["folder"])
    assert (folder / "original-locked.json").is_file()
    assert (folder / "rehearsal-session.json").is_file()
    copy_text = (folder / "rehearsal-session.json").read_text(encoding="utf-8")
    assert ".mp4" not in copy_text
    rolled = director.apply_action(
        "owner-a",
        source_id,
        "rehearsal_rollback",
        {"rehearsal_id": copied["rehearsal_id"]},
    )
    result = rolled["action_result"]
    assert result["rolled_back"] is True
    assert result["originals_untouched"] is True
    assert not folder.exists()
    still = director.store.get("owner-a", source_id)
    assert still is not None
    assert still["id"] == source_id
    assert still["title"] == source_title


def test_rehearsal_copy_refuses_protected_and_other_owner(monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    with pytest.raises(ProtectedProjectError):
        create_rehearsal_copy(
            {
                "id": "sess_forest",
                "owner_id": "owner-a",
                "title": "Magical Forest Adventure",
                "plan": {"title": "Magical Forest Adventure", "characters": []},
            },
            owner_id="owner-a",
            authorize_owner_rehearsal=True,
            confirm_fictional_only=True,
        )
    with pytest.raises(ProtectedProjectError):
        create_rehearsal_copy(
            {
                "id": "sess_letters",
                "owner_id": "owner-a",
                "title": "Kids Letters Come Alive",
                "plan": {"title": "Kids Letters Come Alive", "characters": []},
            },
            owner_id="owner-a",
            authorize_owner_rehearsal=True,
            confirm_fictional_only=True,
        )
    director = CreativeDirector()
    raw = _harbor_session(director)
    from app.core.nova.creative_studio.director_rehearsal import RehearsalError

    with pytest.raises(RehearsalError) as owner_err:
        create_rehearsal_copy(
            raw,
            owner_id="owner-b",
            authorize_owner_rehearsal=True,
            confirm_fictional_only=True,
        )
    assert owner_err.value.code == "REHEARSAL_OWNER_MISMATCH"
    with pytest.raises(RehearsalError) as missing:
        rollback_rehearsal_copy("owner-a", "rehearsal_missing")
    assert missing.value.code == "REHEARSAL_ID_INVALID"


def test_rehearsal_rollback_rejects_path_traversal(monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    from app.core.nova.creative_studio.director_rehearsal import RehearsalError

    for bad in ("..", "../secrets", "../../..", "/tmp", "rehearsal_../ab", "sess_abc123abcd"):
        with pytest.raises(RehearsalError) as exc:
            rollback_rehearsal_copy("owner-a", bad)
        assert exc.value.code == "REHEARSAL_ID_INVALID"
    with pytest.raises(RehearsalError) as owner_exc:
        rollback_rehearsal_copy("../etc", "rehearsal_deadbeefdead")
    assert owner_exc.value.code == "REHEARSAL_ID_INVALID"
    with pytest.raises(RehearsalError) as absent:
        rollback_rehearsal_copy("owner-a", "rehearsal_deadbeefdead")
    assert absent.value.code == "REHEARSAL_NOT_FOUND"


def test_rehearsal_rollback_requires_authorization():
    from app.core.nova.creative_studio.director_rehearsal import RehearsalError

    with pytest.raises(RehearsalError) as exc:
        rollback_rehearsal_copy("owner-a", "rehearsal_deadbeefdead")
    assert exc.value.code == "REHEARSAL_UNAUTHORIZED"


def test_rehearsal_folder_rejects_dot_owners_and_symlink_escape(tmp_path, monkeypatch):
    from app.core.nova.creative_studio.director_rehearsal import RehearsalError

    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    copy_id = "rehearsal_deadbeefdead"
    for bad in (".", "..", "../etc", "..hidden", "owner/../x"):
        with pytest.raises(RehearsalError) as exc:
            rehearsal_folder(bad, copy_id)
        assert exc.value.code == "REHEARSAL_ID_INVALID"
    root = rehearsal_root()
    outside = tmp_path / "outside-rehearsal"
    outside.mkdir()
    escape = root / "escape"
    escape.symlink_to(outside)
    with pytest.raises(RehearsalError) as link_exc:
        rehearsal_folder("escape", copy_id)
    assert link_exc.value.code == "REHEARSAL_PATH_REFUSED"
    assert list(outside.iterdir()) == []


def test_rehearsal_manifest_owner_association(tmp_path, monkeypatch):
    import json

    from app.core.nova.creative_studio.director_rehearsal import RehearsalError, load_rehearsal_manifest

    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    director = CreativeDirector()
    raw = _harbor_session(director)
    copied = create_rehearsal_copy(
        raw,
        owner_id="owner-a",
        authorize_owner_rehearsal=True,
        confirm_fictional_only=True,
    )
    folder = Path(copied["folder"])
    assert folder.is_relative_to(rehearsal_root().resolve())
    with pytest.raises(RehearsalError) as wrong:
        load_rehearsal_manifest("owner-b", copied["rehearsal_id"])
    assert wrong.value.code in {"REHEARSAL_ID_INVALID", "REHEARSAL_NOT_FOUND", "REHEARSAL_OWNER_MISMATCH"}
    manifest_path = folder / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["owner_id"] = "owner-b"
    manifest_path.chmod(0o644)
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RehearsalError) as mismatch:
        verify_rehearsal_checksums("owner-a", copied["rehearsal_id"])
    assert mismatch.value.code == "REHEARSAL_OWNER_MISMATCH"
    with pytest.raises(RehearsalError) as blocked:
        rollback_rehearsal_copy("owner-a", copied["rehearsal_id"])
    assert blocked.value.code == "REHEARSAL_OWNER_MISMATCH"
    assert folder.exists()
    payload["owner_id"] = "owner-a"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    rolled = rollback_rehearsal_copy("owner-a", copied["rehearsal_id"])
    assert rolled["rolled_back"] is True
    assert not folder.exists()


def test_rehearsal_rollback_incomplete_copy_without_manifest(tmp_path, monkeypatch):
    import json

    from app.core.nova.creative_studio.director_rehearsal import RehearsalError

    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    empty_id = "rehearsal_aaaaaaaaaaaa"
    empty = rehearsal_folder("owner-a", empty_id)
    empty.mkdir(parents=True)
    with pytest.raises(RehearsalError) as missing_manifest:
        verify_rehearsal_checksums("owner-a", empty_id)
    assert missing_manifest.value.code == "REHEARSAL_NOT_FOUND"
    rolled_empty = rollback_rehearsal_copy("owner-a", empty_id)
    assert rolled_empty["rolled_back"] is True
    assert not empty.exists()

    locked_id = "rehearsal_bbbbbbbbbbbb"
    locked = rehearsal_folder("owner-a", locked_id)
    locked.mkdir(parents=True)
    (locked / "original-locked.json").write_text(
        json.dumps({"id": "sess_harbor", "owner_id": "owner-a", "title": "Harbor Lamp Co evening"}),
        encoding="utf-8",
    )
    rolled_locked = rollback_rehearsal_copy("owner-a", locked_id)
    assert rolled_locked["rolled_back"] is True
    assert rolled_locked["source_session_id"] == "sess_harbor"
    assert not locked.exists()

    extra_id = "rehearsal_cccccccccccc"
    extra = rehearsal_folder("owner-a", extra_id)
    extra.mkdir(parents=True)
    (extra / "extra.bin").write_bytes(b"nope")
    with pytest.raises(RehearsalError) as refused:
        rollback_rehearsal_copy("owner-a", extra_id)
    assert refused.value.code == "REHEARSAL_PATH_REFUSED"
    assert extra.exists()

    mismatch_id = "rehearsal_dddddddddddd"
    mismatch = rehearsal_folder("owner-a", mismatch_id)
    mismatch.mkdir(parents=True)
    (mismatch / "original-locked.json").write_text(
        json.dumps({"id": "sess_other", "owner_id": "owner-b", "title": "Harbor Lamp Co evening"}),
        encoding="utf-8",
    )
    with pytest.raises(RehearsalError) as owner_err:
        rollback_rehearsal_copy("owner-a", mismatch_id)
    assert owner_err.value.code == "REHEARSAL_OWNER_MISMATCH"
    assert mismatch.exists()


def test_create_rehearsal_copy_cleans_failed_write(monkeypatch):
    from pathlib import Path

    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED", "true")
    director = CreativeDirector()
    raw = _harbor_session(director)
    real_write = Path.write_bytes

    def boom(self, data):
        if self.name == "original-locked.json":
            raise OSError("disk full")
        return real_write(self, data)

    monkeypatch.setattr(Path, "write_bytes", boom)
    with pytest.raises(OSError):
        create_rehearsal_copy(
            raw,
            owner_id="owner-a",
            authorize_owner_rehearsal=True,
            confirm_fictional_only=True,
        )
    owner_root = rehearsal_root() / "owner-a"
    assert not owner_root.exists() or list(owner_root.iterdir()) == []
