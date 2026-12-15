# Customer-facing Nova inventory (pre-edit)

Retired brand family: **Nova** / **Amicor Nova** / **Mrs. Nova Brain** / **Ask Nova** and Nova-prefixed commercial product display names.

## Sources of truth (edit first)

1. `website/catalog.py` — product `name` / `lead` display strings
2. `website/_generate.py` — nav wordmark, Try CTA, shared chrome
3. `website/_refresh.py` — page titles, heroes, marketing body copy
4. `website/functions/api/leads.js` — inquiry allowlist (keep legacy names)
5. `assets/branding/brand.js` and `backend/static/branding/brand.js` — `assistantName`

## Product UIs / assistant

- `backend/static/nova-home/*`, `nova-workspace/*`, `nova-today/*`, `nova-communications/*`, `nova-government/*`, `nova-business/*`
- `backend/static/modules/nova/nova.js`, `backend/static/ux/novaVoiceControls.js`
- `backend/static/ops-shell.js` / `ops-shell.html` — AI Assistant display titles only (Delivery nav frozen)
- `backend/app/core/nova/prompts.py`, `service.py`, communications/government/business assistant prompts

## Commercial / communications display names

- `backend/app/core/nova/signup/offer.py` — Stripe product **display** names (lookup keys preserved)
- `backend/app/modules/marketing/operations_billing.py`
- `backend/app/modules/health_isf/notifications.py`
- `apps/nova-growth-customer-pilot/**` customer-visible titles / From names / Checkout line-item names

## Explicit non-targets

API paths, env var names, DB/migrations, Stripe IDs/lookup keys, webhook paths, CSS/JS technical identifiers, folder names under `nova-*`, Delivery branding beyond AI-assistant labels.
