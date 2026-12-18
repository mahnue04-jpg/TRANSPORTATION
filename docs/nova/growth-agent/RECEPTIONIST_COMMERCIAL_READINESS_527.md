# Nova AI Receptionist — commercial readiness (#527)

**Branch:** `feature/nova-receptionist-527-conversational-voice`  
**Tested commit:** `873397ad349246528be79bf450c4f39b254d4657`  
**Base:** `2cbd06e5bd28ba6a33f5880fe20d2aff4c8f4672`  
**Scope:** Simulated continuous two-way voice, interruption, missed-call recovery, limits/privacy/kill-switch. Live providers remain hard-off.  
**Offline suite:** 45 passed (`continuous_voice` + staging start/diagnostic + existing voice).

## Acceptance results (offline)

| Capability | Result | Evidence |
|---|---|---|
| Staging diagnostic import (guards intact) | PASS | `test_receptionist_staging_start` + `test_staging_start_import_fallback_preserves_guards` |
| Continuous multi-turn conversation (FAQ → availability → book → handoff) | PASS | `test_continuous_conversation_multi_turn_inquiry_book_handoff` |
| Barge-in / interruption | PASS | `test_interruption_barge_in_cancels_prior_agent_speech` |
| Missed-call recovery (CRM + owner notify, no outbound callback) | PASS | `test_missed_call_recovery_captures_lead_and_notifies_owner` |
| Usage / cost ceilings | PASS | `test_turn_limit_enforced`, `test_cost_limit_enforced` |
| Kill switch + emergency shutdown | PASS | `test_kill_switch_blocks_conversation`, `test_emergency_shutdown_kills_session_and_mapping` |
| Customer privacy (redacted transcripts) | PASS | `test_transcripts_are_redacted` |
| `REAL_*` hard-off | PASS | `test_live_flags_remain_hard_off` |

Command:

```bash
python -m pytest backend/tests/test_nova_receptionist_continuous_voice.py \
  backend/tests/test_receptionist_staging_start.py \
  backend/tests/test_receptionist_diagnostic_pythonpath.py \
  backend/tests/test_nova_growth_agent_voice.py -q
```

## What is implemented (code)

- Continuous SIMULATED conversation over existing Twilio webhook boundary (`conversation_turn`)
- Interruption / barge-in handling with redacted transcript ledger
- Missed-call recovery for `no-answer|busy|failed|canceled` → lead capture + transactional owner notification (mock provider)
- Per-call turn + estimated cost ceilings; daily mapping call limit reused
- Mapping kill switch + per-session emergency shutdown
- Owner APIs: `POST /voice/simulator/continuous`, `POST /voice/simulator/missed-call`
- Business FAQ grounding via existing FAQ engine / CRM / calendar / handoff services
- Staging start import hardened with package `__init__` + file-load fallback (guards unchanged)

## Remaining live connection requirements

1. Owner-approved Twilio TEST number mapped in `nova_ga_voice_agent_mappings` (do not purchase without spend authorization).
2. `TWILIO_AUTH_TOKEN` + public webhook URL signature verification on staging.
3. Flip path for live voice remains blocked by hard-coded `REAL_VOICE = False` — requires separate release review to change.
4. Dedicated TEST Google Calendar OAuth grant + freebusy/book write verification.
5. Real owner inbox receipt proof (provider_accepted ≠ inbox today).
6. Staging deploy pin update to this commit after owner approval (autoDeploy stays off).
7. Sustained authenticated browser soak on staging after deploy.

## Commercial readiness verdict

| Question | Answer |
|---|---|
| Ready for offline / simulated acceptance of conversational telephone flows? | **YES** |
| Ready to claim live inbound PSTN AI receptionist for paying customers? | **NO** |
| Ready to activate live payments / buy numbers / raise spend? | **NO** — not authorized |
| Next owner action | Authorize (or defer) Twilio TEST number + Google TEST calendar grant; then pin/deploy this commit to isolated staging only |

## Boundaries observed

No production deploy, no number purchase, no spend increase, no live payment activation, no `REAL_*` enablement.
