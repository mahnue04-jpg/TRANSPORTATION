# WR HQ evidence HTTP 422 repair — 2026-12-16 / recheck 2026-12-23 (America/Chicago)

## Verdict

**422 root cause fixed and live.** Unsigned HQ POST is **403** (signature required), not **422**. Two+ distinct-period accepts were owner-correlated on **2026-12-17**. Authenticated dashboard readback of stored evidence is still **not verified in-agent** (GET 401 without owner session). Do not declare 24/7.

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
Pin merge tip: `4f3eb58a9a91b8752fd721fe789127889e404a1f` on `cursor/uid-enterprise-backend-pin-8d4b`

Change: hoist `Request`/`Depends`/`HTTPException` to module scope; keep `app.auth` imports inside `mount` so offline unit tests remain importable.

## Local verification (2026-12-16)

| Check | Result |
|-------|--------|
| Buggy module unsigned POST | **422** `query.request` |
| Fixed module unsigned POST | **403** `Evidence signature required` |
| `test_http_contract.py` | OK (asserts not 422) |
| `tests/test_work_revenue_evidence_bridge.py` | 5 passed |
| `validate_uid_staging.py` | 54 passed |

## Live recheck — 2026-12-23 15:06 CST

| Check | Result |
|-------|--------|
| HQ `/healthz` | **200** `environment=staging synthetic_only=true` |
| Unsigned `POST .../work-revenue-evidence` | **403** `Evidence signature required` |
| Bad-signature POST | **403** `Evidence signature invalid` |
| Unauthenticated `GET .../work-revenue-evidence` | **401** (auth preserved) |
| Workspace shell `/nova/workspace` | **200**; `#work-revenue-scheduled-evidence` + refresh present |
| `work-revenue-evidence.js` | **200** |
| Owner-correlated accepts (2026-12-17, PR #705) | Five matched `WR_HQ_EVIDENCE_ACCEPTED` / HTTP 200 at UTC `06:02:40`, `08:02:28`, `10:02:00`, `12:02:50`, `14:02:28` |
| Authenticated GET evidence body | **Not verified** this recheck (no owner session; no `RENDER_API_KEY`) |
| Health ISF `/api/health/live` | **200** on `amicor-health-isf.onrender.com` (`main`) and `amicor-health-isf-py.onrender.com` |
| Growth pilot `/api/health/live` | **200** |
| Commerce / #706 | Unchanged by this repair |

## Preserved

| Surface | Tip / note |
|---------|------------|
| WR cron `crn-dca5uqek1f9s738t13p0` | Sender tip `d237e156` remains the correlated accept source |
| Growth Agent S2S | Untouched by the annotation fix |
| Commerce package pin | Untouched by this annotation-only fix |
| Rollback HQ | Prior staging tip / `dep-dc31sggn74is73e4bvi0` baseline remains documented |

## Remaining (not a 422 regression)

1. Authenticated owner GET of stored evidence / dashboard panel (needs owner session).
2. Independent Render log reconfirm (`RENDER_API_KEY` still absent).
3. Do not force dashboard connection flags true from HMAC accepts.

Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_422_FIX/LOCAL_VERIFICATION.json`
