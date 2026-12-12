# Central Intelligence — Final hosted headquarters activation

America/Chicago — 2026-12-11

## Merge readiness (TRANSPORTATION PR #650)

| Check | Status |
| --- | --- |
| Open / mergeable | Yes (`mergeable_state=clean`) |
| CI | Passed (Commerce/Growth + Render diagnostic + Cloudflare Pages) |
| Package tip (after Neon/auth merge) | See `git rev-parse HEAD` on `cursor/nova-central-enterprise-hq-03f6` |
| Base | `cursor/uid-enterprise-backend-8d4b` |
| Bugbot | Neutral (usage limit) |

## Exact staging overlay pin

**Private repo:** `mahnue04-jpg/nova-central-intelligence-staging`  
**Service branch historically:** `cursor/uid-enterprise-backend-pin-8d4b`  
**Live tip before this activation:** `da19376` (pins TRANSPORTATION `3eea7e27`)  
**Render service:** `srv-dbuvlccipgvc73d316ug`  
**URL:** https://nova-central-intelligence-staging.onrender.com/  
**Auto-deploy:** disabled — Manual Deploy required  

### Overlay release branch / commit

- Staging branch: `cursor/nova-central-enterprise-hq-pin-03f6`
- `build.sh` `package_commit` must equal the TRANSPORTATION HQ tip after Neon/auth merge
- Preserve rollback: staging `a5090d16` / Render `dep-dc31sggn74is73e4bvi0`

### Render Manual Deploy

1. Set service branch to `cursor/nova-central-enterprise-hq-pin-03f6` (or merge that tip into the currently tracked pin branch).
2. **Build Command:** `./build.sh`
3. **Start Command:** `./start.sh`
4. Manual Deploy once env + SQL below are ready.
5. Confirm deploy logs print `UID_PACKAGE_PINNED commit=<hq-tip>`.

## PostgreSQL (Neon) acceptance

Database: `nova_central_intelligence_staging` (Neon royal-boat / twilight-frog branch)  
App role: `nova_central_owner_ops_app` (SELECT/INSERT/UPDATE only)

As provisioner, run in order:

1. `sql/nova_central_owner_ops_v1.sql`
2. `sql/nova_central_owner_ops_v2.sql` (objectives, acquisition, campaigns, execution history, assignment extensions)
3. `sql/nova_central_owner_ops_role.sql`

Then set Render env:

```
APP_ENV=staging
AMICOR_ENVIRONMENT=staging
NOVA_CENTRAL_OWNER_OPS_ENABLED=true
NOVA_CENTRAL_OWNER_OPS_DATABASE=postgresql://nova_central_owner_ops_app:***@.../nova_central_intelligence_staging
NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED=true
NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST=...
NOVA_CENTRAL_OWNER_OPS_POSTGRES_DATABASE=nova_central_intelligence_staging
NOVA_CENTRAL_OWNER_OPS_POSTGRES_USER=nova_central_owner_ops_app
NOVA_CENTRAL_OWNER_ORG=<tenant>
NOVA_CENTRAL_OWNER_EMAIL=<owner email>
NOVA_CENTRAL_OWNER_USER_ID=<owner user id>
NOVA_CENTRAL_OWNER_OPS_EXECUTION_EVIDENCE=true
NOVA_CENTRAL_OPS_CYCLE_ENABLED=true
NOVA_CENTRAL_DISPATCH_ENABLED=true
NOVA_WORK_REVENUE_CRON_ID=crn-dca5uqek1f9s738t13p0
# Optional channel honesty flags (no spend/outreach activation):
NOVA_CENTRAL_METRICOOL_CONFIGURED=true|false
NOVA_CENTRAL_GMAIL_CONFIGURED=true|false
NOVA_CENTRAL_SEARCH_CONSOLE_CONFIGURED=true|false
NOVA_CENTRAL_GOOGLE_BUSINESS_CONFIGURED=true|false
```

Keep **unset** until restart proof:

- `NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED`

Keep **false / unset**:

- `NOVA_CENTRAL_PAID_ADS_ACTIVATION`
- `NOVA_CENTRAL_SPENDING_AUTHORIZED`
- any LIVE Stripe write / Creative LIVE payment flags

Do **not** replace Work & Revenue cron `crn-dca5uqek1f9s738t13p0` or staging DB `dpg-dca5ubuk1f9s738svo2g-a`.

## Hosted acceptance sequence (authenticated owner)

1. Sign in at `/nova/workspace`
2. `POST /api/nova/work/enterprise/objectives/ensure-primary` → Dec 31 objective + both divisions
3. `POST /api/nova/work/enterprise/ops-cycle` → creates/assigns pending work; execution evidence recorded
4. `POST /api/nova/work/enterprise/assignments/{id}/acknowledge` with responsible agent
5. `POST /api/nova/work/enterprise/assignments/{id}/execute` (prepare-only; no mass outreach)
6. `GET /api/nova/work/enterprise/headquarters` → objective, divisions, acquisition stage, revenue channels
7. Restart service; confirm objective + assignment evidence still present
8. Only then set `NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED=true`

## Safety boundaries (unchanged)

- No uncontrolled outreach
- No unapproved advertising spend
- No production external submissions
- No Creative Studio LIVE payments
- Creating an assignment is never counted as executing it

## Essential owner actions

1. Merge TRANSPORTATION PR #650 (HQ + Neon/auth combined tip)
2. Merge/deploy staging overlay pin branch to `srv-dbuvlccipgvc73d316ug`
3. Run Neon SQL v1+v2+role; bind Render env above
4. Complete authenticated acceptance; set Postgres verified only after restart proof
5. Configure Metricool/Gmail/Search Console flags honestly when credentials exist
6. Approve any outreach/spend per assignment — never globally
