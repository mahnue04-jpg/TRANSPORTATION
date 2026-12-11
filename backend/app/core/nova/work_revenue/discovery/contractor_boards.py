"""Legitimate remote contractor boards with public APIs.

Uses Remotive's documented public API (already used elsewhere in Nova Work).
Separates company contracts vs employment vs owner-credential interviews.
Excludes fee-to-apply / paid registration listings.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.nova.work_revenue.discovery.base import (
    DEFAULT_TIMEOUT_SECONDS,
    SOURCE_INVALID,
    SOURCE_RATE_LIMITED,
    SOURCE_UNAVAILABLE,
    USER_AGENT,
    NormalizedOpportunity,
    SourceRunResult,
    classify_engagement,
    clean_text,
    listing_has_application_fee,
    result_ok,
    result_status,
)

SOURCE_ID = "contractor_boards"
REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"


def parse_remotive_job(raw: dict[str, Any]) -> NormalizedOpportunity | None:
    """Parse one Remotive public API job into a normalized opportunity."""
    if not isinstance(raw, dict):
        return None
    title = clean_text(raw.get("title"), limit=500)
    company = clean_text(raw.get("company_name"), limit=300)
    url = str(raw.get("url") or "").strip()
    if not title or not company or not url:
        return None

    description = clean_text(raw.get("description"), limit=5000)
    blob = f"{title} {description} {raw.get('job_type') or ''}"
    if listing_has_application_fee(blob):
        return None

    engagement = classify_engagement(blob)
    job_type = str(raw.get("job_type") or "").strip().lower()
    if engagement == "unknown":
        if "contract" in job_type or "freelance" in job_type:
            engagement = "contract"
        elif "full" in job_type or "permanent" in job_type:
            engagement = "employment"

    salary = str(raw.get("salary") or "").strip() or None
    external_id = str(raw.get("id") or "").strip() or None

    return NormalizedOpportunity(
        source_id=SOURCE_ID,
        title=title,
        buyer_name=company,
        source_url=url,
        external_id=external_id,
        agency=company,
        description_snippet=description,
        compensation_text=salary,
        compensation_known=bool(salary),
        geography=str(raw.get("candidate_required_location") or "Remote"),
        remote_status="remote",
        engagement_type=engagement,
        opportunity_kind="contractor_board",
        certification_restricted=False,
        fee_to_apply=False,
        qualification_flags={
            "board": "remotive",
            "engagement_type": engagement,
            "is_company_contract": engagement == "contract",
            "is_employment": engagement == "employment",
            "is_owner_credential_interview": engagement == "owner_credential_interview",
            "qualified_from_keywords": False,
        },
        suggested_route=None,
        raw_metadata={
            "origin": "remotive_public_api",
            "job_type_raw": str(raw.get("job_type") or "") or None,
            "publication_date": str(raw.get("publication_date") or "") or None,
            "category": str(raw.get("category") or "") or None,
        },
        marked_qualified=False,
    )


def partition_engagement(
    rows: list[NormalizedOpportunity],
) -> dict[str, list[NormalizedOpportunity]]:
    buckets = {
        "contract": [],
        "employment": [],
        "owner_credential_interview": [],
        "unknown": [],
    }
    for row in rows:
        key = row.engagement_type if row.engagement_type in buckets else "unknown"
        buckets[key].append(row)
    return buckets


class ContractorBoardsDiscoverySource:
    """Remotive public API contractor-board adapter."""

    source_id = SOURCE_ID
    label = "Remote contractor boards (Remotive public API)"

    def available(self) -> bool:
        return True

    def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        organization_id: str | None = None,
    ) -> SourceRunResult:
        started = time.monotonic()
        capped = max(1, min(25, int(limit)))
        params: dict[str, Any] = {"limit": max(capped * 3, capped)}
        search = str(query or "").strip()
        if search:
            params["search"] = search[:160]

        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=True) as client:
                response = client.get(
                    REMOTIVE_API_URL,
                    params=params,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                )
        except httpx.TimeoutException as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Remotive public API timed out.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except httpx.HTTPError as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Remotive public API network error.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if response.status_code == 429:
            return result_status(
                self.source_id,
                SOURCE_RATE_LIMITED,
                "Remotive public API rate limited the request.",
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code in {401, 403}:
            return result_status(
                self.source_id,
                "AUTH_REQUIRED",
                "Remotive public API unexpectedly required authentication.",
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        if response.status_code >= 400:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                f"Remotive public API returned HTTP {response.status_code}.",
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
                "Remotive public API returned non-JSON content.",
                error_detail=str(exc)[:300],
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        parsed_rows: list[NormalizedOpportunity] = []
        seen: set[str] = set()
        for raw in list(payload.get("jobs") or []):
            row = parse_remotive_job(raw if isinstance(raw, dict) else {})
            if row is None:
                continue
            if row.dedupe_key in seen:
                continue
            seen.add(row.dedupe_key)
            parsed_rows.append(row)

        buckets = partition_engagement(parsed_rows)
        # Prefer company contracts for Work & Revenue; still return employment
        # separately tagged so callers can filter. Owner-credential interviews
        # remain visible but are never auto-contacted.
        ordered = (
            buckets["contract"]
            + buckets["unknown"]
            + buckets["employment"]
            + buckets["owner_credential_interview"]
        )[:capped]

        message = (
            f"Retrieved {len(ordered)} board listing(s) "
            f"(contract={len(buckets['contract'])}, "
            f"employment={len(buckets['employment'])}, "
            f"owner_interview={len(buckets['owner_credential_interview'])}, "
            f"excluded_fee_listings=filtered)."
        )
        # Attach partition counts for registry consumers without inventing rows.
        result = result_ok(
            self.source_id,
            ordered,
            message=message,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        for row in result.opportunities:
            row.raw_metadata.setdefault(
                "engagement_partition_counts",
                {
                    "contract": len(buckets["contract"]),
                    "employment": len(buckets["employment"]),
                    "owner_credential_interview": len(buckets["owner_credential_interview"]),
                    "unknown": len(buckets["unknown"]),
                },
            )
        return result


def exclude_fee_listings(rows: list[NormalizedOpportunity]) -> list[NormalizedOpportunity]:
    """Explicit helper for tests and callers."""
    return [row for row in rows if not row.fee_to_apply and not listing_has_application_fee(
        f"{row.title} {row.description_snippet}"
    )]
