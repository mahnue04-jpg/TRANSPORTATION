# Controlled inbound voice — test procedure (Growth / AI Receptionist)

Commercial sale and live telephony remain **OFF**. This procedure validates a
successful *controlled* inbound conversation using the labeled simulator only.
Do **not** enable Twilio live numbers, SMS, calendar OAuth, or billable AI.

## Preconditions (fail closed)

| Gate | Required value |
|---|---|
| `NOVA_GROWTH_AGENT_ENABLED` | `true` (test harness only) |
| `NOVA_GROWTH_AGENT_VOICE_SIMULATOR` | `true` |
| `REAL_VOICE` | hard-off / false |
| Live Twilio / SMS / calendar | **disabled** |
| Production schema lock | migrations skip DDL when `AMICOR_ENVIRONMENT=production` |

Offline regression (no network):

```bash
cd backend
pytest -q \
  tests/test_nova_growth_agent_voice.py \
  tests/test_nova_growth_voice_router_gates.py \
  tests/test_nova_growth_voice_migration_schema.py \
  tests/test_nova_growth_inquiry_crm_booking_journey.py
```

## Scripted controlled conversation (simulator)

Use `run_labeled_simulator_journey` / `craft_signed_simulator_webhook` only.
Every payload must carry `simulated=true` and label `SIMULATED_VOICE_WEBHOOK`.

1. **Map number → tenant** — insert an active `nova_ga_voice_agent_mappings` row
   for the synthetic called number; kill_switch=false; daily_call_limit ≥ 3.
2. **Inbound FAQ** — signed webhook `event_type=faq_answer` with Twilio-shaped
   signature. Expect grounded FAQ response; session created; usage_count=1.
3. **Lead capture** — `event_type=capture_lead` on the same CallSid. Expect
   CRM contact id returned; no live SMS.
4. **Availability** — `event_type=check_availability`. Expect synthetic slots;
   `calendar_sync.live` must remain false.
5. **Interrupt / turn** — `event_type=interrupt` then `turn_complete` on the
   same CallSid. Expect `crm_mutated=false`; session moves interrupted → active.
6. **Book / confirm** — authorized appointment ids only; unauthorized ids denied.
7. **Handoff** — `event_type=create_handoff` writes `nova_ga_handoff_requests`
   with redacted payload; owner can acknowledge later. Interrupt after handoff
   returns `VOICE_SESSION_CLOSED`.
8. **Replay protection** — resubmit the same `event_id`; expect dedupe, no
   double CRM write.
9. **Kill switch** — set mapping.kill_switch=true; next webhook denied.
10. **Auth negatives** — missing/invalid Twilio signature → reject; unknown
   called number → reject; REAL_VOICE path never entered.

See also `ONE_CALL_ACCEPTANCE_RUNBOOK.md` for the single-call acceptance sequence.

## Pass criteria

- Full FAQ → lead → availability → handoff path completes under simulator.
- No live provider calls; no secrets in logs; commercial/telephony flags stay off.
- Alembic revision `20261206_nova_ga_voice_ctrl` length ≤ 32 and tables present
  on disposable Postgres/SQLite validation.
- Hosted staging pin / Render secret bind / customer-live telephony remain
  **owner-only** and are out of scope for this procedure.

## Owner-only (not authorized by this document)

1. Bind reviewed website KV / staging credentials.
2. Pin Render Growth service to the approved SHA and run migration with owner
   approval (never delete original Growth staging Postgres).
3. Enable any live Twilio number, SMS, or calendar sync.
4. Production release / customer-facing voice.
