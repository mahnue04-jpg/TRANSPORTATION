"""Readiness gate for the dedicated receptionist process.

The full AMICOR app serves voice only after its own startup, so the default is
ready. The staging receptionist runtime sets this false until its own database
check finishes, and the webhook answers with fallback TwiML in the meantime.
"""

from __future__ import annotations

_ready = True


def voice_runtime_ready() -> bool:
    return _ready


def set_voice_runtime_ready(ready: bool) -> None:
    global _ready
    _ready = bool(ready)
