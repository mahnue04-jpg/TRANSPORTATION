# AMICOR Receptionist restoration — findings (2026-12-16)

America/Chicago — 2026-12-16 ~01:00 AM CST (2026-12-16 ~07:00 UTC)

No new spend. No token rotation. No Manual Deploy of HQ/WR. No Health ISF redeploy.
Live voice assumed OFF; code on the live staging tip keeps `REAL_VOICE = False`.
TRANSPORTATION #705 left pending; #706 left draft. Delivery surfaces untouched.

## Verdict

| Question | Answer |
| --- | --- |
| Is receptionist on Health ISF `main` (`0a53dc42`)? | **No** — `backend/app/core/nova/growth_agent` absent; `/api/nova/growth-agent/*` → 404 |
| Is there an existing paid staging surface? | **Yes** — `nova-receptionist-staging-h799` (API up; tip `9a4a41bf`) |
| Is the owner UI restored on that surface? | **No** — `/nova/growth` and `/api/auth/login` → 404 |
| Can we restore with **$0 incremental** spend? | **Yes path exists**: Manual Deploy a tip that remounts auth + static onto **existing** h799 (do not provision a second DB) |
| Code-only restore onto Health ISF `main` this PR? | **Blocked** — would require merging draft stacks #528/#614 (+ migrations) into production ISF |
| Fabricated live receptionist? | **No** |

## What “receptionist restoration” means here

Three related but distinct layers:

1. **Draft pilot #528** (`cursor/nova-receptionist-pilot-527-c9ac` @ `efc87e15`) — full Growth Agent + Google OAuth + sync outbox + Twilio boundary + labeled simulator + owner UI. Stacked on calendar draft #526. **Never merged to main.** Docs: `RECEPTIONIST_PILOT_527.md`, staging approval package.
2. **Draft voice/CRM finish #614** (`cursor/nova-growth-intake-crm-voice-9c64` @ `7c415824`) — intake → CRM → appointments + controlled voice webhook/simulator on a different Growth base. **Still draft.**
3. **Live Rose Garden slim runtime** on paid staging `nova-receptionist-staging-h799` @ `9a4a41bf` (`fix/rose-garden-controlled-voice-window`) — dedicated `receptionist_runtime` FastAPI (23 OpenAPI paths). Health returns `runtime=receptionist`, `voice_ready=true`. That flag means routes finished mounting — **not** live PSTN.

Blueprint correction **#529** documents that Render already has paid DB `nova-receptionist-staging-db-h799` and web `nova-receptionist-staging-h799`. Re-applying the blueprint risks **duplicate paid resources**.

## Live probes (this session)

Source JSON: `evidence/receptionist/probes_20261216.json`

| Surface | Probe | Result |
| --- | --- | --- |
| h799 | `GET /api/health/readiness` | **200** `{"runtime":"receptionist","commit":"9a4a41bff6aa","voice_ready":true}` |
| h799 | `GET /nova/growth` | **404** |
| h799 | `GET /static/nova-growth/index.html` | **404** |
| h799 | `POST /api/auth/login` | **404** (auth router not mounted on slim runtime) |
| h799 | `GET /api/nova/growth-agent/receptionist/status` | **401** Authentication required (API present, auth preserved) |
| h799 | `POST /api/nova/growth-agent/voice/simulator/run` | **401** (simulator present, auth preserved) |
| Health ISF | `GET /api/nova/growth-agent/receptionist/status` | **404** |
| Health ISF | `GET /nova/growth` | **200** platform shell title `AMICOR — Transport. Care. Connect.` (static `?v=0a53dc42d705`) — **not** Growth Agent owner UI |
| Template host `nova-receptionist-staging.onrender.com` | readiness | **404** (not provisioned under that name) |
| `nova-growth-validation-490` | readiness | **503** `not_ready` (existing Growth staging; leave alone) |

OpenAPI on h799: title `AMICOR Nova Receptionist`, **23** paths — calendar/handoff/notification/receptionist/voice only. No `/api/auth/*`.

## Why owner UI is broken on h799 (root cause)

`backend/app/receptionist_runtime.py` on tip `9a4a41bf` mounts only:

- health live/readiness
- asynchronously: `receptionist_router` (Growth Agent API + Twilio webhook)
- early fallback TwiML while voice routes load

It does **not** mount:

- `StaticFiles` for `/static` (even though `backend/static/nova-growth/*` exists in the image tree)
- `/nova/growth` FileResponse (exists on full `main.py` in the same tip)
- `app.auth.router` (`/api/auth/login`, `/api/auth/me`) — required by `growth.js`

So APIs are auth-gated correctly, but there is no way for the owner SPA to obtain a JWT on this process.

## Restore path (preferred — $0 incremental)

**Target:** existing `nova-receptionist-staging-h799` + existing paid DB.  
**Do not** create `nova-receptionist-staging-db` again.  
**Do not** Manual Deploy HQ (`1768057c`) or WR (`d237e156`).  
**Do not** redeploy Health ISF (auto-deploying `0a53dc42`).

1. Start from tip `9a4a41bff6aa` (or successor on `fix/rose-garden-controlled-voice-window`).
2. Apply `evidence/receptionist/RESTORE_OWNER_SURFACE_ON_RUNTIME.patch` (auth + `/nova/growth` + `/static`).
3. Keep hard-offs: `REAL_VOICE=False`, no live SMS/calendar writes, kill switch / number map server-side.
4. Owner **Manual Deploy** that exact SHA to `nova-receptionist-staging-h799` (`autoDeployTrigger: off`).
5. Verify with:

```bash
cd backend
python scripts/verify_receptionist_restore_surface.py \
  --out ../evidence/receptionist/verify_after_deploy.json
```

Expected after restore: `owner_surface_restored: true` (HTML 200, static 200, auth not 404, receptionist/simulator still 401 unauthenticated).

## Paths that remain blocked without owner spend / approvals

| Path | Blocker |
| --- | --- |
| New isolated staging DB while `nova_ga_490_dispos` holds the free Postgres slot | **+$6/mo** Basic-256mb (or free the 490 slot). Agent must not purchase. |
| Merge #528 / #614 into Health ISF `main` | Draft stacks; additive migrations; production DB migration needs separate approval; Delivery freeze; Nova freeze window |
| Live Google OAuth / live Twilio audio / real SMS | Credentials + owner arming; `REAL_*` hard-offs; unauthorized outreach forbidden |
| Reuse 490 tip as receptionist | Wrong tip lineage; missing receptionist tables/OAuth/voice; risk to website-inquiry gates |

## What this PR restores vs leaves blocked

| Restored in-repo (this PR) | Still blocked / owner action |
| --- | --- |
| Honest inventory + probe evidence | Manual Deploy of owner-surface patch to h799 |
| Contract module + unit tests | Merging draft #528/#614 to main |
| Verification script | Any paid Postgres / new Render service purchase |
| Exact patch for slim runtime owner surface | Live voice / SMS / calendar activation |

## Related refs (leave as-is)

| Ref | State | Note |
| --- | --- | --- |
| PR #528 | draft | Full receptionist pilot |
| PR #529 | draft | Paid blueprint correction; warns against duplicate infra |
| PR #614 | draft | Intake/CRM/voice blockers |
| PR #705 | open/pending | Enterprise reliability acceptance — do not disturb |
| PR #706 | draft | HQ package tip only — do not merge to main |
| Health ISF deploy | auto `0a53dc42` | Do not redeploy from this agent |

## How to verify (no spend)

```bash
# Unit (no network). Use --noconftest when local env lacks SQLAlchemy;
# full backend CI loads conftest normally.
cd backend
PYTHONPATH=. python3 -m pytest --noconftest -q tests/test_receptionist_restore_contract.py

# Live honesty probe (read-only HTTP)
python3 scripts/verify_receptionist_restore_surface.py
```

Pass criteria for “restored owner surface on existing staging”: script reports `owner_surface_restored_on_h799: true` and `implies_live_voice: false`.
