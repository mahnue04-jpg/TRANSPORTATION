"""Project duplicate, soft-delete, restore, and deleted-list filtering."""

from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


def _svc() -> CreativeStudioService:
    return CreativeStudioService(CreativeStudioStore())


def _create(svc: CreativeStudioService, owner: str, title: str = "Acceptance Source") -> str:
    created = svc.create_project(
        owner,
        {
            "title": title,
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
            "audience": "owners",
            "tone": "confident",
            "objective": "sell",
        },
    )
    return created["id"]


def test_duplicate_soft_delete_restore_and_list_filter():
    svc = _svc()
    owner = "lifecycle-owner"
    project_id = _create(svc, owner)

    dup = svc.duplicate_project(owner, project_id)
    assert dup["status"] == "DUPLICATED"
    copy = dup["project"]
    assert copy["id"] != project_id
    assert copy["title"].endswith("(copy)")
    assert copy["metadata"].get("duplicated_from") == project_id

    listed = svc.list_projects(owner)
    assert any(row["id"] == project_id for row in listed)
    assert any(row["id"] == copy["id"] for row in listed)

    deleted = svc.soft_delete_project(owner, project_id)
    assert deleted["status"] == "DELETED"
    assert deleted["project"]["status"] == "deleted"

    active = svc.list_projects(owner, include_deleted=False)
    assert all(row["id"] != project_id for row in active)
    with_deleted = svc.list_projects(owner, include_deleted=True)
    assert any(row["id"] == project_id for row in with_deleted)

    try:
        svc.get_project(owner, project_id)
        assert False, "expected get_project on deleted to fail closed"
    except CreativeStudioError as exc:
        assert exc.http_status == 410
        assert exc.code == "PROJECT_DELETED"

    try:
        svc.duplicate_project(owner, project_id)
        assert False, "expected duplicate of deleted project to fail"
    except CreativeStudioError as exc:
        assert exc.http_status == 410

    again = svc.soft_delete_project(owner, project_id)
    assert again["status"] == "ALREADY_DELETED"

    restored = svc.restore_project(owner, project_id)
    assert restored["status"] == "RESTORED"
    assert restored["project"]["status"] != "deleted"
    assert restored["project"]["metadata"].get("deleted") is not True

    detail = svc.get_project(owner, project_id)
    assert detail["project"]["id"] == project_id
    active2 = svc.list_projects(owner, include_deleted=False)
    assert any(row["id"] == project_id for row in active2)


def test_cross_owner_cannot_delete_or_restore():
    svc = _svc()
    project_id = _create(svc, "owner-a", title="Private")
    try:
        svc.soft_delete_project("owner-b", project_id)
        assert False, "cross-owner delete must fail"
    except CreativeStudioError as exc:
        assert exc.http_status == 404
    try:
        svc.restore_project("owner-b", project_id)
        assert False, "cross-owner restore must fail"
    except CreativeStudioError as exc:
        assert exc.http_status == 404
