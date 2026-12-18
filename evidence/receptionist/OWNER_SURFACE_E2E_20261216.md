# Receptionist owner-surface E2E — 2026-12-16

**Branch:** `fix/receptionist-owner-surface-20261216`  
**Service:** `nova-receptionist-staging-h799` (`srv-dbtka2ei0phs73dk80dg`)  
**Timezone:** America/Chicago (CST)

## Code fixes on this tip

1. **`_mount_owner_surface` auth registration** — FastAPI does not register routes copied via `APIRouter.routes.append` + `include_router`. Switched to validate-then-`app.add_api_route` so `/api/auth/login` and `/api/auth/me` actually mount; allowlist mismatch leaves the app unmodified.
2. **Test isolation** — `test_receptionist_status_not_connected` clears leftover `GaCalendarConnection` rows so suite order does not report `revoked` as “Not connected”.

## Local regression results

Command (backend, `PYTHONPATH=.`, `--noconftest`):

```
pytest tests/test_receptionist_owner_surface_allowlist.py \
  tests/test_receptionist_runtime_fallback.py \
  tests/test_receptionist_early_http.py \
  tests/test_receptionist_staging_start.py -k 'not readiness_http_200' \
  tests/test_nova_growth_agent_security.py \
  tests/test_nova_growth_agent_voice.py \
  tests/test_rose_garden_voice_window.py \
  tests/test_nova_receptionist_live_controls_527.py \
  tests/test_nova_growth_agent_receptionist_http.py \
  tests/test_nova_growth_agent_owner_gate.py
```

| Result | Count |
|--------|------:|
| Passed | 87 |
| Skipped | 1 |
| Failed | 0 |
| Deselected | 1 (`test_staging_readiness_http_200_without_google_twilio`) |

Raw log: `evidence/receptionist/TEST_RESULTS_20261216.txt`

## Local owner-surface / auth / voice verify

See `LOCAL_OWNER_SURFACE_VERIFY_20261216.json`:

| Check | Result |
|-------|--------|
| `/nova/growth` | 200 HTML |
| `POST /api/auth/login` | 422 (route present; body validation) |
| `GET /api/auth/me` | 401 (auth required) |
| `POST /api/auth/register` | 404 (restricted off allowlist) |
| Voice webhook before ready (bad signature) | 503 Reject TwiML |
| `REAL_VOICE` | false |

## Exact-commit safeguard

Deploy must set `NOVA_GA_EXPECTED_GIT_COMMIT` to the **full 40-char** tip SHA (exact equality with `RENDER_GIT_COMMIT`). Preserve build guard; do not weaken.

## Render deploy

| Field | Value |
|-------|-------|
| Code tip (owner-auth fix + tests + evidence body) | `04d6271ab61ef4b802301b71c90acac283447c88` |
| Branch HEAD at evidence close | see `git rev-parse origin/fix/receptionist-owner-surface-20261216` |
| Branch | `fix/receptionist-owner-surface-20261216` |
| Pin rule | Set `NOVA_GA_EXPECTED_GIT_COMMIT` to the **exact** 40-char SHA of the Manual Deploy commit (branch HEAD) |
| Deployment ID | _(pending — RENDER_API_KEY not available to agent)_ |
| Live verify | _(pending deploy)_ |

## Live baseline (pre-deploy, America/Chicago)

Service still on tip `9a4a41bff6aa` (owner UI/auth **not** present):

| Path | HTTP |
|------|-----:|
| `/api/health/readiness` | 200 (`runtime=receptionist`, `voice_ready=true`) |
| `/nova/growth` | 404 |
| `/api/auth/login` | 404 |
| `/api/auth/me` | 404 |
| `/api/nova/growth-agent/receptionist/status` | 401 (protected API present) |

PR: https://github.com/mahnue04-jpg/TRANSPORTATION/pull/711  
Branch HEAD for Manual Deploy pin: `f2c011029613de018c90dfd29b5b698fb0b02cbc`

## Constraints honored

- No new Render services / Postgres / spend
- No credential rotation
- Live voice left OFF
- No unauthorized outreach
- Enterprise Commerce deploy `d4616592` untouched
- TRANSPORTATION #706 remains draft; #705 remains on hold
