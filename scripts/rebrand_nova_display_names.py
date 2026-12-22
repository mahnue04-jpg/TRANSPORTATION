#!/usr/bin/env python3
"""Apply customer-facing Nova → AMICOR / AMICOR AI display renames.

Preserves API paths, static asset dirs, env/lookup keys, DB identifiers, and
code symbols by protecting those tokens before phrase replacement.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Longest-first display phrase replacements (customer-facing only).
REPLACEMENTS: list[tuple[str, str]] = [
    ("Nova Anonymous Operations Agent", "AMICOR Anonymous Operations Agent"),
    ("Nova Operations Agent", "AMICOR Operations Agent"),
    ("Nova Creative Studio", "AMICOR Creative Studio"),
    ("Nova Growth Agent", "AMICOR Growth Agent"),
    ("Nova Casting & Auditions", "AMICOR Casting & Auditions"),
    ("Nova Casting and Auditions", "AMICOR Casting & Auditions"),
    ("Nova Work & Revenue", "AMICOR Work & Revenue"),
    ("Nova Work and Revenue", "AMICOR Work & Revenue"),
    ("Nova Central Intelligence", "AMICOR Central Intelligence"),
    ("Nova AI Creative Director", "AMICOR Creative Studio"),
    ("Nova Creative Director", "AMICOR Creative Studio"),
    ("Nova Enterprise", "AMICOR Enterprise"),
    ("Nova AI Watch", "AMICOR AI Watch"),
    ("Nova AI Glasses", "AMICOR AI Glasses"),
    ("Nova Workspace", "AMICOR Workspace"),
    ("Nova Business", "AMICOR Business"),
    ("Nova Freight", "AMICOR Freight"),
    ("Nova Today", "AMICOR Today"),
    ("Nova Snap", "AMICOR Snap"),
    ("Nova Home", "AMICOR Home"),
    ("Nova Platform Support", "AMICOR Platform Support"),
    ("Nova Founding Customer", "AMICOR AI Founding Customer"),
    ("AMICOR Nova Founding Customer", "AMICOR AI Founding Customer"),
    ("Create a Nova Account", "Create an AMICOR AI Account"),
    ("Sign in to Nova", "Sign in to AMICOR AI"),
    ("Sign in to ask Mrs. Nova Brain", "Sign in to ask AMICOR AI"),
    ("New to Nova?", "New to AMICOR AI?"),
    ("Try Nova free", "Try AMICOR AI free"),
    ("Try Nova", "Try AMICOR AI"),
    ("Explore Nova Products", "Explore AMICOR Products"),
    ("Nova Products", "AMICOR Products"),
    ("Nova Tools", "AMICOR AI Tools"),
    ("Nova demonstration", "AMICOR AI demonstration"),
    ("Nova notification", "AMICOR AI notification"),
    ("Nova trial", "AMICOR AI trial"),
    ("My Nova", "My AMICOR"),
    ("Ask Mrs. Nova Brain", "Ask AMICOR"),
    ("Mrs. Nova Brain", "AMICOR AI"),
    ("Ask Nova", "Ask AMICOR"),
    ("AMICOR<small>Nova</small>", "AMICOR<small>AI</small>"),
    ("AMICOR <span>NOVA</span>", "AMICOR <span>AI</span>"),
    ("AMICOR NOVA", "AMICOR AI"),
    ("Amicor Nova", "AMICOR AI"),
    ("AMICOR Nova", "AMICOR AI"),
    ("amicor nova", "AMICOR AI"),
    # Standalone product chrome leftovers after longer phrases.
    ("the Nova assistant", "AMICOR AI"),
    ("Nova assistant:", "AMICOR AI:"),
    ("Nova assistant", "AMICOR AI"),
    ("put Nova to work", "put AMICOR AI to work"),
    ("practical Nova tools", "practical AMICOR AI tools"),
    ("A Nova ", "An AMICOR AI "),
    ("a Nova ", "an AMICOR AI "),
    ("to Nova.", "to AMICOR AI."),
    ("to Nova,", "to AMICOR AI,"),
    ("to Nova ", "to AMICOR AI "),
    ("limited to AMICOR AI", "limited to AMICOR AI"),  # no-op safety
    ("Rejected $29 Nova pricing", "Rejected $29 AMICOR AI pricing"),
    ("what is nova", "what is amicor ai"),
]

# Directories/files allowed for rewrite.
INCLUDE_GLOBS = [
    "website/**/*.html",
    "website/**/*.js",
    "website/**/*.md",
    "assets/branding/**",
    "backend/static/**/*.html",
    "backend/static/**/*.js",
    "backend/static/**/*.cjs",
    "backend/static/**/*.css",
    "backend/static/branding/**",
    "backend/app/index.html",
    "backend/app/core/nova/signup/offer.py",
    "backend/app/core/nova/signup/isolation.py",
    "backend/app/core/nova/prompts.py",
    "backend/app/core/nova/service.py",
    "backend/app/core/nova/government/service.py",
    "backend/app/core/nova/communications/service.py",
    "backend/app/core/nova/v3/growth/catalog.py",
    "backend/app/core/nova/v3/growth/inbound.py",
    "backend/app/core/nova/v3/growth/outreach.py",
    "backend/app/core/nova/today/service.py",
    "backend/app/core/nova/today/router.py",
    "backend/app/core/nova/tenants/provision.py",
    "backend/app/core/nova/freight/settlement.py",
    "backend/app/core/nova/creative_studio/creative_ops_report.py",
    "backend/app/core/nova/creative_studio/service.py",
    "backend/app/core/nova/creative_studio/walking_presenter.py",
    "backend/app/core/nova/creative_studio/growth_director_import.py",
    "backend/app/core/nova/creative_studio/click_destinations.py",
    "backend/app/core/nova/creative_studio/generation.py",
    "backend/app/core/nova/commercial_products.py",
    "backend/app/modules/health_isf/notifications.py",
    "backend/app/modules/marketing/operations_billing.py",
    "backend/app/modules/marketing/notify.py",
    "backend/app/main.py",
    "backend/tests/test_nova_home.py",
    "backend/tests/test_nova_core_v1_freeze.py",
    "backend/tests/test_nova_workspace.py",
    "backend/tests/test_nova_today.py",
    "backend/tests/test_nova_today_phase2.py",
    "backend/tests/test_nova_today_ask_relevance.py",
    "backend/tests/test_nova_communications.py",
    "backend/tests/test_nova_government.py",
    "backend/tests/test_nova_business.py",
    "backend/tests/test_nova_accounting_aging.py",
    "backend/tests/test_nova_accounting_trends.py",
    "backend/tests/test_nova_freight_dispatch.py",
    "backend/tests/test_nova_freight_shipments.py",
    "backend/tests/test_nova_freight_settlement.py",
    "backend/tests/test_nova_founding_customer_signup.py",
    "backend/tests/test_nova_creative_studio.py",
    "backend/tests/test_nova_creative_caption_fallback.py",
    "backend/tests/test_nova_creative_av_sync_helpers.py",
    "backend/tests/test_nova_creative_studio_download_repair.py",
    "backend/tests/test_marketing_leads.py",
    "backend/tests/test_ops_launcher_phase1.py",
    "backend/tests/test_delivery_ops_shell_branding.py",
    "apps/nova-growth-customer-pilot/**/*.js",
    "apps/nova-growth-customer-pilot/**/*.mjs",
    "apps/nova-growth-customer-pilot/**/*.html",
]

SKIP_PARTS = {
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "dist",
    "build",
}

# Compatibility allowlists and legacy lookup tokens must keep pre-rebrand labels.
SKIP_FILES = {
    "website/functions/api/leads.js",
    "website/catalog.py",
    "backend/app/core/nova/tenants/provision.py",
    "backend/app/core/nova/creative_studio/generation.py",
}

# Protect technical tokens before phrase replacement.
PROTECT_PATTERNS = [
    re.compile(r"/api/nova(?:/[A-Za-z0-9_\-./?]*)?"),
    re.compile(r"/static/nova-[A-Za-z0-9_\-./]*"),
    # Legacy public/product paths (keep URLs stable).
    re.compile(
        r"/(?:ask-)?nova(?:-(?:growth|create|operations|snap|today|home|workspace|"
        r"business|communications|government|work|accounting|freight|payments|"
        r"auth|signup|creative|marketplace|synapse|language|anonymous-agent|"
        r"one-minute-demo|master-demo|v3-lab))?"
        r"(?:/[A-Za-z0-9_\-./?#=&%]*)?"
    ),
    re.compile(r"app\.core\.nova(?:\.[A-Za-z0-9_]+)*"),
    re.compile(r"\bNOVA_[A-Z0-9_]+\b"),
    re.compile(r"\bSTRIPE_NOVA_[A-Z0-9_]+\b"),
    re.compile(r"\bnova_[a-z0-9_]+\b"),
    re.compile(r"\bNova[A-Z][A-Za-z0-9_]*\b"),  # NovaCoreService, NovaFreightShipment
    re.compile(r"\btest_nova_[a-z0-9_]+\b"),
    re.compile(r"data-paid-nova\b"),
    re.compile(r"speakNova\b"),
    re.compile(r"renderNova[A-Za-z0-9_]*\b"),
    re.compile(r"amicor\.nova\.[A-Za-z0-9_.]*"),
    re.compile(r"nova-growth-customer-pilot"),
    re.compile(r"nova-saas-[a-z0-9_\-]+"),
    re.compile(r"id=\"nova-[A-Za-z0-9_\-]+\""),
    re.compile(r"id='nova-[A-Za-z0-9_\-]+'"),
    re.compile(r"class=\"[^\"]*\bnova-[^\"]*\""),
    re.compile(r"class='[^']*\bnova-[^']*'"),
    re.compile(r'"nova"'),
    re.compile(r"'nova'"),
    re.compile(r"`nova`"),
]


def iter_files() -> list[Path]:
    found: set[Path] = set()
    for pattern in INCLUDE_GLOBS:
        for path in ROOT.glob(pattern):
            if not path.is_file():
                continue
            if any(part in SKIP_PARTS for part in path.parts):
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel in SKIP_FILES:
                continue
            found.add(path)
    return sorted(found)


def protect(text: str) -> tuple[str, list[str]]:
    bag: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        bag.append(match.group(0))
        return f"__AMICOR_PROTECT_{len(bag) - 1}__"

    out = text
    for pattern in PROTECT_PATTERNS:
        out = pattern.sub(_stash, out)
    return out, bag


def restore(text: str, bag: list[str]) -> str:
    out = text
    for idx, value in enumerate(bag):
        out = out.replace(f"__AMICOR_PROTECT_{idx}__", value)
    return out


def transform(text: str, *, aggressive_word: bool) -> str:
    protected, bag = protect(text)
    out = protected
    for old, new in REPLACEMENTS:
        out = out.replace(old, new)
    if aggressive_word:
        # Remaining visible "Nova" chrome in HTML/Markdown after phrase passes.
        out = re.sub(r"(?<![A-Za-z0-9_/.-])Nova(?![A-Za-z0-9_])", "AMICOR AI", out)
        out = re.sub(r"(?<![A-Za-z0-9_/.-])NOVA(?![A-Za-z0-9_])", "AMICOR AI", out)
    return restore(out, bag)


def main() -> int:
    changed = 0
    scanned = 0
    for path in iter_files():
        scanned += 1
        try:
            original = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        aggressive = path.suffix.lower() in {".html", ".md", ".css"}
        updated = transform(original, aggressive_word=aggressive)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1
            print(f"updated: {path.relative_to(ROOT)}")
    print(f"scanned={scanned} changed={changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
