#!/usr/bin/env python3
"""Inventory-driven customer-facing display remaps for AMICOR / AMICOR AI.

Does NOT rewrite API routes, URL path segments, env names, Stripe lookup keys,
schemas, or technical identifiers. Only applies ordered phrase replacements on
an explicit allowlist of customer-facing files.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Longest phrases first to avoid partial collisions.
PHRASES: list[tuple[str, str]] = [
    ("Ask Mrs. Nova Brain", "Ask AMICOR AI"),
    ("Mrs. Nova Brain", "AMICOR AI"),
    ("AMICOR Nova Founding Customer", "AMICOR AI Founding Customer"),
    ("AMICOR Nova Work &amp; Revenue", "AMICOR Work &amp; Revenue"),
    ("AMICOR Nova Work & Revenue", "AMICOR Work & Revenue"),
    ("AMICOR%20Nova%20Work%20%26%20Revenue", "AMICOR%20Work%20%26%20Revenue"),
    ("AMICOR Nova Today", "AMICOR Today"),
    ("AMICOR%20Nova%20Today", "AMICOR%20Today"),
    ("AMICOR Nova Create", "AMICOR Creative Studio"),
    ("AMICOR%20Nova%20Create", "AMICOR%20Creative%20Studio"),
    ("AMICOR Nova Growth", "AMICOR Growth"),
    ("AMICOR Nova · Growth", "AMICOR · Growth"),
    ("AMICOR Nova Helps", "AMICOR AI Helps"),
    ("AMICOR<small>Nova</small>", "AMICOR<small>AI</small>"),
    ("AMICOR NOVA", "AMICOR AI"),
    ("AMICOR Nova", "AMICOR AI"),
    ("Amicor Nova", "AMICOR AI"),
    ("Nova Casting &amp; Auditions", "AMICOR Casting &amp; Auditions"),
    ("Nova Casting & Auditions", "AMICOR Casting & Auditions"),
    ("Nova%20Casting%20%26%20Auditions", "AMICOR%20Casting%20%26%20Auditions"),
    ("Nova Creative Studio", "AMICOR Creative Studio"),
    ("Nova%20Creative%20Studio", "AMICOR%20Creative%20Studio"),
    ("Nova Growth Agent", "AMICOR Growth Agent"),
    ("Nova%20Growth%20Agent", "AMICOR%20Growth%20Agent"),
    ("Nova Operations Agent", "AMICOR Operations Agent"),
    ("Nova%20Operations%20Agent", "AMICOR%20Operations%20Agent"),
    ("Nova Work &amp; Revenue", "Work &amp; Revenue"),
    ("Nova Work & Revenue", "Work & Revenue"),
    ("Nova Growth website", "AMICOR Growth website"),
    ("Nova Growth monthly", "AMICOR Growth monthly"),
    ("Sign In to Nova", "Sign in to AMICOR AI"),
    ("Sign in to Nova", "Sign in to AMICOR AI"),
    ("Sign In to AMICOR AI", "Sign in to AMICOR AI"),
    ("Create a Nova Account", "Create an AMICOR AI Account"),
    ("Nova account", "AMICOR AI account"),
    ("Nova Account", "AMICOR AI Account"),
    ("Explore Nova Products", "Explore AMICOR AI Products"),
    ("Explore Nova", "Explore AMICOR AI"),
    ("Try Nova", "Try AMICOR AI"),
    ("Ask Nova", "Ask AMICOR AI"),
    ("Nova Snap", "AMICOR Snap"),
    ("Nova Today", "AMICOR Today"),
    ("Nova Workspace", "AMICOR Workspace"),
    ("Nova workspace", "AMICOR workspace"),
    ("Nova software", "AMICOR AI software"),
    ("Nova tools", "AMICOR AI tools"),
    ("Nova Products", "AMICOR AI Products"),
    ("Nova products", "AMICOR AI products"),
    ("Nova demonstration", "AMICOR AI demonstration"),
    ("Nova assistant", "AMICOR AI assistant"),
    ("Nova Home", "AMICOR Home"),
    ("Nova Business", "AMICOR Business"),
    ("Nova Government", "AMICOR Government"),
    ("Nova Communications", "AMICOR Communications"),
    ("Nova Freight", "AMICOR Freight"),
    ("your Nova", "your AMICOR AI"),
    ("Your Nova", "Your AMICOR AI"),
    ("the Nova app", "the AMICOR AI app"),
    ("to Nova to", "to AMICOR AI to"),
    ("as Mrs. Nova", "as AMICOR AI"),  # safety if residual
    ("Answer as AMICOR AI", "Answer as AMICOR AI"),
]

ALLOWLIST_REL = [
    # catalog.py is hand-edited so LEGACY_LEAD_NAMES keep retired inquiry strings.
    "website/_generate.py",
    "website/_refresh.py",
    "website/README.md",
    "website/launch-status/index.html",
    "website/nova-growth",
    "website/assets/js/site.js",
    "assets/branding/brand.js",
    "backend/static/branding/brand.js",
    "backend/static/branding/preview.html",
    "backend/static/ops-shell.js",
    "backend/static/ops-shell.html",
    "backend/static/index.html",
    "backend/static/ux/novaVoiceControls.js",
    "backend/static/modules/nova/nova.js",
    "backend/static/marketing",
    "backend/static/nova-home",
    "backend/static/nova-workspace",
    "backend/static/nova-today",
    "backend/static/nova-communications",
    "backend/static/nova-government",
    "backend/static/nova-business",
    "backend/static/nova-signup",
    "backend/static/nova-anonymous-agent",
    "backend/static/nova-one-minute-demo",
    "backend/static/nova-master-demo",
    "backend/static/nova-creative",
    "backend/static/nova-marketplace",
    "backend/static/nova-synapse",
    "backend/static/nova-work",
    "backend/static/nova-freight",
    "backend/static/nova-auth",
    "backend/static/nova-payments",
    "backend/static/nova-accounting",
    "backend/app/core/nova/prompts.py",
    "backend/app/core/nova/service.py",
    "backend/app/core/nova/memory.py",
    "backend/app/core/nova/signup/offer.py",
    "backend/app/core/nova/signup/isolation.py",
    "backend/app/core/nova/communications/service.py",
    "backend/app/core/nova/government/service.py",
    "backend/app/core/nova/business/service.py",
    "backend/app/core/nova/creative_studio/service.py",
    "backend/app/core/nova/creative_studio/router.py",
    "backend/app/core/nova/tenants/provision.py",
    "backend/app/modules/marketing/operations_billing.py",
    "backend/app/modules/health_isf/notifications.py",
    "apps/nova-growth-customer-pilot",
    "backend/tests/test_nova_home.py",
    "backend/tests/test_nova_workspace.py",
    "backend/tests/test_nova_communications.py",
    "backend/tests/test_nova_government.py",
    "backend/tests/test_nova_business.py",
    "backend/tests/test_nova_core_v1_freeze.py",
    "backend/tests/test_nova_freight_dispatch.py",
    "backend/tests/test_marketing_leads.py",
    "backend/tests/test_nova_founding_customer_signup.py",
]

TEXT_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".html", ".htm", ".md", ".json", ".css", ".txt"}


def iter_allowlisted() -> list[Path]:
    files: list[Path] = []
    for rel in ALLOWLIST_REL:
        path = ROOT / rel
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_file() and child.suffix.lower() in TEXT_SUFFIXES:
                    files.append(child)
    # Unique, stable order
    return sorted(set(files), key=lambda p: str(p))


def remap_text(text: str) -> str:
    out = text
    for old, new in PHRASES:
        if old in out:
            out = out.replace(old, new)
    return out


def main() -> None:
    changed = []
    for path in iter_allowlisted():
        original = path.read_text(encoding="utf-8")
        updated = remap_text(original)
        if updated != original:
            path.write_text(updated, encoding="utf-8", newline="\n")
            changed.append(path.relative_to(ROOT).as_posix())
    print(f"UPDATED_FILES={len(changed)}")
    for rel in changed:
        print(rel)


if __name__ == "__main__":
    main()
