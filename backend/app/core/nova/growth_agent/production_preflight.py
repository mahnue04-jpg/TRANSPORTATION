"""Production startup identity check. No SQL, migrations, Stripe calls, or network I/O."""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlsplit

_SHA = re.compile(r"^[0-9a-f]{40}$")
_HOST = "dpg-d8uvfcugvqtc73bkgj10-a"
_DATABASE = "amicor"
_STAGING_HOST = "dpg-dbqv7mmtlv9c73d7tnb0-a"
_STAGING_DATABASE = "nova_ga_490_dispos"
_LIVE_PRICE = "price_1UhF8rBCDlIbm4gm9w6RN9JJ"


def _disabled(environment: dict[str, str], name: str) -> bool:
    return environment.get(name, "").strip().lower() in {"", "false", "0", "no", "off"}


def validate(environment: dict[str, str]) -> tuple[bool, str]:
    """Confirm the production Growth identity. Never return a credential or URL."""
    current = environment.get("RENDER_GIT_COMMIT", "").strip().lower()
    approved = environment.get("NOVA_GA_APPROVED_PRODUCTION_SHA", "").strip().lower()
    if not _SHA.fullmatch(approved) or not _SHA.fullmatch(current):
        return False, "Missing or invalid exact production commit pin"
    if current != approved:
        return False, "Deployed commit does not match the approved production pin"
    for name in ("APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT"):
        if environment.get(name, "").strip().lower() != "production":
            return False, "Production runtime required"
    raw_url = environment.get("DATABASE_URL", "")
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return False, "Invalid database URL"
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg2"}:
        return False, "Expected production PostgreSQL URL scheme"
    if parsed.hostname == _STAGING_HOST or parsed.path == "/" + _STAGING_DATABASE:
        return False, "Staging database must stay untouched"
    if parsed.hostname != _HOST or parsed.path != "/" + _DATABASE:
        return False, "Database identity does not match production amicor"
    if not parsed.username or not parsed.password:
        return False, "Production database credentials are missing"
    if parsed.query not in {"", "sslmode=require"} or parsed.fragment:
        return False, "Unexpected database URL parameters"
    if environment.get("NOVA_STRIPE_LIVE_ENABLED", "").strip().lower() != "false":
        return False, "Live Stripe submission stays disabled"
    sales = environment.get("NOVA_GROWTH_CUSTOMER_SALES_ENABLED", "").strip().lower()
    if sales not in {"", "false", "0", "no", "off", "true"}:
        return False, "Public Growth sales flag is invalid"
    if not _disabled(environment, "NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED"):
        return False, "Alembic production stamp stays unchanged"
    for name in (
        "NOVA_GROWTH_AGENT_RETENTION_DELETE_ENABLED",
        "NOVA_GROWTH_AGENT_RETENTION_SCHEDULE_ENABLED",
        "NOVA_GROWTH_AGENT_BACKGROUND_WORKER",
        "NOVA_GROWTH_AGENT_DEMO_MODE",
    ):
        if not _disabled(environment, name):
            return False, "Unsafe Growth runtime flag enabled"
    schedule = environment.get("NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED", "").strip().lower()
    if schedule in {"1", "true", "yes", "on"}:
        surface = environment.get("NOVA_GROWTH_AGENT_ENABLED", "").strip().lower()
        if surface not in {"1", "true", "yes", "on"}:
            return False, "Authorized Growth scheduler requires the Growth surface flag"
    elif schedule not in {"", "false", "0", "no", "off"}:
        return False, "Growth scheduler flag is invalid"
    if environment.get("NOVA_GROWTH_LIVE_PRICE_ID", "").strip() != _LIVE_PRICE:
        return False, "Approved live price required"
    live_key = environment.get("STRIPE_GROWTH_LIVE_SECRET_KEY", "").strip()
    if live_key and not live_key.startswith("rk_live_"):
        return False, "Growth live credential must be a restricted key"
    secret_key = environment.get("STRIPE_SECRET_KEY", "")
    if secret_key.startswith(("sk_live_", "rk_live_")):
        return False, "Test Stripe credential must stay separate from the live key"
    if environment.get("NOVA_GA_ISOLATED_SKIP_DB_BOOTSTRAP", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return False, "Production bootstrap skip must be explicit"
    return True, "Growth production preflight passed"


def main() -> int:
    ok, message = validate(dict(os.environ))
    print(message, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
