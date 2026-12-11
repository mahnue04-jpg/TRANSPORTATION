"""Commercial buyer RFP / vendor solicitation discovery from public sources only.

Prioritizes verified purchasing intent. Does not scrape company directories.
Fail closed when no documented public API/feed is configured.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.nova.work_revenue.discovery.base import (
    DEFAULT_TIMEOUT_SECONDS,
    SOURCE_AUTH_REQUIRED,
    SOURCE_INVALID,
    SOURCE_RATE_LIMITED,
    SOURCE_UNAVAILABLE,
    USER_AGENT,
    NormalizedOpportunity,
    SourceRunResult,
    clean_text,
    is_certification_restricted,
    listing_has_application_fee,
    result_ok,
    result_status,
)

SOURCE_ID = "commercial_buyers"

# Purchasing-intent language. Directory/about-us pages without these are rejected.
_PURCHASING_INTENT = re.compile(
    r"\b("
    r"rfp|rfq|rfi|request for (?:proposal|quote|quotation|information)|"
    r"solicitation|vendor (?:request|solicitation|opportunity)|"
    r"purchase request|invitation to (?:bid|tender)|itt\b|"
    r"seeking (?:vendors?|suppliers?|contractors?)|"
    r"statements? of work|sow\b"
    r")\b",
    re.I,
)

_DIRECTORY_REJECT = re.compile(
    r"\b("
    r"about us|our team|careers home|company directory|vendor directory|"
    r"supplier list|meet the team|corporate overview"
    r")\b",
    re.I,
)


def _configured_public_api() -> tuple[str | None, str | None]:
    url = str(os.environ.get("WR_COMMERCIAL_RFP_API_URL") or "").strip()
    key = str(os.environ.get("WR_COMMERCIAL_RFP_API_KEY") or "").strip() or None
    return (url or None, key)


def commercial_public_api_configured() -> bool:
    url, _key = _configured_public_api()
    return bool(url)


def _looks_like_purchasing_intent(title: str, description: str) -> bool:
    blob = f"{title} {description}"
    if _DIRECTORY_REJECT.search(blob) and not _PURCHASING_INTENT.search(blob):
        return False
    return bool(_PURCHASING_INTENT.search(blob))


def parse_commercial_rfp_item(raw: dict[str, Any]) -> NormalizedOpportunity | None:
    """Parse one public commercial buyer RFP / solicitation item."""
    if not isinstance(raw, dict):
        return None
    title = clean_text(raw.get("title") or raw.get("name") or raw.get("opportunity_title"), limit=500)
    buyer = clean_text(
        raw.get("buyer")
        or raw.get("company_name")
        or raw.get("organization")
        or raw.get("client"),
        limit=300,
    )
    url = str(raw.get("url") or raw.get("source_url") or raw.get("link") or "").strip()
    if not title or not buyer or not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None

    description = clean_text(
        raw.get("description") or raw.get("summary") or raw.get("body") or title,
        limit=5000,
    )
    if not _looks_like_purchasing_intent(title, description):
        return None
    if listing_has_application_fee(f"{title} {description}"):
        return None

    external_id = str(raw.get("id") or raw.get("external_id") or "").strip() or None
    deadline = str(raw.get("deadline") or raw.get("response_deadline") or "").strip() or None
    compensation = str(raw.get("budget") or raw.get("compensation") or "").strip() or None
    cert = is_certification_restricted(f"{title} {description}")

    return NormalizedOpportunity(
        source_id=SOURCE_ID,
        title=title,
        buyer_name=buyer,
        source_url=url,
        external_id=external_id,
        agency=buyer,
        solicitation_id=external_id,
        response_deadline=deadline,
        description_snippet=description,
        compensation_text=compensation,
        compensation_known=bool(compensation),
        geography=str(raw.get("geography") or raw.get("location") or ""),
        remote_status=str(raw.get("remote_status") or "unknown"),
        engagement_type="contract",
        opportunity_kind="commercial_rfp",
        certification_restricted=cert,
        fee_to_apply=False,
        qualification_flags={
            "verified_purchasing_intent": True,
            "directory_listing": False,
            "qualified_from_keywords": False,
            "certification_restricted": cert,
        },
        suggested_route="subcontract" if cert else None,
        raw_metadata={
            "origin": "commercial_public_rfp_api",
            "published": str(raw.get("published_at") or raw.get("publication_date") or "") or None,
        },
        marked_qualified=False,
    )


def parse_commercial_payload(payload: Any, *, limit: int = 10) -> list[NormalizedOpportunity]:
    if isinstance(payload, dict):
        rows_raw = (
            payload.get("opportunities")
            or payload.get("results")
            or payload.get("items")
            or payload.get("rfps")
            or payload.get("data")
            or []
        )
    elif isinstance(payload, list):
        rows_raw = payload
    else:
        rows_raw = []

    out: list[NormalizedOpportunity] = []
    seen: set[str] = set()
    for raw in rows_raw:
        parsed = parse_commercial_rfp_item(raw if isinstance(raw, dict) else {})
        if parsed is None:
            continue
        if parsed.dedupe_key in seen:
            continue
        seen.add(parsed.dedupe_key)
        out.append(parsed)
        if len(out) >= limit:
            break
    return out


class CommercialBuyersDiscoverySource:
    """Public commercial buyer RFP adapter. No directory scraping."""

    source_id = SOURCE_ID
    label = "Commercial buyer RFPs (public APIs only)"

    def available(self) -> bool:
        return commercial_public_api_configured()

    def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        organization_id: str | None = None,
    ) -> SourceRunResult:
        started = time.monotonic()
        url, api_key = _configured_public_api()
        if not url:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                (
                    "No public commercial RFP API configured "
                    "(set WR_COMMERCIAL_RFP_API_URL). "
                    "Company directories are not scraped and no listings were invented."
                ),
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        capped = max(1, min(25, int(limit)))
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        params: dict[str, Any] = {"limit": capped}
        if query:
            params["q"] = str(query)[:160]
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=True) as client:
                response = client.get(url, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Commercial RFP API timed out.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Commercial RFP API network error.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if response.status_code in {401, 403}:
            return result_status(
                self.source_id,
                SOURCE_AUTH_REQUIRED,
                "Commercial RFP API requires authentication.",
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code == 429:
            return result_status(
                self.source_id,
                SOURCE_RATE_LIMITED,
                "Commercial RFP API rate limited the request.",
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code >= 400:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                f"Commercial RFP API returned HTTP {response.status_code}.",
                error_detail=response.text[:300],
                retryable=response.status_code >= 500,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        try:
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            return result_status(
                self.source_id,
                SOURCE_INVALID,
                "Commercial RFP API returned non-JSON content.",
                error_detail=str(exc)[:300],
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        rows = parse_commercial_payload(payload, limit=capped)
        return result_ok(
            self.source_id,
            rows,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
