"""Production Growth launcher. No migrations, tests, or platform bootstrap."""
from __future__ import annotations

import os
import sys

from app.core.nova.growth_agent.production_preflight import validate


def prepare_environment(environment: dict[str, str]) -> dict[str, str]:
    prepared = dict(environment)
    url = prepared.get("DATABASE_URL", "")
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    prepared["DATABASE_URL"] = url
    origin = prepared.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if origin:
        prepared["AMICOR_PUBLIC_URL"] = origin
        prepared["ALLOWED_ORIGINS"] = origin
    return prepared


def main() -> int:
    prepared = prepare_environment(dict(os.environ))
    os.environ.update(prepared)
    ok, reason = validate(prepared)
    if not ok:
        print(reason, file=sys.stderr)
        return 1
    os.execvp(
        sys.executable,
        [
            sys.executable, "-m", "uvicorn", "app.main:app",
            "--host", "0.0.0.0", "--port", os.environ["PORT"], "--workers", "1",
        ],
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
