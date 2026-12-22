"""Locate FFmpeg installed for the Windows production worker."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def ensure_tool_path() -> None:
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    root = Path.home() / "amicor-tools" / "ffmpeg"
    if not root.is_dir():
        return
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep) if current else []
    for ffmpeg in sorted(root.glob("**/bin/ffmpeg.exe")):
        bin_dir = ffmpeg.parent
        if not (bin_dir / "ffprobe.exe").is_file():
            continue
        resolved = str(bin_dir)
        if resolved not in parts:
            os.environ["PATH"] = resolved + os.pathsep + current
        return
