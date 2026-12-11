"""Discovery source registry, scheduler slot rotation, and global run helper.

Never auto-submits or contacts buyers. Returns structured results only.
"""

from __future__ import annotations

from typing import Any

from app.core.nova.work_revenue.discovery.base import (
    DiscoverySource,
    NormalizedOpportunity,
    SourceRunResult,
    dedupe_opportunities,
)
from app.core.nova.work_revenue.discovery.commercial_buyers import CommercialBuyersDiscoverySource
from app.core.nova.work_revenue.discovery.contractor_boards import ContractorBoardsDiscoverySource
from app.core.nova.work_revenue.discovery.international import InternationalDiscoverySource
from app.core.nova.work_revenue.discovery.mn_swift import MinnesotaSwiftDiscoverySource
from app.core.nova.work_revenue.discovery.sam_gov import SamGovDiscoverySource

# Default rotation order for scheduler slots. Slot N starts at index N % len(sources).
_DEFAULT_SOURCE_ORDER: tuple[str, ...] = (
    "sam_gov",
    "mn_swift",
    "international",
    "commercial_buyers",
    "contractor_boards",
)

_REGISTRY: dict[str, DiscoverySource] = {}
_ORDER: list[str] = []


def _build_defaults() -> dict[str, DiscoverySource]:
    return {
        "sam_gov": SamGovDiscoverySource(),
        "mn_swift": MinnesotaSwiftDiscoverySource(),
        "international": InternationalDiscoverySource(),
        "commercial_buyers": CommercialBuyersDiscoverySource(),
        "contractor_boards": ContractorBoardsDiscoverySource(),
    }


def register_default_sources(*, reset: bool = True) -> list[str]:
    """Register the built-in Work & Revenue discovery adapters."""
    global _ORDER
    if reset:
        _REGISTRY.clear()
        _ORDER = []
    defaults = _build_defaults()
    for source_id in _DEFAULT_SOURCE_ORDER:
        register_source(defaults[source_id])
    return list(_ORDER)


def register_source(source: DiscoverySource) -> None:
    source_id = str(getattr(source, "source_id", "") or "").strip()
    if not source_id:
        raise ValueError("Discovery source must define source_id")
    if source_id not in _REGISTRY:
        _ORDER.append(source_id)
    _REGISTRY[source_id] = source


def clear_registry() -> None:
    _REGISTRY.clear()
    _ORDER.clear()


def list_discovery_sources() -> list[dict[str, Any]]:
    if not _REGISTRY:
        register_default_sources()
    rows = []
    for source_id in _ORDER:
        source = _REGISTRY[source_id]
        rows.append(
            {
                "source_id": source_id,
                "label": getattr(source, "label", source_id),
                "available": bool(source.available()),
            }
        )
    return rows


def sources_for_slot(slot_index: int, *, count: int | None = None) -> list[DiscoverySource]:
    """Rotate registered sources by scheduler slot.

    slot_index 0 → starts at first source, slot 1 → rotates by one, etc.
    """
    if not _REGISTRY:
        register_default_sources()
    if not _ORDER:
        return []
    start = int(slot_index or 0) % len(_ORDER)
    rotated_ids = _ORDER[start:] + _ORDER[:start]
    if count is not None:
        rotated_ids = rotated_ids[: max(0, int(count))]
    return [_REGISTRY[source_id] for source_id in rotated_ids if source_id in _REGISTRY]


def run_selected_sources(
    sources: list[DiscoverySource] | list[str],
    *,
    query: str | None = None,
    limit: int = 10,
    organization_id: str | None = None,
) -> list[SourceRunResult]:
    if not _REGISTRY:
        register_default_sources()
    resolved: list[DiscoverySource] = []
    for item in sources:
        if isinstance(item, str):
            source = _REGISTRY.get(item)
            if source is not None:
                resolved.append(source)
        else:
            resolved.append(item)

    results: list[SourceRunResult] = []
    for source in resolved:
        try:
            results.append(
                source.run(
                    query=query,
                    limit=limit,
                    organization_id=organization_id,
                )
            )
        except Exception as exc:  # noqa: BLE001 - fail closed per source
            results.append(
                SourceRunResult(
                    source_id=str(getattr(source, "source_id", "unknown")),
                    status="SOURCE_UNAVAILABLE",
                    message="Source adapter raised an unexpected error.",
                    error_detail=str(exc)[:300],
                    retryable=True,
                )
            )
    return results


def run_global_discovery(
    slot_index: int = 0,
    organization_id: str | None = None,
    *,
    query: str | None = None,
    limit_per_source: int = 10,
    source_count: int | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Run discovery for a scheduler slot and return structured results.

    Does not auto-submit, contact buyers, or persist opportunities.
    """
    if not _REGISTRY:
        register_default_sources()

    if source_ids:
        selected = [sid for sid in source_ids if sid in _REGISTRY]
        sources = [_REGISTRY[sid] for sid in selected]
    else:
        sources = sources_for_slot(slot_index, count=source_count)

    results = run_selected_sources(
        sources,
        query=query,
        limit=limit_per_source,
        organization_id=organization_id,
    )

    opportunities: list[NormalizedOpportunity] = []
    for result in results:
        if result.ok:
            opportunities.extend(result.opportunities)
    opportunities = dedupe_opportunities(opportunities)

    statuses = {
        result.source_id: {
            "status": result.status,
            "message": result.message,
            "result_count": len(result.opportunities),
            "auth_required": result.auth_required,
            "retryable": result.retryable,
            "error_detail": result.error_detail,
            "duration_ms": result.duration_ms,
        }
        for result in results
    }

    return {
        "organization_id": organization_id,
        "slot_index": int(slot_index or 0),
        "query": query,
        "sources_selected": [getattr(source, "source_id", "") for source in sources],
        "source_results": [result.as_dict() for result in results],
        "source_statuses": statuses,
        "opportunities": [row.as_dict() for row in opportunities],
        "pipeline_opportunities": [row.to_pipeline_dict() for row in opportunities],
        "deduped_count": len(opportunities),
        "auto_submitted": False,
        "buyers_contacted": False,
        "invented_listings": False,
    }


# Register defaults on import so callers can use run_global_discovery immediately.
register_default_sources()
