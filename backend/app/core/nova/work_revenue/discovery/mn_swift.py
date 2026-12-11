"""Minnesota / public-sector procurement discovery adapter.

Prefers authenticated SWIFT access only when env credentials exist.
Otherwise uses clearly public Minnesota OSP notice pages, or returns AUTH_REQUIRED.
"""

from __future__ import annotations

import html
import os
import re
import time
import httpx

from app.core.nova.work_revenue.discovery.base import (
    DEFAULT_TIMEOUT_SECONDS,
    SOURCE_AUTH_REQUIRED,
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

SOURCE_ID = "mn_swift"

_PUBLIC_PAGES = (
    ("mn_osp_pt", "Minnesota OSP Professional/Technical", "https://osp.admin.mn.gov/PT-auto"),
    ("mn_osp_gs", "Minnesota OSP Goods/Services", "https://osp.admin.mn.gov/GS-auto"),
)

_PRIORITY_AGENCY = re.compile(
    r"\b("
    r"minnesota|mn\b|hennepin|minneapolis|st\.?\s*paul|saint paul|"
    r"metro transit|metropolitan council|transit|library|libraries|"
    r"school|education|university|college|healthcare|health care|hospital|"
    r"department of|county|city of"
    r")\b",
    re.I,
)

_DIGITAL_FILTER = re.compile(
    r"\b("
    r"software|information technology|\bit\b|digital|administrative|"
    r"document|records|data|research|reporting|workflow|automation|"
    r"program support|professional.?technical|consulting|analysis"
    r")\b",
    re.I,
)


def _swift_credentials() -> dict[str, str] | None:
    api_key = str(os.environ.get("MN_SWIFT_API_KEY") or "").strip()
    username = str(os.environ.get("MN_SWIFT_USERNAME") or "").strip()
    password = str(os.environ.get("MN_SWIFT_PASSWORD") or "").strip()
    if api_key:
        return {"api_key": api_key}
    if username and password:
        return {"username": username, "password": password}
    return None


def mn_swift_credentials_configured() -> bool:
    return _swift_credentials() is not None


def _page_to_text(html_text: str) -> str:
    text = str(html_text or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(?:p|div|li|tr|td|th|h[1-6])>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _field(block: str, label: str) -> str | None:
    match = re.search(rf"(?im)^{re.escape(label)}\s*:\s*(.+)$", block)
    return match.group(1).strip() if match else None


def parse_mn_osp_public_page(
    html_text: str,
    *,
    page_source_id: str,
    source_name: str,
    source_url: str,
) -> list[NormalizedOpportunity]:
    """Parse official public Minnesota OSP solicitation pages."""
    text = _page_to_text(html_text)
    chunks = re.split(r"(?=REFERENCE NUMBER:\s*[A-Z0-9-]+)", text, flags=re.I)
    out: list[NormalizedOpportunity] = []
    for block in chunks:
        ref = _field(block, "REFERENCE NUMBER")
        title = _field(block, "Title")
        agency = _field(block, "Contracting Agency") or _field(block, "Purchasing Agency")
        if not ref or not title or not agency:
            continue

        lowered = block.lower()
        if "single source" in lowered and (
            "not a request for bid" in lowered
            or "not a request for proposal" in lowered
            or "no solicitation documents" in lowered
        ):
            continue

        deadline = _field(block, "Response to this solicitation is due no later than")
        solicitation = _field(block, "Solicitation Number") or ref
        estimated = _field(block, "Estimated Cost")
        posted = _field(block, "Date This Solicitation Was Posted")

        description = ""
        desc_match = re.search(
            r"(?is)(?:Description of Work|Notes)\s*:\s*(.+?)(?:Date This Solicitation Was Posted\s*:|Category Codes\s*:|$)",
            block,
        )
        if desc_match:
            description = clean_text(desc_match.group(1), limit=5000)
        if not description:
            description = clean_text(block, limit=5000)

        blob = f"{title} {agency} {description}"
        # Prioritize MN / local public-sector language; still allow other MN OSP notices.
        priority_hit = bool(_PRIORITY_AGENCY.search(blob))
        digital_hit = bool(_DIGITAL_FILTER.search(blob))
        if not priority_hit and not digital_hit:
            continue

        cert = is_certification_restricted(blob)
        fee = listing_has_application_fee(blob)
        if fee:
            continue

        out.append(
            NormalizedOpportunity(
                source_id=SOURCE_ID,
                title=clean_text(title, limit=500),
                buyer_name=clean_text(agency, limit=300),
                source_url=source_url,
                external_id=ref,
                agency=clean_text(agency, limit=300),
                solicitation_id=solicitation,
                response_deadline=deadline,
                description_snippet=description,
                compensation_text=estimated,
                compensation_known=bool(estimated),
                geography="Minnesota",
                remote_status="unknown",
                engagement_type="contract",
                opportunity_kind="government",
                certification_restricted=cert,
                fee_to_apply=False,
                qualification_flags={
                    "ordinary_procurement": not cert,
                    "certification_restricted": cert,
                    "priority_agency_language": priority_hit,
                    "qualified_from_keywords": False,
                },
                suggested_route="subcontract" if cert else None,
                raw_metadata={
                    "origin": "mn_osp_public_posting",
                    "page_source_id": page_source_id,
                    "source_name": source_name,
                    "posted_date": posted,
                    "reference_number": ref,
                },
                marked_qualified=False,
            )
        )
    return out


class MinnesotaSwiftDiscoverySource:
    """Minnesota SWIFT / public procurement discovery scaffold."""

    source_id = SOURCE_ID
    label = "Minnesota SWIFT / public procurement"

    def available(self) -> bool:
        # Public OSP pages are always attemptable; authenticated SWIFT needs credentials.
        return True

    def _run_authenticated(self, *, limit: int, started: float) -> SourceRunResult:
        """Authenticated SWIFT endpoint scaffold.

        No live SWIFT private API client is wired without an owner-approved
        endpoint URL. Credentials alone are not enough to invent listings.
        """
        endpoint = str(os.environ.get("MN_SWIFT_API_URL") or "").strip()
        if not endpoint:
            return result_status(
                self.source_id,
                SOURCE_AUTH_REQUIRED,
                (
                    "MN SWIFT credentials are present, but MN_SWIFT_API_URL is not configured. "
                    "Refusing to invent listings. Falling back is not automatic for private APIs."
                ),
                auth_required=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        # Explicitly fail closed: do not call arbitrary private endpoints without a
        # vetted client implementation. This keeps the scaffold honest.
        return result_status(
            self.source_id,
            SOURCE_UNAVAILABLE,
            (
                "Authenticated MN SWIFT client is scaffolded only. "
                "No private API calls are executed until a vetted connector is approved."
            ),
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _run_public_pages(self, *, query: str | None, limit: int, started: float) -> SourceRunResult:
        capped = max(1, min(25, int(limit)))
        rows: list[NormalizedOpportunity] = []
        errors: list[str] = []
        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=True) as client:
                for page_id, source_name, source_url in _PUBLIC_PAGES:
                    try:
                        response = client.get(
                            source_url,
                            headers={"User-Agent": USER_AGENT},
                        )
                        if response.status_code in {401, 403}:
                            errors.append(f"{page_id}: auth required")
                            continue
                        if response.status_code == 429:
                            return result_status(
                                self.source_id,
                                SOURCE_RATE_LIMITED,
                                "Minnesota OSP rate limited the public notice request.",
                                retryable=True,
                                duration_ms=int((time.monotonic() - started) * 1000),
                            )
                        if response.status_code >= 400:
                            errors.append(f"{page_id}: HTTP {response.status_code}")
                            continue
                        rows.extend(
                            parse_mn_osp_public_page(
                                response.text,
                                page_source_id=page_id,
                                source_name=source_name,
                                source_url=source_url,
                            )
                        )
                    except httpx.HTTPError as exc:
                        errors.append(f"{page_id}: {exc}")
        except httpx.HTTPError as exc:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Minnesota public procurement pages are unreachable.",
                error_detail=str(exc)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if not rows and errors and not any("HTTP" not in err and "auth" not in err.lower() for err in errors):
            # All public endpoints required auth.
            if all("auth" in err.lower() for err in errors):
                return result_status(
                    self.source_id,
                    SOURCE_AUTH_REQUIRED,
                    "Minnesota public notice endpoints required authentication.",
                    auth_required=True,
                    error_detail="; ".join(errors)[:300],
                    duration_ms=int((time.monotonic() - started) * 1000),
                )

        if not rows and errors:
            return result_status(
                self.source_id,
                SOURCE_UNAVAILABLE,
                "Minnesota public procurement sources were unavailable.",
                error_detail="; ".join(errors)[:300],
                retryable=True,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        tokens = {
            token
            for token in re.findall(r"[a-z0-9]+", str(query or "").lower())
            if len(token) > 2
            and token
            not in {
                "remote",
                "contract",
                "contractor",
                "minnesota",
                "vendor",
                "project",
                "support",
                "services",
            }
        }
        scored: list[tuple[int, NormalizedOpportunity]] = []
        for row in rows:
            blob = f"{row.title} {row.buyer_name} {row.description_snippet}".lower()
            hits = sum(1 for token in tokens if token in blob)
            if tokens and hits == 0 and not row.qualification_flags.get("priority_agency_language"):
                # Keep priority MN agency notices even on broad queries.
                if not _DIGITAL_FILTER.search(blob):
                    continue
            boost = 2 if row.qualification_flags.get("priority_agency_language") else 0
            # Prefer ordinary procurement over certification-restricted when scoring.
            boost += 0 if row.certification_restricted else 1
            scored.append((hits + boost, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        selected = [row for _, row in scored[:capped]]

        # Partition metadata is retained on each row via qualification_flags.
        ordinary = [row for row in selected if not row.certification_restricted]
        restricted = [row for row in selected if row.certification_restricted]
        message = (
            f"Retrieved {len(selected)} Minnesota public listing(s) "
            f"({len(ordinary)} ordinary, {len(restricted)} certification-restricted)."
        )
        return result_ok(
            self.source_id,
            selected,
            message=message,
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
        if mn_swift_credentials_configured():
            # Authenticated path is preferred when credentials exist, but remains fail-closed.
            auth_result = self._run_authenticated(limit=limit, started=started)
            if auth_result.status not in {SOURCE_AUTH_REQUIRED, SOURCE_UNAVAILABLE}:
                return auth_result
            # Fall through to clearly public notice endpoints only.
        return self._run_public_pages(query=query, limit=limit, started=started)
