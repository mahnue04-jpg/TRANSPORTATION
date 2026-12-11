"""Discovery source contracts shared by Work & Revenue adapters.

Fail closed. Never invent opportunities. Never submit or contact buyers.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Explicit run outcomes. Callers must distinguish empty success from outages.
SOURCE_OK = "OK"
SOURCE_NO_RESULTS = "NO_RESULTS"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
SOURCE_AUTH_REQUIRED = "AUTH_REQUIRED"
SOURCE_RATE_LIMITED = "RATE_LIMITED"
SOURCE_INVALID = "INVALID"

SourceStatus = str

DEFAULT_TIMEOUT_SECONDS = 12.0
USER_AGENT = "AMICOR-Nova-WorkRevenue/1.0 discovery-adapter"

_FEE_TO_APPLY = re.compile(
    r"\b("
    r"fee to apply|application fee|pay to apply|paid registration|"
    r"membership (?:fee|required) to apply|upfront (?:fee|payment) to apply|"
    r"purchase (?:credits?|tokens?) to (?:apply|bid|submit)|"
    r"connects? (?:required|needed) to apply"
    r")\b",
    re.I,
)

_EMPLOYMENT = re.compile(
    r"\b("
    r"w-?2|full[- ]time employee|permanent employee|staff (?:role|position)|"
    r"benefits eligible|payroll employee|join our team as an employee"
    r")\b",
    re.I,
)

_CONTRACT = re.compile(
    r"\b("
    r"1099|independent contractor|freelance|freelancer|contract(?:or|ing)?|"
    r"vendor|statement of work|fixed[- ]price|project[- ]based|b2b"
    r")\b",
    re.I,
)

_OWNER_INTERVIEW = re.compile(
    r"\b("
    r"owner interview|founder interview|credential interview|"
    r"portfolio review call|screening interview required|"
    r"must interview with (?:the )?owner"
    r")\b",
    re.I,
)

_CERTIFICATION_RESTRICTED = re.compile(
    r"\b("
    r"certification required|certified (?:firm|vendor|business) required|"
    r"mbe|wbe|dbe|hubzone|8\(a\)|veteran[- ]owned|vosb|sdvosb|"
    r"set[- ]aside|certification[- ]restricted|"
    r"must be (?:a )?certified"
    r")\b",
    re.I,
)

_TRACKING_QUERY_KEYS = {
    "ref",
    "referrer",
    "source",
    "src",
    "campaign",
    "campaign_id",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_text(value: Any, *, limit: int = 5000) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def canonical_url(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw.lower()
    host = str(parsed.hostname or "").lower()
    if not host:
        return raw.lower()
    port = parsed.port
    netloc = host
    if port and not (
        (parsed.scheme.lower() == "https" and port == 443)
        or (parsed.scheme.lower() == "http" and port == 80)
    ):
        netloc = f"{host}:{port}"
    path = re.sub(r"/+", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    query = [
        (key, val)
        for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_QUERY_KEYS
    ]
    return urlunparse((parsed.scheme.lower() or "https", netloc, path, "", urlencode(sorted(query)), ""))


def identity_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def opportunity_dedupe_key(
    *,
    source_id: str,
    external_id: str | None = None,
    source_url: str | None = None,
    title: str | None = None,
    buyer_name: str | None = None,
) -> str:
    """Stable idempotent key used across discovery runs."""
    source = str(source_id or "").strip().lower()
    notice = str(external_id or "").strip().lower()
    if source == "sam_gov" and notice:
        return f"sam_notice:{notice}"
    if source.startswith("mn_") and notice:
        return f"mn_notice:{notice}"
    url = canonical_url(str(source_url or ""))
    if url:
        return f"url:{url}"
    if source and notice:
        return f"provider:{source}:{notice}"
    blob = "|".join([identity_text(buyer_name), identity_text(title)])
    return "identity:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]


def listing_has_application_fee(text: str) -> bool:
    return bool(_FEE_TO_APPLY.search(text or ""))


def classify_engagement(text: str) -> str:
    """Return employment | contract | owner_credential_interview | unknown."""
    blob = str(text or "")
    if _OWNER_INTERVIEW.search(blob):
        return "owner_credential_interview"
    has_employment = bool(_EMPLOYMENT.search(blob))
    has_contract = bool(_CONTRACT.search(blob))
    if has_employment and not has_contract:
        return "employment"
    if has_contract:
        return "contract"
    if has_employment:
        return "employment"
    return "unknown"


def is_certification_restricted(text: str) -> bool:
    return bool(_CERTIFICATION_RESTRICTED.search(text or ""))


@dataclass
class NormalizedOpportunity:
    """Common opportunity shape for capability_first_discovery / first_client_pipeline."""

    source_id: str
    title: str
    buyer_name: str
    source_url: str
    external_id: str | None = None
    agency: str | None = None
    solicitation_id: str | None = None
    naics: str | None = None
    set_aside: str | None = None
    response_deadline: str | None = None
    description_snippet: str = ""
    compensation_text: str | None = None
    compensation_known: bool = False
    contacts: list[dict[str, str]] = field(default_factory=list)
    geography: str = ""
    remote_status: str = "unknown"
    engagement_type: str = "unknown"  # employment | contract | owner_credential_interview | unknown
    opportunity_kind: str = "unknown"  # government | commercial_rfp | contractor_board | international
    certification_restricted: bool = False
    fee_to_apply: bool = False
    qualification_flags: dict[str, bool] = field(default_factory=dict)
    suggested_route: str | None = None  # e.g. subcontract when prime fails
    raw_metadata: dict[str, Any] = field(default_factory=dict)
    fetched_at: str = field(default_factory=utc_now_iso)
    # Never true from keyword matches alone. Callers must run real qualification.
    marked_qualified: bool = False
    dedupe_key: str = ""

    def __post_init__(self) -> None:
        if not self.dedupe_key:
            self.dedupe_key = opportunity_dedupe_key(
                source_id=self.source_id,
                external_id=self.external_id or self.solicitation_id,
                source_url=self.source_url,
                title=self.title,
                buyer_name=self.buyer_name,
            )
        # Safety invariant: discovery adapters never assert qualification.
        self.marked_qualified = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_pipeline_dict(self) -> dict[str, Any]:
        """Shape consumed by capability_first_discovery / first_client_pipeline helpers."""
        return {
            "provider_id": self.source_id,
            "provider_identifier": self.external_id or self.solicitation_id or self.source_url,
            "source_name": self.source_id,
            "source_attribution": self.source_id,
            "source_url": self.source_url,
            "application_url": self.source_url,
            "title": self.title,
            "opportunity_title": self.title,
            "company_name": self.buyer_name,
            "client": self.buyer_name,
            "agency": self.agency or self.buyer_name,
            "notice_id": self.external_id,
            "solicitation_number": self.solicitation_id,
            "naics_code": self.naics,
            "set_aside": self.set_aside,
            "response_deadline": self.response_deadline,
            "description": self.description_snippet,
            "compensation_text": self.compensation_text if self.compensation_known else None,
            "geography": self.geography,
            "remote_status": self.remote_status,
            "job_type": self.engagement_type,
            "contract_type": self.engagement_type,
            "fee_required": "yes" if self.fee_to_apply else "no",
            "certification_restricted": self.certification_restricted,
            "qualification_flags": dict(self.qualification_flags),
            "suggested_route": self.suggested_route,
            "contacts": list(self.contacts),
            "simulated": False,
            "real_or_simulated": "REAL",
            "marked_qualified": False,
            "dedupe_key": self.dedupe_key,
            "fetched_at": self.fetched_at,
            "raw_source_metadata": dict(self.raw_metadata),
            "opportunity_kind": self.opportunity_kind,
        }


@dataclass
class SourceRunResult:
    source_id: str
    status: SourceStatus
    message: str
    opportunities: list[NormalizedOpportunity] = field(default_factory=list)
    error_detail: str | None = None
    auth_required: bool = False
    retryable: bool = False
    duration_ms: int | None = None
    queried_at: str = field(default_factory=utc_now_iso)

    @property
    def ok(self) -> bool:
        return self.status in {SOURCE_OK, SOURCE_NO_RESULTS}

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "status": self.status,
            "message": self.message,
            "opportunities": [row.as_dict() for row in self.opportunities],
            "pipeline_opportunities": [row.to_pipeline_dict() for row in self.opportunities],
            "error_detail": self.error_detail,
            "auth_required": self.auth_required,
            "retryable": self.retryable,
            "duration_ms": self.duration_ms,
            "queried_at": self.queried_at,
            "ok": self.ok,
            "result_count": len(self.opportunities),
        }


class DiscoverySource(Protocol):
    source_id: str
    label: str

    def available(self) -> bool:
        """True when the source can be attempted without guaranteed auth failure."""
        ...

    def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        organization_id: str | None = None,
    ) -> SourceRunResult:
        ...


def result_ok(
    source_id: str,
    opportunities: list[NormalizedOpportunity],
    *,
    message: str | None = None,
    duration_ms: int | None = None,
) -> SourceRunResult:
    if opportunities:
        return SourceRunResult(
            source_id=source_id,
            status=SOURCE_OK,
            message=message or f"Retrieved {len(opportunities)} public listing(s).",
            opportunities=opportunities,
            duration_ms=duration_ms,
        )
    return SourceRunResult(
        source_id=source_id,
        status=SOURCE_NO_RESULTS,
        message=message or "Source responded successfully but returned no matching listings.",
        opportunities=[],
        duration_ms=duration_ms,
    )


def result_status(
    source_id: str,
    status: SourceStatus,
    message: str,
    *,
    error_detail: str | None = None,
    auth_required: bool = False,
    retryable: bool = False,
    duration_ms: int | None = None,
) -> SourceRunResult:
    return SourceRunResult(
        source_id=source_id,
        status=status,
        message=message,
        opportunities=[],
        error_detail=error_detail,
        auth_required=auth_required or status == SOURCE_AUTH_REQUIRED,
        retryable=retryable,
        duration_ms=duration_ms,
    )


def redact_secret(text: str, secret: str | None) -> str:
    msg = str(text or "")
    if secret:
        msg = msg.replace(secret, "[REDACTED]")
    msg = re.sub(r"(?i)(api_key=)[^&\s\"']+", r"\1[REDACTED]", msg)
    msg = re.sub(r"(?i)(authorization:\s*bearer\s+)\S+", r"\1[REDACTED]", msg)
    return msg


def dedupe_opportunities(rows: list[NormalizedOpportunity]) -> list[NormalizedOpportunity]:
    seen: set[str] = set()
    out: list[NormalizedOpportunity] = []
    for row in rows:
        key = row.dedupe_key or opportunity_dedupe_key(
            source_id=row.source_id,
            external_id=row.external_id or row.solicitation_id,
            source_url=row.source_url,
            title=row.title,
            buyer_name=row.buyer_name,
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out
