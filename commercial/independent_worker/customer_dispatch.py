"""Submit a customer studio job to the local independent worker.

The Creative Studio API does not render the commercial itself. A localhost
controller accepts the job and a separate worker process renders it.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from commercial.independent_worker.controller import serve
from commercial.production.registry import jobs_root, repo_root


class DispatchError(RuntimeError):
    pass


_DISPATCH_LOCK = threading.Lock()


def _request(
    url: str,
    token: str,
    tenant_id: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    idempotency_key: str = "",
    timeout: float = 15,
) -> tuple[int, dict[str, Any] | bytes]:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("X-Tenant-Id", tenant_id)
    if idempotency_key:
        request.add_header("Idempotency-Key", idempotency_key)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            content_type = response.headers.get_content_type()
            if content_type == "application/json":
                return response.status, json.loads(body.decode())
            return response.status, body
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed: dict[str, Any] | bytes = json.loads(body.decode())
        except json.JSONDecodeError:
            parsed = body
        return exc.code, parsed


def _worker_root() -> Path:
    configured = os.environ.get("AMICOR_STUDIO_WORKER_ROOT", "").strip()
    if configured:
        return Path(configured)
    return jobs_root() / "worker"


def execute_studio_production(
    payload: dict[str, Any],
    *,
    tenant_id: str,
    idempotency_key: str,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    """Render one studio job in a worker process and return its summary."""
    if not tenant_id or not idempotency_key:
        raise DispatchError("tenant and idempotency key are required")
    with _DISPATCH_LOCK:
        return _execute_studio_production(
            payload,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            timeout_seconds=timeout_seconds,
        )


def _execute_studio_production(
    payload: dict[str, Any],
    *,
    tenant_id: str,
    idempotency_key: str,
    timeout_seconds: float | None,
) -> dict[str, Any]:
    timeout = float(timeout_seconds or os.environ.get("AMICOR_STUDIO_WORKER_TIMEOUT", "900"))
    parent = _worker_root()
    parent.mkdir(parents=True, exist_ok=True)
    root = parent / secrets.token_hex(8)
    root.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("INDEPENDENT_WORKER_TOKEN", "").strip() or secrets.token_hex(16)
    worker_id = "studio-" + secrets.token_hex(4)
    previous_token = os.environ.get("INDEPENDENT_WORKER_TOKEN")
    os.environ["INDEPENDENT_WORKER_TOKEN"] = token
    server = None
    worker: subprocess.Popen[str] | None = None
    job_id = ""
    base = ""
    log_path = root / "worker.log"
    try:
        server = serve(root, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        base = f"http://{host}:{port}"
        env = os.environ.copy()
        env["INDEPENDENT_WORKER_TOKEN"] = token
        env["INDEPENDENT_WORKER_ROOT"] = str(root)
        env["INDEPENDENT_WORKER_URL"] = base
        env["INDEPENDENT_WORKER_ID"] = worker_id
        env["PYTHONPATH"] = str(repo_root()) + os.pathsep + env.get("PYTHONPATH", "")
        with log_path.open("w", encoding="utf-8") as log_handle:
            worker = subprocess.Popen(
                [sys.executable, "-m", "commercial.independent_worker.worker"],
                cwd=str(repo_root()),
                env=env,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                text=True,
            )
        status, created = _request(
            base + "/jobs",
            token,
            tenant_id,
            method="POST",
            payload={"kind": "studio_production", "payload": payload},
            idempotency_key=idempotency_key,
        )
        if status != 200 or not isinstance(created, dict):
            detail = created.get("error") if isinstance(created, dict) else "worker controller rejected the job"
            blockers = created.get("blockers") if isinstance(created, dict) else None
            if blockers:
                detail = f"{detail}: " + "; ".join(str(item) for item in blockers)
            raise DispatchError(str(detail))
        job_id = str(created["job"]["job_id"])
        deadline = time.monotonic() + timeout
        job = created["job"]
        while time.monotonic() < deadline:
            if worker.poll() is not None and job.get("status") not in {"complete", "failed", "cancelled"}:
                raise DispatchError("studio worker stopped before the job finished")
            status, current = _request(base + f"/jobs/{job_id}", token, tenant_id)
            if status != 200 or not isinstance(current, dict):
                raise DispatchError("studio worker job could not be read")
            job = current["job"]
            if job.get("status") in {"complete", "failed", "cancelled"}:
                break
            time.sleep(0.2)
        else:
            raise DispatchError("studio worker timed out")
        if job.get("status") != "complete":
            raise DispatchError(str(job.get("error") or "studio worker failed"))
        status, artifact = _request(base + f"/jobs/{job_id}/artifact", token, tenant_id, timeout=60)
        if status != 200 or not isinstance(artifact, (bytes, bytearray)):
            raise DispatchError("studio worker artifact is missing")
        summary_path = root / "studio" / job_id / "studio-summary.json"
        if not summary_path.is_file():
            raise DispatchError("studio worker summary is missing")
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        commercial = root / "studio" / job_id / "commercial.mp4"
        if not commercial.is_file():
            commercial.write_bytes(bytes(artifact))
        summary["commercial"] = str(commercial)
        summary["worker_job_id"] = job_id
        summary["execution"] = "independent_worker"
        summary["artifact"] = bytes(artifact)
        return summary
    except Exception:
        if job_id and base:
            try:
                _request(base + f"/jobs/{job_id}/cancel", token, tenant_id, method="POST", payload={})
            except Exception:
                pass
        raise
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker.kill()
        if server is not None:
            server.shutdown()
        if previous_token is None:
            os.environ.pop("INDEPENDENT_WORKER_TOKEN", None)
        else:
            os.environ["INDEPENDENT_WORKER_TOKEN"] = previous_token
        shutil.rmtree(root, ignore_errors=True)
