# Creative Studio production verification — 2026-12-16

**Timezone:** America/Chicago (UTC-6)  
**Main tip verified in git:** `0a53dc42d705c112cccf52fbf546be905d6bec97` (PR #708 merge)  
**Constraint:** Read-only HTTP probes only. No Render Manual Deploy. No paid Kling/fal jobs. No Delivery changes. No fabricated playback success.

## Host map (honesty)

| Host | Role | Observed `deploy_commit` | Observed `deploy_branch` | First check (Chicago) |
|---|---|---|---|---|
| `https://amicor-health-isf.onrender.com` | **Canonical #708 live host** | `0a53dc42d705c112cccf52fbf546be905d6bec97` | `main` | 2026-12-16T01:06:34-0600 |
| `https://amicor-health-isf-py.onrender.com` | Separate service — still old tip | `90c75a4251867cc9ca4dd61118e43c04782bd5ca` | `fix/creative-studio-restore-page-20261031` | 2026-12-16T00:57:11-0600 (poll start); still unchanged at 2026-12-16T01:06:34-0600 |

**Verdict on deploy tip:** PASS on `amicor-health-isf.onrender.com` (`deploy_commit` starts with `0a53dc42`).  
**Do not treat** `amicor-health-isf-py.onrender.com` as the #708 production tip — it remained on `90c75a42…` throughout this verification window.

Initial mis-poll of the `-py` host (00:57–01:05 Chicago) is preserved below for honesty; all Creative Studio acceptance checks were re-run against the canonical host after correction.

---

## Verification matrix

| # | Check | Host | HTTP | Pass/Fail | Notes |
|---|---|---|---|---|---|
| 1 | `/api/health/live` tip = `0a53dc42…` | `amicor-health-isf` | 200 | **PASS** | `deploy_commit=0a53dc42d705c112cccf52fbf546be905d6bec97`, `deploy_branch=main` (2026-12-16T01:06:34-0600) |
| 1b | Same tip on `-py` host | `amicor-health-isf-py` | 200 | **FAIL (expected — different service)** | Still `90c75a4251867cc9ca4dd61118e43c04782bd5ca` / `fix/creative-studio-restore-page-20261031` |
| 2 | Creative Studio shell `/nova/creative/` | `amicor-health-isf` | 200 | **PASS** | Title `AMICOR Creative Studio`; header `brand-kicker=AMICOR`; h1 `Creative Studio`; `$49` present in shell |
| 3 | `/api/nova/creative/ops-report` | `amicor-health-isf` | **401** | **PASS** | Auth gate (`Authentication required`), **not** 404. Contrast: `-py` host returns **404** |
| 4 | `/api/nova/creative/enterprise-status` | `amicor-health-isf` | **401** | **PASS** | Auth gate, not 404. Contrast: `-py` host returns **404** |
| 5 | Public hero branding AMICOR (not Nova kicker) | `amicor-health-isf` | 200 | **PASS** | Header/title use plain **AMICOR**. Body still contains “AMICOR Nova” in demo/script defaults (not hero kicker) |
| 6 | Commercial products surface | `amicor-health-isf` | mixed | **PARTIAL** | Standalone `/api/nova/commercial-products` → **404** (absent from OpenAPI on this tip). Creative `/api/nova/creative/pricing` → **401** auth gate (present). Shell shows **$49**. Contrast: `-py` OpenAPI **has** `/api/nova/commercial-products` (401) |
| 7 | Auth-metadata `production_owner` + `financial_intelligence` | `amicor-health-isf` | 200 | **PASS** | Both keys present after #708. `production_owner.connected=true`, `matched_code=AMICOR-DEFAULT`. `financial_intelligence.fabricated=false`, LIVE settled unavailable |
| 7b | Same keys on `-py` (pre-#708 tip) | `amicor-health-isf-py` | 200 | **FAIL (absent)** | Keys missing on old tip (expected until that host moves) |
| 8 | PR #701 / genuine motion (high-level, no spend) | git + live | n/a | **NOT LIVE on main tip** | PR #701 still **open**, base `fix/creative-studio-restore-page-20261031`, head **not** in `main` ancestry. Live assemble routes **404**. Report claims prior playable artifacts under `/opt/cursor/artifacts/` from 2026-12-15 — **not re-played or re-spent here** |

---

## Probe detail — canonical host (`amicor-health-isf.onrender.com`)

Probed 2026-12-16T01:06:39–01:06:43 America/Chicago.

### `/api/health/live` — PASS

```json
{
  "status": "ok",
  "environment": "production",
  "deploy_commit": "0a53dc42d705c112cccf52fbf546be905d6bec97",
  "deploy_branch": "main",
  "frontend_build_version": "0a53dc42d705",
  "hydration_version": "0a53dc42d705"
}
```

HTTP **200**.

### `/nova/creative/` shell — PASS

| Signal | Observed |
|---|---|
| HTTP | 200 (~25 122 bytes) |
| `<title>` | `AMICOR Creative Studio` |
| Header brand-kicker | `AMICOR` |
| Header h1 | `Creative Studio` |
| `$49` in page | present |
| “AMICOR Nova” in hero/header kicker | **no** (kicker is plain AMICOR) |
| “AMICOR Nova” elsewhere in body | yes (60s demo card, brand defaults, presenter script) — not counted as hero failure |

### `/api/nova/creative/ops-report` — PASS (auth gate)

- HTTP **401** `{"detail":"Authentication required"}`
- OpenAPI on this host lists the route (`GET`)

### `/api/nova/creative/enterprise-status` — PASS (auth gate)

- HTTP **401** `{"detail":"Authentication required"}`
- OpenAPI lists the route (`GET`)

### `/api/enterprise/nova-growth/auth-metadata` — PASS

HTTP **200**. Keys include:

- `production_owner` — **present**
  - `connected: true`
  - `matched_code: "AMICOR-DEFAULT"`
  - `resolution_source: "health_isf_amicor_code"`
  - `creates_duplicate_org: false`
- `financial_intelligence` — **present**
  - `fabricated: false`
  - `test.status: "separated"`
  - `live_settled.available: false` / `status: "not_provisioned_in_enterprise_reporter"`
  - `operations.enterprise_grants_stripe_live: false`
  - `operations.customer_charged_by_enterprise: false`

Note: Growth S2S token appears **unconfigured** on this host (`configured: false`, `normalize_status: "missing"`). That is orthogonal to field presence from #708.

### Commercial products — PARTIAL

| Path | HTTP | OpenAPI on tip? | Notes |
|---|---|---|---|
| `/api/nova/commercial-products` | **404** | **No** on `amicor-health-isf` | Referenced by Enterprise dashboard helper code; standalone route not registered on this tip |
| `/api/nova/creative/pricing` | **401** | Yes | Auth gate — Creative commercial pricing surface exists |
| Shell `$49` | n/a | n/a | Visible in Creative Studio HTML |

Honest outcome: commercial Creative offer signals exist (pricing auth-gate + `$49` copy). The named `/api/nova/commercial-products` catalog endpoint is **not** live on the #708 host (it **is** present on the older `-py` tip).

### Genuine motion / PR #701 — high-level only (no paid jobs)

| Item | Observation |
|---|---|
| PR #701 state | **Open** (not merged); title covers Issue #700 Kling walk+lipsync |
| Base branch | `fix/creative-studio-restore-page-20261031` |
| In `main` ancestry? | **No** (`09fefe96…` not ancestor of `0a53dc42`) |
| `genuine_motion.py` on main tip | **Absent** |
| Live `…/assemble/genuine-walking-proof` | **404** |
| Live `…/assemble/genuine-walking-commercial-30s` | **404** |
| Branch report | `docs/verification/creative-studio-issue-700-2026-12-15-REPORT.md` claims prior 5s + 30s playable MP4s from existing fal credits (2026-12-15). **This verification did not replay media, start Kling/fal jobs, or spend credits.** |

---

## Contrast probes — stuck `-py` host (`amicor-health-isf-py.onrender.com`)

Recorded for honesty; **not** the #708 acceptance host.

| Path | HTTP | Notes (Chicago window 00:57–01:06) |
|---|---|---|
| `/api/health/live` | 200 | `deploy_commit=90c75a425186…`, `deploy_branch=fix/creative-studio-restore-page-20261031` (unchanged across ~15 min poll) |
| `/nova/creative/` | 200 | Also titled AMICOR Creative Studio on this tip |
| `/api/nova/creative/ops-report` | **404** | Route missing on this tip |
| `/api/nova/creative/enterprise-status` | **404** | Route missing on this tip |
| `/api/enterprise/nova-growth/auth-metadata` | 200 | **No** `production_owner`; **no** `financial_intelligence` |
| `/api/nova/commercial-products` | **401** | Present on OpenAPI; auth gate |

---

## Summary

| Area | Result |
|---|---|
| #708 tip live | **PASS** on `amicor-health-isf.onrender.com` (`0a53dc42…` / `main`) |
| `-py` host | Still old tip — different service; do not confuse with #708 |
| Creative shell + AMICOR hero branding | **PASS** |
| ops-report / enterprise-status | **PASS** (401 auth, not 404) |
| auth-metadata owner + financial fields | **PASS** (present) |
| commercial-products named route | **PARTIAL** (404 on #708 host; Creative pricing 401 + `$49` copy OK) |
| PR #701 genuine motion on this tip | **NOT LIVE** (PR open; routes 404; no new spend / no playback claim) |

**No Render deploys were triggered. No paid provider calls were made.**
