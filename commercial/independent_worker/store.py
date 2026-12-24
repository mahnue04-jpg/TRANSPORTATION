"""Durable tenant-scoped job store with idempotency and a single claim."""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

TERMINAL = {"complete", "failed", "cancelled"}
LEASE_SECONDS = 30.0


class JobStoreError(ValueError):
    pass


class JobStore:
    def __init__(self, root: Path, lease_seconds: float = LEASE_SECONDS) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.root / "store.lock"
        self.lease_seconds = float(lease_seconds)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.lock_path.touch(exist_ok=True)
        with self.lock_path.open("a+") as handle:
            _lock_store_file(handle)
            try:
                yield
            finally:
                _unlock_store_file(handle)

    def _job_path(self, job_id: str) -> Path:
        if not job_id or any(part in job_id for part in ("/", "\\", "..")):
            raise JobStoreError("invalid job id")
        return self.jobs_dir / f"{job_id}.json"

    def _write(self, job: dict[str, Any]) -> None:
        path = self._job_path(job["job_id"])
        temp = path.with_suffix(".partial")
        temp.write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)

    def _read_all(self) -> list[dict[str, Any]]:
        jobs = []
        for path in self.jobs_dir.glob("*.json"):
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        return jobs

    def _expire_leases(self) -> None:
        now = time.time()
        for job in self._read_all():
            if job.get("status") != "running":
                continue
            claimed = float(job.get("claimed_unix") or 0)
            if now - claimed <= self.lease_seconds:
                continue
            if job.get("cancel_requested"):
                job["status"] = "cancelled"
                job["error"] = "cancelled"
            elif int(job.get("attempts") or 0) < int(job.get("max_attempts") or 1):
                job["status"] = "queued"
                job["error"] = "worker lease expired"
                job["worker_id"] = ""
            else:
                job["status"] = "failed"
                job["error"] = "worker lease expired"
            job["updated_unix"] = now
            self._write(job)

    def get(self, job_id: str) -> dict[str, Any] | None:
        path = self._job_path(job_id)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def get_for_tenant(self, tenant_id: str, job_id: str) -> dict[str, Any] | None:
        with self._locked():
            job = self.get(job_id)
        if job is None or job.get("tenant_id") != tenant_id:
            return None
        return job

    def find_idempotent(self, tenant_id: str, idempotency_key: str) -> dict[str, Any] | None:
        if not tenant_id or not idempotency_key:
            return None
        with self._locked():
            for job in self._read_all():
                if job.get("tenant_id") == tenant_id and job.get("idempotency_key") == idempotency_key:
                    return job
        return None

    def create(
        self,
        *,
        tenant_id: str,
        kind: str,
        payload: dict[str, Any],
        idempotency_key: str,
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        if not tenant_id or not idempotency_key:
            raise JobStoreError("tenant and idempotency key are required")
        if kind not in {"synthetic_fixture", "commercial_30s", "production_30s", "studio_production"}:
            raise JobStoreError("unsupported job kind")
        with self._locked():
            for existing in self._read_all():
                if existing.get("tenant_id") == tenant_id and existing.get("idempotency_key") == idempotency_key:
                    return existing
            job = {
                "job_id": uuid.uuid4().hex[:16],
                "tenant_id": tenant_id,
                "kind": kind,
                "payload": payload,
                "idempotency_key": idempotency_key,
                "status": "queued",
                "attempts": 0,
                "max_attempts": max(1, min(int(max_attempts), 3)),
                "cancel_requested": False,
                "artifact_sha256": "",
                "error": "",
                "worker_id": "",
                "claimed_unix": 0,
                "created_unix": time.time(),
                "updated_unix": time.time(),
            }
            self._write(job)
            return job

    def cancel(self, tenant_id: str, job_id: str) -> dict[str, Any] | None:
        with self._locked():
            job = self.get(job_id)
            if job is None or job.get("tenant_id") != tenant_id:
                return None
            if job["status"] in TERMINAL:
                return job
            job["cancel_requested"] = True
            job["status"] = "cancelled"
            job["error"] = "cancelled"
            job["updated_unix"] = time.time()
            self._write(job)
            return job

    def claim_next(self, worker_id: str) -> dict[str, Any] | None:
        with self._locked():
            self._expire_leases()
            if any(job.get("status") == "running" for job in self._read_all()):
                return None
            queued = [
                job
                for job in self._read_all()
                if job.get("status") == "queued" and not job.get("cancel_requested")
            ]
            queued.sort(key=lambda job: float(job.get("created_unix") or 0))
            if not queued:
                return None
            job = queued[0]
            now = time.time()
            job["status"] = "running"
            job["worker_id"] = worker_id
            job["attempts"] = int(job.get("attempts") or 0) + 1
            job["claimed_unix"] = now
            job["updated_unix"] = now
            self._write(job)
            return job

    def renew(self, job_id: str, worker_id: str, attempts: int) -> dict[str, Any]:
        with self._locked():
            job = self.get(job_id)
            if job is None:
                raise JobStoreError("job not found")
            if job.get("status") != "running":
                raise JobStoreError("job is not running")
            if job.get("worker_id") != worker_id or int(job.get("attempts") or 0) != int(attempts):
                raise JobStoreError("lease renewal does not match the claim")
            job["claimed_unix"] = time.time()
            job["updated_unix"] = job["claimed_unix"]
            self._write(job)
            return job

    def finish(
        self,
        job_id: str,
        *,
        status: str,
        worker_id: str,
        artifact_sha256: str = "",
        error: str = "",
        commercial_ready: bool = False,
        production_ready: bool = False,
        attempts: int | None = None,
    ) -> dict[str, Any]:
        with self._locked():
            job = self.get(job_id)
            if job is None:
                raise JobStoreError("job not found")
            if attempts is None or int(job.get("attempts") or 0) != int(attempts):
                raise JobStoreError("completion attempt does not match the claim")
            if job.get("status") == "cancelled":
                if not worker_id or job.get("worker_id") != worker_id:
                    raise JobStoreError("completion worker does not match the claim")
                return job
            if job.get("status") != "running":
                raise JobStoreError("job is not running")
            if not worker_id or job.get("worker_id") != worker_id:
                raise JobStoreError("completion worker does not match the claim")
            if job.get("cancel_requested"):
                status = "cancelled"
                error = error or "cancelled"
                artifact_sha256 = ""
            elif job.get("kind") == "commercial_30s" and status == "complete" and not commercial_ready:
                raise JobStoreError("commercial production is not ready")
            elif job.get("kind") == "production_30s" and status == "complete" and not production_ready:
                raise JobStoreError("production is not ready")
            if status == "complete":
                artifact = self.artifact_path(job_id)
                if not artifact.is_file() or sha256_file(artifact) != artifact_sha256:
                    raise JobStoreError("artifact integrity check failed")
            if status == "failed" and int(job.get("attempts") or 0) < int(job.get("max_attempts") or 1):
                job["status"] = "queued"
                job["error"] = error
                job["worker_id"] = ""
                job["claimed_unix"] = 0
            else:
                job["status"] = status
                job["error"] = error
                job["artifact_sha256"] = artifact_sha256
            job["updated_unix"] = time.time()
            self._write(job)
            return job

    def artifact_path(self, job_id: str) -> Path:
        return self.root / "artifacts" / f"{job_id}.bin"

    def publish_artifact(self, job_id: str, worker_id: str, attempts: int, data: bytes) -> str:
        with self._locked():
            job = self.get(job_id)
            if job is None or job.get("status") != "running":
                raise JobStoreError("job is not running")
            if job.get("worker_id") != worker_id or int(job.get("attempts") or 0) != int(attempts):
                raise JobStoreError("artifact publish does not match the claim")
            path = self.artifact_path(job_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_token(expected: str, provided: str) -> bool:
    if not expected or not provided:
        return False
    return hashlib.sha256(expected.encode()).digest() == hashlib.sha256(provided.encode()).digest() and len(expected) == len(provided)


def env_token() -> str:
    return os.environ.get("INDEPENDENT_WORKER_TOKEN", "")


def _lock_store_file(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        if handle.read(1) == "":
            handle.write("0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _unlock_store_file(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
