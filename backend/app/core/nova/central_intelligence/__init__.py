"""Nova Central Intelligence Master Workspace (issue #542)."""

from app.core.nova.central_intelligence.flags import central_intelligence_enabled
from app.core.nova.central_intelligence.release import rehearse_activation
from app.core.nova.central_intelligence.security import assert_executive_owner, grant_owner_approval
from app.core.nova.central_intelligence.service import CentralIntelligenceService

__all__ = [
    "CentralIntelligenceService",
    "central_intelligence_enabled",
    "rehearse_activation",
    "assert_executive_owner",
    "grant_owner_approval",
]
