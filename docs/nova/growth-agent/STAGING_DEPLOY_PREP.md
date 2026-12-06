# Staging deployment preparation — Growth Agent + AI Receptionist

**Draft only.** No Render create, no production migrate, no live telephony from this agent.

## What is already prepared in-repo

| Artifact | Purpose |
|---|---|
| `render.nova-growth-staging.yaml` | Free-plan blueprint updated for #614 branch + Alembic `20261206_nova_ga_voice_ctrl` + voice simulator flag. Prefer pin-existing over create. |
| `RENDER_STAGING_OWNER_APPROVAL.md` | Cost gate before any paid Render resource |
| `OWNER_STAGING_CHECKLIST.md` | Synthetic CRM/booking/mock-worker acceptance |
| Alembic `20261206_nova_ga_voice_ctrl` | Voice/handoff tables; prod DDL locked |
| `tests/test_nova_growth_voice_migration_schema.py` | Offline schema + VARCHAR(32) guards |
| `ONE_CALL_ACCEPTANCE_RUNBOOK.md` | Controlled inbound acceptance (simulator) |
| `CONTROLLED_VOICE_TEST_PROCEDURE.md` | Full signed-webhook procedure |

## PostgreSQL migration validation (offline / disposable)

```bash
cd backend
export NOVA_GROWTH_AGENT_ENABLED=true
export NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true
pytest -q tests/test_nova_growth_voice_migration_schema.py \
  tests/test_nova_growth_agent_postgres.py
python3 scripts/validate_growth_migration_head.py
```

Expect: revision id ≤ 32 chars; voice/handoff tables created when not production-locked;
production lock skips DDL.

## Staging deploy sequence (owner-approved only)

1. Confirm exact-head CI green on `cursor/nova-growth-intake-crm-voice-9c64`.
2. Prefer pinning an **existing** approved Growth staging service to the tip SHA.
   Do **not** create new paid Render resources. Free blueprint only if no service
   exists and free slots remain (`RENDER_STAGING_OWNER_APPROVAL.md`).
3. Backup staging Postgres (`pg_dump`) before Alembic upgrade.
4. Apply migrations through `20261206_nova_ga_voice_ctrl` with owner approval;
   never delete the original Growth staging DB.
5. Keep live email/SMS/AI/Stripe/Twilio **unset or hard-off**; simulator may be on.
6. Run `OWNER_STAGING_CHECKLIST.md` + `ONE_CALL_ACCEPTANCE_RUNBOOK.md` (simulator only).
7. Confirm Central Intelligence `GET /api/nova/commercial-products` shows Growth
   activity/readiness signals (`commercial_sale: BLOCKED`).

## Rollback

1. Redeploy previous known-good SHA on the same service.
2. Restore `pg_dump` if schema upgrade must be undone (prefer forward-fix when safe).
3. Keep `NOVA_GROWTH_AGENT_RETENTION_DELETE_ENABLED=false`.
4. Kill switch / disable Growth flags if needed.
5. Never point rollback at production `amicor-health-isf` data as a scratch pad.

## Security

- Tenant isolation on every CRM/appointment/voice path (covered by journey tests).
- Twilio signature required; unsigned simulator blocked when flag off.
- REAL_VOICE hard-off; no phone activation in acceptance procedures.
- Widget/JWT secrets only in vault/env — never git.

## Explicitly not done by this agent

Provisioning Render, binding live Twilio, customer outreach, production DDL unlock, merge.
