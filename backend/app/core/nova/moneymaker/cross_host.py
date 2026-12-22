"""Secure MoneyMaker and Growth cross-host communication plan.

MoneyMaker checkout returns to the verified canonical Health ISF origin.
Growth and website enterprise probes stay on the existing Python origin.
This module does not redirect Growth, rotate tokens, or deploy either host.
"""

from __future__ import annotations

from typing import Any

from app.core.nova.moneymaker.payments import (
    CANONICAL_PRODUCTION_ORIGIN,
    GROWTH_PYTHON_ORIGIN,
    moneymaker_checkout_urls,
)


def cross_host_status() -> dict[str, Any]:
    urls = moneymaker_checkout_urls()
    return {
        "moneymaker_origin": CANONICAL_PRODUCTION_ORIGIN,
        "moneymaker_success_url": urls["success_url"],
        "moneymaker_cancel_url": urls["cancel_url"],
        "growth_enterprise_origin": GROWTH_PYTHON_ORIGIN,
        "website_origin": GROWTH_PYTHON_ORIGIN,
        "growth_redirected": False,
        "python_origin_preserved": True,
        "canonical_service": "amicor-health-isf",
        "do_not_deploy_service": "amicor-health-isf-py",
        "token_name": "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN",
        "token_rotation_required": False,
        "cross_host_ready_for_owner_bind": True,
        "note": (
            "Bind the existing Python-origin Growth token onto the canonical "
            "service without changing Growth NOVA_ENTERPRISE_API_BASE until "
            "canonical Growth self-check succeeds."
        ),
    }
