#!/usr/bin/env python3
"""One-shot update + Manual Deploy for existing nova-receptionist-staging-h799.

Requires RENDER_API_KEY from Saye's authorized Render workspace.
Does not create services, rotate secrets, or change DATABASE_URL / startCommand.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

SERVICE_ID = "srv-dbtka2ei0phs73dk80dg"
API = "https://api.render.com/v1"


def _req(method: str, path: str, token: str, body: dict | None = None) -> tuple[int, dict | list | str]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        f"{API}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed: dict | list | str = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = raw
            return resp.status, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = raw
        return exc.code, parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--commit",
        default="28a54bafea83cf06f97eaf8f60d5fb395302a583",
        help="Full 40-char SHA for NOVA_GA_EXPECTED_GIT_COMMIT",
    )
    parser.add_argument(
        "--branch",
        default="fix/receptionist-owner-surface-20261216",
    )
    parser.add_argument("--service-id", default=SERVICE_ID)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    commit = str(args.commit).strip().lower()
    if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        print("ERROR: --commit must be a full 40-character hex SHA", file=sys.stderr)
        return 2

    token = str(os.environ.get("RENDER_API_KEY") or "").strip()
    if not token and not args.dry_run:
        print(
            "ERROR: RENDER_API_KEY not set. Add Saye workspace API key, then re-run.",
            file=sys.stderr,
        )
        return 3

    print(f"service={args.service_id} branch={args.branch} commit={commit}")

    # 1) Set branch (preserve other fields via PATCH)
    branch_body = {"branch": args.branch}
    if args.dry_run:
        print("DRY-RUN PATCH service branch", branch_body)
    else:
        code, payload = _req("PATCH", f"/services/{args.service_id}", token, branch_body)
        print("PATCH branch", code, json.dumps(payload)[:400])
        if code >= 300:
            return 4

    # 2) Upsert NOVA_GA_EXPECTED_GIT_COMMIT only
    env_path = f"/services/{args.service_id}/env-vars"
    code, existing = _req("GET", env_path, token)
    if code >= 300:
        print("GET env-vars failed", code, existing, file=sys.stderr)
        return 5
    env_list = existing if isinstance(existing, list) else []
    key = "NOVA_GA_EXPECTED_GIT_COMMIT"
    found = None
    for row in env_list:
        if isinstance(row, dict) and row.get("key") == key:
            found = row
            break
    env_body = {"value": commit}
    if args.dry_run:
        print("DRY-RUN upsert env", key, commit, "exists" if found else "create")
    else:
        if found and found.get("id"):
            code, payload = _req(
                "PUT",
                f"/services/{args.service_id}/env-vars/{found['id']}",
                token,
                env_body,
            )
        else:
            code, payload = _req(
                "POST",
                f"/services/{args.service_id}/env-vars",
                token,
                {"key": key, "value": commit},
            )
        print("upsert env", code, json.dumps(payload)[:400])
        if code >= 300:
            return 6

    # 3) Trigger exactly one deploy of clearCommit
    deploy_body = {"clearCache": "do_not_clear"}
    if args.dry_run:
        print("DRY-RUN POST deploy", deploy_body)
        return 0

    code, payload = _req(
        "POST",
        f"/services/{args.service_id}/deploys",
        token,
        deploy_body,
    )
    print("POST deploy", code, json.dumps(payload)[:800])
    if code >= 300:
        return 7

    deploy_id = None
    if isinstance(payload, dict):
        deploy_id = payload.get("id") or (payload.get("deploy") or {}).get("id")
    print("DEPLOYMENT_ID", deploy_id or "(unknown)")

    # Optional short poll
    if deploy_id:
        for _ in range(12):
            time.sleep(10)
            c2, st = _req("GET", f"/services/{args.service_id}/deploys/{deploy_id}", token)
            status = st.get("status") if isinstance(st, dict) else st
            print("deploy_status", c2, status)
            if status in {"live", "update_failed", "canceled", "deactivated", "build_failed"}:
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
