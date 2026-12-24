"""Outbound worker. Polls the localhost controller and renders claimed jobs."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from commercial.independent_worker.readiness import commercial_blockers
from commercial.independent_worker.store import JobStore, JobStoreError


class WorkerError(RuntimeError):
    pass


def _request(url: str, token: str, method: str = "GET", payload: dict | None = None, worker_id: str = "worker-1") -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("X-Worker-Id", worker_id)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        raise WorkerError(f"controller returned {exc.code}") from exc


def _render_and_complete(base_url: str, token: str, store: JobStore, worker_id: str, job: dict, *, production: bool) -> dict:
    from commercial.independent_worker.render import render_commercial_job, render_production_job
    from commercial.production.readiness import production_blockers

    blockers = production_blockers() if production else commercial_blockers()
    if blockers:
        label = "production is not ready: " if production else "commercial production is not ready: "
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={
                "job_id": job["job_id"],
                "status": "failed",
                "error": label + "; ".join(blockers),
                "attempts": job.get("attempts"),
            },
            worker_id=worker_id,
        )
    stop = threading.Event()

    def _renew() -> None:
        while not stop.wait(10):
            try:
                store.renew(job["job_id"], worker_id, int(job.get("attempts") or 0))
            except JobStoreError as exc:
                message = str(exc)
                if "does not match" in message or "not running" in message or "not found" in message:
                    return
            except Exception:
                continue

    heartbeat = threading.Thread(target=_renew, daemon=True)
    heartbeat.start()
    try:
        rendered = render_production_job(job, store) if production else render_commercial_job(job, store)
    except Exception as exc:
        stop.set()
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={
                "job_id": job["job_id"],
                "status": "failed",
                "error": str(exc)[:500],
                "attempts": job.get("attempts"),
            },
            worker_id=worker_id,
        )
    finally:
        stop.set()
    return _request(
        base_url.rstrip("/") + "/worker/complete",
        token,
        method="POST",
        payload={
            "job_id": job["job_id"],
            "status": "complete",
            "artifact_sha256": rendered["sha256"],
            "attempts": job.get("attempts"),
        },
        worker_id=worker_id,
    )


def process_once(base_url: str, token: str, store: JobStore, worker_id: str = "worker-1") -> dict | None:
    polled = _request(base_url.rstrip("/") + "/worker/poll", token, worker_id=worker_id)
    job = polled.get("job")
    if not job:
        return None
    if job.get("cancel_requested"):
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={"job_id": job["job_id"], "status": "cancelled", "error": "cancelled", "attempts": job.get("attempts")},
            worker_id=worker_id,
        )
    if job.get("kind") == "production_30s":
        return _render_and_complete(base_url, token, store, worker_id, job, production=True)
    if job.get("kind") == "studio_production":
        from commercial.independent_worker.render import render_studio_production_job

        stop = threading.Event()

        def _renew() -> None:
            while not stop.wait(10):
                try:
                    store.renew(job["job_id"], worker_id, int(job.get("attempts") or 0))
                except JobStoreError as exc:
                    message = str(exc)
                    if "does not match" in message or "not running" in message or "not found" in message:
                        return
                except Exception:
                    continue

        heartbeat = threading.Thread(target=_renew, daemon=True)
        heartbeat.start()
        try:
            rendered = render_studio_production_job(job, store)
        except Exception as exc:
            return _request(
                base_url.rstrip("/") + "/worker/complete",
                token,
                method="POST",
                payload={
                    "job_id": job["job_id"],
                    "status": "failed",
                    "error": str(exc)[:500],
                    "attempts": job.get("attempts"),
                },
                worker_id=worker_id,
            )
        finally:
            stop.set()
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={
                "job_id": job["job_id"],
                "status": "complete",
                "artifact_sha256": rendered["sha256"],
                "attempts": job.get("attempts"),
            },
            worker_id=worker_id,
        )
    if job.get("kind") == "commercial_30s":
        blockers = commercial_blockers()
        if not blockers:
            from commercial.independent_worker.render import render_commercial_job

            stop = threading.Event()

            def _renew() -> None:
                while not stop.wait(10):
                    try:
                        store.renew(job["job_id"], worker_id, int(job.get("attempts") or 0))
                    except JobStoreError as exc:
                        message = str(exc)
                        if "does not match" in message or "not running" in message or "not found" in message:
                            return
                    except Exception:
                        continue

            heartbeat = threading.Thread(target=_renew, daemon=True)
            heartbeat.start()
            try:
                rendered = render_commercial_job(job, store)
            except Exception as exc:
                stop.set()
                return _request(
                    base_url.rstrip("/") + "/worker/complete",
                    token,
                    method="POST",
                    payload={
                        "job_id": job["job_id"],
                        "status": "failed",
                        "error": str(exc)[:500],
                        "attempts": job.get("attempts"),
                    },
                    worker_id=worker_id,
                )
            finally:
                stop.set()
            return _request(
                base_url.rstrip("/") + "/worker/complete",
                token,
                method="POST",
                payload={
                    "job_id": job["job_id"],
                    "status": "complete",
                    "artifact_sha256": rendered["sha256"],
                    "attempts": job.get("attempts"),
                },
                worker_id=worker_id,
            )
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={
                "job_id": job["job_id"],
                "status": "failed",
                "error": "commercial production is not ready: " + "; ".join(blockers),
                "attempts": job.get("attempts"),
            },
            worker_id=worker_id,
        )
    if job.get("kind") != "synthetic_fixture":
        return _request(
            base_url.rstrip("/") + "/worker/complete",
            token,
            method="POST",
            payload={"job_id": job["job_id"], "status": "failed", "error": "unsupported job kind", "attempts": job.get("attempts")},
            worker_id=worker_id,
        )
    artifact = store.artifact_path(job["job_id"])
    artifact.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(
        {"fixture": True, "job_id": job["job_id"], "tenant_id": job["tenant_id"], "payload": job.get("payload") or {}},
        sort_keys=True,
    ).encode()
    artifact.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    return _request(
        base_url.rstrip("/") + "/worker/complete",
        token,
        method="POST",
        payload={"job_id": job["job_id"], "status": "complete", "artifact_sha256": digest, "attempts": job.get("attempts")},
        worker_id=worker_id,
    )


def run_loop(
    base_url: str,
    token: str,
    store: JobStore,
    worker_id: str = "worker-1",
    *,
    idle_exit_seconds: float | None = None,
) -> None:
    idle_started: float | None = None
    while True:
        finished = process_once(base_url, token, store, worker_id)
        if finished is None:
            if idle_exit_seconds is not None:
                if idle_started is None:
                    idle_started = time.monotonic()
                elif time.monotonic() - idle_started >= idle_exit_seconds:
                    return
            time.sleep(0.2)
            continue
        idle_started = None


if __name__ == "__main__":
    from commercial.independent_worker.store import env_token

    root = Path(os.environ["INDEPENDENT_WORKER_ROOT"])
    run_loop(os.environ["INDEPENDENT_WORKER_URL"], env_token(), JobStore(root), os.environ.get("INDEPENDENT_WORKER_ID", "worker-1"))
