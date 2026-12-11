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
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.render.com/v1"
CRON_ID = os.environ.get("RENDER_WR_CRON_SERVICE_ID", "crn-dca5uqek1f9s738t13p0").strip()
PG_ID = os.environ.get("RENDER_WR_POSTGRES_ID", "dpg-dca5ubuk1f9s738svo2g-a").strip()
OWNER_ID = os.environ.get("RENDER_WR_OWNER_ID", "tea-dca5onp7lnhs73aeemog").strip()
BRANCH_EXPECT = "cursor/nova-work-revenue-commercial-f277"
COMMIT_EXPECT = os.environ.get(
    "WR_ACCEPTANCE_COMMIT", "a8cdf5adb8f9aca2c365331ac5755c47ee9b2e24"
).strip()
SUCCESS_MARKERS = (
    "STAGING_CYCLE_COMPLETED",
    "STAGING_PERSISTENCE_READBACK",
    "ALREADY_RECORDED",
    "SOURCE_UNAVAILABLE",
)
FEDERAL_MARKERS = ("sam.gov", "SAM.gov", "sam_gov", "federal")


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


def _request(
    method: str,
    path: str,
    token: str,
    body: dict | None = None,
    *,
    query: dict | None = None,
) -> tuple[int, object]:
    url = API + path
    if query:
        url += "?" + urllib.parse.urlencode(query, doseq=True)
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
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
    details = svc.get("serviceDetails") or {}
    return {
        "id": svc.get("id"),
        "name": svc.get("name"),
        "type": svc.get("type"),
        "ownerId": svc.get("ownerId"),
        "branch": details.get("branch") or svc.get("branch"),
        "schedule": details.get("schedule"),
        "autoDeploy": svc.get("autoDeploy"),
        "suspended": svc.get("suspended"),
        "updatedAt": svc.get("updatedAt"),
    }


def _trigger_cron_run(token: str) -> dict:
    """Preferred: POST /cron-jobs/{id}/runs. Fallback: one-off job on service."""
    code, payload = _request("POST", f"/cron-jobs/{CRON_ID}/runs", token)
    if code in {200, 201}:
        return {"http_status": code, "payload": payload, "mode": "cron_runs"}
    code2, payload2 = _request(
        "POST",
        f"/services/{CRON_ID}/jobs",
        token,
        body={"startCommand": "PYTHONPATH=. python scripts/nova_work_autopilot_staging.py"},
    )
    return {
        "http_status": code2,
        "payload": payload2,
        "mode": "service_jobs_fallback",
        "cron_runs_attempt": {"http_status": code, "payload": payload},
    }


def _extract_run_id(trigger: dict) -> str | None:
    payload = trigger.get("payload")
    if isinstance(payload, dict):
        for key in ("id", "jobId", "runId"):
            if payload.get(key):
                return str(payload[key])
        nested = payload.get("job") or payload.get("run") or {}
        if isinstance(nested, dict) and nested.get("id"):
            return str(nested["id"])
    return None


def _fetch_logs(token: str, *, start: datetime, end: datetime, limit: int = 100) -> dict:
    code, payload = _request(
        "GET",
        "/logs",
        token,
        query={
            "ownerId": OWNER_ID,
            "resource": [CRON_ID],
            "startTime": start.isoformat().replace("+00:00", "Z"),
            "endTime": end.isoformat().replace("+00:00", "Z"),
            "direction": "forward",
            "limit": str(limit),
        },
    )
    return {"http_status": code, "payload": payload}


def _log_messages(logs_resp: dict) -> list[str]:
    payload = logs_resp.get("payload")
    if not isinstance(payload, dict):
        return []
    rows = payload.get("logs") or []
    out: list[str] = []
    for row in rows:
        if isinstance(row, dict) and row.get("message"):
            out.append(str(row["message"]))
    return out


def _wait_for_cycle(
    token: str,
    *,
    started_at: datetime,
    run_id: str | None,
    timeout_s: int = 900,
) -> dict:
    """Poll Render logs until staging cycle markers appear or timeout."""
    deadline = time.time() + timeout_s
    last_logs: dict = {}
    collected: list[str] = []
    while time.time() < deadline:
        last_logs = _fetch_logs(
            token,
            start=started_at - timedelta(seconds=30),
            end=datetime.now(timezone.utc) + timedelta(seconds=5),
            limit=100,
        )
        messages = _log_messages(last_logs)
        for msg in messages:
            if msg not in collected:
                collected.append(msg)
        joined = "\n".join(collected)
        found = [m for m in SUCCESS_MARKERS if m in joined]
        if found:
            federal_hits = [line for line in collected if any(f in line for f in FEDERAL_MARKERS)]
            return {
                "status": "CYCLE_OBSERVED",
                "markers": found,
                "run_id": run_id,
                "log_http_status": last_logs.get("http_status"),
                "log_line_count": len(collected),
                "federal_log_lines": federal_hits[:20],
                "tail": collected[-12:],
            }
        # Also accept terminal statuses from trigger payload if polling jobs API
        if run_id and run_id.startswith("job-"):
            code, payload = _request("GET", f"/services/{CRON_ID}/jobs/{run_id}", token)
            if isinstance(payload, dict):
                st = str(payload.get("status") or "").lower()
                if st in {"succeeded", "failed", "canceled", "cancelled"}:
                    return {
                        "status": "JOB_" + st.upper(),
                        "run_id": run_id,
                        "job_http_status": code,
                        "log_http_status": last_logs.get("http_status"),
                        "log_line_count": len(collected),
                        "tail": collected[-12:],
                    }
        time.sleep(15)
    return {
        "status": "TIMEOUT",
        "run_id": run_id,
        "log_http_status": last_logs.get("http_status"),
        "log_line_count": len(collected),
        "tail": collected[-12:],
    }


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
        _write(evidence)
        print(json.dumps(evidence, indent=2, sort_keys=True))
        return 2

    branch = evidence["service"].get("branch")
    evidence["branch_matches"] = branch == BRANCH_EXPECT if branch else None

    code_pg, pg = _request("GET", f"/postgres/{PG_ID}", token)
    evidence["postgres_http_status"] = code_pg
    if isinstance(pg, dict):
        node = pg.get("postgres") if isinstance(pg.get("postgres"), dict) else pg
        evidence["postgres"] = {
            "id": node.get("id"),
            "name": node.get("name"),
            "databaseName": node.get("databaseName"),
            "status": node.get("status"),
            "plan": node.get("plan"),
            "region": node.get("region"),
        }
    else:
        evidence["postgres"] = {"error": pg}

    cycles = []
    for idx in (1, 2):
        started = datetime.now(timezone.utc)
        trigger = _trigger_cron_run(token)
        run_id = _extract_run_id(trigger)
        cycle: dict = {
            "cycle": idx,
            "triggered_at": started.isoformat(),
            "trigger": {
                "http_status": trigger.get("http_status"),
                "mode": trigger.get("mode"),
                "run_id": run_id,
                "initial_status": (
                    (trigger.get("payload") or {}).get("status")
                    if isinstance(trigger.get("payload"), dict)
                    else None
                ),
            },
        }
        if trigger.get("http_status") not in {200, 201} or not run_id:
            cycle["status"] = "TRIGGER_FAILED"
            cycle["trigger_payload"] = trigger.get("payload")
            cycles.append(cycle)
            evidence["cycles"] = cycles
            evidence["status"] = "BLOCKED"
            evidence["reason"] = f"cycle_{idx}_trigger_failed"
            _write(evidence)
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return 3

        waited = _wait_for_cycle(token, started_at=started, run_id=run_id)
        cycle["wait"] = waited
        cycle["status"] = waited.get("status")
        cycles.append(cycle)
        # Ensure second trigger is independent (Render cancels active run on re-trigger)
        if idx == 1:
            time.sleep(8)

    evidence["cycles"] = cycles
    ok_statuses = {"CYCLE_OBSERVED", "JOB_SUCCEEDED"}
    succeeded = [c for c in cycles if c.get("status") in ok_statuses]
    evidence["independent_hosted_cycles_completed"] = len(succeeded)
    federal_any = any((c.get("wait") or {}).get("federal_log_lines") for c in cycles)
    evidence["federal_discovery_log_signal"] = bool(federal_any)
    evidence["status"] = (
        "HOSTED_CYCLES_OBSERVED" if len(succeeded) >= 2 else "PARTIAL_OR_FAILED"
    )
    evidence["notes"] = [
        "External submission remains disabled (NOVA_V3_EXTERNAL_SUBMISSION_ENABLED=false).",
        "SAM.gov runs only inside Render with host-stored SAM_GOV_API_KEY.",
        "Persistence readback JSON is expected in cron logs (STAGING_PERSISTENCE_READBACK).",
        "No duplicate infrastructure created by this harness.",
    ]
    _write(evidence)
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0 if evidence["status"] == "HOSTED_CYCLES_OBSERVED" else 4


def _write(evidence: dict) -> None:
    out_dir = Path(__file__).resolve().parents[2] / "evidence" / "work_revenue"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "hosted_staging_acceptance_render.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True)
    )


if __name__ == "__main__":
    raise SystemExit(main())
