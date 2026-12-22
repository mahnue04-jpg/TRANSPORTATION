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
    for ffmpeg in root.glob("**/bin/ffmpeg.exe"):
        bin_dir = str(ffmpeg.parent)
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        return
