"""Hosted staging acceptance against the existing Render WR cron + Postgres.

Requires RENDER_API_KEY in the environment (Cloud Agent / CI secret).
Does not enable external submission, create infrastructure, or spend.

Usage:
  RENDER_API_KEY=... PYTHONPATH=. python scripts/nova_work_hosted_staging_acceptance.py

Default IDs (override with env):
  RENDER_WR_CRON_SERVICE_ID=crn-dca5uqek1f9s738t13p0
  RENDER_WR_POSTGRES_ID=dpg-dca5ubuk1f9s738svo2g-a
  RENDER_WR_OWNER_ID=tea-dca5onp7lnhs73aeemog
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.render.com/v1"
CRON_ID = os.environ.get("RENDER_WR_CRON_SERVICE_ID", "crn-dca5uqek1f9s738t13p0").strip()
PG_ID = os.environ.get("RENDER_WR_POSTGRES_ID", "dpg-dca5ubuk1f9s738svo2g-a").strip()
OWNER_ID = os.environ.get("RENDER_WR_OWNER_ID", "tea-dca5onp7lnhs73aeemog").strip()
BRANCH_EXPECT = "cursor/nova-work-revenue-commercial-f277"
COMMIT_EXPECT = os.environ.get("WR_ACCEPTANCE_COMMIT", "a8cdf5adb8f9aca2c365331ac5755c47ee9b2e24").strip()


def _token() -> str:
    token = (os.environ.get("RENDER_API_KEY") or os.environ.get("RENDER_API_TOKEN") or "").strip()
    if not token:
        raise SystemExit(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "reason": "RENDER_API_KEY_missing",
                    "message": (
                        "Hosted acceptance requires RENDER_API_KEY as a Cloud Agent secret. "
                        "Add it in Cursor Cloud Agent Secrets (Render Account Settings → API Keys). "
                        "Do not paste the value into chat."
                    ),
                    "cron_service_id": CRON_ID,
                    "postgres_id": PG_ID,
                    "owner_id": OWNER_ID,
                    "external_submission_allowed": False,
                },
                indent=2,
            )
        )
    return token


def _request(method: str, path: str, token: str, body: dict | None = None) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8") or "null"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else {"message": str(exc)}
        except json.JSONDecodeError:
            payload = {"message": raw[:500]}
        return exc.code, payload


def _redact_service(payload: object) -> dict:
    if not isinstance(payload, dict):
        return {"raw_type": type(payload).__name__}
    svc = payload.get("service") if "service" in payload else payload
    if not isinstance(svc, dict):
        return {"keys": list(payload.keys())}
    return {
        "id": svc.get("id"),
        "name": svc.get("name"),
        "type": svc.get("type"),
        "ownerId": svc.get("ownerId"),
        "branch": (svc.get("serviceDetails") or {}).get("branch")
        or (svc.get("branch")),
        "schedule": (svc.get("serviceDetails") or {}).get("schedule"),
        "autoDeploy": svc.get("autoDeploy"),
        "suspended": svc.get("suspended"),
        "updatedAt": svc.get("updatedAt"),
    }


def _trigger_job(token: str) -> dict:
    # Render cron manual run: POST /services/{id}/jobs  body {"startCommand": ...} optional
    code, payload = _request("POST", f"/services/{CRON_ID}/jobs", token, body={})
    return {"http_status": code, "payload": payload}


def _list_jobs(token: str, limit: int = 10) -> dict:
    code, payload = _request("GET", f"/services/{CRON_ID}/jobs?limit={limit}", token)
    return {"http_status": code, "payload": payload}


def _job_status(token: str, job_id: str) -> dict:
    code, payload = _request("GET", f"/services/{CRON_ID}/jobs/{job_id}", token)
    return {"http_status": code, "payload": payload}


def _wait_job(token: str, job_id: str, timeout_s: int = 900) -> dict:
    started = time.time()
    last = {}
    while time.time() - started < timeout_s:
        last = _job_status(token, job_id)
        payload = last.get("payload") or {}
        status = ""
        if isinstance(payload, dict):
            status = str(payload.get("status") or (payload.get("job") or {}).get("status") or "")
        if status.lower() in {"succeeded", "failed", "canceled", "cancelled", "complete", "completed"}:
            return last
        time.sleep(10)
    last["timeout"] = True
    return last


def _extract_job_id(trigger: dict) -> str | None:
    payload = trigger.get("payload")
    if isinstance(payload, dict):
        for key in ("id", "jobId"):
            if payload.get(key):
                return str(payload[key])
        job = payload.get("job")
        if isinstance(job, dict) and job.get("id"):
            return str(job["id"])
    return None


def main() -> int:
    token = _token()
    evidence: dict = {
        "status": "IN_PROGRESS",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "branch_expected": BRANCH_EXPECT,
        "commit_expected": COMMIT_EXPECT,
        "cron_service_id": CRON_ID,
        "postgres_id": PG_ID,
        "owner_id": OWNER_ID,
        "external_submission_allowed": False,
        "production_release_authorized": False,
    }

    code, svc = _request("GET", f"/services/{CRON_ID}", token)
    evidence["service_http_status"] = code
    evidence["service"] = _redact_service(svc if code == 200 else {"error": svc})
    if code != 200:
        evidence["status"] = "BLOCKED"
        evidence["reason"] = "cron_service_unreadable"
        print(json.dumps(evidence, indent=2, sort_keys=True))
        return 2

    branch = evidence["service"].get("branch")
    evidence["branch_matches"] = branch == BRANCH_EXPECT if branch else None

    code_pg, pg = _request("GET", f"/postgres/{PG_ID}", token)
    evidence["postgres_http_status"] = code_pg
    if isinstance(pg, dict):
        evidence["postgres"] = {
            "id": pg.get("id") or (pg.get("postgres") or {}).get("id"),
            "name": pg.get("name") or (pg.get("postgres") or {}).get("name"),
            "databaseName": pg.get("databaseName") or (pg.get("postgres") or {}).get("databaseName"),
            "status": pg.get("status") or (pg.get("postgres") or {}).get("status"),
            "plan": pg.get("plan") or (pg.get("postgres") or {}).get("plan"),
        }
    else:
        evidence["postgres"] = {"error": pg}

    cycles = []
    for idx in (1, 2):
        trigger = _trigger_job(token)
        job_id = _extract_job_id(trigger)
        cycle = {
            "cycle": idx,
            "trigger": {
                "http_status": trigger.get("http_status"),
                "job_id": job_id,
                "payload_keys": sorted(list((trigger.get("payload") or {}).keys()))
                if isinstance(trigger.get("payload"), dict)
                else type(trigger.get("payload")).__name__,
            },
        }
        if not job_id:
            cycle["status"] = "TRIGGER_FAILED"
            cycles.append(cycle)
            evidence["cycles"] = cycles
            evidence["status"] = "BLOCKED"
            evidence["reason"] = f"cycle_{idx}_trigger_failed"
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return 3
        waited = _wait_job(token, job_id)
        payload = waited.get("payload") if isinstance(waited.get("payload"), dict) else {}
        cycle["wait"] = {
            "http_status": waited.get("http_status"),
            "timeout": bool(waited.get("timeout")),
            "status": payload.get("status") or (payload.get("job") or {}).get("status"),
            "startedAt": payload.get("startedAt") or (payload.get("job") or {}).get("startedAt"),
            "finishedAt": payload.get("finishedAt") or (payload.get("job") or {}).get("finishedAt"),
        }
        # Fetch recent jobs list for persistence evidence (ids/timestamps only)
        listed = _list_jobs(token, limit=5)
        cycle["recent_jobs_http_status"] = listed.get("http_status")
        cycles.append(cycle)
        if idx == 1:
            # Ensure the second cycle is independently triggered (not a duplicate of the same request)
            time.sleep(5)

    evidence["cycles"] = cycles
    succeeded = [
        c
        for c in cycles
        if str((c.get("wait") or {}).get("status") or "").lower()
        in {"succeeded", "complete", "completed"}
    ]
    evidence["independent_hosted_cycles_completed"] = len(succeeded)
    evidence["status"] = (
        "HOSTED_CYCLES_OBSERVED" if len(succeeded) >= 2 else "PARTIAL_OR_FAILED"
    )
    evidence["notes"] = [
        "External submission must remain disabled on the cron service.",
        "SAM.gov discovery runs inside the cron with Render-hosted SAM_GOV_API_KEY.",
        "PostgreSQL persistence proof requires cron readback JSON in logs or DB query with private connection.",
    ]

    out_dir = Path(__file__).resolve().parents[2] / "evidence" / "work_revenue"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "hosted_staging_acceptance_render.json"
    out_path.write_text(json.dumps(evidence, indent=2, sort_keys=True))
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0 if evidence["status"] == "HOSTED_CYCLES_OBSERVED" else 4


if __name__ == "__main__":
    raise SystemExit(main())
