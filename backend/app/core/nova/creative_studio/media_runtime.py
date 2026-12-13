"""Shared media capacity and cgroup-aware encoder protection."""
from __future__ import annotations

import functools
import logging
from pathlib import Path
import subprocess
import tempfile
import threading
import time

logger = logging.getLogger(__name__)
_media_lock = threading.RLock()
MIB = 1024 * 1024
ENCODER_HEADROOM = 256 * MIB
SERVER_RESERVE = 96 * MIB


def memory_budget() -> tuple[int, int] | None:
    for used_path, limit_path in (
        ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.max"),
        ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    ):
        try:
            used = int(Path(used_path).read_text().strip())
            limit = int(Path(limit_path).read_text().strip())
            if 0 < limit < 1 << 60:
                return used, limit
        except (OSError, ValueError):
            continue
    return None


def adaptive_encoder_headroom(preferred: int) -> int:
    """Choose encoder headroom from free cgroup RAM — no Render plan upgrade.

    When free memory is below ``preferred``, step down toward walking floors
    (48 MiB, then 32 MiB). Never require less than 16 MiB.
    """
    preferred_bytes = max(16 * MIB, int(preferred))
    budget = memory_budget()
    if not budget:
        return preferred_bytes
    free = max(0, budget[1] - budget[0])
    if free >= preferred_bytes:
        return preferred_bytes
    for floor in (48 * MIB, 32 * MIB, 16 * MIB):
        if free >= floor:
            return floor
    return 16 * MIB


def serialized_media(fn):
    """Images, scene motion and final promos share one reentrant capacity slot."""
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with _media_lock:
            logger.info("CREATIVE_MEDIA_BEGIN phase=%s memory_budget=%s", fn.__name__, memory_budget())
            try:
                return fn(*args, **kwargs)
            finally:
                logger.info("CREATIVE_MEDIA_END phase=%s memory_budget=%s", fn.__name__, memory_budget())
    return wrapped


def run_encoder(
    cmd: list[str],
    *,
    timeout: int,
    required_headroom: int | None = None,
    kill_reserve: int | None = None,
) -> subprocess.CompletedProcess:
    """Bound logs and abort the encoder while memory remains for web traffic.

    When ``required_headroom`` is omitted, keep the conservative 256 MiB default.
    When it is provided (walking commercials), honor it down to a 16 MiB floor —
    do NOT clamp up to SERVER_RESERVE (96 MiB), or light encodes never start on
    512 MiB Render hosts that idle around ~64 MiB free.
    """
    budget = memory_budget()
    if required_headroom is None:
        headroom = ENCODER_HEADROOM
    else:
        headroom = max(16 * MIB, int(required_headroom))
    stop_floor = SERVER_RESERVE if kill_reserve is None else max(16 * MIB, int(kill_reserve))
    if budget and budget[1] - budget[0] < headroom:
        free_mib = max(0, (budget[1] - budget[0]) // MIB)
        message = (
            "Nova paused video rendering: insufficient server memory headroom. "
            f"No encoder was started. Free memory about {free_mib} MiB; "
            f"encode needs ~{headroom // MIB} MiB free."
        )
        logger.warning("CREATIVE_ENCODER_MEMORY_BLOCKED memory_budget=%s required_headroom_bytes=%s", budget, headroom)
        return subprocess.CompletedProcess(cmd, 1, "", message)
    started = time.monotonic()
    stopped_for_memory = False
    peak = budget[0] if budget else 0
    with tempfile.TemporaryFile() as output:
        child = subprocess.Popen(cmd, stdout=output, stderr=output)
        try:
            while child.poll() is None:
                budget = memory_budget()
                if budget:
                    peak = max(peak, budget[0])
                    if budget[1] - budget[0] < stop_floor:
                        stopped_for_memory = True
                        child.kill()
                        logger.warning("CREATIVE_ENCODER_MEMORY_STOPPED memory_budget=%s stop_floor=%s", budget, stop_floor)
                        break
                if time.monotonic() - started > timeout:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                time.sleep(0.02)
            child.wait()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        output.seek(0, 2)
        output.seek(max(0, output.tell() - 16384))
        detail = output.read().decode("utf-8", errors="replace")
    logger.info("CREATIVE_ENCODER_END peak_cgroup_bytes=%s returncode=%s", peak, child.returncode)
    if stopped_for_memory:
        detail = "Nova stopped video rendering to protect the server from its memory limit. The render did not complete."
    return subprocess.CompletedProcess(cmd, child.returncode or (1 if stopped_for_memory else 0), "", detail)
