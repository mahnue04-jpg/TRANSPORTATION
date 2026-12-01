"""Contract Execution Intelligence — preparation and demonstration only.

No tender submission, contract acceptance, live email, or customer charges.
Demonstration packages use fictional or permitted public material and must never
be represented as completed client projects or historical AMICOR references.
"""

from app.core.nova.central_intelligence.contract_execution.service import (
    contract_execution_snapshot,
    ensure_demonstration_packages,
    get_artifact_path,
    list_artifacts,
    run_demonstration,
)

__all__ = [
    "contract_execution_snapshot",
    "ensure_demonstration_packages",
    "get_artifact_path",
    "list_artifacts",
    "run_demonstration",
]
