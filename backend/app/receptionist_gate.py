"""Process-local readiness flag for the staging receptionist.

This module stays outside the Nova package so the HTTP port can open before
that package is imported.
"""

from __future__ import annotations

_ready = True


def voice_runtime_ready() -> bool:
    return _ready


def set_voice_runtime_ready(ready: bool) -> None:
    global _ready
    _ready = bool(ready)
