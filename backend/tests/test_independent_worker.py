"""Synthetic fixture tests for the isolated Creative Studio worker."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from commercial.independent_worker.controller import serve
from commercial.independent_worker.store import JobStore
from commercial.independent_worker.worker import process_once

TOKEN = "test-worker-token"


def _write_artifact(store: JobStore, job_id: str, body: bytes) -> str:
    import hashlib

    path = store.artifact_path(job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return hashlib.sha256(body).hexdigest()


def _call(url: str, method: str = "GET", payload: dict | None = None, tenant: str = "tenant-a", idem: str = "", worker: str = "") -> tuple[int, dict | bytes]:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {TOKEN}")
    request.add_header("X-Tenant-Id", tenant)
    if worker:
        request.add_header("X-Worker-Id", worker)
    if idem:
        request.add_header("Idempotency-Key", idem)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                return response.status, json.loads(body.decode())
            return response.status, body
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return exc.code, json.loads(body.decode())
        except json.JSONDecodeError:
            return exc.code, body


def _start(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("INDEPENDENT_WORKER_TOKEN", TOKEN)
    server = serve(tmp_path, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}"


def test_synthetic_job_is_tenant_scoped_and_downloadable(tmp_path, monkeypatch):
    server, base = _start(tmp_path, monkeypatch)
    try:
        status, created = _call(base + "/jobs", "POST", {"kind": "synthetic_fixture", "payload": {"n": 1}}, idem="one")
        assert status == 200
        job_id = created["job"]["job_id"]
        status, again = _call(base + "/jobs", "POST", {"kind": "synthetic_fixture", "payload": {"n": 1}}, idem="one")
        assert again["job"]["job_id"] == job_id
        finished = process_once(base, TOKEN, JobStore(tmp_path))
        assert finished["job"]["status"] == "complete"
        status, denied = _call(base + f"/jobs/{job_id}", tenant="tenant-b")
        assert status == 404
        status, artifact = _call(base + f"/jobs/{job_id}/artifact")
        assert status == 200
        assert isinstance(artifact, bytes)
        assert b"fixture" in artifact
    finally:
        server.shutdown()


def test_cancel_queued_job_and_commercial_fail_closed(tmp_path, monkeypatch):
    server, base = _start(tmp_path, monkeypatch)
    try:
        status, created = _call(base + "/jobs", "POST", {"kind": "synthetic_fixture"}, idem="cancel-me")
        job_id = created["job"]["job_id"]
        status, cancelled = _call(base + f"/jobs/{job_id}/cancel", "POST", {})
        assert cancelled["job"]["status"] == "cancelled"
        status, blocked = _call(base + "/jobs", "POST", {"kind": "commercial_30s"}, idem="commercial")
        assert status == 409
        assert blocked["blockers"]
        status, readiness = _call(base + "/readiness")
        assert readiness["commercial_ready"] is False
    finally:
        server.shutdown()


def test_second_claim_waits_while_one_job_runs(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    first = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="a")
    second = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="b")
    claimed = store.claim_next("worker-1")
    assert claimed["job_id"] == first["job_id"]
    assert store.claim_next("worker-2") is None
    digest = _write_artifact(store, first["job_id"], b"first")
    store.finish(first["job_id"], status="complete", worker_id="worker-1", artifact_sha256=digest, attempts=claimed["attempts"])
    claimed_second = store.claim_next("worker-2")
    assert claimed_second["job_id"] == second["job_id"]


def test_failed_job_retries_until_bound(tmp_path):
    store = JobStore(tmp_path)
    job = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="retry", max_attempts=2)
    first_claim = store.claim_next("worker-1")
    retried = store.finish(job["job_id"], status="failed", worker_id="worker-1", error="temporary", attempts=first_claim["attempts"])
    assert retried["status"] == "queued"
    second_claim = store.claim_next("worker-1")
    failed = store.finish(job["job_id"], status="failed", worker_id="worker-1", error="still failing", attempts=second_claim["attempts"])
    assert failed["status"] == "failed"
    assert failed["attempts"] == 2


def test_expired_running_job_releases_the_queue(tmp_path):
    store = JobStore(tmp_path, lease_seconds=0.01)
    first = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="lease-a")
    second = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="lease-b")
    claimed = store.claim_next("worker-1")
    assert claimed["job_id"] == first["job_id"]
    time.sleep(0.03)
    reclaimed = store.claim_next("worker-2")
    assert reclaimed is not None
    assert reclaimed["job_id"] == first["job_id"]
    digest = _write_artifact(store, first["job_id"], b"reclaimed")
    store.finish(first["job_id"], status="complete", worker_id="worker-2", artifact_sha256=digest, attempts=reclaimed["attempts"])
    claimed_second = store.claim_next("worker-2")
    assert claimed_second["job_id"] == second["job_id"]


def test_cancel_running_job_releases_the_queue(tmp_path):
    store = JobStore(tmp_path)
    first = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="run-a")
    second = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="run-b")
    store.claim_next("worker-1")
    cancelled = store.cancel("tenant-a", first["job_id"])
    assert cancelled["status"] == "cancelled"
    claimed = store.claim_next("worker-2")
    assert claimed["job_id"] == second["job_id"]


def test_completion_rejects_unclaimed_and_closed_commercial_jobs(tmp_path, monkeypatch):
    server, base = _start(tmp_path, monkeypatch)
    try:
        status, created = _call(base + "/jobs", "POST", {"kind": "synthetic_fixture"}, idem="queued-complete")
        job_id = created["job"]["job_id"]
        status, rejected = _call(
            base + "/worker/complete",
            "POST",
            {"job_id": job_id, "status": "complete", "artifact_sha256": "abc"},
        )
        assert status == 409
        _call(base + f"/jobs/{job_id}/cancel", "POST", {})
        store = JobStore(tmp_path)
        commercial = store.create(
            tenant_id="tenant-a",
            kind="commercial_30s",
            payload={},
            idempotency_key="commercial-open",
        )
        claimed = store.claim_next("worker-1")
        status, blocked = _call(
            base + "/worker/complete",
            "POST",
            {"job_id": commercial["job_id"], "status": "complete", "artifact_sha256": "abc", "attempts": claimed["attempts"]},
            worker="worker-1",
        )
        assert status == 409
        assert "not ready" in blocked["error"]
    finally:
        server.shutdown()


def test_commercial_idempotent_replay_returns_existing_job(tmp_path, monkeypatch):
    personal = tmp_path / "personal.png"
    business = tmp_path / "business.png"
    personal.write_bytes(b"personal-screen")
    business.write_bytes(b"business-screen")
    monkeypatch.setenv("CRYSTAL_WAV2LIP_COMMERCIAL_CLEARED", "1")
    monkeypatch.setenv("CRYSTAL_NARRATION_COMMERCIAL_CLEARED", "1")
    monkeypatch.setenv("CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED", "1")
    monkeypatch.setenv("CRYSTAL_WORKER_READY", "1")
    monkeypatch.setenv("CRYSTAL_PERSONAL_SCREEN", str(personal))
    monkeypatch.setenv("CRYSTAL_BUSINESS_SCREEN", str(business))
    server, base = _start(tmp_path, monkeypatch)
    try:
        status, created = _call(base + "/jobs", "POST", {"kind": "commercial_30s"}, idem="commercial-replay")
        assert status == 200
        monkeypatch.setenv("CRYSTAL_WORKER_READY", "0")
        status, replay = _call(base + "/jobs", "POST", {"kind": "commercial_30s"}, idem="commercial-replay")
        assert status == 200
        assert replay["job"]["job_id"] == created["job"]["job_id"]
    finally:
        server.shutdown()


def test_stale_attempt_cannot_finish_a_reclaimed_job(tmp_path):
    store = JobStore(tmp_path, lease_seconds=0.01)
    job = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="fence")
    first = store.claim_next("worker-1")
    time.sleep(0.03)
    reclaimed = store.claim_next("worker-1")
    assert reclaimed["attempts"] == first["attempts"] + 1
    try:
        store.finish(
            job["job_id"],
            status="complete",
            worker_id="worker-1",
            artifact_sha256="stale",
            attempts=first["attempts"],
        )
        raise AssertionError("stale completion was accepted")
    except Exception as exc:
        assert "attempt" in str(exc)
    digest = _write_artifact(store, job["job_id"], b"fresh")
    finished = store.finish(
        job["job_id"],
        status="complete",
        worker_id="worker-1",
        artifact_sha256=digest,
        attempts=reclaimed["attempts"],
    )
    assert finished["status"] == "complete"
    assert finished["artifact_sha256"] == digest


def test_worker_completion_after_running_cancel_returns_cancelled(tmp_path, monkeypatch):
    server, base = _start(tmp_path, monkeypatch)
    try:
        status, created = _call(base + "/jobs", "POST", {"kind": "synthetic_fixture"}, idem="cancel-running")
        job_id = created["job"]["job_id"]
        store = JobStore(tmp_path)
        claimed = store.claim_next("worker-1")
        assert claimed["job_id"] == job_id
        status, cancelled = _call(base + f"/jobs/{job_id}/cancel", "POST", {})
        assert cancelled["job"]["status"] == "cancelled"
        status, acknowledged = _call(
            base + "/worker/complete",
            "POST",
            {"job_id": job_id, "status": "complete", "artifact_sha256": "abc", "attempts": claimed["attempts"]},
            worker="worker-1",
        )
        assert status == 200
        assert acknowledged["job"]["status"] == "cancelled"
    finally:
        server.shutdown()


def test_complete_requires_matching_artifact(tmp_path):
    store = JobStore(tmp_path)
    job = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="artifact")
    claimed = store.claim_next("worker-1")
    try:
        store.finish(job["job_id"], status="complete", worker_id="worker-1", artifact_sha256="abc", attempts=claimed["attempts"])
        raise AssertionError("completion without a media file was accepted")
    except Exception as exc:
        assert "artifact" in str(exc)
    digest = _write_artifact(store, job["job_id"], b"playable")
    finished = store.finish(job["job_id"], status="complete", worker_id="worker-1", artifact_sha256=digest, attempts=claimed["attempts"])
    assert finished["status"] == "complete"


def test_lease_renewal_keeps_a_long_job_claimed(tmp_path):
    store = JobStore(tmp_path, lease_seconds=0.4)
    job = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="renew")
    claimed = store.claim_next("worker-1")
    time.sleep(0.15)
    store.renew(job["job_id"], "worker-1", claimed["attempts"])
    time.sleep(0.15)
    assert store.claim_next("worker-2") is None
    assert store.get(job["job_id"])["status"] == "running"


def test_stale_claim_cannot_publish_an_artifact(tmp_path):
    store = JobStore(tmp_path, lease_seconds=0.01)
    job = store.create(tenant_id="tenant-a", kind="synthetic_fixture", payload={}, idempotency_key="publish")
    first = store.claim_next("worker-1")
    time.sleep(0.03)
    reclaimed = store.claim_next("worker-1")
    assert reclaimed["attempts"] == first["attempts"] + 1
    try:
        store.publish_artifact(job["job_id"], "worker-1", first["attempts"], b"stale")
        raise AssertionError("stale artifact publish was accepted")
    except Exception as exc:
        assert "claim" in str(exc)
    digest = store.publish_artifact(job["job_id"], "worker-1", reclaimed["attempts"], b"fresh")
    assert store.artifact_path(job["job_id"]).read_bytes() == b"fresh"
    assert digest
