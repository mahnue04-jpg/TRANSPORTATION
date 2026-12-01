"""Read-only external connector adapters for Marketing Acquisition."""

from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
    google_owner_authorization_workflow,
    retrieve_google_ecosystem,
)
from app.core.nova.central_intelligence.marketing_acquisition.adapters.metricool import (
    retrieve_metricool,
)

__all__ = [
    "google_owner_authorization_workflow",
    "retrieve_google_ecosystem",
    "retrieve_metricool",
]
