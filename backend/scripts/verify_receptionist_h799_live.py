#!/usr/bin/env python3
"""Post-deploy probes for nova-receptionist-staging-h799 owner surface."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def _get(url: str, method: str = "GET", body: bytes | None = None) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--base",
        default="https://nova-receptionist-staging-h799.onrender.com",
    )
    parser.add_argument(
        "--enterprise",
        default="https://amicor-health-isf.onrender.com",
    )
    parser.add_argument(
        "--expect-commit",
        default="28a54bafea83cf06f97eaf8f60d5fb395302a583",
    )
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    expect = args.expect_commit.strip().lower()[:12]

    chicago = datetime.now(ZoneInfo("America/Chicago")).isoformat()
    rows: list[dict] = []

    def add(name: str, ok: bool, **extra: object) -> None:
        rows.append({"name": name, "ok": ok, **extra})

    code, body = _get(f"{base}/api/health/readiness")
    commit = ""
    try:
        payload = json.loads(body)
        commit = str(payload.get("commit") or "")
    except Exception:
        payload = {}
    add(
        "readiness",
        code == 200 and (not expect or commit.startswith(expect[:12]) or commit.startswith(expect)),
        http=code,
        commit=commit,
        body=payload if isinstance(payload, dict) else body[:200],
    )

    code, body = _get(f"{base}/nova/growth")
    add("owner_ui", code == 200 and ("html" in body[:200].lower() or "<!doctype" in body[:32].lower()), http=code)

    code, body = _get(f"{base}/api/auth/login", method="POST", body=b"{}")
    add("login_route_present", code != 404, http=code, snippet=body[:120])

    code, body = _get(f"{base}/api/auth/me")
    add("me_auth_required", code in {401, 403}, http=code)

    code, body = _get(f"{base}/api/auth/register", method="POST", body=b"{}")
    add("register_restricted", code == 404, http=code)

    code, body = _get(f"{base}/api/nova/growth-agent/receptionist/status")
    add("protected_status", code in {401, 403}, http=code, snippet=body[:120])

    code, body = _get(f"{args.enterprise.rstrip('/')}/api/enterprise/nova-growth/auth-metadata")
    ent_ok = False
    ent = {}
    if code == 200:
        try:
            ent = json.loads(body)
            po = ent.get("production_owner") or {}
            ent_ok = bool(po.get("connected")) and po.get("matched_code") in {
                "AMICOR-DEFAULT",
                "AMICOR-ISF",
            }
        except Exception:
            ent_ok = False
    add("enterprise_owner", ent_ok, http=code, production_owner=ent.get("production_owner"))

    report = {
        "captured_at_chicago": chicago,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "base": base,
        "expect_commit": args.expect_commit,
        "results": rows,
        "all_ok": all(r["ok"] for r in rows),
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
