"""General studio production: two presenters, isolation, cache, and honest failures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from commercial.independent_worker.controller import Controller, make_handler
from commercial.independent_worker.store import JobStore
from commercial.independent_worker.worker import process_once
from commercial.production.engine import ProductionError
from commercial.production.registry import RegistryError, load_asset, write_asset
from commercial.production.studio_job import render_studio_job, studio_job_blockers, validate_studio_job
from commercial.studio_jobs.job_spec import JobSpecError, validate_job_spec
from http.server import ThreadingHTTPServer
import threading
import urllib.error
import urllib.request


def _png(path: Path, color: tuple[int, int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (96, 140), color).save(path)
    return path


def _register(tmp_path: Path, tenant: str, kind: str, asset_id: str, color: tuple[int, int, int, int], rights: str = "test-fixture") -> None:
    media = _png(tmp_path / f"{tenant}-{asset_id}.png", color)
    if kind == "voice":
        media = tmp_path / f"{tenant}-{asset_id}.json"
        media.write_text('{"engine":"test-tone"}\n', encoding="utf-8")
    write_asset(
        {
            "tenant_id": tenant,
            "kind": kind,
            "id": asset_id,
            "rights": rights,
            "owner_approval": True,
            "source": "local-test-fixture",
            "license": "test-only",
        },
        media,
    )


def _job(tenant: str, presenter: str, script: str, product: str) -> dict:
    return {
        "tenant_id": tenant,
        "project_id": f"project-{presenter}",
        "duration_seconds": 2,
        "presenter_id": presenter,
        "voice_id": "voice-tone",
        "environment_id": "office-day",
        "product_ids": [product],
        "script": script,
        "pronunciations": {"AMICOR": "AH mih kor"},
        "fps": 6,
        "size": [240, 426],
    }


def _seed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AMICOR_STUDIO_REGISTRY", str(tmp_path / "registry"))
    monkeypatch.setenv("AMICOR_STUDIO_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("AMICOR_STUDIO_JOBS", str(tmp_path / "jobs"))
    _register(tmp_path, "tenant-a", "presenter", "presenter-red", (220, 30, 30, 255))
    _register(tmp_path, "tenant-a", "presenter", "presenter-blue", (30, 40, 220, 255))
    _register(tmp_path, "tenant-a", "voice", "voice-tone", (0, 0, 0, 255))
    _register(tmp_path, "tenant-a", "environment", "office-day", (230, 236, 240, 255))
    _register(tmp_path, "tenant-a", "product", "ledger-card", (20, 90, 70, 255))
    _register(tmp_path, "tenant-a", "product", "growth-card", (90, 40, 20, 255))
    _register(tmp_path, "tenant-a", "environment", "office-night", (20, 24, 40, 255))


def test_two_presenters_render_distinct_customer_jobs(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    first = render_studio_job(_job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card"), tmp_path / "job-red")
    second_payload = _job("tenant-a", "presenter-blue", "Growth Agent plans marketing.", "growth-card")
    second_payload["environment_id"] = "office-night"
    second = render_studio_job(second_payload, tmp_path / "job-blue")
    assert second["environment_id"] == "office-night"
    assert first["crystal_footage_used"] is False
    assert second["crystal_footage_used"] is False
    assert first["presenter_id"] != second["presenter_id"]
    assert first["sha256"] != second["sha256"]
    assert first["validation"]["video_codec"] == "h264"
    assert "crystal" not in first["commercial"]
    assert first["lines"][0]["spoken"].startswith("Meet AH mih kor")
    warm = render_studio_job(_job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card"), tmp_path / "job-red-warm")
    assert warm["cache_hit"] is True
    assert warm["sha256"] == first["sha256"]
    assert warm["validation"]["video_codec"] == "h264"
    jpeg = tmp_path / "tenant-a-presenter-jpeg.jpg"
    Image.new("RGB", (96, 140), (20, 160, 40)).save(jpeg)
    write_asset(
        {
            "tenant_id": "tenant-a",
            "kind": "presenter",
            "id": "presenter-jpeg",
            "rights": "test-fixture",
            "owner_approval": True,
            "source": "local-test-fixture",
            "license": "test-only",
        },
        jpeg,
    )
    jpeg_job = render_studio_job(_job("tenant-a", "presenter-jpeg", "Meet AMICOR.", "ledger-card"), tmp_path / "job-jpeg")
    assert jpeg_job["validation"]["audio_codec"] == "aac"


def test_duration_and_crystal_leakage_fail_closed(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    for duration in (15, 30, 60):
        payload = _job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card")
        payload["duration_seconds"] = duration
        spec = validate_studio_job(payload)
        assert spec["duration_seconds"] == duration
    nine = _job("tenant-a", "presenter-red", "\n".join(f"Line {index}." for index in range(1, 10)), "ledger-card")
    nine["duration_seconds"] = 60
    assert len(validate_studio_job(nine)["lines"]) == 9
    bad = _job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card")
    bad["duration_seconds"] = 45
    try:
        validate_studio_job(bad)
        raise AssertionError("45-second job was accepted")
    except ProductionError as exc:
        assert "15, 30, or 60" in str(exc)
    crystal = _job("tenant-a", "crystal", "Meet AMICOR.", "ledger-card")
    blockers = studio_job_blockers(crystal)
    assert blockers
    assert any("Crystal" in item or "not registered" in item for item in blockers)


def test_uncleared_asset_and_other_tenant_are_rejected(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    _register(tmp_path, "tenant-a", "presenter", "presenter-uncleared", (10, 10, 10, 255), rights="unknown")
    payload = _job("tenant-a", "presenter-uncleared", "Meet AMICOR.", "ledger-card")
    payload["duration_seconds"] = 15
    blockers = studio_job_blockers(payload)
    assert any("rights are not cleared" in item for item in blockers)
    try:
        load_asset("tenant-b", "presenter", "presenter-red")
        raise AssertionError("tenant-b loaded tenant-a presenter")
    except RegistryError:
        pass


def test_voice_config_changes_the_cache_key_and_wrong_piper_is_rejected(tmp_path, monkeypatch):
    from commercial.production import studio_job

    _seed(tmp_path, monkeypatch)
    model = tmp_path / "voice-model.onnx"
    model.write_bytes(b"onnx-bytes")
    config = tmp_path / "voice-model.onnx.json"
    config.write_text('{"audio":{"sample_rate":22050}}\n', encoding="utf-8")
    write_asset(
        {
            "tenant_id": "tenant-a",
            "kind": "voice",
            "id": "voice-model",
            "rights": "test-fixture",
            "owner_approval": True,
            "source": "local-test-fixture",
            "license": "test-only",
        },
        model,
    )
    payload = _job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card")
    payload["voice_id"] = "voice-model"
    first = validate_studio_job(payload)
    first_key = studio_job._cache_key(first)
    registered_config = Path(first["records"]["voice"]["path"]).with_suffix(".onnx.json")
    registered_config.write_text('{"audio":{"sample_rate":16000}}\n', encoding="utf-8")
    try:
        validate_studio_job(payload)
        raise AssertionError("changed voice config was accepted without re-registration")
    except Exception as exc:
        assert "config hash" in str(exc)
    config.write_text('{"audio":{"sample_rate":16000}}\n', encoding="utf-8")
    write_asset(
        {
            "tenant_id": "tenant-a",
            "kind": "voice",
            "id": "voice-model",
            "rights": "test-fixture",
            "owner_approval": True,
            "source": "local-test-fixture",
            "license": "test-only",
        },
        model,
    )
    second = validate_studio_job(payload)
    assert studio_job._cache_key(second) != first_key
    monkeypatch.setattr("commercial.production.narration.piper_command", lambda: ["piper"])
    monkeypatch.setattr("commercial.production.narration.piper_version", lambda: "piper 1.8.0")
    try:
        studio_job._synthesize_registered_voice(second, "Meet AMICOR.", tmp_path / "out.wav")
        raise AssertionError("registered voice synthesized with the wrong Piper version")
    except ProductionError as exc:
        assert "1.9.2" in str(exc)
    config.unlink()
    write_asset(
        {
            "tenant_id": "tenant-a",
            "kind": "voice",
            "id": "voice-model",
            "rights": "test-fixture",
            "owner_approval": True,
            "source": "local-test-fixture",
            "license": "test-only",
        },
        model,
    )
    assert not registered_config.is_file()
    try:
        validate_studio_job(payload)
        raise AssertionError("voice without a registered config was accepted")
    except Exception as exc:
        assert "config is missing" in str(exc)


def test_abandoned_worker_job_does_not_block_the_next_dispatch(tmp_path, monkeypatch):
    from commercial.independent_worker.customer_dispatch import execute_studio_production
    from commercial.independent_worker.store import JobStore
    from commercial.production.registry import jobs_root

    _seed(tmp_path, monkeypatch)
    stale_root = jobs_root() / "worker"
    stale = JobStore(stale_root)
    stale.create(
        tenant_id="tenant-b",
        kind="studio_production",
        payload=_job("tenant-b", "presenter-red", "Meet AMICOR.", "ledger-card"),
        idempotency_key="abandoned",
    )
    produced = execute_studio_production(
        _job("tenant-a", "presenter-blue", "Meet AMICOR.", "ledger-card"),
        tenant_id="tenant-a",
        idempotency_key="fresh-dispatch",
    )
    assert produced["execution"] == "independent_worker"
    assert produced["presenter_id"] == "presenter-blue"
    leftover = stale.find_idempotent("tenant-b", "abandoned")
    assert leftover is not None and leftover["status"] == "queued"


def test_two_processes_can_dispatch_studio_jobs_together(tmp_path, monkeypatch):
    import multiprocessing

    _seed(tmp_path, monkeypatch)
    registry = str(tmp_path / "registry")
    cache = str(tmp_path / "cache")
    jobs = str(tmp_path / "jobs")

    def _run(presenter: str, key: str, queue) -> None:
        import os

        os.environ["AMICOR_STUDIO_REGISTRY"] = registry
        os.environ["AMICOR_STUDIO_CACHE"] = cache
        os.environ["AMICOR_STUDIO_JOBS"] = jobs
        from commercial.independent_worker.customer_dispatch import execute_studio_production

        produced = execute_studio_production(
            _job("tenant-a", presenter, "Meet AMICOR.", "ledger-card"),
            tenant_id="tenant-a",
            idempotency_key=key,
        )
        queue.put((produced["presenter_id"], produced["execution"], produced["sha256"]))

    queue = multiprocessing.Queue()
    workers = [
        multiprocessing.Process(target=_run, args=("presenter-red", "proc-red", queue)),
        multiprocessing.Process(target=_run, args=("presenter-blue", "proc-blue", queue)),
    ]
    for worker in workers:
        worker.start()
    results = [queue.get(timeout=60) for _ in workers]
    for worker in workers:
        worker.join(timeout=10)
        assert worker.exitcode == 0
    presenters = {item[0] for item in results}
    assert presenters == {"presenter-red", "presenter-blue"}
    assert all(item[1] == "independent_worker" for item in results)
    assert results[0][2] != results[1][2]


def test_corrupt_cache_is_rebuilt_and_same_job_can_render_concurrently(tmp_path, monkeypatch):
    import multiprocessing

    from commercial.production import studio_job
    from commercial.production.registry import cache_root

    _seed(tmp_path, monkeypatch)
    payload = _job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card")
    first = render_studio_job(payload, tmp_path / "seed-cache")
    cached = cache_root() / studio_job._cache_key(validate_studio_job(payload)) / "commercial.mp4"
    cached.write_bytes(b"partial-mp4")
    rebuilt = render_studio_job(payload, tmp_path / "rebuilt-cache")
    short = tmp_path / "short.mp4"
    import hashlib
    import subprocess

    subprocess.run(
        ["ffmpeg", "-y", "-i", str(cached), "-t", "0.6", "-c", "copy", str(short)],
        check=True,
        capture_output=True,
    )
    cached.write_bytes(short.read_bytes())
    cached.with_name("commercial.sha256").write_text(
        hashlib.sha256(short.read_bytes()).hexdigest() + "\n",
        encoding="utf-8",
    )
    duration_rebuilt = render_studio_job(payload, tmp_path / "duration-rebuilt")
    assert duration_rebuilt["cache_hit"] is False
    assert abs(duration_rebuilt["validation"]["duration_seconds"] - 2) <= 0.35
    assert rebuilt["cache_hit"] is False
    assert rebuilt["validation"]["video_codec"] == "h264"
    assert rebuilt["sha256"] != ""
    assert cached.read_bytes() != b"partial-mp4"
    assert first["presenter_id"] == rebuilt["presenter_id"]

    registry = str(tmp_path / "registry")
    cache = str(tmp_path / "cache")
    jobs = str(tmp_path / "jobs")

    def _run(key: str, queue) -> None:
        import os

        os.environ["AMICOR_STUDIO_REGISTRY"] = registry
        os.environ["AMICOR_STUDIO_CACHE"] = cache
        os.environ["AMICOR_STUDIO_JOBS"] = jobs
        from commercial.independent_worker.customer_dispatch import execute_studio_production

        produced = execute_studio_production(payload, tenant_id="tenant-a", idempotency_key=key)
        queue.put((produced["execution"], produced["validation"]["video_codec"], produced["sha256"]))

    queue = multiprocessing.Queue()
    workers = [
        multiprocessing.Process(target=_run, args=("same-a", queue)),
        multiprocessing.Process(target=_run, args=("same-b", queue)),
    ]
    for worker in workers:
        worker.start()
    results = [queue.get(timeout=60) for _ in workers]
    for worker in workers:
        worker.join(timeout=10)
        assert worker.exitcode == 0
    assert all(item[0] == "independent_worker" and item[1] == "h264" for item in results)
    assert cached.is_file() and cached.stat().st_size > 1000


def test_customer_still_presenter_fails_closed_and_plans_scenes(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    payload = _job("tenant-a", "presenter-red", "Meet AMICOR.", "ledger-card")
    payload["duration_seconds"] = 15
    preview = validate_studio_job(payload)
    assert [scene["index"] for scene in preview["scenes"]] == [1]
    assert preview["scenes"][0]["end"] == 15
    for kind, asset_id in (
        ("presenter", "presenter-red"),
        ("voice", "voice-tone"),
        ("environment", "office-day"),
        ("product", "ledger-card"),
    ):
        record_path = tmp_path / "registry" / "tenant-a" / kind / asset_id / "asset.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["rights"] = "commercial-cleared"
        record["license"] = "owner-cleared-test"
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    blockers = studio_job_blockers(payload)
    assert any("still presenter cannot provide realistic motion" in item for item in blockers)
    assert any("lip sync" in item for item in blockers)
    try:
        render_studio_job(payload, tmp_path / "blocked-still")
        raise AssertionError("still customer presenter was rendered as production")
    except ProductionError as exc:
        assert "still presenter" in str(exc)


def test_crystal_demo_still_rejects_other_presenters():
    try:
        validate_job_spec(
            {
                "job_kind": "existing_asset_commercial_30s",
                "character_id": "presenter-red",
                "lines": [{"name": "intro", "text": "Meet AMICOR."}],
            }
        )
        raise AssertionError("demo adapter accepted a non-Crystal presenter")
    except JobSpecError as exc:
        assert "Crystal" in str(exc)


def test_customer_worker_path_renders_without_cursor(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    store = JobStore(tmp_path / "worker-store")
    token = "studio-test-token"
    controller = Controller(store, token)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(controller))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        payload = _job("tenant-a", "presenter-blue", "VoiceLedger Pro Personal tracks mileage.", "ledger-card")
        body = json.dumps({"kind": "studio_production", "payload": payload}).encode()
        request = urllib.request.Request(base + "/jobs", data=body, method="POST")
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("X-Tenant-Id", "tenant-a")
        request.add_header("Idempotency-Key", "studio-1")
        request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(request, timeout=10) as response:
            created = json.loads(response.read().decode())
        mismatched = dict(payload)
        mismatched["tenant_id"] = "tenant-b"
        bad = json.dumps({"kind": "studio_production", "payload": mismatched}).encode()
        bad_request = urllib.request.Request(base + "/jobs", data=bad, method="POST")
        bad_request.add_header("Authorization", f"Bearer {token}")
        bad_request.add_header("X-Tenant-Id", "tenant-a")
        bad_request.add_header("Idempotency-Key", "studio-mismatch")
        bad_request.add_header("Content-Type", "application/json")
        try:
            urllib.request.urlopen(bad_request, timeout=10)
            raise AssertionError("mismatched tenant payload was accepted")
        except urllib.error.HTTPError as exc:
            assert exc.code == 409
        finished = process_once(base, token, store)
        assert finished["job"]["status"] == "complete"
        artifact = store.artifact_path(created["job"]["job_id"])
        assert artifact.is_file() and artifact.stat().st_size > 1000
        summary = json.loads((store.root / "studio" / created["job"]["job_id"] / "studio-summary.json").read_text())
        assert summary["presenter_id"] == "presenter-blue"
        assert summary["crystal_footage_used"] is False
        assert summary["public_release_approved"] is False
        cancel_body = json.dumps({"kind": "studio_production", "payload": payload}).encode()
        cancel_request = urllib.request.Request(base + "/jobs", data=cancel_body, method="POST")
        cancel_request.add_header("Authorization", f"Bearer {token}")
        cancel_request.add_header("X-Tenant-Id", "tenant-a")
        cancel_request.add_header("Idempotency-Key", "studio-cancel")
        cancel_request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(cancel_request, timeout=10) as response:
            queued = json.loads(response.read().decode())
        cancel = urllib.request.Request(base + f"/jobs/{queued['job']['job_id']}/cancel", data=b"{}", method="POST")
        cancel.add_header("Authorization", f"Bearer {token}")
        cancel.add_header("X-Tenant-Id", "tenant-a")
        cancel.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(cancel, timeout=10) as response:
            cancelled = json.loads(response.read().decode())
        assert cancelled["job"]["status"] == "cancelled"
        restarted = JobStore(tmp_path / "worker-store")
        assert restarted.get_for_tenant("tenant-a", queued["job"]["job_id"])["status"] == "cancelled"
        assert restarted.get_for_tenant("tenant-b", created["job"]["job_id"]) is None
    finally:
        server.shutdown()


def test_signed_in_studio_production_api_uses_registered_assets(tmp_path, monkeypatch):
    import importlib

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.creative_studio.router import router
    from app.core.nova.creative_studio.service import CreativeStudioService
    from app.core.nova.creative_studio.store import CreativeStudioStore
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    _seed(tmp_path, monkeypatch)
    for kind, asset_id, color in (
        ("presenter", "presenter-blue", (30, 40, 220, 255)),
        ("environment", "office-day", (230, 236, 240, 255)),
        ("product", "ledger-card", (20, 90, 70, 255)),
    ):
        _register(tmp_path, "org-a", kind, asset_id, color)
    _register(tmp_path, "org-a", "voice", "voice-tone", (0, 0, 0, 255))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path / "media"))
    service = CreativeStudioService(CreativeStudioStore())
    studio_router = importlib.import_module("app.core.nova.creative_studio.router")
    monkeypatch.setattr(studio_router, "get_service", lambda db=None: service)
    app = FastAPI()
    app.include_router(router)
    user = UserContext(user_id="owner-studio", email="owner-studio@example.invalid", role="staff", organization_id="org-a")
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: user
    app.dependency_overrides[get_db] = lambda: None
    client = TestClient(app)
    created = client.post(
        "/api/nova/creative/projects",
        json={"title": "Studio customer", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    assert created.status_code == 200, created.text
    project_id = created.json()["id"]
    service.generate_storyboard("owner-studio", project_id)
    rendered = client.post(
        f"/api/nova/creative/projects/{project_id}/assemble/studio-production",
        json={
            "duration_seconds": 30,
            "presenter_id": "presenter-blue",
            "voice_id": "voice-tone",
            "environment_id": "office-day",
            "product_ids": ["ledger-card"],
            "script": "Meet AMICOR.",
        },
    )
    assert rendered.status_code == 200, rendered.text
    body = rendered.json()
    assert body["render_mode"] == "studio_production"
    assert body["execution"] == "independent_worker"
    assert body["worker_job_id"]
    assert body["crystal_footage_used"] is False
    assert body["commercial_complete"] is False
    assert body["paid_provider_charges"] is False
    uploaded = client.post(
        "/api/nova/creative/studio-assets",
        data={
            "kind": "environment",
            "asset_id": "office-night",
            "rights": "unknown",
            "source": "customer-upload",
            "license_name": "",
            "owner_approval": "false",
        },
        files={"file": ("office-night.png", (tmp_path / "tenant-a-office-day.png").read_bytes(), "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    listed = client.get("/api/nova/creative/studio-assets")
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == "office-night" for item in listed.json()["assets"])
    outside = tmp_path / "escaped-upload.png"
    rejected = client.post(
        "/api/nova/creative/studio-assets",
        data={
            "kind": "environment",
            "asset_id": str(outside.with_suffix("")),
            "rights": "unknown",
            "source": "customer-upload",
        },
        files={"file": ("office-night.png", (tmp_path / "tenant-a-office-day.png").read_bytes(), "image/png")},
    )
    assert rejected.status_code == 422
    assert not outside.exists()
    blocked = client.post(
        f"/api/nova/creative/projects/{project_id}/assemble/studio-production",
        json={
            "duration_seconds": 30,
            "presenter_id": "missing-presenter",
            "voice_id": "voice-tone",
            "environment_id": "office-day",
            "product_ids": ["ledger-card"],
            "script": "Meet AMICOR.",
        },
    )
    assert blocked.status_code == 409
