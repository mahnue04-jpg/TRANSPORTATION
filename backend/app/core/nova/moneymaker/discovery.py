"""Compliant global discovery using the existing Growth public-directory catalog.

No scrapers, paid APIs, or outreach. Prospects are accepted only when they
match the frozen Growth purchasing catalog and cite a public source URL.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.nova.moneymaker.paths import GROWTH_PROSPECT_POLICY

PLACEHOLDER_EMAIL_RE = re.compile(
    r"@(?:[^@]+\.)?(?:example|invalid|test|localhost)(?:\.|$)|@example\.com$",
    re.I,
)
JORDAN_DEMO_NAMES = {"jordan lee", "jordan demo", "jordan studio"}
JORDAN_DEMO_EMAILS = {
    "jordan@business.example",
    "jordan@example.com",
    "jordan@example.invalid",
    "jordan.lee@example.com",
}


def is_placeholder_email(email: str) -> bool:
    value = str(email or "").strip().lower()
    if not value or "@" not in value:
        return True
    if PLACEHOLDER_EMAIL_RE.search(value):
        return True
    domain = value.split("@")[-1]
    return domain in {"example.com"} or domain.endswith((".example", ".invalid", ".test"))


def is_jordan_demo(*, name: str = "", email: str = "", company: str = "") -> bool:
    n = str(name or "").strip().lower()
    e = str(email or "").strip().lower()
    c = str(company or "").strip().lower()
    if n in JORDAN_DEMO_NAMES or e in JORDAN_DEMO_EMAILS:
        return True
    if e.startswith("jordan") and (
        e.endswith(".example") or e.endswith(".invalid") or e.endswith("@example.com")
    ):
        return True
    return bool(re.search(r"\bjordan\b", n) and re.search(r"\bdemo\b", f"{n} {c}"))


def _extract_objects(block: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for match in re.finditer(r"\{\s*id:\s*\"([^\"]+)\"(.*?)\n  \}", block, re.S):
        body = match.group(0)
        fields = {"id": match.group(1)}
        for key, value in re.findall(r"(\w+):\s*\"([^\"]*)\"", body):
            fields[key] = value
        records.append(fields)
    return records


def load_growth_public_catalog() -> list[dict[str, Any]]:
    """Load permitted Growth purchasing prospects from the existing policy file."""
    if not GROWTH_PROSPECT_POLICY.is_file():
        return []
    text = GROWTH_PROSPECT_POLICY.read_text(encoding="utf-8")
    purchasing_src = text.split("export const MEDIA_PUBLIC_CONTACTS", 1)[0]
    media_src = ""
    if "export const MEDIA_PUBLIC_CONTACTS" in text:
        media_src = text.split("export const MEDIA_PUBLIC_CONTACTS", 1)[1].split(
            "export function listPermittedPublicProspects", 1
        )[0]
    purchasing = _extract_objects(purchasing_src)
    media = _extract_objects(media_src)
    rows: list[dict[str, Any]] = []
    for raw in purchasing:
        rows.append({**raw, "contact_role": raw.get("contact_role") or "purchasing", "purchasable": True})
    for raw in media:
        rows.append({**raw, "contact_role": "media", "purchasable": False, "locality": raw.get("locality") or ""})
    return rows


def discover_prospects(*, locality: str | None = None, include_media: bool = False) -> dict[str, Any]:
    """Discover catalog prospects. Media contacts never qualify as buyers."""
    catalog = load_growth_public_catalog()
    wanted = str(locality or "").strip().lower()
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for row in catalog:
        reasons: list[str] = []
        if is_placeholder_email(row.get("email") or ""):
            reasons.append("placeholder_email")
        if is_jordan_demo(name=row.get("name") or "", email=row.get("email") or "", company=row.get("company") or ""):
            reasons.append("jordan_demo_fictional")
        if not str(row.get("public_source_url") or "").startswith("https://"):
            reasons.append("missing_public_source")
        role = str(row.get("contact_role") or "").lower()
        if role == "media" and not include_media:
            reasons.append("media_contact_not_purchasing")
        if role not in {"purchasing", "procurement", "media"}:
            reasons.append("unsupported_contact_role")
        if wanted and wanted not in str(row.get("locality") or "").strip().lower() and wanted != "global":
            reasons.append("locality_mismatch")
        item = {
            "growth_prospect_id": row.get("id"),
            "name": row.get("name"),
            "email": row.get("email"),
            "company": row.get("company"),
            "locality": row.get("locality") or "",
            "contact_role": role,
            "public_source_url": row.get("public_source_url"),
            "source": "nova_growth_permitted_public_directory",
            "purchasable": bool(row.get("purchasable")) and role in {"purchasing", "procurement"},
        }
        if reasons:
            rejected.append({**item, "reject_reasons": reasons})
        else:
            accepted.append(item)
    localities = sorted({str(r.get("locality") or "") for r in catalog if r.get("locality")})
    return {
        "source": "nova_growth_permitted_public_directory",
        "automatic_outreach": False,
        "scraping": False,
        "paid_apis": False,
        "global_scope": True,
        "catalog_localities": localities,
        "requested_locality": locality or "global",
        "discovered": accepted,
        "rejected": rejected,
        "discovered_count": len(accepted),
        "rejected_count": len(rejected),
        "fabricated": False,
    }
