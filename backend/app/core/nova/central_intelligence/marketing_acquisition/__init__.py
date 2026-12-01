"""Marketing and Customer Acquisition Intelligence for Central Intelligence.

Preparation, auditing, and gated background operations only.
Does not publish social posts, send unauthorized messages, charge customers,
submit tenders, or activate paid Google APIs without explicit owner approval.
"""

from app.core.nova.central_intelligence.marketing_acquisition.service import (
    marketing_acquisition_snapshot,
    run_marketing_sync_tick,
)

__all__ = [
    "marketing_acquisition_snapshot",
    "run_marketing_sync_tick",
]
