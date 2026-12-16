# WR HQ evidence HTTP 422 repair — 2026-12-16 (America/Chicago)

## Verdict (this session)

**Code defect identified, corrected, tested, and merged to the HQ Render pin branch.** Production accept confirmation is blocked only on Manual Deploy of HQ tip `4f3eb58` (no `RENDER_API_KEY` in this agent; auto-deploy off).

## Root cause

Live `POST /api/nova/work/enterprise/work-revenue-evidence` returned:

```json
{"detail":[{"type":"missing","loc":["query","request"],"msg":"Field required","input":null}]}
```

Not a sender payload mismatch. The Enterprise receiver imported FastAPI `Request` inside `mount_work_revenue_evidence` while the module used `from __future__ import annotations`. Nested route annotations resolve from **module** globals, so FastAPI treated `request` as a required query field and never reached HMAC validation. Sender tip `d237e156` logged this as `WR_HQ_EVIDENCE_HTTP_422`.

## Correction

Repo: `nova-central-intelligence-staging`  
PR: https://github.com/mahnue04-jpg/nova-central-intelligence-staging/pull/16 (merged)  
Fix commit: `63c9e40f7364d63f38fc8279e71405f8d06cee71`  
Pin merge tip for Manual Deploy: `4f3eb58a9a91b8752fd721fe789127889e404a1f` on `cursor/uid-enterprise-backend-pin-8d4b`

Change: hoist `Request`/`Depends`/`HTTPException` to module scope; keep `app.auth` imports inside `mount` so offline unit tests remain importable.

## Local verification

| Check | Result |
|-------|--------|
| Buggy module unsigned POST | **422** `query.request` |
| Fixed module unsigned POST | **403** `Evidence signature required` |
| `test_http_contract.py` | OK (asserts not 422) |
| `tests/test_work_revenue_evidence_bridge.py` | 5 passed |
| `validate_uid_staging.py` | 54 passed |

## Preserved

| Surface | Tip / note |
|---------|------------|
| WR cron `crn-dca5uqek1f9s738t13p0` | Keep `d237e156` (no redeploy required for this defect) |
| Growth Agent S2S | Untouched |
| Commerce package pin | Untouched by this annotation-only fix |
| Rollback HQ | Prior staging tip / `dep-dc31sggn74is73e4bvi0` baseline remains documented |

## Owner action required for production pass

1. Render Manual Deploy **only** `srv-dbuvlccipgvc73d316ug` from branch `cursor/uid-enterprise-backend-pin-8d4b` tip `4f3eb58` (Build `./build.sh`, Start `./start.sh`).
2. Confirm unsigned POST returns **403** (not 422).
3. Confirm two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` / HQ `accepted:true` from the existing WR cron (or provide `RENDER_API_KEY` / evidence key so the agent can verify).

Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_422_FIX/LOCAL_VERIFICATION.json`
