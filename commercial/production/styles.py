"""Production styles for Creative Studio.

A primitive cartoon figure is an internal preview only. It is not the default
for commercials, 3D animation, or children's productions.
"""

from __future__ import annotations

DEFAULT_STYLE = "realistic_human"
INTERNAL_PREVIEW_STYLE = "internal_avery"

STYLES = {
    "realistic_human": {
        "label": "Realistic human commercial",
        "presenter": "realistic-human",
        "customer_default": True,
        "requires_cleared_presenter": True,
    },
    "professional_3d": {
        "label": "Professional 3D animation",
        "presenter": "professional-3d",
        "customer_default": False,
        "requires_cleared_presenter": True,
    },
    "children_cartoon": {
        "label": "High-quality children's cartoon",
        "presenter": "children-cartoon",
        "customer_default": False,
        "requires_cleared_presenter": True,
    },
    "internal_avery": {
        "label": "Internal Avery preview",
        "presenter": "original-avery",
        "customer_default": False,
        "requires_cleared_presenter": False,
    },
    "internal_jordan": {
        "label": "Internal Jordan preview",
        "presenter": "original-jordan",
        "customer_default": False,
        "requires_cleared_presenter": False,
    },
}


class StyleError(ValueError):
    pass


def normalize_style(value: object) -> str:
    text = str(value or DEFAULT_STYLE).strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "realistic": "realistic_human",
        "realistic_human_commercial": "realistic_human",
        "3d": "professional_3d",
        "professional_3d_animation": "professional_3d",
        "cartoon": "children_cartoon",
        "children": "children_cartoon",
        "childrens_cartoon": "children_cartoon",
        "avery": "internal_avery",
        "original_avery": "internal_avery",
        "jordan": "internal_jordan",
        "original_jordan": "internal_jordan",
    }
    style = aliases.get(text, text)
    if style not in STYLES:
        raise StyleError("production style must be realistic_human, professional_3d, children_cartoon, internal_avery, or internal_jordan")
    return style


def style_for_presenter(presenter: object) -> str:
    text = str(presenter or "").strip().lower()
    if text in {"", "realistic-human", "realistic_human"}:
        return "realistic_human"
    if text in {"original-avery", "avery", "internal-avery"}:
        return "internal_avery"
    if text in {"original-jordan", "jordan", "internal-jordan"}:
        return "internal_jordan"
    if text in {"professional-3d", "professional_3d"}:
        return "professional_3d"
    if text in {"children-cartoon", "children_cartoon"}:
        return "children_cartoon"
    raise StyleError(f"unsupported presenter: {presenter}")
