# Telephone integration package — Nova AI Receptionist (#527)

**Base:** `e4202f0a401904f3da7fbce9103865ebfa33c4d9`  
**Branch:** `feature/nova-receptionist-527-telephone-integration`  
**Tip:** `90b24fba5441d40b05565967ef528052677ca18d`

Live activation remains default-off (`REAL_VOICE` / `REAL_EMAIL_SEND` / `REAL_CALENDAR_WRITE` hard-coded `False`). No number purchase, paid egress, payment enablement, or hosting spend in this package.

## Implementation evidence

| Component | Path | Behavior |
|---|---|---|
| Media Streams duplex session | `voice/media_stream_session.py` | Twilio JSON protocol: start/media/mark/stop; barge-in `clear`; reconnect grace; duration/cost ceilings; CRM turns |
| WebSocket handler | `receptionist_router.py` `WS /voice/twilio/media-stream` | Accepts simulator or fully armed live; refuses otherwise |
| Speech I/O | `voice/speech.py` | Synthetic STT/TTS for offline audio; injected HTTP STT/TTS adapters |
| Conversational AI HTTP | `voice/conversational_ai.py` | Real request shaping via **injected** client only (no implicit egress) |
| Owner email delivery | `providers/injectable_email.py` + `owner_notifications.py` | Adapter-gated delivery; mock + injectable HTTP complete `provider_accepted` |
| Google Calendar | existing `providers/google_calendar_transport.py` | Freebusy/write via injected HTTP client (verified offline) |

## Offline acceptance

| Suite | Result |
|---|---|
| Telephone integration | **199 passed**, 14 skipped (full GA); telephone integration **11 passed** |
| Full Growth Agent + receptionist | **199 passed**, 14 skipped (full GA); telephone integration **11 passed** |

Synthetic duplex command:

```bash
python -m pytest backend/tests/test_nova_receptionist_telephone_integration.py -q
```

## 14 skipped regression tests — commercial impact

| Count | Reason | Blocks commercial readiness? |
|---|---|---|
| 13 | `NOVA_GA_PG_TEST_URL` unset (disposable Postgres) | **No** for local; covered in CI when DSN set |
| 1 | `analytics@amicor.local` not seeded | **No** for voice/telephony; owner-gate analytics only |

## Staging deploy / rollback (existing h799 only)

1. Pin Build Command + `NOVA_GA_EXPECTED_GIT_COMMIT` to tip SHA (40-char).  
2. Keep `NOVA_GA_LIVE_VOICE_ARM` unset; keep simulator on for smoke.  
3. Manual deploy; require readiness HTTP 200.  
4. Rollback: restore prior SHA pins and redeploy.

## Minimum owner actions for one controlled live call

1. Approve tip deploy to `nova-receptionist-staging-h799`.  
2. Provide owned/TEST Twilio number + `TWILIO_AUTH_TOKEN` + public URL (no purchase unless separately approved).  
3. Map number → tenant.  
4. Authorize TEST Google Calendar OAuth secrets + consent.  
5. Separate change-control to set `REAL_VOICE=True` in code + arm `NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED` + `NOVA_GA_LIVE_VOICE_ARM`.  
6. Approve minute/AI spend ceiling; place one test call; then kill switch and restore hard-off.
