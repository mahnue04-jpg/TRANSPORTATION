"""SAM.gov Get Opportunities Public API adapter.

Uses SAM_GOV_API_KEY when present. Fail closed without inventing listings.
Never marks opportunities qualified from keyword matches alone.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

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
    redact_secret,
    result_ok,
    result_status,
)

SOURCE_ID = "sam_gov"
# Official public Get Opportunities API (api.sam.gov host returns HTTP 404).
API_URL = "https://sam.gov/api/prod/opportunities/v2/search"
PUBLIC_OPP_URL = "https://sam.gov/opp/{notice_id}/view"
_ENV_KEY = "SAM_GOV_API_KEY"

# Software / IT / admin / digital services / small-business oriented filters.
_RELEVANCE = re.compile(
    r"\b("
    r"software|information technology|\bit\b|digital|cyber|cloud|"
    r"administrative|admin(?:istrative)? support|document|records|"
    r"data (?:entry|cleanup|support|management)|research|reporting|"
    r"workflow|automation|api|web (?:development|services)|"
    r"program support|management support|business operations|"
    r"technical writing|clerical|office support|virtual assistant|"
    r"small business|set[- ]aside"
    r")\b",
    re.I,
)

_HARD_REJECT = re.compile(
    r"\b("
    r"construction|renovation|demolition|janitorial|custodial|"
    r"security guard|registered nurse|nursing|electrician|plumbing|"
    r"hvac|truck driving|weapons|ammunition|facility maintenance|"
    r"roofing|paving|asphalt|pest control"
    r")\b",
    re.I,
)


def _api_key() -> str | None:
    key = str(os.environ.get(_ENV_KEY) or "").strip()
    return key or None


def sam_gov_key_configured() -> bool:
    return _api_key() is not None


def _pop_name(node: Any) -> str:
    if isinstance(node, dict):
        return str(node.get("name") or node.get("code") or "").strip()
    return str(node or "").strip()


def _format_place(raw: Any) -> str:
    if not isinstance(raw, dict):
        return ""
    parts = [
        _pop_name(raw.get("city")),
        _pop_name(raw.get("state")),
        str(raw.get("zip") or "").strip(),
        _pop_name(raw.get("country")),
    ]
    return ", ".join(part for part in parts if part)


def _award_compensation(award: Any) -> tuple[str | None, bool]:
    if not isinstance(award, dict):
        return None, False
    amount = award.get("amount")
    if amount is None or amount == "":
        return None, False
    try:
        return f"${float(amount):,.2f} award", True
    except (TypeError, ValueError):
        text = str(amount).strip()
        return (text, True) if text else (None, False)


def _extract_contacts(raw: dict[str, Any]) -> list[dict[str, str]]:
    contacts: list[dict[str, str]] = []
    for key in ("pointOfContact", "officeAddress"):
        nodes = raw.get(key)
        if isinstance(nodes, dict):
            nodes = [nodes]
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            row = {
                "name": str(node.get("fullName") or node.get("name") or "").strip(),
                "email": str(node.get("email") or "").strip(),
                "phone": str(node.get("phone") or node.get("phoneNumber") or "").strip(),
                "title": str(node.get("title") or "").strip(),
            }
            if any(row.values()):
                contacts.append({k: v for k, v in row.items() if v})
    return contacts[:8]


def _digitally_relevant(title: str, blob: str) -> bool:
    if _HARD_REJECT.search(title):
        return False
    if _HARD_REJECT.search(blob) and not _RELEVANCE.search(title):
        return False
    return bool(_RELEVANCE.search(blob))


def parse_sam_opportunity(raw: dict[str, Any], *, enforce_relevance: bool = True) -> NormalizedOpportunity | None:
    """Parse one SAM.gov opportunity payload. Returns None when incomplete or irrelevant."""
    if not isinstance(raw, dict):
        return None
    notice_id = str(raw.get("noticeId") or "").strip()
    title = clean_text(raw.get("title"), limit=500)
    if not notice_id or not title:
        return None

    desc_raw = str(raw.get("description") or "").strip()
    if desc_raw.lower().startswith("http"):
        desc_text = ""
    else:
        desc_text = clean_text(desc_raw, limit=3500)

    agency = (
        str(raw.get("fullParentPathName") or "").strip()
        or str(raw.get("department") or "").strip()
        or str(raw.get("subTier") or "").strip()
        or "U.S. Government"
    )
    solicitation = str(raw.get("solicitationNumber") or "").strip() or None
    naics = str(raw.get("naicsCode") or "").strip() or None
    set_aside = (
        str(raw.get("typeOfSetAsideDescription") or raw.get("setAside") or "").strip()
        or str(raw.get("typeOfSetAside") or raw.get("setAsideCode") or "").strip()
        or None
    )
    deadline = str(raw.get("responseDeadLine") or raw.get("reponseDeadLine") or "").strip() or None
    place = _format_place(raw.get("placeOfPerformance"))
    compensation, compensation_known = _award_compensation(raw.get("award"))
    contacts = _extract_contacts(raw)

    snippet_parts = [
        title,
        f"NAICS: {naics}" if naics else "",
        f"Set-aside: {set_aside}" if set_aside else "",
        f"Agency: {agency}",
        f"Place of performance: {place}" if place else "",
        desc_text,
    ]
    snippet = clean_text(" ".join(part for part in snippet_parts if part), limit=5000)
    relevance_blob = f"{title} {desc_text} {set_aside or ''} {naics or ''}"
    if enforce_relevance and not _digitally_relevant(title, relevance_blob):
        return None

    place_lower = place.lower()
    if any(token in place_lower for token in ("remote", "virtual", "telework", "nationwide")):
        remote_status = "remote"
    else:
        remote_status = "unknown"

    fee = listing_has_application_fee(snippet)
    # Government solicitations are contracts, never employment listings.
    engagement = "contract"
    cert_restricted = bool(set_aside) or is_certification_restricted(snippet)

    return NormalizedOpportunity(
        source_id=SOURCE_ID,
        title=title,
        buyer_name=agency,
        source_url=PUBLIC_OPP_URL.format(notice_id=notice_id),
        external_id=notice_id,
        agency=agency,
        solicitation_id=solicitation,
        naics=naics,
        set_aside=set_aside,
        response_deadline=deadline,
        description_snippet=snippet,
        compensation_text=compensation,
        compensation_known=compensation_known,
        contacts=contacts,
        geography=place or "United States",
        remote_status=remote_status,
        engagement_type=engagement,
        opportunity_kind="government",
        certification_restricted=cert_restricted,
        fee_to_apply=fee,
        qualification_flags={
            "keyword_match_only": True,
            "qualified_from_keywords": False,
            "small_business_set_aside": bool(set_aside and re.search(r"small business|sba", set_aside, re.I)),
        },
        suggested_route=None,
        raw_metadata={
            "origin": "sam_gov",
            "notice_type": str(raw.get("type") or "").strip() or None,
            "active": str(raw.get("active") or "").strip() or None,
            "posted_date": str(raw.get("postedDate") or "").strip() or None,
        },
        marked_qualified=False,
    )


class SamGovDiscoverySource:
    """Read-only SAM.gov opportunities adapter."""

    source_id = SOURCE_ID
    label = "SAM.gov opportunities"

    def available(self) -> bool:
        return sam_gov_key_configured()

    def _title_term(self, query: str | None) -> str:
        cleaned = re.sub(r"\s+", " ", str(query or "").strip())
        low = cleaned.lower()
        canonical = (
            ("software", "information technology"),
            ("api", "information technology"),
            ("automation", "workflow"),
            ("administrative", "administrative support"),
            ("document", "document support"),
            ("data", "data support"),
            ("research", "research support"),
            ("digital", "digital services"),
            ("small business", "administrative support"),
        )
        for signal, term in canonical:
            if signal in low:
                return term
        tokens = [
            token
            for token in re.findall(r"[A-Za-z]{3,}", cleaned)
            if token.lower() not in {"the", "and", "for", "remote", "contractor", "freelance"}
        ]
        if not tokens:
            return "administrative support"
        return " ".join(tokens[:3])[:80]

    def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        organization_id: str | None = None,
    ) -> SourceRunResult:
        started = time.monotonic()
        key = _api_key()
        if not key:
            return result_status(
                self.source_id,
                SOURCE_AUTH_REQUIRED,
                "SAM.gov requires SAM_GOV_API_KEY. No listings were invented.",
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        capped = max(1, min(25, int(limit)))
        today = datetime.now(timezone.utc).date()
        posted_from = (today - timedelta(days=30)).strftime("%m/%d/%Y")
        posted_to = today.strftime("%m/%d/%Y")
        params = {
            "api_key": key,
            "postedFrom": posted_from,
            "postedTo": posted_to,
            "limit": min(100, max(capped * 4, 25)),
            "offset": 0,
            "ptype": "o,k,r",
            "title": self._title_term(query),
        }

        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=True) as client:
                response = client.get(
                    API_URL,
                    params=params,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                )
        except httpx.TimeoutException as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "SAM.gov request timed out.",
                error_detail=redact_secret(str(exc), key),
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "SAM.gov network error.",
                error_detail=redact_secret(str(exc), key),
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if response.status_code in {401, 403}:
            return result_status(
                self.source_id,
                SOURCE_AUTH_REQUIRED,
                "SAM.gov rejected the API key or authorization.",
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code == 429:
            return result_status(
                self.source_id,
                SOURCE_RATE_LIMITED,
                "SAM.gov rate limited the request.",
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code == 404:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "SAM.gov endpoint not found (HTTP 404). Verify API_URL uses "
                "https://sam.gov/api/prod/opportunities/v2/search — not api.sam.gov.",
                error_detail=redact_secret(response.text[:300], key),
                retryable=False,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code >= 400:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                f"SAM.gov returned HTTP {response.status_code}.",
                error_detail=redact_secret(response.text[:300], key),
                retryable=response.status_code >= 500,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        try:
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            return result_status(
                self.source_id,
                SOURCE_INVALID,
                "SAM.gov returned a non-JSON payload.",
                error_detail=redact_secret(str(exc), key),
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        rows: list[NormalizedOpportunity] = []
        seen: set[str] = set()
        for raw in list(payload.get("opportunitiesData") or []):
            parsed = parse_sam_opportunity(raw if isinstance(raw, dict) else {})
            if parsed is None:
                continue
            if parsed.fee_to_apply:
                continue
            if parsed.dedupe_key in seen:
                continue
            seen.add(parsed.dedupe_key)
            # Never leak the API key into returned records.
            if key in parsed.source_url or key in parsed.description_snippet:
                continue
            rows.append(parsed)
            if len(rows) >= capped:
                break

        return result_ok(
            self.source_id,
            rows,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
