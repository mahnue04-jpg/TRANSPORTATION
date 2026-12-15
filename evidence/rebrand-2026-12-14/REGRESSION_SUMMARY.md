# Rebrand regression summary — 2026-12-14

Production baseline: `main` @ `44be95961a6c21a161a9c562d2ea4a5b474f434f`  
Render live version observed: `2026.08.01-phase56a-fast-boot.1`

## Passed on this branch

| Suite | Result |
|---|---|
| `website/tests/test_website_redesign.py` | 12 passed |
| `website/tests/lead_allowlist_staging.mjs` | 7 probes passed |
| `website/tests/growth_owner_inbox.test.mjs` | 5 passed |
| `website/tests/test_early_access_honeypot.py` | 10 passed |
| Backend brand-focused: core freeze, home, workspace, communications, business, marketing leads | 68 passed |
| `test_nova_government_route_loads` + navigation (after display-path assert sync) | included in follow-up |

## Preservation spot-checks

- `/nova` route paths unchanged
- Stripe lookup keys `nova_saas_founding_monthly` / `nova_saas_standard_monthly` unchanged
- Env name `NOVA_WORK_INPUT_DIR` unchanged in `render.yaml`
- `/api/enterprise/dashboard` path unchanged
- Legal entity string `AMICOR HEALTH ISF LLC` retained on public site
- Pricing amounts unchanged in Operations / Growth copy

## CI (PR #694)

Tip: `7acf0128` on `cursor/amicor-ecosystem-rebrand-2ef9`  
All required GitHub Actions checks green (2026-12-14 America/Chicago): qualification-regression, backend-diagnostic, work-and-revenue, website leads, casting preview, creative narration smoke, Jekyll, packaging, owner-activity.

## Publish status

**Not published.** Trademark clearance and acceptance checklist remain open (`docs/rebrand/ACCEPTANCE_CHECKLIST.md`). Rollback documented in `docs/rebrand/ROLLBACK.md`.

## Known non-blocking

Government functional tests around source-inspection / search mocks show pre-existing behavioral drift unrelated to display rebrand; not expanded in this change.
