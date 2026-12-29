"""Resource-aware Movie Studio character capacity.

The imported-character renderer is not limited to two or six characters.
A scene may request the progressive tiers 12, 25, 50, 100, and 500, and
larger casts when available memory allows. The number that can actually
be drawn depends on available memory and the chosen detail level. This
module does not invent characters or start a production render.
"""

from __future__ import annotations

from typing import Any

CAPACITY_TIERS = (12, 25, 50, 100, 500)
PROGRESSIVE_CAPACITY_TARGET = 500
ARCHITECTURAL_CHARACTER_CEILING = 2000
CHARACTER_ROLES = ("main", "supporting", "background", "dancer", "performer", "crowd")
PRODUCTION_KINDS = (
    "african_movie",
    "animated_cartoon",
    "childrens_movie",
    "music_video",
    "commercial",
    "television_series",
    "full_length_movie",
)
ROLE_ORDER = {
    "crowd": 0,
    "background": 1,
    "dancer": 2,
    "performer": 3,
    "supporting": 4,
    "main": 5,
}
ROLE_BANDS = {
    "crowd": (0.22, 0.68),
    "background": (0.28, 0.74),
    "dancer": (0.48, 0.86),
    "performer": (0.48, 0.86),
    "supporting": (0.58, 0.92),
    "main": (0.62, 0.96),
}


def available_memory_mb() -> float:
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        return 0.0
    return 0.0


def normalize_role(value: Any) -> str:
    role = str(value or "main").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "children": "supporting",
        "child": "supporting",
        "lead": "main",
        "hero": "main",
        "extra": "background",
        "extras": "crowd",
        "dancers": "dancer",
        "performers": "performer",
    }
    role = aliases.get(role, role)
    if role not in CHARACTER_ROLES:
        return "main"
    return role


def normalize_production_kind(value: Any) -> str:
    kind = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "african": "african_movie",
        "africa": "african_movie",
        "cartoon": "animated_cartoon",
        "animation": "animated_cartoon",
        "children": "childrens_movie",
        "childrens": "childrens_movie",
        "kids": "childrens_movie",
        "music": "music_video",
        "ad": "commercial",
        "series": "television_series",
        "tv": "television_series",
        "feature": "full_length_movie",
        "movie": "full_length_movie",
    }
    kind = aliases.get(kind, kind)
    if kind not in PRODUCTION_KINDS:
        return ""
    return kind


def choose_detail(character_count: int, available_mb: float | None = None) -> str:
    memory = available_memory_mb() if available_mb is None else float(available_mb)
    if memory < 256:
        return "crowd"
    if character_count <= 12 and memory >= 768:
        return "full"
    if character_count <= 50 and memory >= 512:
        return "medium"
    return "crowd"


def resource_budget(character_count: int = 0, available_mb: float | None = None) -> dict[str, Any]:
    memory = available_memory_mb() if available_mb is None else float(available_mb)
    detail = choose_detail(max(1, character_count), memory)
    bytes_per_character = {"full": 900_000, "medium": 280_000, "crowd": 48_000}[detail]
    usable = max(0.0, memory - 384.0)
    safe = int((usable * 1024.0 * 1024.0) / bytes_per_character) if bytes_per_character else 0
    # Low memory must not split a small cast: a speaker has to share the frame with the others,
    # and a dozen prepared sprites need only about 10 MB.
    safe = max(CAPACITY_TIERS[0], min(ARCHITECTURAL_CHARACTER_CEILING, safe))
    return {
        "available_memory_mb": round(memory, 1),
        "detail": detail,
        "safe_character_count": safe,
        "architectural_ceiling": ARCHITECTURAL_CHARACTER_CEILING,
        "progressive_target": PROGRESSIVE_CAPACITY_TARGET,
        "tiers": list(CAPACITY_TIERS),
        "requested": character_count,
        "within_safe_capacity": character_count <= safe if character_count else True,
        "needs_segmentation": bool(character_count and character_count > safe),
    }


def segment_cast(character_ids: list[str], safe_count: int) -> list[list[str]]:
    if safe_count <= 0:
        return []
    if not character_ids:
        return []
    return [character_ids[index : index + safe_count] for index in range(0, len(character_ids), safe_count)]
