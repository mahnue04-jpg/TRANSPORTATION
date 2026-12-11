"""Work & Revenue discovery source adapters.

Read-only opportunity retrieval. Never invents listings, never auto-submits,
never contacts buyers, and never charges application fees.
"""

from __future__ import annotations

from app.core.nova.work_revenue.discovery.base import (
    DiscoverySource,
    NormalizedOpportunity,
    SourceRunResult,
    SourceStatus,
)
from app.core.nova.work_revenue.discovery.registry import (
    list_discovery_sources,
    register_default_sources,
    run_global_discovery,
    run_selected_sources,
    sources_for_slot,
)

__all__ = [
    "DiscoverySource",
    "NormalizedOpportunity",
    "SourceRunResult",
    "SourceStatus",
    "list_discovery_sources",
    "register_default_sources",
    "run_global_discovery",
    "run_selected_sources",
    "sources_for_slot",
]
