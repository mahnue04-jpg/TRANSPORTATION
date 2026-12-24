"""Localhost controller. Workers poll outbound. No public bind by default."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from commercial.independent_worker.readiness import commercial_blockers, commercial_ready
from commercial.production.readiness import production_blockers, production_ready
from commercial.independent_worker.store import JobStore, JobStoreError, env_token, require_token, sha256_file


class Controller:
    def __init__(self, store: JobStore, token: str) -> None:
        self.store = store
        self.token = token

    def authorized(self, header: str) -> bool:
        prefix = "Bearer "
        if not header.startswith(prefix):
            return False
        return require_token(self.token, header[len(prefix) :])


def make_handler(controller: Controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _auth(self) -> bool:
            if controller.authorized(self.headers.get("Authorization", "")):
                return True
            self._json(401, {"error": "unauthorized"})
            return False

        def _tenant(self) -> str:
            return (self.headers.get("X-Tenant-Id") or "").strip()

        def do_GET(self) -> None:  # noqa: N802
            if not self._auth():
                return
            parsed = urlparse(self.path)
            if parsed.path == "/worker/poll":
                job = controller.store.claim_next(self.headers.get("X-Worker-Id") or "worker")
                self._json(200, {"job": job})
                return
            if parsed.path == "/readiness":
                blockers = commercial_blockers()
                production = production_blockers()
                self._json(
                    200,
                    {
                        "commercial_ready": not blockers,
                        "blockers": blockers,
                        "production_ready": not production,
                        "production_blockers": production,
                    },
                )
                return
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 2 and parts[0] == "jobs":
                job = controller.store.get_for_tenant(self._tenant(), parts[1])
                if job is None:
                    self._json(404, {"error": "not found"})
                    return
                self._json(200, {"job": job})
                return
            if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "artifact":
                job = controller.store.get_for_tenant(self._tenant(), parts[1])
                path = controller.store.artifact_path(parts[1])
                if job is None or job.get("status") != "complete" or not path.is_file():
                    self._json(404, {"error": "not found"})
                    return
                data = path.read_bytes()
                if sha256_file(path) != job.get("artifact_sha256"):
                    self._json(409, {"error": "artifact integrity check failed"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("X-Artifact-Sha256", job["artifact_sha256"])
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self._json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._auth():
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            parsed = urlparse(self.path)
            if parsed.path == "/jobs":
                kind = str(payload.get("kind") or "")
                idempotency_key = self.headers.get("Idempotency-Key") or ""
                existing = controller.store.find_idempotent(self._tenant(), idempotency_key)
                if existing is not None:
                    self._json(200, {"job": existing})
                    return
                if kind == "commercial_30s":
                    blockers = commercial_blockers()
                    if blockers:
                        self._json(409, {"error": "commercial production is not ready", "blockers": blockers})
                        return
                if kind == "production_30s":
                    blockers = production_blockers()
                    if blockers:
                        self._json(409, {"error": "production is not ready", "blockers": blockers})
                        return
                if kind == "studio_production":
                    from commercial.independent_worker.readiness import studio_blockers

                    job_payload = dict(payload.get("payload") or {})
                    tenant_id = self._tenant()
                    payload_tenant = str(job_payload.get("tenant_id") or "").strip()
                    if payload_tenant and payload_tenant != tenant_id:
                        self._json(409, {"error": "studio production tenant does not match the job tenant"})
                        return
                    job_payload["tenant_id"] = tenant_id
                    blockers = studio_blockers(job_payload)
                    if blockers:
                        self._json(409, {"error": "studio production is not ready", "blockers": blockers})
                        return
                    payload = dict(payload)
                    payload["payload"] = job_payload
                try:
                    job = controller.store.create(
                        tenant_id=self._tenant(),
                        kind=kind,
                        payload=payload.get("payload") or {},
                        idempotency_key=idempotency_key,
                    )
                except JobStoreError as exc:
                    self._json(400, {"error": str(exc)})
                    return
                self._json(200, {"job": job})
                return
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "cancel":
                job = controller.store.cancel(self._tenant(), parts[1])
                if job is None:
                    self._json(404, {"error": "not found"})
                    return
                self._json(200, {"job": job})
                return
            if parsed.path == "/worker/complete":
                job_id = str(payload.get("job_id") or "")
                status = str(payload.get("status") or "")
                if status not in {"complete", "failed", "cancelled"}:
                    self._json(400, {"error": "invalid status"})
                    return
                raw_attempts = payload.get("attempts")
                try:
                    attempts = int(raw_attempts)
                except (TypeError, ValueError):
                    self._json(409, {"error": "completion attempt does not match the claim"})
                    return
                try:
                    job = controller.store.finish(
                        job_id,
                        status=status,
                        worker_id=self.headers.get("X-Worker-Id") or "",
                        artifact_sha256=str(payload.get("artifact_sha256") or ""),
                        error=str(payload.get("error") or ""),
                        commercial_ready=commercial_ready(),
                        production_ready=production_ready(),
                        attempts=attempts,
                    )
                except JobStoreError as exc:
                    message = str(exc)
                    code = 404 if message == "job not found" else 409
                    self._json(code, {"error": message})
                    return
                self._json(200, {"job": job})
                return
            self._json(404, {"error": "not found"})

    return Handler


def serve(root: Path, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "localhost"}:
        raise JobStoreError("controller binds to localhost only")
    token = env_token()
    if not token:
        raise JobStoreError("INDEPENDENT_WORKER_TOKEN is required")
    controller = Controller(JobStore(root), token)
    server = ThreadingHTTPServer((host, port), make_handler(controller))
    return server
