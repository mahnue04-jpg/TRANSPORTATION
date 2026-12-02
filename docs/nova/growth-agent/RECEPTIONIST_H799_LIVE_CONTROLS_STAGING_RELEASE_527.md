# h799 staging release package — live-test controls (#527)

**Branch:** `feature/nova-receptionist-527-live-controls`  
**PR:** https://github.com/mahnue04-jpg/TRANSPORTATION/pull/597  
**Prior h799 tip:** `87d485d106826f56fce08eaacd52c0faa34d3491`  
**Scope:** OpenAI Realtime bridge (refuse-closed) + enforceable live-test controls.  
**Live posture:** `REAL_VOICE=False` (hard-off). Kill switch **on** for `+17633437114`. No live calling, no credit purchase, no hosting upgrade, no other AMICOR product changes.

### Credential / spend posture (owner update)

| Check | Result |
|---|---|
| `OPENAI_API_KEY` on h799 | **Present** (non-empty; value not logged) |
| OpenAI credits / auto-reload | Owner-reported ~$29.85 available; auto-reload **disabled** |
| Spend ceiling | **$5 / 24h** (Twilio + OpenAI Realtime) |
| Per-attempt reserve | **$2.00** (covers ~$1.85 worst-case) |
| Attempts / duration / concurrency | 2 / 300s / 1 |
| Allowlist | Owner enters `NOVA_GA_VOICE_ALLOWED_CALLERS` privately in Render (see OpenAI controls doc) |

## Independent verification (this machine)

| Suite | Result |
|---|---|
| Live-controls + Realtime acceptance (`test_nova_receptionist_live_controls_527.py`) | **13 passed** |
| Full Growth Agent + receptionist regression (`test_nova_growth_agent_*` + `test_nova_receptionist_*` + `test_receptionist_*`) | **212 passed**, 14 skipped, 24 subtests |
| Security acceptance (`test_nova_growth_agent_security.py`) | **9 passed** |

Reserve check: Twilio+OpenAI Realtime worst-case ≤5 min ≈ **$1.84**; per-attempt reserve raised **$1 → $2**; two attempts = **$4 ≤ $5** ceiling.

## What this package adds

| Area | Status |
|---|---|
| OpenAI Realtime ↔ Twilio Media Streams (`audio/pcmu` @ 8 kHz) | Implemented; live sockets refuse until `REAL_VOICE` change-control |
| Caller allowlist (fail-closed) | Enforced when controls enabled |
| $5 / 24h spend ceiling (Twilio + OpenAI) | Enforced via persistent `GaUsageEvent` meters |
| $2.00 per-attempt reserve | Covers ~$1.84 worst-case Twilio+Realtime + contingency; 2 attempts = $4 ≤ $5 |
| Max 2 attempts / 24h, concurrency 1, duration 300s auto-terminate | Enforced |
| Duplicate Twilio webhook callbacks | Idempotent (`status=duplicate`) |
| Kill switch precedence | Unchanged — still wins |

## Exact-commit deploy (existing infrastructure only)

| Item | Value |
|---|---|
| Service | `nova-receptionist-staging-h799` (`srv-dbtka2ei0phs73dk80dg`) |
| DB | `nova-receptionist-staging-db-h799` / `nova_ga_receptionist_dispos` |
| Plan | free web — **no upgrade** |
| autoDeploy | **off** |
| Start | `python scripts/receptionist_staging_start.py` |

### Deploy steps (after PR merge / owner pin)

1. Confirm tip SHA: `git rev-parse HEAD` (40-char hex of this package).
2. Re-run regression + security suites on that tip; record pass counts in the PR.
3. Render staging service only:
   - Build guard: `test "$RENDER_GIT_COMMIT" = <FULL_SHA> && pip install -r requirements.txt`
   - `NOVA_GA_EXPECTED_GIT_COMMIT=<FULL_SHA>`
   - Keep `REAL_VOICE` hard-off; **do not** set `NOVA_GA_LIVE_VOICE_ARM`, `NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED`, or `NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED`
   - Keep kill switch **on** for `+17633437114`
4. Manual Deploy of that exact commit only.
5. Accept when `GET /api/health/readiness` → 200 and `traffic_ready: true`.
6. Confirm live flags still show `REAL_VOICE: false` and mapping `kill_switch: true`.

### Optional env (controls prep only — still refuse live)

Non-secret controls may be staged **without** clearing the kill switch:

- `NOVA_GA_VOICE_TEST_CONTROLS_ENABLED=true`
- `NOVA_GA_VOICE_TEST_SPEND_CEILING_USD=5`
- `NOVA_GA_VOICE_TEST_RESERVE_PER_ATTEMPT_USD=2`
- `NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H=2`
- `NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS=300`
- `NOVA_GA_VOICE_MAX_CONCURRENT_CALLS=1`
- `NOVA_GA_VOICE_ALLOWED_CALLERS=+1XXXXXXXXXX` *(owner From only)*
- `NOVA_GA_CONVERSATIONAL_AI_PROVIDER=openai_realtime` *(selection only)*

Still required before any live arm (separate owner step): `OPENAI_API_KEY` secret on Render.

### Rollback

1. Restore build guard + `NOVA_GA_EXPECTED_GIT_COMMIT` to `87d485d106826f56fce08eaacd52c0faa34d3491` (or prior known-good).
2. Manual Deploy that SHA.
3. Confirm readiness 200; leave kill switch on.

## Deployment readiness

| Question | Answer |
|---|---|
| Ready to **review / merge** this branch for h799 staging pin? | **YES** after suite green on tip |
| Ready to **activate live calling**? | **NO** — kill switch on, `REAL_VOICE` hard-off, `OPENAI_API_KEY` / allowlist still owner-gated |
| Purchase credits / raise hosting / touch other products? | **NO** |

See also: `RECEPTIONIST_OPENAI_REALTIME_LIVE_CONTROLS_527.md`.
