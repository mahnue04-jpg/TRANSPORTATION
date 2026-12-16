# AMICOR Ecosystem Rebranding — 2026-12-14

Owner authorization: December 14, 2026  
Branch: `cursor/amicor-ecosystem-rebrand-2ef9`  
Legal entity (unchanged): **AMICOR HEALTH ISF LLC**

## Production baseline (pre-change)

| Surface | Identifier |
|---|---|
| Git production branch | `main` @ `44be95961a6c21a161a9c562d2ea4a5b474f434f` |
| Commit subject | Reconcile Creative Studio production completion onto current main (#690) |
| Render service | `amicor-health-isf` → `https://amicor-health-isf-py.onrender.com` |
| Render `APP_VERSION` | `2026.08.01-phase56a-fast-boot.1` |
| Public website | `https://getamicor.com` (Cloudflare Pages `amicor-public`) |

Evidence: `evidence/rebrand-2026-12-14/production-baseline.txt`

## Display-name mapping (customer-facing only)

| Retired display string | New display string |
|---|---|
| AMICOR Nova / Amicor Nova / AMICOR NOVA | AMICOR AI |
| Mrs. Nova Brain | AMICOR AI |
| Ask Nova / Ask Mrs. Nova Brain | Ask AMICOR AI |
| Try Nova / Sign In to Nova / Explore Nova | Try AMICOR AI / Sign in to AMICOR AI / Explore AMICOR AI |
| Nova Growth Agent | AMICOR Growth Agent |
| Nova Operations Agent | AMICOR Operations Agent |
| Nova Creative Studio | AMICOR Creative Studio |
| Nova Casting & Auditions | AMICOR Casting & Auditions |
| Nova Snap | AMICOR Snap |
| Nova Today | AMICOR Today |
| Nova Workspace | AMICOR Workspace |
| AMICOR Nova Founding Customer | AMICOR AI Founding Customer |

Parent brand remains **AMICOR**. Assistant / AI platform layer is **AMICOR AI**.

## Explicitly preserved (do not rename)

- API routes and URL path segments (`/nova`, `/api/nova/*`, `/ask-nova/`, `/nova-*` public routes)
- Database schemas, tables, columns, Alembic migration history
- Environment variable **names** (e.g. `NOVA_WORK_INPUT_DIR`, `STRIPE_NOVA_SAAS_WEBHOOK_SECRET`)
- Authentication mechanics, scheduler job IDs
- Stripe price/product **IDs** and lookup keys (`nova_saas_*`); webhook **endpoint paths**
- Product availability restrictions, pricing amounts, security controls
- Delivery ops-shell Delivery branding/navigation (Delivery freeze)
- Legal company name **AMICOR HEALTH ISF LLC**

Lead store continues to accept retired product inquiry strings via `LEGACY_LEAD_NAMES` / leads allowlist so in-flight forms do not break.

## Freeze override note

Nova Core V1 freeze protected the `Mrs. Nova Brain` display name. Owner authorization dated 2026-12-14 explicitly requires customer-facing assistant identity transition to **AMICOR AI**. This branch applies that authorized display rename only; routes, schemas, and intelligence-layer design remain unchanged.

## Publish gates (required before production deploy)

1. Trademark clearance recorded by owner
2. Acceptance checklist in `docs/rebrand/ACCEPTANCE_CHECKLIST.md` signed off
3. Regression suite green against this branch
4. Rollback plan reviewed (`docs/rebrand/ROLLBACK.md`)

**Do not publish** website (Cloudflare Pages) or Render backend until gates 1–4 pass.

## Method

No repository-wide search-and-replace. Updates are inventory-driven on customer-facing generators, product UI display copy, assistant prompts/labels, commercial display names, and matching display-string tests.
