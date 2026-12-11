"""Reusable character identity profiles for cross-scene / cross-episode continuity.

Profiles are owner-scoped planning assets. They do not unlock paid providers.
Visual consistency in local renders uses palette + description seeds until
owner-approved reference assets and cinematic providers are enabled.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_character_id() -> str:
    return f"char_{uuid4().hex[:12]}"


@dataclass
class CharacterIdentityProfile:
    id: str
    owner_id: str
    name: str
    appearance: str = ""
    skin_complexion: str = ""
    hair: str = ""
    body_proportions: str = ""
    clothing: str = ""
    voice: str = "alloy"
    speaking_style: str = ""
    personality: str = ""
    age_appearance: str = ""
    physical_characteristics: str = ""
    reference_asset_ids: list[str] = field(default_factory=list)
    project_ids: list[str] = field(default_factory=list)
    palette_seed: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class CharacterIdentityStore:
    """In-memory owner-scoped character profile store (tests + local runtime)."""

    def __init__(self) -> None:
        self._rows: dict[str, CharacterIdentityProfile] = {}

    def reset(self) -> None:
        self._rows.clear()

    def save(self, row: CharacterIdentityProfile) -> CharacterIdentityProfile:
        row.updated_at = _now()
        self._rows[row.id] = row
        return row

    def get(self, character_id: str, owner_id: str) -> CharacterIdentityProfile | None:
        row = self._rows.get(character_id)
        if row is None or row.owner_id != owner_id:
            return None
        return row

    def list_for_owner(self, owner_id: str) -> list[CharacterIdentityProfile]:
        return sorted(
            [r for r in self._rows.values() if r.owner_id == owner_id],
            key=lambda r: r.updated_at,
            reverse=True,
        )

    def delete(self, character_id: str, owner_id: str) -> bool:
        row = self.get(character_id, owner_id)
        if row is None:
            return False
        del self._rows[character_id]
        return True

    def attach_to_project(self, character_id: str, owner_id: str, project_id: str) -> CharacterIdentityProfile:
        row = self.get(character_id, owner_id)
        if row is None:
            raise KeyError(character_id)
        if project_id not in row.project_ids:
            row.project_ids.append(project_id)
        return self.save(row)


_STORE = CharacterIdentityStore()


def character_identity_store() -> CharacterIdentityStore:
    return _STORE


def create_character_profile(owner_id: str, payload: dict[str, Any]) -> CharacterIdentityProfile:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Character name is required.")
    row = CharacterIdentityProfile(
        id=new_character_id(),
        owner_id=owner_id,
        name=name,
        appearance=str(payload.get("appearance") or "").strip(),
        skin_complexion=str(payload.get("skin_complexion") or "").strip(),
        hair=str(payload.get("hair") or "").strip(),
        body_proportions=str(payload.get("body_proportions") or "").strip(),
        clothing=str(payload.get("clothing") or "").strip(),
        voice=str(payload.get("voice") or "alloy").strip() or "alloy",
        speaking_style=str(payload.get("speaking_style") or "").strip(),
        personality=str(payload.get("personality") or "").strip(),
        age_appearance=str(payload.get("age_appearance") or "").strip(),
        physical_characteristics=str(payload.get("physical_characteristics") or "").strip(),
        reference_asset_ids=[str(x) for x in (payload.get("reference_asset_ids") or [])],
        project_ids=[str(x) for x in (payload.get("project_ids") or [])],
        palette_seed=int(payload.get("palette_seed") or 0),
        metadata=dict(payload.get("metadata") or {}),
    )
    return character_identity_store().save(row)


def update_character_profile(
    owner_id: str, character_id: str, payload: dict[str, Any]
) -> CharacterIdentityProfile:
    row = character_identity_store().get(character_id, owner_id)
    if row is None:
        raise KeyError(character_id)
    for key in (
        "name",
        "appearance",
        "skin_complexion",
        "hair",
        "body_proportions",
        "clothing",
        "voice",
        "speaking_style",
        "personality",
        "age_appearance",
        "physical_characteristics",
    ):
        if key in payload and payload[key] is not None:
            setattr(row, key, str(payload[key]).strip())
    if "reference_asset_ids" in payload:
        row.reference_asset_ids = [str(x) for x in (payload.get("reference_asset_ids") or [])]
    if "palette_seed" in payload and payload["palette_seed"] is not None:
        row.palette_seed = int(payload["palette_seed"])
    if "metadata" in payload and isinstance(payload.get("metadata"), dict):
        row.metadata = dict(payload["metadata"])
    if not row.name:
        raise ValueError("Character name is required.")
    return character_identity_store().save(row)


def profiles_consistency_check(profiles: list[CharacterIdentityProfile]) -> dict[str, Any]:
    """Verify recurring series can reuse the same identity fields."""
    by_name = {p.name.lower(): p for p in profiles}
    return {
        "ok": len(by_name) == len(profiles),
        "count": len(profiles),
        "unique_names": len(by_name),
        "voices": sorted({p.voice for p in profiles}),
        "has_clothing": all(bool(p.clothing) for p in profiles),
        "has_appearance": all(bool(p.appearance or p.physical_characteristics) for p in profiles),
        "paid_provider_charges": False,
    }


def amicor_commercial_presenter_profile(owner_id: str = "owner_review") -> CharacterIdentityProfile:
    """Owner-approved commercial presenter direction as a reusable profile."""
    return CharacterIdentityProfile(
        id="char_amicor_presenter_navy",
        owner_id=owner_id,
        name="AMICOR Presenter",
        appearance="Young adult African-American woman, consistent facial features",
        skin_complexion="medium-deep warm brown",
        hair="natural coily dark hair, consistent silhouette",
        body_proportions="full-body adult presenter framing",
        clothing="professional navy blazer, light blouse, navy trousers",
        voice="shimmer",
        speaking_style="medium pace, clear professional delivery",
        personality="confident, warm, precise",
        age_appearance="young adult",
        physical_characteristics="full-body walking presenter for office commercial",
        metadata={
            "production_role": "amicor_30s_presenter",
            "environment": "modern professional office",
            "cta": "getamicor.com",
            "production_quality_class": "local_procedural",
        },
    )
