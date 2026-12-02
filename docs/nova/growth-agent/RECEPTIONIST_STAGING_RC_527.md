# Staging release candidate — Nova AI Receptionist (#527)

**Branch:** `feature/nova-receptionist-527-conversational-voice`  
**Base:** `9c28a1a8c06968fe58704faea65822195154c8c3`  
**Candidate tip:** `a7eb562b83ccba500876124888a34f9505507344`  
**Feature RC commit:** `8f141be8c8d36de379d0006186182292c381c7b9`

Live providers, payments, number purchases, and public website changes are **not** authorized by this package.

## Independent verification (this machine)

| Suite | Result |
|---|---|
| Prior 45-test conversational / staging import bundle | **45 passed** |
| Full Growth Agent + receptionist regression (`test_nova_growth_agent_*` + `test_nova_receptionist_*` + `test_receptionist_*`) | **188 passed**, 14 skipped, 24 subtests |
| Staging RC acceptance (`test_nova_receptionist_staging_rc_527.py`) + continuous/staging import | **55 passed** on tip |

Commands:

```bash
python -m pytest backend/tests/test_nova_receptionist_continuous_voice.py \
  backend/tests/test_receptionist_staging_start.py \
  backend/tests/test_receptionist_diagnostic_pythonpath.py \
  backend/tests/test_nova_growth_agent_voice.py -q

python -m pytest backend/tests/test_nova_growth_agent_*.py \
  backend/tests/test_nova_receptionist_*.py \
  backend/tests/test_receptionist_*.py -q
```

## What this RC prepares (still default-off)

| Area | Status |
|---|---|
| Continuous conversation + barge-in + missed-call (simulated) | Implemented + tested |
| Twilio Media Streams bidirectional audio plan / TwiML | Prepared; live connect refuse-closed |
| Conversational AI provider boundary | `mock_faq` default; HTTP adapter refuse-closed |
| Activation gates | `NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED`, `NOVA_GA_LIVE_VOICE_ARM`, `NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED` default off; `REAL_VOICE` hard-coded `False` |
| Google Calendar test connection | OAuth/select/sync code ready; `REAL_CALENDAR_WRITE` hard-off |
| Usage limits / emergency shutdown / tenant isolation / duplicate recovery | Verified offline |

## Exact-commit staging deploy (existing infrastructure)

Target existing isolated service only (do **not** create new paid resources):

| Item | Value |
|---|---|
| Service | `nova-receptionist-staging-h799` (`srv-dbtka2ei0phs73dk80dg`) |
| DB | existing `nova-receptionist-staging-db-h799` (`nova_ga_receptionist_dispos`) |
| Plan | free web; paid Postgres already authorized historically — **no new spend** |
| autoDeploy | **off** |
| Start | `python scripts/receptionist_staging_start.py` |

### Deploy steps

1. Confirm tip SHA: `git rev-parse HEAD` (40-char hex).  
2. Re-run the verification commands above on that tip; record pass counts.  
3. In Render **staging** service settings only:  
   - Update Build Command guard to  
     `test "$RENDER_GIT_COMMIT" = <FULL_SHA> && pip install -r requirements.txt`  
   - Set `NOVA_GA_EXPECTED_GIT_COMMIT=<FULL_SHA>`  
   - Keep `REAL_*` unset/unused; do **not** set `NOVA_GA_LIVE_VOICE_ARM` or `NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED`.  
4. Manual Deploy of that exact commit.  
5. Accept only when `GET /api/health/readiness` → **200** and `traffic_ready: true`.  
6. Owner UI smoke: `/nova/growth` sign-in, receptionist status, simulated continuous + missed-call endpoints.

### Rollback

1. Restore Build Command guard + `NOVA_GA_EXPECTED_GIT_COMMIT` to previous known-good SHA (e.g. prior staging pin).  
2. Manual Deploy that prior SHA.  
3. Confirm readiness 200; if kill switch was armed in DB, clear only after owner review.  
4. Do not downgrade Alembic on the shared receptionist DB unless a dedicated recovery runbook is followed (`RECEPTIONIST_POSTGRES_RECOVERY.md`).

## Remaining software gaps before live telephone authorization

1. **Hard `REAL_VOICE = False`** — requires a separate change-controlled commit after owner approval (env flags alone cannot enable live PSTN).  
2. **Live Media Stream WebSocket accept path** — connect is refuse-closed; full duplex audio frame handling + STT/TTS loop not authorized/live-wired.  
3. **External conversational AI HTTP** — stub raises `VOICE_AI_HTTP_NOT_IMPLEMENTED_LIVE` even if env gates are forced on with a future `REAL_VOICE` flip; needs explicit implementation + spend review.  
4. **Twilio TEST number mapping** — no number purchase in this RC; owner must supply an already-owned/test number or separately authorize purchase.  
5. **Google TEST calendar live grant** — OAuth secrets + owner consent + optional `NOVA_GA_GOOGLE_OAUTH_HTTP_ENABLED`; calendar writes still need `REAL_CALENDAR_WRITE` change control.  
6. **Owner inbox proof** — mock `provider_accepted` ≠ real inbox receipt.  
7. **Signed live webhook soak** on staging public URL with Twilio signature validation.

## Precise owner actions for the first live telephone call

Do **not** proceed until each box is explicit:

1. [ ] Approve deploy of this RC tip to `nova-receptionist-staging-h799` (exact SHA pin; no autoDeploy).  
2. [ ] Authorize use of a **TEST** Twilio number (existing trial/owned number preferred — **no purchase** unless separately approved with cost).  
3. [ ] Set staging secrets (names only): `TWILIO_AUTH_TOKEN`, `AMICOR_PUBLIC_URL`, mapping row for called number → tenant.  
4. [ ] Authorize dedicated **TEST** Google Calendar + OAuth client secrets + encryption key; complete consent.  
5. [ ] Separate change-control to flip `REAL_VOICE` (and only then arm `NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED` + `NOVA_GA_LIVE_VOICE_ARM`).  
6. [ ] Approve any Twilio minute / AI provider spend ceiling for the acceptance call.  
7. [ ] After one test call: kill switch, restore hard-off, record pass/fail on #527 (no secrets).

## Commercial readiness

| Question | Answer |
|---|---|
| Ready as consolidated **staging software RC** (simulated + gated prep)? | **YES** (after tip tests green) |
| Ready for first **live** telephone call today? | **NO** — gaps 1–7 above |
| Number purchase / paid provider activation / spend increase in this RC? | **NO** |
