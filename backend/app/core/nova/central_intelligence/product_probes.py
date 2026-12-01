"""Safe read-only functional probes for registered AMICOR products.

Does not mutate production data, send mail, publish, charge, or hit paid Maps.
Registry presence and database availability alone are never treated as operational proof.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import requests
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.product_registry import list_products

_TIMEOUT = 8
_PROTECTED = frozenset({"amicor_health", "amicor_delivery"})


def _http_probes_enabled() -> bool:
    """Skip outbound HTTP during unit tests; allow safe HEAD/GET against own host otherwise."""
    if str(os.getenv("TESTING") or "").strip().lower() in {"1", "true", "yes"}:
        return False
    if str(os.getenv("NOVA_CI_PRODUCT_HTTP_PROBES") or "true").strip().lower() in {"0", "false", "no"}:
        return False
    return True

# Product id -> expected FastAPI route prefixes / page paths (mounted in this app).
_ROUTE_EXPECTATIONS: dict[str, dict[str, Any]] = {
    "nova_central_intelligence": {
        "api_prefixes": ["/api/nova/central-intelligence"],
        "page_paths": ["/nova/central-intelligence"],
        "hosted_on_growth_ci": True,
    },
    "nova_operations": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/anonymous-operations", "/nova/anonymous-agent"],
        "hosted_on_growth_ci": True,
        "payment_fulfillment": "supervised_fulfillment_gated",
    },
    "nova_growth": {
        "api_prefixes": ["/api/nova/growth"],
        "page_paths": ["/nova/growth/owner", "/nova/growth"],
        "hosted_on_growth_ci": True,
    },
    "nova_work_revenue": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/work"],
        "hosted_on_growth_ci": True,
    },
    "nova_creative": {
        "api_prefixes": ["/api/nova/creative"],
        "page_paths": ["/nova/creative"],
        "hosted_on_growth_ci": True,
    },
    "nova_casting": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/creative"],
        "hosted_on_growth_ci": True,
        "classification": "preview",
    },
    "ask_nova": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/today"],
        "hosted_on_growth_ci": True,
    },
    "nova_today": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/today"],
        "hosted_on_growth_ci": True,
    },
    "voiceledger_pro": {
        "api_prefixes": ["/api"],
        "page_paths": ["/nova/voice"],
        "hosted_on_growth_ci": True,
    },
    "nova_home_hub": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova"],
        "hosted_on_growth_ci": True,
    },
    "nova_workspace": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/workspace"],
        "hosted_on_growth_ci": True,
    },
    "nova_synapse": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/synapse"],
        "hosted_on_growth_ci": True,
    },
    "nova_communications": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/communications"],
        "hosted_on_growth_ci": True,
    },
    "nova_government": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/government"],
        "hosted_on_growth_ci": True,
    },
    "nova_business": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/business"],
        "hosted_on_growth_ci": True,
    },
    "nova_marketplace": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/marketplace"],
        "hosted_on_growth_ci": True,
    },
    "nova_accounting": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/accounting"],
        "hosted_on_growth_ci": True,
    },
    "nova_payments": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/payments/readiness"],
        "hosted_on_growth_ci": True,
    },
    "nova_freight": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/freight"],
        "hosted_on_growth_ci": True,
    },
    "nova_signup": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/signup"],
        "hosted_on_growth_ci": True,
    },
    "nova_snap": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/workspace"],
        "hosted_on_growth_ci": True,
        "classification": "development",
    },
    "nova_v3_lab": {
        "api_prefixes": ["/api/nova"],
        "page_paths": ["/nova/v3-lab"],
        "hosted_on_growth_ci": True,
        "classification": "development",
    },
    "nova_master_demo": {
        "api_prefixes": [],
        "page_paths": ["/nova/master-demo"],
        "hosted_on_growth_ci": True,
        "classification": "preview",
    },
    "cfss_budget_copilot": {
        "api_prefixes": [],
        "page_paths": ["/health-isf"],
        "hosted_on_growth_ci": False,
        "classification": "preview",
        "protected_read_only": True,
    },
    "lifesaver_ai_care_cloud": {
        "classification": "future",
    },
    "amicor_farm": {"classification": "future"},
    "amicor_nova_smart_glasses": {"classification": "future"},
    "amicor_health": {
        "page_paths": ["/health-isf"],
        "hosted_on_growth_ci": False,
        "classification": "protected",
        "protected_read_only": True,
    },
    "amicor_delivery": {
        "page_paths": ["/ops-shell"],
        "hosted_on_growth_ci": False,
        "classification": "protected",
        "protected_read_only": True,
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _service_version() -> dict[str, Any]:
    sha = (
        str(os.getenv("RENDER_GIT_COMMIT") or "").strip()
        or str(os.getenv("NOVA_GA_APPROVED_PRODUCTION_SHA") or "").strip()
        or None
    )
    return {
        "status": "known" if sha else "unknown",
        "commit_sha": sha,
        "service": "nova-growth-validation-490" if sha else None,
        "note": "Service-level deploy SHA — not a per-product version unless hosted on Growth/CI",
    }


def _public_base() -> str:
    return (
        str(os.getenv("RENDER_EXTERNAL_URL") or "").strip()
        or str(os.getenv("AMICOR_PUBLIC_URL") or "").strip()
        or "https://nova-growth-validation-490.onrender.com"
    ).rstrip("/")


def _collect_route_paths() -> set[str]:
    try:
        from app.main import app

        paths: set[str] = set()
        for route in getattr(app, "routes", []) or []:
            path = getattr(route, "path", None)
            if isinstance(path, str) and path:
                paths.add(path)
        return paths
    except Exception:
        return set()


def _route_registered(expectations: dict[str, Any], mounted: set[str]) -> dict[str, Any]:
    prefixes = list(expectations.get("api_prefixes") or [])
    pages = list(expectations.get("page_paths") or [])
    api_hits = []
    for prefix in prefixes:
        api_hits.append(
            {
                "prefix": prefix,
                "registered": any(p == prefix or p.startswith(prefix.rstrip("/") + "/") for p in mounted),
            }
        )
    page_hits = []
    for page in pages:
        page_hits.append(
            {
                "path": page,
                "registered": page in mounted or any(p.startswith(page) for p in mounted),
            }
        )
    api_ok = all(h["registered"] for h in api_hits) if api_hits else None
    page_ok = all(h["registered"] for h in page_hits) if page_hits else None
    return {
        "api_route_checks": api_hits,
        "page_route_checks": page_hits,
        "api_routes_registered": api_ok,
        "page_routes_registered": page_ok,
    }


def _http_probe(path: str) -> dict[str, Any]:
    """Read-only HTTP probe — HEAD then GET fallback. Never posts or mutates."""
    url = _public_base() + path
    try:
        res = requests.head(url, timeout=_TIMEOUT, allow_redirects=True)
        status = res.status_code
        if status in {405, 501}:
            res = requests.get(url, timeout=_TIMEOUT, allow_redirects=True)
            status = res.status_code
        return {
            "url": url,
            "http_status": status,
            "reachable": status < 500,
            "auth_wall_or_ok": status in {200, 301, 302, 303, 307, 308, 401, 403},
            "method": res.request.method if res.request else "HEAD",
        }
    except requests.RequestException as exc:
        return {
            "url": url,
            "http_status": None,
            "reachable": False,
            "auth_wall_or_ok": False,
            "error": type(exc).__name__,
        }


def probe_product(product: dict[str, Any], *, mounted_routes: set[str] | None = None) -> dict[str, Any]:
    pid = str(product.get("id") or "")
    expectations = _ROUTE_EXPECTATIONS.get(pid) or {}
    classification = expectations.get("classification") or product.get("connection")
    verified_at = _utc_now()
    version = _service_version() if expectations.get("hosted_on_growth_ci") else {
        "status": "unknown",
        "commit_sha": None,
        "note": "Not attributed to Growth/CI service deploy SHA",
    }

    if pid in _PROTECTED or classification == "protected" or product.get("connection") == "frozen":
        return {
            "id": pid,
            "name": product.get("name"),
            "probe_status": "protected_read_only",
            "functional_health": {
                "status": "protected_production",
                "detail": "Protected production — CI performs no mutating probes",
                "assumed_online": False,
            },
            "production_deployment_and_version": version if expectations.get("hosted_on_growth_ci") else {
                "status": "protected_external",
                "commit_sha": None,
                "note": "External protected surface; version not claimed from Growth/CI",
            },
            "http_probes": [],
            "route_evidence": _route_registered(expectations, mounted_routes or set()),
            "authorized_integration_status": "protected_no_ci_mutation",
            "payment_and_fulfillment_readiness": {
                "status": "not_applicable" if pid != "nova_operations" else "supervised_fulfillment_gated",
                "detail": "Protected product billing isolated from CI",
            },
            "last_verification_timestamp": verified_at,
            "evidence_references": ["protected_classification", "no_mutating_probe"],
            "commercial_availability": "protected",
            "supervised_operation": False,
            "autonomous_execution": False,
        }

    if classification == "future" or product.get("connection") == "future":
        return {
            "id": pid,
            "name": product.get("name"),
            "probe_status": "not_built",
            "functional_health": {"status": "not_built", "detail": "Future concept — no probe", "assumed_online": False},
            "production_deployment_and_version": {"status": "not_applicable", "commit_sha": None},
            "http_probes": [],
            "route_evidence": {},
            "authorized_integration_status": "not_applicable",
            "payment_and_fulfillment_readiness": {"status": "not_applicable"},
            "last_verification_timestamp": verified_at,
            "evidence_references": ["future_classification"],
            "commercial_availability": "future",
            "supervised_operation": False,
            "autonomous_execution": False,
        }

    mounted = mounted_routes if mounted_routes is not None else _collect_route_paths()
    routes = _route_registered(expectations, mounted)
    http_results = []
    # Only probe paths for products hosted on this Growth/CI runtime (safe, same host).
    if (
        _http_probes_enabled()
        and expectations.get("hosted_on_growth_ci")
        and not expectations.get("protected_read_only")
    ):
        for path in list(expectations.get("page_paths") or [])[:2]:
            http_results.append(_http_probe(path))

    reachable = [r for r in http_results if r.get("auth_wall_or_ok")]
    routes_ok = routes.get("page_routes_registered") is True or routes.get("api_routes_registered") is True
    is_preview = classification in {"preview", "development"} or product.get("connection") in {"preview", "development"}
    if is_preview:
        # Preserve preview/development classification — surface reachability is not production readiness.
        health_status = "not_production_ready"
        detail = (
            f"Classification={classification or product.get('connection')}; "
            "preview/development surfaces may respond but are not production-verified commercial operations"
        )
        if reachable or routes_ok:
            detail += "; route/HTTP evidence recorded without upgrading classification"
    elif reachable and routes_ok:
        health_status = "verified_operational"
        detail = "Route registration verified and HTTP probe returned auth-wall or success"
    elif reachable or routes_ok:
        health_status = "partially_verified"
        detail = "Partial evidence: routes and/or HTTP probe succeeded; not full business capability proof"
    else:
        health_status = "unverified"
        detail = "No successful route/HTTP evidence — registry entry alone is insufficient"

    payment = {"status": "unknown", "detail": "No payment evidence from probe"}
    if pid == "nova_operations":
        payment = {
            "status": "supervised_fulfillment_gated",
            "detail": "Operations supports supervised fulfillment/workflow surfaces; live customer charges and unsupervised fulfillment remain off",
            "live_charges": False,
            "synthetic_fulfillment_gated": True,
            "execution_from_ci": "supervised_only",
        }
    elif pid in {"nova_payments", "nova_signup", "nova_marketplace"}:
        payment = {
            "status": "readiness_surface",
            "detail": "Payments/signup readiness surfaces present; unauthorized charges disabled",
            "live_charges": False,
        }
    elif pid in {"nova_growth", "nova_work_revenue", "nova_central_intelligence"}:
        payment = {"status": "not_applicable", "detail": "Not a payment product"}

    return {
        "id": pid,
        "name": product.get("name"),
        "probe_status": health_status,
        "functional_health": {
            "status": health_status,
            "detail": detail,
            "assumed_online": False,
            "evidence_refs": ["route_registration", "http_probe"] if (reachable or routes_ok) else ["insufficient_evidence"],
        },
        "production_deployment_and_version": version,
        "http_probes": http_results,
        "route_evidence": routes,
        "authorized_integration_status": (
            "integrated_partial"
            if health_status == "partially_verified"
            else "integrated"
            if health_status == "verified_operational"
            else "unverified"
        ),
        "payment_and_fulfillment_readiness": payment,
        "last_verification_timestamp": verified_at,
        "evidence_references": [
            "product_probes",
            *(["http_probe"] if http_results else []),
            *(["route_registration"] if mounted else []),
            *(["service_commit"] if version.get("commit_sha") else []),
        ],
        "access_path_verified": bool(reachable) or routes.get("page_routes_registered") is True,
        "working_product_access_link": (product.get("path") if (reachable or routes_ok) else product.get("path")),
        "commercial_availability": product.get("audience") or "unknown",
        "supervised_operation": pid in {"nova_operations", "nova_growth", "nova_work_revenue", "nova_central_intelligence"},
        "autonomous_execution": pid in {"nova_growth", "nova_work_revenue", "nova_central_intelligence"},
        "verified_revenue_claim": False,
    }


def run_product_health_probes(*, db: Session | None = None, organization_id: str | None = None) -> dict[str, Any]:
    """Execute safe probes for all registered products and optionally persist evidence."""
    _ = organization_id
    mounted = _collect_route_paths()
    products = list_products(include_future=True, db=db)
    results = [probe_product(p, mounted_routes=mounted) for p in products]
    summary = {
        "generated_at_utc": _utc_now(),
        "probed_count": len(results),
        "verified_operational": sum(1 for r in results if (r.get("functional_health") or {}).get("status") == "verified_operational"),
        "partially_verified": sum(1 for r in results if (r.get("functional_health") or {}).get("status") == "partially_verified"),
        "unverified": sum(1 for r in results if (r.get("functional_health") or {}).get("status") == "unverified"),
        "protected": sum(1 for r in results if (r.get("functional_health") or {}).get("status") == "protected_production"),
        "not_built": sum(1 for r in results if (r.get("functional_health") or {}).get("status") == "not_built"),
        "service_version": _service_version(),
        "products": results,
        "mutating_actions": False,
        "charge": False,
        "live_email": False,
        "publish": False,
    }
    if db is not None and organization_id:
        try:
            from sqlalchemy import inspect

            if inspect(db.get_bind()).has_table("nova_ga_audit_events"):
                from app.core.nova.growth_agent.service import GrowthAgentService

                GrowthAgentService(db).audit(
                    organization_id,
                    action="central_intelligence.product_health_probe",
                    entity_type="ci_product_health",
                    entity_id=organization_id,
                    actor_user_id="ci-product-health",
                    summary=f"Product health probes: verified={summary['verified_operational']} partial={summary['partially_verified']}",
                    payload={
                        "verified_operational": summary["verified_operational"],
                        "partially_verified": summary["partially_verified"],
                        "unverified": summary["unverified"],
                        "protected": summary["protected"],
                        "probed_count": summary["probed_count"],
                        "service_version": summary["service_version"],
                        "generated_at_utc": summary["generated_at_utc"],
                    },
                )
                db.commit()
                summary["persisted_audit"] = True
        except Exception:
            summary["persisted_audit"] = False
    return summary
