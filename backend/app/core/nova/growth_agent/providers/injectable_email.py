"""Injectable HTTP email transport for owner notifications.

Completes the delivery adapter path without enabling hard-off live send by
default. Offline tests inject a fake HTTP client. Live egress requires
``REAL_EMAIL_SEND`` (still hard-coded False in flags).
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from app.core.nova.growth_agent.commercial import UNIT_COST_MODEL
from app.core.nova.growth_agent.flags import REAL_EMAIL_SEND
from app.core.nova.growth_agent.providers.base import DeliveryResult
from app.core.nova.growth_agent.redact import redact_mapping


class InjectableHttpEmailAdapter:
    """POST JSON mail payloads through an injected client only."""

    name = "injectable_http_email"
    live = True

    def __init__(
        self,
        http_client: Any,
        *,
        url: str,
        api_key: str = "",
        respect_live_flag: bool = True,
    ) -> None:
        self.http_client = http_client
        self.url = url
        self.api_key = api_key
        self.respect_live_flag = respect_live_flag

    def send(self, *, channel: str, payload: dict[str, Any]) -> DeliveryResult:
        if channel != "email":
            return DeliveryResult(
                status="failed",
                provider=self.name,
                error_code="UNSUPPORTED_CHANNEL",
            )
        if self.respect_live_flag and not REAL_EMAIL_SEND:
            return DeliveryResult(
                status="suppressed",
                provider=self.name,
                error_code="LIVE_EMAIL_DISABLED",
                meta={"reason": "REAL_EMAIL_SEND hard-off"},
            )
        body = json.dumps(
            {
                "to": "[REDACTED]",
                "subject": payload.get("subject") or payload.get("event_type") or "notification",
                "text": payload.get("summary") or payload.get("event_type") or "",
            }
        )
        resp = self.http_client.request(
            "POST",
            self.url,
            headers={
                "Authorization": f"Bearer {self.api_key or 'injected'}",
                "Content-Type": "application/json",
            },
            data=body,
            timeout=15.0,
        )
        status = int(getattr(resp, "status_code", 0) or 0)
        if status >= 400:
            return DeliveryResult(
                status="failed",
                provider=self.name,
                error_code=f"HTTP_{status}",
            )
        data = resp.json() if hasattr(resp, "json") else {}
        external_id = str((data or {}).get("id") or f"email-{uuid4().hex[:12]}")
        return DeliveryResult(
            status="provider_accepted",
            provider=self.name,
            cost_estimate_usd=float(UNIT_COST_MODEL.get("email_live_estimate_usd", 0.0) or 0.0),
            external_id=external_id,
            meta={
                "preview": redact_mapping({"subject": payload.get("subject")}),
                "inbox_delivered": False,
                "injected": True,
            },
        )
