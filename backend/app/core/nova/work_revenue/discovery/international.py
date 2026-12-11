"""International public procurement discovery: World Bank + UNGM-oriented adapter.

World Bank procurement notices are public. UNGM requires registration —
without auth credentials this adapter returns AUTH_REQUIRED and invents nothing.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

from app.core.nova.work_revenue.discovery.base import (
    DEFAULT_TIMEOUT_SECONDS,
    SOURCE_AUTH_REQUIRED,
    SOURCE_INVALID,
    SOURCE_NO_RESULTS,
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

SOURCE_ID = "international"
WORLD_BANK_SOURCE_ID = "world_bank"
UNGM_SOURCE_ID = "ungm"

# Documented World Bank public procurement notices search API.
WORLD_BANK_API_URL = "https://search.worldbank.org/api/v2/procnotices"

_LOCAL_PRESENCE = re.compile(
    r"\b("
    r"local presence|local office|registered locally|in[- ]country presence|"
    r"must be (?:locally )?incorporated|physical presence in"
    r")\b",
    re.I,
)
_CITIZENSHIP = re.compile(
    r"\b("
    r"citizenship required|must be a citizen|nationals? only|citizens? only"
    r")\b",
    re.I,
)
_AUDITED_FINANCIAL = re.compile(
    r"\b("
    r"audited financial(?:s| statements)?|three years of audited|"
    r"audited accounts required"
    r")\b",
    re.I,
)
_PRIOR_CONTRACT = re.compile(
    r"\b("
    r"prior (?:contract|contracts|experience) (?:required|mandatory)|"
    r"previous (?:world bank|ungm|un) contract|"
    r"must have completed (?:similar )?contracts?"
    r")\b",
    re.I,
)


def _ungm_credentials() -> dict[str, str] | None:
    api_key = str(os.environ.get("UNGM_API_KEY") or "").strip()
    username = str(os.environ.get("UNGM_USERNAME") or "").strip()
    password = str(os.environ.get("UNGM_PASSWORD") or "").strip()
    if api_key:
        return {"api_key": api_key}
    if username and password:
        return {"username": username, "password": password}
    return None


def ungm_credentials_configured() -> bool:
    return _ungm_credentials() is not None


def extract_international_flags(text: str) -> dict[str, bool]:
    blob = str(text or "")
    return {
        "local_presence_required": bool(_LOCAL_PRESENCE.search(blob)),
        "citizenship_required": bool(_CITIZENSHIP.search(blob)),
        "audited_financials_required": bool(_AUDITED_FINANCIAL.search(blob)),
        "prior_contract_required": bool(_PRIOR_CONTRACT.search(blob)),
        "certification_restricted": is_certification_restricted(blob),
        "qualified_from_keywords": False,
    }


def suggest_route_for_flags(flags: dict[str, bool]) -> str | None:
    """When prime qualification likely fails, suggest a subcontract route."""
    prime_blockers = (
        flags.get("local_presence_required"),
        flags.get("citizenship_required"),
        flags.get("audited_financials_required"),
        flags.get("prior_contract_required"),
        flags.get("certification_restricted"),
    )
    if any(prime_blockers):
        return "subcontract"
    return None


def parse_world_bank_notice(raw: dict[str, Any]) -> NormalizedOpportunity | None:
    """Parse one World Bank procurement notice object."""
    if not isinstance(raw, dict):
        return None

    notice_id = str(
        raw.get("id")
        or raw.get("notice_id")
        or raw.get("noticeid")
        or raw.get("procurement_notice_id")
        or ""
    ).strip()
    title = clean_text(
        raw.get("title") or raw.get("project_name") or raw.get("notice_title"),
        limit=500,
    )
    if not title:
        return None

    buyer = clean_text(
        raw.get("project_ctry")
        or raw.get("country")
        or raw.get("borrower_name")
        or raw.get("organization")
        or "World Bank Borrower",
        limit=300,
    )
    url = str(
        raw.get("url")
        or raw.get("notice_url")
        or raw.get("details_url")
        or ""
    ).strip()
    if not url:
        # Without a source-provided public URL we refuse to invent a listing link.
        return None

    description = clean_text(
        raw.get("description")
        or raw.get("notice_text")
        or raw.get("project_desc")
        or raw.get("synopsis")
        or title,
        limit=5000,
    )
    deadline = str(
        raw.get("deadline_date")
        or raw.get("submission_deadline")
        or raw.get("noticedeadline")
        or ""
    ).strip() or None
    published = str(raw.get("noticedate") or raw.get("publication_date") or "").strip() or None

    flags = extract_international_flags(f"{title} {description}")
    if listing_has_application_fee(f"{title} {description}"):
        return None

    return NormalizedOpportunity(
        source_id=WORLD_BANK_SOURCE_ID,
        title=title,
        buyer_name=buyer,
        source_url=url,
        external_id=notice_id or None,
        agency=buyer,
        solicitation_id=notice_id or None,
        response_deadline=deadline,
        description_snippet=description,
        compensation_text=None,
        compensation_known=False,
        geography=str(raw.get("project_ctry") or raw.get("country") or "International"),
        remote_status="unknown",
        engagement_type="contract",
        opportunity_kind="international",
        certification_restricted=bool(flags.get("certification_restricted")),
        fee_to_apply=False,
        qualification_flags=flags,
        suggested_route=suggest_route_for_flags(flags),
        raw_metadata={
            "origin": "world_bank_procnotices",
            "published": published,
            "parent_source": SOURCE_ID,
        },
        marked_qualified=False,
    )


def parse_world_bank_payload(payload: Any, *, limit: int = 10) -> list[NormalizedOpportunity]:
    rows_raw: list[Any]
    if isinstance(payload, dict):
        rows_raw = (
            payload.get("procnotices")
            or payload.get("documents")
            or payload.get("results")
            or payload.get("response")
            or payload.get("data")
            or []
        )
        if isinstance(rows_raw, dict):
            # Some World Bank responses nest docs under an id map.
            rows_raw = list(rows_raw.values())
    elif isinstance(payload, list):
        rows_raw = payload
    else:
        rows_raw = []

    out: list[NormalizedOpportunity] = []
    seen: set[str] = set()
    for raw in rows_raw:
        parsed = parse_world_bank_notice(raw if isinstance(raw, dict) else {})
        if parsed is None:
            continue
        if parsed.dedupe_key in seen:
            continue
        seen.add(parsed.dedupe_key)
        out.append(parsed)
        if len(out) >= limit:
            break
    return out


class InternationalDiscoverySource:
    """World Bank public notices + UNGM auth-gated scaffold."""

    source_id = SOURCE_ID
    label = "International procurement (World Bank / UNGM)"

    def available(self) -> bool:
        # World Bank public API is always attemptable.
        return True

    def _run_ungm(self, *, started: float) -> SourceRunResult:
        if not ungm_credentials_configured():
            return result_status(
                UNGM_SOURCE_ID,
                SOURCE_AUTH_REQUIRED,
                (
                    "UNGM requires registration and credentials (UNGM_API_KEY or "
                    "UNGM_USERNAME/UNGM_PASSWORD). No UNGM listings were invented."
                ),
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        # Credentials exist but no vetted UNGM client is wired yet.
        return result_status(
            UNGM_SOURCE_ID,
            SOURCE_UNAVAILABLE,
            (
                "UNGM credentials are present, but the authenticated UNGM client is "
                "scaffolded only. No listings were invented."
            ),
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _run_world_bank(
        self,
        *,
        query: str | None,
        limit: int,
        started: float,
    ) -> SourceRunResult:
        capped = max(1, min(25, int(limit)))
        params = {
            "format": "json",
            "fl": "*",
            "rows": max(capped * 2, 10),
            "os": 0,
            "qterm": str(query or "software OR digital OR consulting OR administrative").strip()[:120],
        }
        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=True) as client:
                response = client.get(
                    WORLD_BANK_API_URL,
                    params=params,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                )
        except httpx.TimeoutException as exc:
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_UNAVAILABLE,
                "World Bank procurement API timed out.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_UNAVAILABLE,
                "World Bank procurement API network error.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if response.status_code in {401, 403}:
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_AUTH_REQUIRED,
                "World Bank procurement API unexpectedly required authentication.",
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code == 429:
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_RATE_LIMITED,
                "World Bank procurement API rate limited the request.",
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code >= 400:
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_UNAVAILABLE,
                f"World Bank procurement API returned HTTP {response.status_code}.",
                error_detail=response.text[:300],
                retryable=response.status_code >= 500,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        try:
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            return result_status(
                WORLD_BANK_SOURCE_ID,
                SOURCE_INVALID,
                "World Bank procurement API returned non-JSON content.",
                error_detail=str(exc)[:300],
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        rows = parse_world_bank_payload(payload, limit=capped)
        return result_ok(
            WORLD_BANK_SOURCE_ID,
            rows,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        organization_id: str | None = None,
    ) -> SourceRunResult:
        started = time.monotonic()
        world_bank = self._run_world_bank(query=query, limit=limit, started=started)
        ungm = self._run_ungm(started=started)

        combined = list(world_bank.opportunities)
        # Prefer World Bank public results; surface UNGM status in metadata message.
        if world_bank.ok and combined:
            message = (
                f"{world_bank.message} UNGM status: {ungm.status} — {ungm.message}"
            )
            return result_ok(
                self.source_id,
                combined,
                message=message,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if world_bank.ok and not combined:
            # Successful empty World Bank search; still report UNGM auth requirement.
            if ungm.status == SOURCE_AUTH_REQUIRED:
                return result_status(
                    self.source_id,
                    SOURCE_NO_RESULTS,
                    (
                        "World Bank returned no matching public notices. "
                        f"UNGM: {ungm.message}"
                    ),
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            return result_ok(
                self.source_id,
                [],
                message=world_bank.message,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        # World Bank failed. If UNGM only needs auth, prefer that clear signal
        # when no public results exist.
        if world_bank.status == SOURCE_UNAVAILABLE and ungm.status == SOURCE_AUTH_REQUIRED:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                (
                    f"World Bank unavailable ({world_bank.message}). "
                    f"UNGM: {ungm.message}"
                ),
                error_detail=world_bank.error_detail,
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        return result_status(
            self.source_id,
            world_bank.status,
            world_bank.message,
            error_detail=world_bank.error_detail,
            auth_required=world_bank.auth_required,
            retryable=world_bank.retryable,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
