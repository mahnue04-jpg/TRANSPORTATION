"""Durable tenant-scoped job store with idempotency and a single claim."""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

TERMINAL = {"complete", "failed", "cancelled"}


class JobStoreError(ValueError):
    pass


class JobStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.root / "store.lock"

    def _job_path(self, job_id: str) -> Path:
        if not job_id or any(part in job_id for part in ("/", "\\", "..")):
            raise JobStoreError("invalid job id")
        return self.jobs_dir / f"{job_id}.json"

    def _write(self, job: dict[str, Any]) -> None:
        path = self._job_path(job["job_id"])
        temp = path.with_suffix(".partial")
        temp.write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)

    def get(self, job_id: str) -> dict[str, Any] | None:
        path = self._job_path(job_id)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def get_for_tenant(self, tenant_id: str, job_id: str) -> dict[str, Any] | None:
        job = self.get(job_id)
        if job is None or job.get("tenant_id") != tenant_id:
            return None
        return job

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
        if kind not in {"synthetic_fixture", "commercial_30s"}:
            raise JobStoreError("unsupported job kind")
        for path in self.jobs_dir.glob("*.json"):
            existing = json.loads(path.read_text(encoding="utf-8"))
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
            "created_unix": time.time(),
            "updated_unix": time.time(),
        }
        self._write(job)
        return job

    def cancel(self, tenant_id: str, job_id: str) -> dict[str, Any] | None:
        job = self.get_for_tenant(tenant_id, job_id)
        if job is None:
            return None
        if job["status"] in TERMINAL:
            return job
        job["cancel_requested"] = True
        if job["status"] == "queued":
            job["status"] = "cancelled"
        job["updated_unix"] = time.time()
        self._write(job)
        return job

    def claim_next(self, worker_id: str) -> dict[str, Any] | None:
        queued = []
        for path in self.jobs_dir.glob("*.json"):
            job = json.loads(path.read_text(encoding="utf-8"))
            if job.get("status") == "queued" and not job.get("cancel_requested"):
                queued.append(job)
        queued.sort(key=lambda job: float(job.get("created_unix") or 0))
        if not queued:
            return None
        # Concurrency 1: refuse a new claim while any job is running.
        for path in self.jobs_dir.glob("*.json"):
            job = json.loads(path.read_text(encoding="utf-8"))
            if job.get("status") == "running":
                return None
        job = queued[0]
        job["status"] = "running"
        job["worker_id"] = worker_id
        job["attempts"] = int(job.get("attempts") or 0) + 1
        job["updated_unix"] = time.time()
        self._write(job)
        return job

    def finish(
        self,
        job_id: str,
        *,
        status: str,
        artifact_sha256: str = "",
        error: str = "",
    ) -> dict[str, Any]:
        job = self.get(job_id)
        if job is None:
            raise JobStoreError("job not found")
        if job.get("cancel_requested") and status != "cancelled":
            status = "cancelled"
            error = error or "cancelled"
        if status == "failed" and int(job.get("attempts") or 0) < int(job.get("max_attempts") or 1):
            job["status"] = "queued"
            job["error"] = error
        else:
            job["status"] = status
            job["error"] = error
            job["artifact_sha256"] = artifact_sha256
        job["updated_unix"] = time.time()
        self._write(job)
        return job

    def artifact_path(self, job_id: str) -> Path:
        return self.root / "artifacts" / f"{job_id}.bin"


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
