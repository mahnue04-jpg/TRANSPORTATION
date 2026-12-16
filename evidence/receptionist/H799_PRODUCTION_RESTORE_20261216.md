# h799 Receptionist production restore — 2026-12-16 (America/Chicago)

## 1. Verified CI tip (reconciled)

| Field | Value |
|-------|-------|
| Branch | `fix/receptionist-owner-surface-20261216` |
| Exact commit | `28a54bafea83cf06f97eaf8f60d5fb395302a583` |
| PR | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/711 |
| CI | **24 checks, 0 failures** (20 success + 3 neutral/skip incl. Bugbot usage limit) |
| Mergeable | CLEAN |

Includes owner-auth allowlist mount fix, suite isolation, and Py3.11 `nova_router` import fix.


**Deploy pin policy:** Manual Deploy / `NOVA_GA_EXPECTED_GIT_COMMIT` must use CI-green code tip `28a54bafea83cf06f97eaf8f60d5fb395302a583`. Later docs/script commits on the same branch are evidence-only and must not change the pin unless CI is re-verified on a new code tip.

## CI refresh (2026-12-16 02:53 CST)

| Ref | Result |
|-----|--------|
| Deploy pin `28a54bafea83cf06f97eaf8f60d5fb395302a583` | 23 checks: 20 success + 3 neutral; **0 failures** |
| Branch tip `9a97af1f91d7c3ad1bd9c417c7d573f33a7135da` | 23 checks: 20 success + 3 neutral; **0 failures** (docs/scripts only) |
| Ancestry | `28a54baf` ⊂ tip `9a97af1f` — **pin unchanged** |

Snapshot: `evidence/receptionist/CI_STATUS_TIP_AND_PIN_20261216.json`

Live re-probe (2026-12-16 02:53 CST): readiness 200 `commit=9a4a41bff6aa` `runtime=receptionist`; `/nova/growth` 404; `/api/auth/login` 404; `/api/auth/me` 404; status 401; Enterprise `AMICOR-DEFAULT` connected. Artifact: `/opt/cursor/artifacts/H799_PRODUCTION_RESTORE/LIVE_VERIFY_STILL_PREDEPLOY_20261216T085330Z.json`

**Blocker unchanged:** `RENDER_API_KEY` missing — cannot PATCH/deploy `srv-dbtka2ei0phs73dk80dg`. #705 open/pending, #706 draft — untouched.

## 2. Existing Render target (do not create new)

| Field | Value |
|-------|-------|
| Service | `nova-receptionist-staging-h799` |
| Service ID | `srv-dbtka2ei0phs73dk80dg` |
| URL | https://nova-receptionist-staging-h799.onrender.com |
| Start command | `python scripts/receptionist_staging_start.py` (preserve) |
| DB | existing `nova-receptionist-staging-db-h799` / `nova_ga_receptionist_dispos` (preserve) |
| Auto-deploy | keep **off** |

## 3. Exact-commit safeguard update

Set **only** this env (preserve all other env vars / secrets):

```
NOVA_GA_EXPECTED_GIT_COMMIT=28a54bafea83cf06f97eaf8f60d5fb395302a583
```

Guard behavior (`receptionist_staging_start.py`): full **40-char hex**, exact equality with `RENDER_GIT_COMMIT`/`GIT_COMMIT` — no prefix match. Do **not** weaken.

Also set service **branch** to `fix/receptionist-owner-surface-20261216`.

## 4. One Manual Deploy (Saye Render workspace)

Blocked in this agent: no `RENDER_API_KEY`.

Owner/API path (single deploy):

1. Update branch + `NOVA_GA_EXPECTED_GIT_COMMIT` as above  
2. Manual Deploy **once**  
3. Record `dep-…` ID below  

| Field | Value |
|-------|-------|
| Deployment ID | _(pending)_ |
| Live `commit` from `/api/health/readiness` | _(pending — must start with `28a54baf`)_ |

Helper (when key is available):

```bash
export RENDER_API_KEY=…   # Saye workspace
python backend/scripts/deploy_receptionist_h799_once.py \
  --commit 28a54bafea83cf06f97eaf8f60d5fb395302a583 \
  --branch fix/receptionist-owner-surface-20261216
```

## 5. Pre-deploy live baseline (still old tip)

Re-probed 2026-12-16 02:53 CST (still waiting on Manual Deploy):

| Path | Result |
|------|--------|
| `/api/health/readiness` | 200 `runtime=receptionist`, tip `9a4a41bff6aa` |
| `/nova/growth` | 404 |
| `/api/auth/login` | 404 |
| `/api/auth/me` | 404 |
| `/api/nova/growth-agent/receptionist/status` | 401 (API present, auth-gated) |
| Enterprise auth-metadata | `production_owner.connected=true`, `AMICOR-DEFAULT` |

## 6. Post-deploy verify checklist

```bash
python backend/scripts/verify_receptionist_h799_live.py \
  --expect-commit 28a54bafea83cf06f97eaf8f60d5fb395302a583
```

Expect:

| Check | Pass when |
|-------|-----------|
| Owner UI `/nova/growth` | 200 HTML |
| Login route | not 404 (401/422 without valid body/creds) |
| `/api/auth/me` | 401 without token |
| `/api/auth/register` | 404 (allowlist) |
| Protected receptionist status | 401 |
| Voice fallback / readiness | `voice_ready` boolean; `REAL_VOICE` stays false |
| Enterprise | Health ISF `production_owner` still connected (`AMICOR-DEFAULT`) — separate host |

## 7. Constraints

- #705 pending · #706 draft  
- No HQ / Commerce `d4616592` redeploy  
- No new spend, infra, credential rotation, live voice, unauthorized outreach  
