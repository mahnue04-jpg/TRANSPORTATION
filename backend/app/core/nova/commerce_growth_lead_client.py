"""Restricted, read-only commercial inquiry aggregate client."""
import json
import re
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from .commerce_growth_lead_summary import review_lead_summary

ENDPOINT = "https://getamicor.com/api/commercial-lead-summary"
STAGING_ENDPOINT = "https://getamicor.com/api/commercial-lead-summary-staging"
MAX_BYTES = 16384

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def fetch(secret, *, endpoint=ENDPOINT):
    if endpoint not in (ENDPOINT, STAGING_ENDPOINT):
        raise ValueError("Endpoint not allowed")
    request = Request(endpoint, headers={"Authorization": "Bearer " + secret,
        "Accept": "application/json", "Accept-Encoding": "identity"}, method="GET")
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
        if (response.geturl() != endpoint or response.status != 200
                or response.headers.get_content_type() != "application/json"
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise ValueError("Unexpected response")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Response too large")
        return json.loads(raw)

def observe_leads(*, secret="", enabled=False, allow_live_read=False, fetcher=None, staging=False, allow_staging_read=False):
    if enabled is not True:
        return {"status": "DISABLED"}
    if type(staging) is not bool:
        return {"status": "CONFIGURATION_REQUIRED"}
    if ((allow_staging_read is not True if staging else allow_live_read is not True) or not isinstance(secret, str)
            or re.fullmatch(r"[a-f0-9]{64}", secret) is None):
        return {"status": "CONFIGURATION_REQUIRED"}
    try:
        snapshot = fetcher(secret) if fetcher is not None else (fetch(secret, endpoint=STAGING_ENDPOINT) if staging else fetch(secret))
        expected_mode = "staging_machine_aggregate" if staging else "machine_authenticated_aggregate"
        if not isinstance(snapshot, dict) or snapshot.get("mode") != expected_mode:
            raise ValueError("Unexpected envelope")
        # Reuse the strict aggregate schema; supplied evidence is never itself authentication.
        report = review_lead_summary({**snapshot, "mode": "owner_authenticated_aggregate"})
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        return {"status": "FETCH_OR_PARSE_FAILED", "source_authentication_performed": False,
                "external_actions_authorized": False}
    return {**report, "status": "OBSERVED", "review_status": report["status"],
            "source_mode": ("staging_endpoint_response" if staging else "machine_endpoint_response") if fetcher is None else "injected_fixture",
            "staging_data": staging,
            "source_authentication_performed": fetcher is None,
            "unique_buyers_verified": False, "revenue_verified": False,
            "external_actions_authorized": False}
