#!/usr/bin/env python3
"""Prepare an isolated Creative Studio customer-acceptance workspace.

Copies/links existing Crystal footage assets without touching the approved
review commercial under commercial/crystal-30s/deliver/.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

SOURCE = Path("/opt/cursor/artifacts/crystal-30s-continuous")
DEFAULT_ISOLATED = Path("/tmp/crystal-30s-customer-acceptance")


def link_or_copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        else:
            dest.unlink()
    try:
        dest.symlink_to(src)
    except OSError:
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(DEFAULT_ISOLATED))
    args = parser.parse_args()
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    for name in ("recovered", "screens", "mattes", "voice-v5"):
        link_or_copy(SOURCE / name, root / name)
    if (SOURCE / "stage-plate.png").exists():
        link_or_copy(SOURCE / "stage-plate.png", root / "stage-plate.png")
    if (SOURCE / "stage-plate.stamp").exists():
        link_or_copy(SOURCE / "stage-plate.stamp", root / "stage-plate.stamp")
    (root / "deliver").mkdir(parents=True, exist_ok=True)
    (root / "cache").mkdir(parents=True, exist_ok=True)
    (root / "orders").mkdir(parents=True, exist_ok=True)
    # Seed presenter matte/placement caches when available so cold customer waits
    # stay inside the five-minute existing-footage target.
    source_cache = SOURCE / "cache"
    for name in ("placements.json",):
        item = source_cache / name
        if item.exists():
            shutil.copy2(item, root / "cache" / name)
    print(root)


if __name__ == "__main__":
    main()
