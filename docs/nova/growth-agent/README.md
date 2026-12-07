# AMICOR Nova AI Business Growth Agent

Consent-first multi-tenant customer engagement MVP hosted on the FastAPI Nova platform (`amicor-health-isf`).

- APIs: `/api/nova/growth-agent/*` (default-off: `NOVA_GROWTH_AGENT_ENABLED`)  
- UI: `/nova/growth`  
- Docs: this folder  
- Issue: #485  

See `ARCHITECTURE_INVENTORY.md`, `CHANGE_MAP.md`, `THREAT_MODEL.md`, `RELEASE_CHECKLIST.md`, `DEMO_RUNBOOK.md`, `SELF_AUDIT.md`.

Commercial release prep (draft PRs; no live telephony):

- `OWNER_RELEASE_PROCEDURE.md` — **single** owner release procedure (use this)
- `OWNER_COMMERCIAL_RELEASE_CHECKLIST.md` — condensed checklist mirroring the procedure
- `STAGING_DEPLOY_PREP.md` — staging pin, PG migration, rollback, security
- `ONE_CALL_ACCEPTANCE_RUNBOOK.md` / `CONTROLLED_VOICE_TEST_PROCEDURE.md` — AI Receptionist simulator acceptance
- `backend/scripts/validate_growth_migration_head.py` — offline Alembic head validation
