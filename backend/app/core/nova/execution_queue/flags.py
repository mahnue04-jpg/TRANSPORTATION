"""Fail-closed flags for the independent execution queue."""

from __future__ import annotations

import os

_TRUE = {"1", "true", "yes", "on"}

WORKER_FLAG = "AMICOR_EXECUTION_QUEUE_WORKER_ENABLED"
KILL_SWITCH_FLAG = "AMICOR_EXECUTION_KILL_SWITCH"
BACKUP_DIR_FLAG = "AMICOR_EXECUTION_BACKUP_DIR"
SLOT_HOURS = 2
CATCH_UP_BOUND = 2
LEASE_SECONDS = 120
MAX_ATTEMPTS = 3
MAX_TASKS_PER_TICK = 8
HEARTBEAT_STALE_SECONDS = 3 * 60 * 60
DEFAULT_ORG = "AMICOR-DEFAULT"


def env_true(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in _TRUE


def worker_enabled() -> bool:
    return env_true(WORKER_FLAG)


def env_kill_switch() -> bool:
    return env_true(KILL_SWITCH_FLAG)


def backup_dir() -> str:
    configured = str(os.getenv(BACKUP_DIR_FLAG) or "").strip()
    if configured:
        return configured
    if os.path.isdir("/data/onboarding_docs"):
        return "/data/onboarding_docs/execution_queue_backups"
    return os.path.join(os.getenv("TMPDIR") or "/tmp", "amicor_execution_queue_backups")
