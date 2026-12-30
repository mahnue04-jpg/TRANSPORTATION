"""Imported compositor wrap must keep title/CTA inside the frame on portrait and landscape."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.core.nova.creative_studio.director import CreativeDirector, DirectorError
from app.core.nova.creative_studio.director_library import compose_imported_poster, write_fictional_product_still
from app.core.nova.creative_studio.director_motion import wrap_text_to_width
from app.core.nova.creative_studio.store import reset_store_for_tests


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.delenv("NOVA_CREATIVE_MEDIA_DIR", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_store_for_tests()
    yield
    reset_store_for_tests()


def _assert_fit(path: Path, *, width: int, height: int, phrases: list[str]) -> None:
    image = Image.open(path).convert("RGB")
    assert image.size == (width, height)
    draw = ImageDraw.Draw(image)
    margin = max(14, width // 36)
    usable = max(40, width - margin * 2 - 4)
    joined = " ".join(phrases)
    from app.core.nova.creative_studio.director_media import load_font

    font = load_font(16)
    lines = wrap_text_to_width(draw, joined, font, usable, 4)
    blob = " ".join(lines)
    for phrase in phrases:
        assert "…" not in blob
        assert phrase.lower() in blob.lower() or phrase.split()[-1].lower() in blob.lower()
    # Right-edge pixels of the title bar stay the dark overlay, not cropped glyphs.
    overflow = 0
    for y in range(4, min(48, height)):
        red, green, blue = image.getpixel((width - 3, y))
        if red + green + blue > 420:
            overflow += 1
    assert overflow == 0, f"right-edge crop on {path.name}: {overflow} bright pixels"
    # Title text is actually painted inside the left safe margin.
    painted = 0
    for x in range(margin, min(width - margin, margin + 220)):
        for y in range(4, min(56, height)):
            red, green, blue = image.getpixel((x, y))
            if red + green + blue > 500:
                painted += 1
    assert painted > 20, f"title was not painted on {path.name}"


def test_harbor_portrait_title_and_cta_fit(tmp_path: Path):
    still = tmp_path / "harbor-lamp.png"
    write_fictional_product_still(still, kind="lamp", title="Harbor Lamp Co")
    poster = tmp_path / "a01-portrait.png"
    compose_imported_poster(
        poster,
        width=540,
        height=960,
        title="Harbor Lamp Co — evening glow",
        caption="Harbor Lamp Co lights the evening walk.",
        cta="Visit harborlamp.example — fictional brand, not a live offer",
        product=still,
    )
    _assert_fit(
        poster,
        width=540,
        height=960,
        phrases=["Harbor Lamp Co", "evening glow", "fictional brand"],
    )


def test_willow_portrait_and_landscape_fit(tmp_path: Path):
    still = tmp_path / "willow-store.png"
    write_fictional_product_still(still, kind="crate", title="Willow & Pine")
    portrait = tmp_path / "a07-portrait.png"
    compose_imported_poster(
        portrait,
        width=540,
        height=960,
        title="Willow & Pine Provisions — vertical social",
        caption="Willow & Pine Provisions opens at first light.",
        cta="Willow & Pine Provisions · fictional grocer",
        product=still,
    )
    _assert_fit(
        portrait,
        width=540,
        height=960,
        phrases=["Willow & Pine Provisions", "vertical", "fictional grocer"],
    )
    landscape = tmp_path / "a07-landscape.png"
    compose_imported_poster(
        landscape,
        width=960,
        height=540,
        title="Willow & Pine Provisions kit",
        caption="Original grocer, original shelves, original story.",
        cta="Willow & Pine Provisions · fictional grocer",
        product=still,
    )
    _assert_fit(
        landscape,
        width=960,
        height=540,
        phrases=["Willow & Pine Provisions", "fictional grocer"],
    )


def test_invalid_character_rig_is_rejected():
    director = CreativeDirector()
    session = director.create_session("owner-a", prompt="Pip and the Paper Moon", category="childrens_story", mode="guided")
    director.apply_action("owner-a", session["id"], "update_plan", {"title": "Pip and the Paper Moon", "category": "childrens_story"})
    director.apply_action("owner-a", session["id"], "create_project", {"title": "Pip and the Paper Moon"})
    director.apply_action(
        "owner-a",
        session["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    with pytest.raises(DirectorError) as exc:
        director.ingest_library(
            "owner-a",
            session["id"],
            data=b'{"name": "Pip Quill"}',
            filename="pip-rig.json",
            role="character_rig",
            authorized=True,
        )
    assert exc.value.code == "INVALID_RIG"


def test_imported_shot_layouts_are_visually_distinct(tmp_path: Path):
    still = tmp_path / "kettle.png"
    write_fictional_product_still(still, kind="kettle", title="Northwind Kettle")
    product = Image.open(still).convert("RGB")
    from app.core.nova.creative_studio.director_library import draw_imported_frame

    hashes = []
    for shot in range(5):
        frame = draw_imported_frame(
            width=960,
            height=540,
            title="Northwind Kettle — steady heat",
            caption=f"Calder waits on the boil, shot {shot + 1}.",
            cta="Northwind Kettle · fictional kitchen brand",
            product=product,
            palette=((40, 56, 64), (180, 156, 120)),
            shot_index=shot,
            shot_count=5,
            t=float(shot),
            characters=[{"name": "Calder Finch", "color": (72, 108, 140)}],
        )
        hashes.append(frame.tobytes())
    assert len({item for item in hashes}) == 5
