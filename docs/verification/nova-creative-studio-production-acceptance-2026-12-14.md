# AMICOR Nova Creative Studio — Production Acceptance

**Date:** 2026-12-14 (America/Chicago)  
**Creative production branch:** `fix/creative-studio-restore-page-20261031`  
**Merged PR #687:** `c4259a17` (CI SUCCESS, mergeable CLEAN)  
**Follow-up UI PR branch:** `cursor/nova-creative-acceptance-ui-3528` (Enterprise `nova_creative` visual strip)  
**Do not merge:** draft PR #413 → `main`

## Merge verification

| Check | Result |
|---|---|
| PR #687 CI | SUCCESS (9 successful required/optional checks) |
| Merge into Creative production branch | **MERGED** at `c4259a17` |
| Base | `fix/creative-studio-restore-page-20261031` |

## Deploy status

Render `amicor-health-isf` requires **Manual Deploy** for this branch. No Render API token is available to this agent.

**Owner deploy steps (authorized Manual Deploy):**
1. Render → `amicor-health-isf` → Manual Deploy from `fix/creative-studio-restore-page-20261031` at `c4259a17` (or later acceptance-ui merge tip).
2. Confirm `/api/health` returns ok.
3. Confirm both `/nova/creative` and `/nova/creative/` titles are **AMICOR Nova Creative Studio**.
4. Confirm Growth self-check remains `operations_linked` + `bidirectional`.

## Pre-deploy live baseline (America/Chicago ~01:11)

| Probe | Result |
|---|---|
| Growth self-check | `connected` / `operations_linked` / `bidirectional` |
| Genova plate on `/media/nova-creative/...` | HTTP 200 (durable disk content still served) |
| `/nova/creative` | Creative Studio |
| `/nova/creative/` | Wrong SPA shell (**pending deploy of slash fix**) |
| Owner-preview route | Not live until Manual Deploy |

## Enterprise Dashboard visual strip

`health-isf.js` now renders `#nova-creative-enterprise-strip` from `enterpriseDashboard.nova_creative`, including:
- Studio link / status / durable media / Central ops sync
- Sale gate BLOCKED
- Paid photoreal motion owner-gated
- Free assemble 15/30/60
- Growth bidirectional indicator

## Owner-preview generation

Local acceptance MP4s (Genova, pipeline_ok):
- `/opt/cursor/artifacts/amicor-creative-studio-15s-acceptance.mp4`
- `/opt/cursor/artifacts/amicor-creative-studio-30s-acceptance.mp4`
- `/opt/cursor/artifacts/amicor-creative-studio-60s-acceptance.mp4`

Token mint evidence (local JWT): `/opt/cursor/artifacts/nova-creative-owner-preview-acceptance.json`

**Production working links** are minted after deploy via:
`POST /api/nova/creative/projects/{id}/assets/{asset_id}/owner-preview`  
then opened at `GET /api/nova/creative/owner-preview/{token}`.

## Spend / owner-approval gates (must remain enforced)

| Gate | Expected |
|---|---|
| Image live | OFF unless `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` |
| Video/Kling live | OFF unless dual video/kling flags |
| Talking presenter (D-ID) | OFF unless live flag |
| External publishing | OFF |
| Commercial sale | BLOCKED |
| Owner preview | `publish_ready=false` |

## Remaining before full production acceptance PASS

1. Owner Manual Deploy of Creative production branch
2. Post-deploy trailing-slash recheck
3. Import/register 15/30/60 acceptance MP4s (or re-assemble on host) and mint live owner-preview URLs
4. Confirm Enterprise dashboard strip visible while signed in as staff/ops
5. Durable media marker/files still present after that restart/deploy

## Nova Work & Revenue

Once the deploy checklist above is green, Creative Studio is **prepare-only owner-review ready**. Independent Nova Work & Revenue execution can proceed without reopening Creative P1–P4.


## Merge updates (same day)

| PR | Result |
|---|---|
| #687 | MERGED `c4259a17` into Creative production branch |
| #688 (Enterprise `nova_creative` visual strip) | MERGED `7c5ed991` into Creative production branch |

**Current Creative production tip (GitHub):** `7c5ed991`

Live host still on older deploy (Growth ops echo `b78a49cff5ed`) until Render Manual Deploy.

## Deploy authorization status

Render dashboard is **not signed in** in this agent environment (login-next). No `RENDER_API_KEY` / deploy hook secret is bound.

**Owner Manual Deploy required now:**
- Service: `amicor-health-isf`
- Branch: `fix/creative-studio-restore-page-20261031`
- Tip: `7c5ed991` (includes #687 + #688 + interim Creative fixes)

### Post-deploy acceptance commands

```bash
# Trailing slash
curl -sS https://amicor-health-isf-py.onrender.com/nova/creative | rg -o '<title>[^<]+'
curl -sS https://amicor-health-isf-py.onrender.com/nova/creative/ | rg -o '<title>[^<]+'
# Both must be AMICOR Nova Creative Studio

# Growth
curl -sS https://amicor-health-isf-py.onrender.com/api/enterprise/nova-growth/self-check | jq '.nova_growth|{connected,operations_linked,bidirectional}'

# Durable Genova plate still present after restart/deploy
curl -sS -o /dev/null -w '%{http_code} %{size_download}\n' \
  https://amicor-health-isf-py.onrender.com/media/nova-creative/nova-c4edd02f88a04f7081a79a18fd98a935.png

# Owner preview (after authenticated mint)
# POST /api/nova/creative/projects/{id}/assets/{asset_id}/owner-preview
# GET  /api/nova/creative/owner-preview/{token}
```

Local preview mint evidence: `/opt/cursor/artifacts/nova-creative-owner-preview-acceptance.json`  
Local commercials: `/opt/cursor/artifacts/amicor-creative-studio-{15,30,60}s-acceptance.mp4`

## Verdict (pre Manual Deploy)

**Code acceptance: PASS** on Creative production branch tip `7c5ed991`.  
**Live production acceptance: BLOCKED on owner Manual Deploy.**  
Do not declare Creative Studio fully live-complete until trailing slash + owner-preview APIs are verified on the Render host.

Nova Work & Revenue may be prepared for independent execution in parallel; Creative owner-review can start from local acceptance artifacts immediately.
