"""Permitted public research for the Growth engine.

Uses the existing no-fee public listing feeds already used by Nova.
This module does not scrape private sites, buy data, or invent contact addresses.
"""

from __future__ import annotations

from typing import Any, Callable

from app.core.nova.work_revenue.flags import v3_live_discovery_env_enabled


RawJobs = list[dict[str, Any]]
Fetcher = Callable[[str, int], RawJobs]


def _country(location: str) -> str:
    text = (location or "").lower()
    if any(token in text for token in ("united states", "usa", "u.s.", " us")):
        return "US"
    return "INTL"


_CONTRACT_PROVIDERS = {"sam_gov", "mn_osp"}
_EMPLOYMENT_PROVIDERS = {"remotive", "remoteok", "jobicy"}
_CONTRACT_TEXT = ("rfp", "solicitation", "request for proposal", "contract opportunity", "vendor opportunity")
_BUYER_RANK = {"contract": 0, "unspecified": 1, "employment": 2}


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


def buyers_from_public_jobs(jobs: RawJobs, services: list[str]) -> list[dict[str, Any]]:
    """Keep cited business listings that match the owner's service catalog."""
    catalog = [item.strip().lower() for item in services if str(item).strip()]
    found: list[dict[str, Any]] = []
    excluded = 0
    for job in jobs:
        company = str(job.get("company_name") or "").strip()
        title = str(job.get("title") or "").strip()
        source_url = str(job.get("url") or job.get("source_url") or "").strip()
        summary = str(job.get("description") or job.get("summary") or "").strip()
        if not company or not title or not source_url.startswith("https://"):
            continue
        haystack = f"{title} {summary}".lower()
        if catalog and not any(service in haystack for service in catalog):
            continue
        email = str(job.get("email") or "").strip().lower()
        kind = buyer_kind(job)
        if kind == "employment":
            excluded += 1
            continue
        found.append({
            "company_name": company[:200],
            "title": title[:200],
            "source_url": source_url[:500],
            "source_name": str(job.get("source_attribution") or job.get("source_name") or "Remotive")[:120],
            "location": str(job.get("candidate_required_location") or job.get("geography") or "")[:120],
            "country": _country(str(job.get("candidate_required_location") or job.get("geography") or "")),
            "summary": summary[:500],
            "email": email[:254],
            "inbound": False,
            "buyer_kind": kind,
            "provider_id": str(job.get("provider_id") or "")[:40],
        })
    found.sort(key=lambda item: (_BUYER_RANK[str(item["buyer_kind"])], str(item["company_name"]).casefold()))
    buyers_from_public_jobs.employment_excluded = excluded  # type: ignore[attr-defined]
    return found


class PermittedResearch:
    """Independent discovery. Manual records are not required."""

    def __init__(self, fetch: Fetcher | None = None) -> None:
        self.fetch = fetch

    def discover(self, settings) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        services = [str(item) for item in (settings.services_json or [])]
        query = " ".join(services) or "supervised intake"
        providers: list[str] = []
        if self.fetch is not None:
            jobs = list(self.fetch(query, 20) or [])
            status = "fixture"
        elif not v3_live_discovery_env_enabled():
            return [], {
                "provider": "permitted_public",
                "status": "live_discovery_off",
                "fetched": 0,
                "matched": 0,
            }
        else:
            from app.core.nova.v3.multi_source_discovery import (
                live_providers,
                sam_gov_key_configured,
                search_multi_source_jobs,
            )

            permitted = []
            for provider in live_providers():
                meta = provider.meta
                if not meta.enabled or meta.requires_fee or meta.requires_login:
                    continue
                if meta.provider_id == "sam_gov" and not sam_gov_key_configured():
                    continue
                permitted.append(meta.provider_id)
            try:
                payload = search_multi_source_jobs(
                    query,
                    limit=20,
                    provider_ids=permitted,
                    include_simulated=False,
                )
                jobs = list(payload.get("jobs") or [])
                status = "live"
                providers = list(payload.get("providers_queried") or permitted)
            except Exception:
                return [], {
                    "provider": "permitted_public",
                    "providers": permitted,
                    "status": "source_unavailable",
                    "fetched": 0,
                    "matched": 0,
                }
        matched = buyers_from_public_jobs(jobs, services)
        report = {
            "provider": "remotive" if status == "fixture" else "permitted_public",
            "status": status,
            "fetched": len(jobs),
            "matched": len(matched),
            "employment_excluded": int(getattr(buyers_from_public_jobs, "employment_excluded", 0)),
        }
        if status == "live":
            report["providers"] = providers
        return matched, report


class ReplyMailbox:
    """Inbound replies already stored by an authorized mailbox. No network send."""

    def __init__(self, messages: list[dict[str, Any]] | None = None) -> None:
        self.messages = list(messages or [])

    def poll(self, organization_id: str) -> list[dict[str, Any]]:
        return [dict(item) for item in self.messages if item.get("organization_id") in {None, organization_id}]
