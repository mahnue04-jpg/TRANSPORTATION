# One-call acceptance runbook (offline / simulator only)

Purpose: prove a single controlled inbound voice conversation through signed
webhook → FAQ → interrupt → turn_complete → lead → availability → book →
handoff → replay denial, **without placing or receiving a real phone call**.

Live Twilio activation, SMS, calendar OAuth, and production deploy remain
**owner-only** and are forbidden by this runbook.

## Hard gates

| Control | Required |
|---|---|
| `REAL_VOICE` | false / hard-off |
| `NOVA_GROWTH_AGENT_VOICE_SIMULATOR` | true |
| Phone numbers | synthetic only (`+1555…`) |
| Network to Twilio | not required; do not configure live credentials for this run |
| Commercial sale / live Stripe | untouched |

## Prerequisites

1. Disposable Postgres or SQLite test DB with Growth migrations applied
   (`20261206_nova_ga_voice_ctrl` and prior GA revisions).
2. Active `nova_ga_voice_agent_mappings` row: kill_switch=false, daily limit ≥ 5.
3. Growth owner auth available to the test client (or use the pytest fixtures).

## Exact offline command

```bash
cd backend
export NOVA_GROWTH_AGENT_ENABLED=true
export NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true
pytest -q \
  tests/test_nova_growth_agent_voice.py \
  tests/test_nova_growth_voice_router_gates.py \
  tests/test_nova_growth_inquiry_crm_booking_journey.py \
  tests/test_nova_growth_agent_integration.py::test_channel_opt_out_without_blanket_dnc
```

## Scripted one-call sequence (simulator)

Drive `run_labeled_simulator_journey` with one shared `CallSid`:

1. `faq_answer` — grounded FAQ; session created.
2. `interrupt` — barge-in; `crm_mutated=false`; session status `interrupted`.
3. `turn_complete` — turn boundary; session returns `active`; no CRM write.
4. `capture_lead` — CRM contact bound to session.
5. `check_availability` — slots; `calendar_sync.live` stays false.
6. `book` — authorized appointment id recorded on session.
7. `listening_complete` — confirm `listened_until_finished=true` (no CRM write).
8. `create_handoff` — owner escalation row; session `handed_off`.
9. Optional: `missed_call` on a fresh CallSid → CRM lead + owner handoff;
   `live_telephony=false`.
10. Replay any prior `event_id` → `duplicate` (no second CRM mutation).
11. Optional negative: `interrupt` after handoff → `VOICE_SESSION_CLOSED`.
12. Owner `GET /commercial-readiness` publishes verified analytics into Nova
    Central Intelligence via the existing event bus (no live spend).

## Pass / fail

**Pass** only when every step above succeeds under the simulator label
`SIMULATED_VOICE_WEBHOOK`, REAL_VOICE remains off, and no live provider call
is attempted.

**Fail closed** on missing signature, unknown called number, tenant mismatch,
kill switch, or any attempt to enable live telephony.

## Owner-only (out of scope)

- Binding Twilio Auth Token / live numbers
- Render pin / staging secret bind
- Production migration or customer-facing voice
