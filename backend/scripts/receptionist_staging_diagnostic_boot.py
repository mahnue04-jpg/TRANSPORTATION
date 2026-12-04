#!/usr/bin/env python3
"""Standalone, guarded staging diagnostic boot path.

This is an alternative start entrypoint for the isolated Nova receptionist
staging service. The existing bootstrap file is deliberately not modified.
It reuses the exact pinned-commit, destination, advisory lock, and Alembic
checks from receptionist_staging_start.migrate_only(), before starting the
diagnostic Uvicorn process. No production or provider configuration changes.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    # Render may invoke this through runpy from the backend working directory.
    # Make sibling bootstrap import deterministic in either invocation mode.
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import receptionist_staging_start as existing

    print("[receptionist-diag-bootstrap] running existing guarded migration checks", flush=True)
    existing.migrate_only()
    print("[receptionist-diag-bootstrap] migration verified; launching receptionist runtime", flush=True)
    os.chdir(str(existing._backend_dir()))
    port = os.environ.get("PORT", "8000")
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.receptionist_runtime:app",
            "--host",
            "0.0.0.0",
            "--port",
            port,
        ],
    )


if __name__ == "__main__":
    main()
