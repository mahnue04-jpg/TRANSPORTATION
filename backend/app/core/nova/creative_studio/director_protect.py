"""Fail-closed guard for Magical Forest Adventure and related owner records.

Director V2 never reads private media, clones, renders, migrates, or deletes
the protected owner project. Identification uses titles, aliases, known
character names, and explicit IDs — not a live shared-database scan.
If identification is uncertain for a mutating shared-store workflow, refuse.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

PROTECTED_PROJECT_TITLES = frozenset(
    {
        "magical forest adventure",
        "magical forest adventure — owner acceptance",
        "magical forest adventure - owner acceptance",
        "magical forest adventure owner acceptance",
        "amicor kids letters come alive",
        "kids letters come alive",
        "amicor kids letters",
        "kids letters come alive — owner acceptance",
        "kids letters come alive - owner acceptance",
        "amicor kids: little world band",
        "amicor kids little world band",
        "little world band",
    }
)

PROTECTED_TITLE_FRAGMENTS = (
    "magical forest adventure",
    "enchanted river",
    "finding the star",
    "kids letters come alive",
    "amicor kids letters",
    "little world band",
    "amicor kids little world",
)

PROTECTED_CHARACTER_NAMES = frozenset(
    {
        "mahyen",
        "issa",
        "yeawon",
    }
)

# Owner-project animal assets named in the freeze. Do not reuse as fixtures.
PROTECTED_ASSET_ALIASES = frozenset(
    {
        "rabbit",
        "owl",
        "forest friends",
        "six-character forest",
    }
)

PROTECTED_ID_ENV = "NOVA_CREATIVE_PROTECTED_PROJECT_IDS"

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class ProtectedProjectError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class IsolatedReviewError(Exception):
    """Fail-closed isolated review mode. HTTP maps http_status."""

    def __init__(self, code: str, message: str, *, http_status: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def configured_protected_ids() -> set[str]:
    raw = str(os.getenv(PROTECTED_ID_ENV) or "").strip()
    if not raw:
        return set()
    return {item.strip() for item in raw.split(",") if item.strip()}


def _norm(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _tokens(value: Any) -> set[str]:
    return set(_TOKEN_RE.findall(_norm(value)))


def _blob(*parts: Any) -> str:
    return " ".join(_norm(part) for part in parts if part is not None)


def text_mentions_protected(*parts: Any) -> list[str]:
    """Return matching protected labels. Used to keep fixtures original."""
    blob = _blob(*parts)
    hits: list[str] = []
    if not blob:
        return hits
    if any(fragment in blob for fragment in PROTECTED_TITLE_FRAGMENTS):
        hits.append("protected_title_fragment")
    names = _tokens(blob)
    if PROTECTED_CHARACTER_NAMES & names:
        hits.append("protected_character")
    tokens = names
    for alias in PROTECTED_ASSET_ALIASES:
        if " " in alias:
            if alias in blob:
                hits.append("protected_asset_alias")
                break
        elif alias in tokens:
            hits.append("protected_asset_alias")
            break
    return hits


def is_protected_project(
    *,
    project_id: str | None = None,
    title: str | None = None,
    metadata: dict[str, Any] | None = None,
    extra_text: str | None = None,
) -> bool:
    pid = str(project_id or "").strip()
    if pid and pid in configured_protected_ids():
        return True
    meta = metadata or {}
    if meta.get("protected_owner_project") is True:
        return True
    if meta.get("magical_forest_adventure") is True:
        return True
    if meta.get("kids_letters_come_alive") is True:
        return True
    if str(meta.get("owner_hold") or "").strip().lower() in {
        "magical_forest_adventure",
        "kids_letters_come_alive",
        "family_project",
    }:
        return True
    title_norm = _norm(title) or _norm(meta.get("title") or meta.get("working_title"))
    if title_norm in PROTECTED_PROJECT_TITLES:
        return True
    blob = _blob(title, extra_text, meta.get("source_title"), meta.get("import_title"))
    if any(fragment in blob for fragment in PROTECTED_TITLE_FRAGMENTS):
        return True
    character_blob = _blob(
        extra_text,
        meta.get("characters"),
        meta.get("cast"),
        " ".join(str(row) for row in (meta.get("character_names") or [])),
    )
    names = _tokens(character_blob)
    if len(PROTECTED_CHARACTER_NAMES & names) >= 2:
        return True
    if PROTECTED_CHARACTER_NAMES & names and "forest" in character_blob:
        return True
    return False


def assert_not_protected(
    *,
    project_id: str | None = None,
    title: str | None = None,
    metadata: dict[str, Any] | None = None,
    extra_text: str | None = None,
    operation: str = "director_action",
) -> None:
    if is_protected_project(
        project_id=project_id,
        title=title,
        metadata=metadata,
        extra_text=extra_text,
    ):
        raise ProtectedProjectError(
            "PROTECTED_PROJECT",
            (
                "Magical Forest Adventure and AMICOR Kids Letters Come Alive, "
                "including their characters, recordings, scenes, jobs, and checkpoints, "
                f"are frozen. Refused {operation}."
            ),
        )


def assert_fixture_is_original(*parts: Any) -> None:
    hits = text_mentions_protected(*parts)
    if hits:
        raise ProtectedProjectError(
            "PROTECTED_FIXTURE_REFUSED",
            "Synthetic fixtures must not reuse Magical Forest Adventure or Kids Letters Come Alive names, assets, or scenes.",
        )


def assert_isolated_storage(path: Path, *, extra_forbidden: list[Path] | None = None) -> Path:
    """Refuse Director storage that overlaps public/private Creative media roots."""
    resolved = path.expanduser().resolve()
    forbidden = [
        Path("/data/onboarding_docs/nova_creative_media"),
        Path("/data/onboarding_docs/nova_creative_movie_private"),
    ]
    configured_media = str(os.getenv("NOVA_CREATIVE_MEDIA_DIR") or "").strip()
    if configured_media:
        forbidden.append(Path(configured_media))
    private_media = str(os.getenv("NOVA_CREATIVE_MOVIE_PRIVATE_DIR") or "").strip()
    if private_media:
        forbidden.append(Path(private_media))
    for extra in extra_forbidden or []:
        forbidden.append(Path(extra))
    for candidate in forbidden:
        try:
            other = candidate.expanduser().resolve()
        except OSError:
            continue
        if resolved == other or other in resolved.parents or resolved in other.parents:
            raise ProtectedProjectError(
                "SHARED_STORAGE_REFUSED",
                "Director V2 may only use isolated synthetic storage, never Creative Studio media roots.",
            )
    return resolved
