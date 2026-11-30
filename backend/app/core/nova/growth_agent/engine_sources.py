"""Permitted public research for the Growth engine.

Uses the existing no-fee public listing feeds already used by Nova.
This module does not scrape private sites, buy data, or invent contact addresses.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable

from app.core.nova.work_revenue.capability_classification import (
    CANNOT_PERFORM,
    classify_opportunity_capability,
)
from app.core.nova.work_revenue.flags import v3_live_discovery_env_enabled


RawJobs = list[dict[str, Any]]
Fetcher = Callable[[str, int], RawJobs]


def _country(location: str) -> str:
    text = (location or "").lower()
    if any(token in text for token in ("united states", "usa", "u.s.", " us")):
        return "US"
    return "INTL"


_CONTRACT_PROVIDERS = {"sam_gov", "mn_osp", "uk_contracts_finder", "ted", "world_bank"}
_EMPLOYMENT_PROVIDERS = {"remotive", "remoteok", "jobicy"}
_CONTRACT_SOURCE_IDS = ("mn_osp", "sam_gov")
_CONTRACT_TEXT = ("rfp", "solicitation", "request for proposal", "contract opportunity", "vendor opportunity")
_BUYER_RANK = {"contract": 0, "unspecified": 1, "employment": 2}
# Commercial categories grounded in the public AMICOR catalog, shipped software,
# and the Work & Revenue capability registry. Each category is searched alone.
AMICOR_SERVICE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "category": "software development",
        "query": "software development services",
        "terms": ("software development", "custom software", "application development", "software engineering"),
    },
    {
        "category": "website development",
        "query": "website development services",
        "terms": ("website development", "web development", "website design", "web design services"),
    },
    {
        "category": "administrative support",
        "query": "administrative support services",
        "terms": ("administrative support", "administrative services", "document preparation", "virtual assistant"),
    },
    {
        "category": "data processing",
        "query": "data processing services",
        "terms": ("data processing", "data entry", "data cleanup", "spreadsheet cleanup"),
    },
    {
        "category": "database services",
        "query": "database services",
        "terms": ("database services", "database management", "database development"),
    },
    {
        "category": "market research",
        "query": "market research services",
        "terms": ("market research", "research report", "public-source research"),
    },
    {
        "category": "business automation",
        "query": "business automation services",
        "terms": ("business automation", "workflow automation", "process automation"),
    },
    {
        "category": "crm support",
        "query": "CRM support services",
        "terms": ("crm support", "crm implementation", "customer relationship management"),
    },
    {
        "category": "digital content",
        "query": "digital content services",
        "terms": ("digital content", "content creation", "content writing"),
    },
    {
        "category": "customer management",
        "query": "customer management services",
        "terms": ("customer management", "customer support operations", "client management"),
    },
)
_BUYER_INTENT = re.compile(
    r"\b(request for proposal|requests for proposal|\brfp\b|invitation to tender|invitation to bid|"
    r"request for quotation|\brfq\b|solicitation|\btender\b|contract opportunity|"
    r"seeking (?:a )?contractors?|vendor opportunity|expression of interest|"
    r"procurement notice|call for proposals|bid submission)\b",
    re.I,
)
_APPLICATION_FEE = re.compile(
    r"\b(application fee|pay to apply|bidding fee|fee to (?:submit|bid)|registration fee)\b",
    re.I,
)
_FEE_WAIVER = re.compile(r"\b(no|without|zero|waived|free)\b", re.I)
_CLOSED_STATUS = ("expired", "closed", "awarded", "cancelled", "canceled", "archived", "withdrawn")
_INELIGIBLE = re.compile(
    r"\b(foreign (?:firms|bidders|companies) (?:are |is )?not eligible|"
    r"only (?:local|national) firms may|applications? will not be accepted from)\b",
    re.I,
)
_CLEARANCE = re.compile(r"\b(security clearance|government clearance|secret clearance)\b", re.I)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def buyer_kind(job: dict[str, Any]) -> str:
    """Job-board listings stay employment, including ones that say contract."""
    provider = str(job.get("provider_id") or "").strip().lower()
    job_type = str(job.get("job_type") or "").strip().lower()
    contract_type = str(job.get("contract_type") or "").strip().lower()
    blob = " ".join(
        str(job.get(key) or "")
        for key in ("title", "description", "summary", "contract_type")
    ).lower()
    contract_text = any(token in contract_type or token in blob for token in _CONTRACT_TEXT)
    if provider in _EMPLOYMENT_PROVIDERS:
        return "employment"
    if provider in _CONTRACT_PROVIDERS or job_type == "contract" or contract_text:
        return "contract"
    if job_type in {"job", "full_time", "employment"}:
        return "employment"
    return "unspecified"


def _catalog_for(services: list[str]) -> list[dict[str, Any]]:
    known = {str(item["category"]): item for item in AMICOR_SERVICE_CATALOG}
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in services:
        original = " ".join(str(raw).split())
        label = original.casefold()
        if not label or label in seen:
            continue
        seen.add(label)
        selected.append(known.get(label) or {"category": label, "query": original, "terms": (label,)})
    return selected or list(AMICOR_SERVICE_CATALOG)


def service_queries(services: list[str]) -> list[str]:
    """One buyer-oriented search per service category. The catalog is not joined."""
    queries: list[str] = []
    seen: set[str] = set()
    for item in _catalog_for(services):
        query = " ".join(str(item["query"]).split())
        key = query.casefold()
        if not query or key in seen:
            continue
        seen.add(key)
        queries.append(query[:120])
    return queries


def terms_for_query(query: str) -> tuple[str, ...]:
    folded = " ".join(str(query).casefold().split())
    for item in AMICOR_SERVICE_CATALOG:
        if folded in {str(item["category"]), str(item["query"]).casefold()}:
            return tuple(item["terms"])
    return (folded,) if folded else ()


def _deadline_value(record: dict[str, Any]) -> str:
    for key in ("response_deadline", "deadline", "submission_date", "submission_deadline"):
        text = str(record.get(key) or "").strip()
        if text:
            return text[:80]
    return ""


def _compensation_value(record: dict[str, Any]) -> str:
    for key in ("compensation_text", "compensation", "estimated_cost"):
        text = str(record.get(key) or "").strip()
        if text and text.lower() not in {"none", "null", "n/a"}:
            return text[:120]
    return ""


def _deadline_passed(value: str, today: date | None = None) -> bool:
    match = _ISO_DATE.search(value or "")
    if not match:
        return False
    try:
        found = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return False
    return found < (today or datetime.now(timezone.utc).date())


def _application_fee(record: dict[str, Any], text: str) -> bool:
    if str(record.get("fee_required") or "").strip().lower() == "yes":
        return True
    for match in _APPLICATION_FEE.finditer(text):
        prefix = text[max(0, match.start() - 40):match.start()]
        if _FEE_WAIVER.search(prefix):
            continue
        return True
    return False


def assess_opportunity(record: dict[str, Any], services: list[str]) -> dict[str, Any]:
    """Contextual fit for one notice. Exact internal product phrases are not required."""
    title = str(record.get("title") or "").strip()
    summary = str(record.get("description") or record.get("summary") or "").strip()
    text = f"{title} {summary}"
    folded = text.casefold()
    kind = buyer_kind(record)
    compensation = _compensation_value(record) or None
    deadline = _deadline_value(record) or None
    base = {
        "qualified": False,
        "categories": [],
        "service_requirements": (summary or title)[:300],
        "compensation": compensation,
        "deadline": deadline,
        "buyer_kind": kind,
    }
    if kind == "employment":
        return {**base, "reason": "employment"}
    categories = [
        str(item["category"])
        for item in _catalog_for(services)
        if any(str(term).casefold() in folded for term in item["terms"])
    ]
    if not categories:
        return {**base, "reason": "no_service_fit"}
    status = " ".join(
        str(record.get(key) or "")
        for key in ("status", "notice_status", "opportunity_status")
    ).casefold()
    if any(word in status for word in _CLOSED_STATUS) or _deadline_passed(deadline or ""):
        return {**base, "reason": "expired", "categories": categories}
    if _application_fee(record, text):
        return {**base, "reason": "application_fee", "categories": categories}
    if _INELIGIBLE.search(text):
        return {**base, "reason": "ineligible", "categories": categories}
    intent = (
        kind == "contract"
        or bool(_BUYER_INTENT.search(text))
        or bool(record.get("inbound"))
    )
    if not intent:
        return {**base, "reason": "no_buyer_intent", "categories": categories}
    capability = classify_opportunity_capability({
        "title": title,
        "description": summary,
        "requirements": summary,
        "job_type": record.get("job_type") or record.get("contract_type") or "",
    })
    if capability["capability_classification"] == CANNOT_PERFORM or _CLEARANCE.search(summary):
        return {**base, "reason": "beyond_capability", "categories": categories}
    return {
        **base,
        "qualified": True,
        "reason": "service_fit",
        "categories": categories,
    }


def buyers_from_public_jobs(jobs: RawJobs, services: list[str]) -> list[dict[str, Any]]:
    """Keep active buyer notices that fit a searched AMICOR service category."""
    found: list[dict[str, Any]] = []
    excluded = 0
    for job in jobs:
        company = str(job.get("company_name") or "").strip()
        title = str(job.get("title") or "").strip()
        source_url = str(job.get("url") or job.get("source_url") or "").strip()
        if not company or not title or not source_url.startswith("https://"):
            continue
        decision = assess_opportunity(job, services)
        if decision["reason"] == "employment":
            excluded += 1
            continue
        if not decision["qualified"]:
            continue
        email = str(job.get("email") or "").strip().lower()
        found.append({
            "company_name": company[:200],
            "title": title[:200],
            "source_url": source_url[:500],
            "source_name": str(job.get("source_attribution") or job.get("source_name") or "public contract source")[:120],
            "location": str(job.get("candidate_required_location") or job.get("geography") or "")[:120],
            "country": _country(str(job.get("candidate_required_location") or job.get("geography") or "")),
            "summary": decision["service_requirements"][:500],
            "email": email[:254],
            "inbound": False,
            "buyer_kind": decision["buyer_kind"],
            "provider_id": str(job.get("provider_id") or "")[:40],
            "service_categories": decision["categories"],
            "service_requirements": decision["service_requirements"],
            "compensation": decision["compensation"],
            "deadline": decision["deadline"],
        })
    found.sort(key=lambda item: (_BUYER_RANK.get(str(item["buyer_kind"]), 1), str(item["company_name"]).casefold()))
    buyers_from_public_jobs.employment_excluded = excluded  # type: ignore[attr-defined]
    return found


def _https(value: object) -> str:
    text = str(value or "").strip()
    return text if text.startswith("https://") else ""


def _uk_notices(payload: object, limit: int) -> list[dict[str, Any]]:
    releases = payload.get("releases") if isinstance(payload, dict) else payload
    found: list[dict[str, Any]] = []
    for release in list(releases or []):
        if not isinstance(release, dict):
            continue
        tender = release.get("tender") if isinstance(release.get("tender"), dict) else {}
        buyer = release.get("buyer") if isinstance(release.get("buyer"), dict) else {}
        company = str(buyer.get("name") or "").strip()
        if not company:
            for party in release.get("parties") or []:
                if isinstance(party, dict) and "buyer" in {str(role).lower() for role in (party.get("roles") or [])}:
                    company = str(party.get("name") or "").strip()
                    break
        title = str(tender.get("title") or "").strip()
        notice_id = str(tender.get("id") or release.get("id") or "").strip()
        period = tender.get("tenderPeriod") if isinstance(tender.get("tenderPeriod"), dict) else {}
        value = tender.get("value") if isinstance(tender.get("value"), dict) else {}
        amount = str(value.get("amount") or "").strip()
        currency = str(value.get("currency") or "").strip()
        url = _https(release.get("uri"))
        if not url and notice_id:
            url = f"https://www.contractsfinder.service.gov.uk/Notice/{notice_id}"
        if not company or not title or not url.startswith("https://"):
            continue
        found.append({
            "company_name": company,
            "title": title,
            "description": str(tender.get("description") or ""),
            "source_url": url,
            "source_attribution": "UK Contracts Finder",
            "provider_id": "uk_contracts_finder",
            "geography": "United Kingdom",
            "job_type": "contract",
            "contract_type": "tender",
            "response_deadline": str(period.get("endDate") or ""),
            "compensation_text": " ".join(part for part in (amount, currency) if part),
        })
        if len(found) >= limit:
            break
    return found


def _matching_phrase(jobs: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    phrase = " ".join(query.casefold().split())
    if not phrase:
        return []
    return [
        job for job in jobs
        if phrase in f"{job.get('title') or ''} {job.get('description') or ''}".casefold()
    ]


def _matching_terms(jobs: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Keep notices that evidence a category term. The search string itself is not required."""
    terms = tuple(term.casefold() for term in terms_for_query(query) if str(term).strip())
    if not terms:
        return []
    return [
        job for job in jobs
        if any(term in f"{job.get('title') or ''} {job.get('description') or ''}".casefold() for term in terms)
    ]


def uk_contract_notices(query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Official UK notice search. No key, no fee, and no message is sent."""
    import httpx

    capped = max(1, min(20, int(limit)))
    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        response = client.get(
            "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search",
            params={"keyword": query, "limit": capped},
            headers={"User-Agent": "AMICOR-Nova/1.0 growth-engine", "Accept": "application/json"},
        )
        response.raise_for_status()
        return _matching_terms(_uk_notices(response.json(), capped), query)


def _ted_text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("eng", "ENG", "en"):
            text = _ted_text(value.get(key))
            if text:
                return text
        for item in value.values():
            text = _ted_text(item)
            if text:
                return text
    if isinstance(value, list):
        for item in value:
            text = _ted_text(item)
            if text:
                return text
    return ""


def _ted_notices(payload: object, limit: int) -> list[dict[str, Any]]:
    notices = payload.get("notices") if isinstance(payload, dict) else None
    found: list[dict[str, Any]] = []
    for notice in list(notices or []):
        if not isinstance(notice, dict):
            continue
        title = _ted_text(notice.get("notice-title") or notice.get("title"))
        company = _ted_text(notice.get("buyer-name") or notice.get("buyer"))
        links = notice.get("links") if isinstance(notice.get("links"), dict) else {}
        url = _https(_ted_text((links.get("html") if isinstance(links.get("html"), dict) else links.get("html"))))
        publication = str(notice.get("publication-number") or "").strip()
        if not url and publication:
            url = f"https://ted.europa.eu/en/notice/-/detail/{publication}"
        if not company or not title or not url.startswith("https://"):
            continue
        found.append({
            "company_name": company,
            "title": title,
            "description": _ted_text(notice.get("description-proc") or notice.get("description")),
            "source_url": url,
            "source_attribution": "TED",
            "provider_id": "ted",
            "geography": "European Union",
            "job_type": "contract",
            "contract_type": "tender",
        })
        if len(found) >= limit:
            break
    return found


def ted_notices(query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Official EU TED search. No key, no fee, and no message is sent."""
    import httpx

    capped = max(1, min(20, int(limit)))
    safe = query.replace('"', " ").strip()
    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        response = client.post(
            "https://api.ted.europa.eu/v3/notices/search",
            json={
                "query": f'notice-title ~ ("{safe}") OR description-proc ~ ("{safe}")',
                "limit": capped,
                "scope": "ACTIVE",
                "fields": ["publication-number", "notice-title", "buyer-name", "description-proc", "links"],
            },
            headers={"User-Agent": "AMICOR-Nova/1.0 growth-engine", "Accept": "application/json"},
        )
        response.raise_for_status()
        return _matching_terms(_ted_notices(response.json(), capped), query)


def world_bank_notices(query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Official World Bank procurement search. No key, no fee, and no message is sent."""
    import httpx

    capped = max(1, min(20, int(limit)))
    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        response = client.get(
            "https://search.worldbank.org/api/v2/procnotices",
            params={"format": "json", "qterm": query, "rows": capped, "os": 0},
            headers={"User-Agent": "AMICOR-Nova/1.0 growth-engine", "Accept": "application/json"},
        )
        response.raise_for_status()
        payload = response.json()
    found: list[dict[str, Any]] = []
    for notice in list(payload.get("procnotices") or []):
        if not isinstance(notice, dict):
            continue
        notice_id = str(notice.get("id") or "").strip()
        title = str(notice.get("project_name") or "").strip()
        description = str(notice.get("bid_description") or notice.get("notice_text") or "")
        company = str(notice.get("contact_organization") or "").strip()
        if not notice_id or not title or not company:
            continue
        amount = str(notice.get("estimated_cost") or notice.get("contract_value") or "").strip()
        found.append({
            "company_name": company,
            "title": title,
            "description": description,
            "source_url": f"https://projects.worldbank.org/en/projects-operations/procurement-detail/{notice_id}",
            "source_attribution": "World Bank",
            "provider_id": "world_bank",
            "geography": str(notice.get("project_ctry_name") or "International"),
            "job_type": "contract",
            "contract_type": str(notice.get("notice_type") or "tender"),
            "notice_status": str(notice.get("notice_status") or ""),
            "response_deadline": str(notice.get("submission_date") or notice.get("submission_deadline") or ""),
            "compensation_text": amount,
        })
    return _matching_terms(found, query)[:capped]


def _dedupe(jobs: RawJobs) -> RawJobs:
    found: RawJobs = []
    seen: set[str] = set()
    for job in jobs:
        url = str(job.get("url") or job.get("source_url") or "").strip()
        key = url or "|".join((str(job.get("company_name") or ""), str(job.get("title") or "")))
        if not key or key in seen:
            continue
        seen.add(key)
        found.append(job)
    return found


class PermittedResearch:
    """Independent discovery. Manual records are not required."""

    def __init__(self, fetch: Fetcher | None = None) -> None:
        self.fetch = fetch

    def discover(self, settings) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        services = [str(item) for item in (settings.services_json or [])]
        queries = service_queries(services)
        providers: list[str] = []
        unavailable: list[str] = []
        if self.fetch is not None:
            jobs = _dedupe([job for query in queries for job in list(self.fetch(query, 20) or [])])
            status = "fixture"
        elif not v3_live_discovery_env_enabled():
            return [], {
                "provider": "permitted_public",
                "queries": queries,
                "status": "live_discovery_off",
                "fetched": 0,
                "matched": 0,
            }
        else:
            jobs, providers, unavailable = self._live_jobs(queries)
            status = "live" if jobs or providers else "source_unavailable"
        matched = buyers_from_public_jobs(jobs, services)
        report = {
            "provider": "remotive" if status == "fixture" else "permitted_public",
            "status": status,
            "queries": queries,
            "fetched": len(jobs),
            "matched": len(matched),
            "employment_excluded": int(getattr(buyers_from_public_jobs, "employment_excluded", 0)),
            "opportunities": [
                {
                    "buyer": row["company_name"],
                    "company_name": row["company_name"],
                    "title": row["title"],
                    "service_requirements": row.get("service_requirements") or row["summary"],
                    "service_categories": row.get("service_categories") or [],
                    "compensation": row.get("compensation"),
                    "deadline": row.get("deadline"),
                    "source_url": row["source_url"],
                    "source_name": row["source_name"],
                    "country": row["country"],
                    "buyer_kind": row["buyer_kind"],
                }
                for row in matched
            ],
        }
        if status != "fixture":
            report["providers"] = providers
            report["sources_unavailable"] = unavailable
        return matched, report

    def _live_jobs(self, queries: list[str]) -> tuple[RawJobs, list[str], list[str]]:
        from app.core.nova.v3.multi_source_discovery import (
            live_providers,
            sam_gov_key_configured,
            search_multi_source_jobs,
        )

        permitted = []
        for provider in live_providers():
            meta = provider.meta
            if meta.provider_id not in _CONTRACT_SOURCE_IDS:
                continue
            if not meta.enabled or meta.requires_fee or meta.requires_login:
                continue
            if meta.provider_id == "sam_gov" and not sam_gov_key_configured():
                continue
            permitted.append(meta.provider_id)
        jobs: RawJobs = []
        queried: list[str] = []
        unavailable: list[str] = []
        for query in queries:
            try:
                payload = search_multi_source_jobs(
                    query,
                    limit=20,
                    provider_ids=permitted,
                    include_simulated=False,
                )
                jobs.extend(payload.get("jobs") or [])
                for name in payload.get("providers_queried") or permitted:
                    if name not in queried:
                        queried.append(name)
            except Exception:
                if "permitted_public" not in unavailable:
                    unavailable.append("permitted_public")
            for name, searcher in (
                ("uk_contracts_finder", uk_contract_notices),
                ("ted", ted_notices),
                ("world_bank", world_bank_notices),
            ):
                try:
                    jobs.extend(searcher(query, limit=10))
                    if name not in queried:
                        queried.append(name)
                except Exception:
                    if name not in unavailable:
                        unavailable.append(name)
        return _dedupe(jobs), queried, unavailable


class ReplyMailbox:
    """Inbound replies already stored by an authorized mailbox. No network send."""

    def __init__(self, messages: list[dict[str, Any]] | None = None) -> None:
        self.messages = list(messages or [])

    def poll(self, organization_id: str) -> list[dict[str, Any]]:
        return [dict(item) for item in self.messages if item.get("organization_id") in {None, organization_id}]
