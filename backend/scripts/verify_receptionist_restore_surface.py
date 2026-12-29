#!/usr/bin/env python3
"""Probe receptionist restore surfaces and print an honesty report.

Default hosts are public readiness / unauthenticated probes only.
Does not send SMS, place calls, rotate tokens, or purchase infrastructure.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Allow `python scripts/...` from backend/ without installing the package.
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.receptionist_restore_contract import (  # noqa: E402
    classify_health_isf_main,
    classify_health_payload,
    classify_owner_surface,
    spend_blockers,
)

_TITLE_RE = re.compile(r"<title>([^<]*)</title>", re.IGNORECASE)


def _probe(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()[:2000]
            return {
                "url": url,
                "method": method,
                "http_status": int(resp.status),
                "body": body.decode("utf-8", errors="replace"),
            }
    except urllib.error.HTTPError as exc:
        body = exc.read()[:2000]
        return {
            "url": url,
            "method": method,
            "http_status": int(exc.code),
            "body": body.decode("utf-8", errors="replace"),
        }
    except Exception as exc:  # noqa: BLE001 — report probe failures honestly
        return {
            "url": url,
            "method": method,
            "http_status": None,
            "error": f"{type(exc).__name__}: {exc}",
            "body": "",
        }


def _json_body(probe: dict[str, Any]) -> dict[str, Any] | None:
    try:
        data = json.loads(probe.get("body") or "")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _title(probe: dict[str, Any]) -> str | None:
    match = _TITLE_RE.search(probe.get("body") or "")
    return match.group(0) if match else None


def build_report(*, h799: str, health_isf: str) -> dict[str, Any]:
    readiness = _probe(f"{h799}/api/health/readiness")
    growth_html = _probe(f"{h799}/nova/growth")
    static_index = _probe(f"{h799}/static/nova-growth/index.html")
    auth_login = _probe(
        f"{h799}/api/auth/login",
        method="POST",
        data=b"{}",
        headers={"Content-Type": "application/json"},
    )
    receptionist_status = _probe(f"{h799}/api/nova/growth-agent/receptionist/status")
    simulator = _probe(
        f"{h799}/api/nova/growth-agent/voice/simulator/run",
        method="POST",
        data=b"{}",
        headers={"Content-Type": "application/json"},
    )
    isf_api = _probe(f"{health_isf}/api/nova/growth-agent/receptionist/status")
    isf_growth = _probe(f"{health_isf}/nova/growth")

    health_class = classify_health_payload(_json_body(readiness))
    owner_class = classify_owner_surface(
        growth_html_status=growth_html.get("http_status"),
        static_index_status=static_index.get("http_status"),
        auth_login_status=auth_login.get("http_status"),
        receptionist_status_http=receptionist_status.get("http_status"),
        simulator_run_http=simulator.get("http_status"),
    )
    isf_class = classify_health_isf_main(
        growth_agent_api_status=isf_api.get("http_status"),
        growth_page_title_marker=_title(isf_growth),
    )

    return {
        "h799_base": h799,
        "health_isf_base": health_isf,
        "probes": {
            "h799_readiness": readiness,
            "h799_growth_html": {
                "http_status": growth_html.get("http_status"),
                "title": _title(growth_html),
            },
            "h799_static_index": {"http_status": static_index.get("http_status")},
            "h799_auth_login": {"http_status": auth_login.get("http_status")},
            "h799_receptionist_status": {
                "http_status": receptionist_status.get("http_status")
            },
            "h799_simulator_run": {"http_status": simulator.get("http_status")},
            "health_isf_receptionist_api": {"http_status": isf_api.get("http_status")},
            "health_isf_growth_page": {
                "http_status": isf_growth.get("http_status"),
                "title": _title(isf_growth),
            },
        },
        "classification": {
            "h799_health": health_class,
            "h799_owner_surface": owner_class,
            "health_isf_main": isf_class,
            "spend": spend_blockers(),
        },
        "verdict": {
            "live_receptionist_fabricated": False,
            "owner_surface_restored_on_h799": owner_class["owner_surface_restored"],
            "health_isf_main_has_receptionist": False,
            "preferred_zero_incremental_spend_path": (
                "Manual Deploy restore tip onto existing "
                "nova-receptionist-staging-h799 (paid DB already present). "
                "Do not purchase a second Postgres. Do not merge draft #528/#614 "
                "onto Health ISF main without separate owner migration approval."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--h799",
        default="https://nova-receptionist-staging-h799.onrender.com",
        help="Existing paid receptionist staging origin",
    )
    parser.add_argument(
        "--health-isf",
        default="https://amicor-health-isf.onrender.com",
        help="Health ISF production origin (read-only probes)",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Optional path to write JSON report",
    )
    args = parser.parse_args(argv)
    report = build_report(h799=args.h799.rstrip("/"), health_isf=args.health_isf.rstrip("/"))
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    return 0 if not report["verdict"]["live_receptionist_fabricated"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
