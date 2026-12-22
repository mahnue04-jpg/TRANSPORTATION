"""Authentic AMICOR product displays for the production engine."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image

ASSET_DIR = Path(__file__).resolve().parent / "assets" / "screens"
LOGO = Path(__file__).resolve().parents[2] / "assets" / "branding" / "amicor-logo-primary.png"
LOGO_SHA256 = "c3b7f8f66c319e013cf8f5769ab0e1c5dc64be2d54da36774a4e7043d0ec23f5"

PRODUCTS = {
    "personal": {
        "title": "VoiceLedger Pro Personal",
        "file": "voiceledger-personal.png",
        "sha256": "946c98c7888b6315dccb2b2ac6f2b7b9cad15238cfe6cb0c389ba5551c3d95af",
        "must_contain_hint": "Personal",
    },
    "business": {
        "title": "VoiceLedger Pro Business",
        "file": "voiceledger-business.png",
        "sha256": "a8570e2963170b6b715130429162b88236f887be52e58553ad3e46e43b84c86f",
        "must_contain_hint": "Business",
    },
    "growth": {
        "title": "Growth Agent",
        "file": "growth-site.png",
        "sha256": "d156b87cf6679378a0762a32942be737bc6d1308b1fa5ce3f1176d0c45a1f4c3",
        "must_contain_hint": "Growth",
    },
    "operations": {
        "title": "Operations Agent",
        "file": "operations-site.png",
        "sha256": "1660488e8f2120e9ec423779441b8864f5071331e45467c43196ba394f389496",
        "must_contain_hint": "Operations",
    },
    "work": {
        "title": "Work & Revenue",
        "file": "work-revenue.png",
        "sha256": "2beab5bc862db77759f5fd764117fb16ae0ccda542f3b3b7e4f0d23ce9c6ece7",
        "must_contain_hint": "Work",
    },
    "studio": {
        "title": "Creative Studio",
        "file": "creative-studio.png",
        "sha256": "3eef096725795934c2316920c0c4aebd4dfb07851948692d03e41692005c42c2",
        "must_contain_hint": "Creative Studio",
    },
}
PRODUCT_ORDER = ("personal", "business", "growth", "operations", "work", "studio")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def screen_path(product: str) -> Path:
    if product not in PRODUCTS:
        raise ValueError(f"unknown product: {product}")
    return ASSET_DIR / PRODUCTS[product]["file"]


def verify_product_assets() -> list[str]:
    """Return blockers. An empty list means all six displays are configured."""
    blockers: list[str] = []
    seen: dict[str, str] = {}
    for product in PRODUCT_ORDER:
        path = screen_path(product)
        expected = PRODUCTS[product]
        if not path.is_file():
            blockers.append(f"{expected['title']} screen is missing")
            continue
        digest = sha256_file(path)
        if digest != expected["sha256"]:
            blockers.append(f"{expected['title']} screen hash does not match the configured capture")
        if digest in seen:
            blockers.append(f"{expected['title']} screen is not distinct from {seen[digest]}")
        seen[digest] = expected["title"]
        try:
            with Image.open(path) as image:
                image.load()
                width, height = image.size
        except OSError:
            blockers.append(f"{expected['title']} screen is not a readable image")
            continue
        if width < 640 or height < 640:
            blockers.append(f"{expected['title']} screen is too small to read")
    if not LOGO.is_file() or sha256_file(LOGO) != LOGO_SHA256:
        blockers.append("Official AMICOR logo is missing or changed")
    return blockers


def load_screen(product: str) -> Image.Image:
    path = screen_path(product)
    with Image.open(path) as image:
        return image.convert("RGB")
