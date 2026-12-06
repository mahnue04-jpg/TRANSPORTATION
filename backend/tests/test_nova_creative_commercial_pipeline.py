"""Commercial pipeline, delivery access, synthetic fixture, and runbook tests."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.core.nova.creative_studio.commercial_pipeline import (
    evaluate_pipeline_stages,
    prepare_commercial_pipeline,
)
from app.core.nova.creative_studio.commercial_production_prepare import DEFAULT_MAX_ONE_SHOT_COST_USD
from app.core.nova.creative_studio.commercial_runbook import (
    build_costed_acceptance_package,
    build_owner_release_bundle,
    deployment_rollback_runbook,
)
from app.core.nova.creative_studio.delivery_access import (
    DeliveryAccessError,
    DeliveryAccessStore,
    claim_or_replay_job,
    reset_delivery_access_store_for_tests,
)
from app.core.nova.creative_studio.storage_integrity import verify_asset_integrity
from app.core.nova.creative_studio.synthetic_motion_fixture import (
    FIXTURE_KIND,
    SyntheticFixtureError,
    render_synthetic_motion_mp4,
)


def _scene():
    return SimpleNamespace(
        index=1,
        visual_prompt="Actors walk beside a canoe",
        description="",
        duration_seconds=5,
    )


def _image(path):
    return SimpleNamespace(
        id="img-1",
        kind="image",
        status="GENERATED",
        url=str(path),
        metadata={"scene_index": 1},
    )


def _adapter(checked="0.35"):
    def adapter(cap: Decimal):
        assert cap <= DEFAULT_MAX_ONE_SHOT_COST_USD
        return {
            "checked_cost_usd": checked,
            "currency": "USD",
            "network_contacted": False,
        }

    return adapter


def test_pipeline_stages_report_blockers_until_complete():
    empty = evaluate_pipeline_stages({})
    assert empty["complete"] is False
    assert "BRIEF_REQUIRED" in empty["blockers"]
    assert empty["provider_submission_authorized"] is False

    filled = evaluate_pipeline_stages({
        "brief": {"goal": "sell"},
        "script": "Hello from AMICOR",
        "storyboard": [{"beat": 1}],
        "scene_jobs": [{"status": "SUCCEEDED"}],
        "narration": {"engine": "nova-voice"},
        "captions_burned_in": True,
        "master_export_ready": True,
        "private_playback_authorized": True,
        "secure_download_authorized": True,
    })
    assert filled["complete"] is True
    assert filled["blockers"] == []
    assert filled["stripe_live"] is False


def test_pipeline_prepare_is_idempotent_and_never_spends(tmp_path):
    picture = tmp_path / "scene.png"
    picture.write_bytes(b"image-bytes")
    ledger = {}
    state = {
        "brief": {"ok": True},
        "script": "Narration",
        "scenes": [_scene()],
        "scene_jobs": [{"status": "SUCCEEDED"}],
        "narration": {"engine": "licensed"},
        "captions": "Caption",
        "master_export_ready": True,
    }
    first = prepare_commercial_pipeline(
        owner_id="owner-a",
        project_id="proj-1",
        project_state=state,
        scenes=[_scene()],
        assets=[_image(picture)],
        provider_status=SimpleNamespace(status="AVAILABLE"),
        budget_confirmed=True,
        media_resolver=lambda url: url,
        quote_adapter=_adapter(),
        job_ledger=ledger,
    )
    second = prepare_commercial_pipeline(
        owner_id="owner-a",
        project_id="proj-1",
        project_state=state,
        scenes=[_scene()],
        assets=[_image(picture)],
        provider_status=SimpleNamespace(status="AVAILABLE"),
        budget_confirmed=True,
        media_resolver=lambda url: url,
        quote_adapter=_adapter(),
        job_ledger=ledger,
    )
    assert first["mode"] == "COMMERCIAL_PIPELINE_PREPARE"
    assert first["prepare"]["status"] == "READY_FOR_OWNER_REVIEW"
    assert first["generation_submitted"] is False
    assert first["paid_execution_authorized"] is False
    assert first["idempotency"]["idempotent_replay"] is False
    assert second["idempotency"]["idempotent_replay"] is True
    assert second["fal_submission_authorized"] is False
    assert len(ledger) == 1


def test_delivery_grants_expire_revoke_and_block_cross_owner():
    reset_delivery_access_store_for_tests()
    store = DeliveryAccessStore()
    now = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
    grant = store.issue_grant(
        owner_id="owner-a",
        project_id="proj-1",
        asset_id="asset-1",
        purpose="protected_playback",
        ttl_seconds=120,
        sha256="a" * 64,
        now=now,
    )
    ok = store.authorize(
        owner_id="owner-a",
        project_id="proj-1",
        asset_id="asset-1",
        grant_id=grant["grant_id"],
        purpose="protected_playback",
        now=now + timedelta(seconds=30),
        sha256="a" * 64,
    )
    assert ok["authorized"] is True

    expired = store.authorize(
        owner_id="owner-a",
        project_id="proj-1",
        asset_id="asset-1",
        grant_id=grant["grant_id"],
        purpose="protected_playback",
        now=now + timedelta(seconds=121),
    )
    assert expired["authorized"] is False
    assert "GRANT_EXPIRED" in expired["blockers"]

    store.revoke_grant(owner_id="owner-a", grant_id=grant["grant_id"], now=now)
    revoked = store.authorize(
        owner_id="owner-a",
        project_id="proj-1",
        asset_id="asset-1",
        grant_id=grant["grant_id"],
        purpose="protected_playback",
        now=now + timedelta(seconds=10),
    )
    assert "GRANT_REVOKED" in revoked["blockers"]

    with pytest.raises(DeliveryAccessError) as exc:
        store.authorize(
            owner_id="owner-b",
            project_id="proj-1",
            asset_id="asset-1",
            grant_id=grant["grant_id"],
            purpose="protected_playback",
            now=now,
        )
    assert exc.value.code == "CROSS_OWNER_DENIED"

    isolation = store.assert_tenant_isolation(
        owner_id="owner-a",
        other_owner_id="owner-b",
        grant_id=grant["grant_id"],
    )
    assert isolation["isolated"] is True
    assert isolation["cross_owner_denied"] is True


def test_job_claim_replay_and_conflict():
    ledger = {}
    first = claim_or_replay_job(
        ledger,
        owner_id="o",
        project_id="p",
        job_kind="scene",
        idempotency_key="k1",
        payload={"n": 1},
    )
    replay = claim_or_replay_job(
        ledger,
        owner_id="o",
        project_id="p",
        job_kind="scene",
        idempotency_key="k1",
        payload={"n": 1},
    )
    conflict = claim_or_replay_job(
        ledger,
        owner_id="o",
        project_id="p",
        job_kind="scene",
        idempotency_key="k1",
        payload={"n": 2},
    )
    assert first["status"] == "CLAIMED"
    assert replay["idempotent_replay"] is True
    assert conflict["status"] == "CONFLICT"
    assert first["record"]["provider_submission_authorized"] is False


@pytest.mark.skipif(
    __import__("shutil").which("ffmpeg") is None or __import__("shutil").which("ffprobe") is None,
    reason="ffmpeg/ffprobe required",
)
def test_synthetic_motion_fixture_is_offline_and_labeled(tmp_path):
    out = tmp_path / "synthetic.mp4"
    result = render_synthetic_motion_mp4(out, seconds=5.0)
    assert result["status"] == "SYNTHETIC_FIXTURE_READY"
    assert Path(result["path"]).is_file()
    meta = result["metadata"]
    assert meta["fixture_kind"] == FIXTURE_KIND
    assert meta["paid_provider_render"] is False
    assert meta["provider_charge_incurred"] is False
    assert meta["real_motion"] is True
    assert meta["lip_sync"] is False
    assert meta["publish_ready"] is False
    assert meta["quality_state"] == "PREVIEW_ONLY"
    assert Path(result["caption_path"]).is_file()
    assert len(meta["sha256"]) == 64


def test_synthetic_fixture_rejects_bad_duration(tmp_path):
    with pytest.raises(SyntheticFixtureError):
        render_synthetic_motion_mp4(tmp_path / "bad.mp4", seconds=30)


def test_costed_acceptance_and_runbook_never_authorize_spend():
    blocked = build_costed_acceptance_package()
    assert blocked["paid_execution_authorized"] is False
    assert blocked["generation_submitted"] is False
    assert "Approve one five-second" in blocked["approval_phrase_required"]

    ready = build_costed_acceptance_package(quote_adapter=_adapter())
    assert ready["status"] == "PREPARED_AWAITING_OWNER_APPROVAL"
    assert ready["cost_quote"]["verified"] is True
    assert ready["cost_quote"]["checked_cost_usd"] == "0.35"
    assert ready["synthetic_fixture"]["may_substitute_for_paid_acceptance"] is False

    runbook = deployment_rollback_runbook()
    assert runbook["production_deploy_authorized"] is False
    assert "production merge without explicit owner authorization" in runbook["forbidden"]

    bundle = build_owner_release_bundle(quote_adapter=_adapter())
    assert bundle["stripe_live"] is False
    assert bundle["nci_summary"]["paid_execution_authorized"] is False
    assert bundle["acceptance"]["status"] == "PREPARED_AWAITING_OWNER_APPROVAL"


def test_pipeline_acceptance_storage_still_blocks_without_private_bucket(tmp_path):
    picture = tmp_path / "scene.png"
    picture.write_bytes(b"image-bytes")
    with patch("app.core.nova.creative_studio.private_object_storage.enabled", return_value=False):
        package = prepare_commercial_pipeline(
            owner_id="owner-a",
            project_id="proj-1",
            project_state={"brief": True, "script": "x", "scenes": [_scene()]},
            scenes=[_scene()],
            assets=[_image(picture)],
            provider_status=SimpleNamespace(status="AVAILABLE"),
            budget_confirmed=True,
            media_resolver=lambda url: url,
            quote_adapter=_adapter(),
        )
    assert "PRIVATE_STORAGE_DISABLED" in package["acceptance"]["blockers"]
    assert package["paid_execution_authorized"] is False


def test_storage_integrity_detects_mismatch_and_match(tmp_path):
    blob = tmp_path / "asset.bin"
    blob.write_bytes(b"integrity-bytes")
    digest = __import__("hashlib").sha256(b"integrity-bytes").hexdigest()
    ok = verify_asset_integrity(
        local_path=blob,
        expected_sha256=digest,
        metadata={"sha256": digest},
    )
    assert ok["ok"] is True
    assert ok["publish_ready"] is False
    bad = verify_asset_integrity(
        local_path=blob,
        expected_sha256="b" * 64,
        metadata={"sha256": digest},
    )
    assert bad["ok"] is False
    assert "CHECKSUM_MISMATCH" in bad["blockers"]
