"""Readiness gate for the dedicated receptionist process.

The flag lives outside this package so the staging process can answer HTTP
before Nova is imported. Callers inside Nova share that same flag.
"""

from __future__ import annotations

from app.receptionist_gate import set_voice_runtime_ready, voice_runtime_ready

__all__ = ["set_voice_runtime_ready", "voice_runtime_ready"]
