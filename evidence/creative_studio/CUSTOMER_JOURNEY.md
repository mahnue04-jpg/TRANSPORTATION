# AMICOR Nova Creative Studio — Customer Journey (Phases 5–7 TEST)

**Branch:** `cursor/creative-studio-acceptance-266f`  
**Base commit before evidence:** `e6d156ec`  
**Mode:** Stripe TEST / local fake only. `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` unset/false. LIVE remains OFF.

## Journey map (code paths)

| Step | Customer / owner action | UI (`creative.js`) | API / service | Module |
|------|-------------------------|--------------------|---------------|--------|
| 1 | Sign in + open Studio | Guardrails + readiness panel | `GET /api/nova/creative/guardrails` | `router` → `service` |
| 2 | Select / create 30s project | Project list / Second Commercial | `POST/GET /projects` | `store` + `service` |
| 3 | Load AMICOR pricing | `#load-studio-pricing` | `GET /api/nova/creative/pricing` | `studio_checkout.public_pricing` |
| 4 | Accept voice license | `#accept-voice-license` | `POST .../voice-license` | `service.accept_voice_license` |
| 5 | Optional local walking commercial | `#build-walking-commercial-30s` | `POST .../assemble/walking-commercial-30s` | local FFmpeg path; no paid providers |
| 6 | Start AMICOR checkout | `#start-studio-checkout` | `POST .../checkout` | `service.start_studio_checkout` → `create_studio_checkout_order` (runs `preflight_quote` first) |
| 7a | Complete TEST without card | `#complete-studio-test-checkout` | `POST .../checkout/orders/{id}/complete-test` | `complete_test_checkout` (fake or sync TEST session) |
| 7b | Or pay with Stripe TEST card | Opens `checkout.url` | Stripe Checkout + webhook | `POST /api/nova/creative/stripe/webhook` |
| 8 | Refresh orders / receipt | `#refresh-studio-orders` | `GET .../checkout/orders` | owner-scoped list |
| 9 | Download when ready | Asset file control | `GET .../assets/{id}/file` | owner auth; no query-string tokens |

## What works locally (this acceptance VM)

- **Pricing & readiness:** `public_pricing()` returns customer price **$49.00**, internal render ceiling **$8.00**, `auto_billing=false`, `requires_explicit_checkout=true`.
- **Checkout readiness without Stripe secrets:** `payment_mode=unconfigured`, `local_test_simulation_available=true`, `live_flag_enabled=false`, `live_checkout_available=false`, `real_test_checkout_available=false`.
- **TEST-simulated checkout:** Fake client creates AMICOR-branded Checkout session URL; `complete-test` marks order `paid`, issues `rcpt_*` receipt, sets `job_status=queued_for_production` (or `ready_for_download` when a 30s walking asset is already linked).
- **Webhook fail-closed:** Unsigned payloads rejected with 400 `Missing Stripe-Signature header.` Invalid signatures rejected with 400 when a webhook secret is configured.
- **LIVE gate:** Simulated `sk_live_*` without `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` → `live_blocked`; checkout create refuses LIVE until flag is true. Flag was **not** enabled in this run.
- **Local production path:** Walking presenter / 30s walking commercial use edge-TTS + local encode; fulfillment explicitly sets `paid_providers_activated=false` and does not purchase fal/Kling/D-ID credits.
- **UI wiring:** `creative.js` exposes pricing, start checkout, complete-test, refresh orders; readiness panel shows LIVE billing / paid providers / publish as OFF.

## Blocked / not available in this environment

| Item | Status | Why |
|------|--------|-----|
| Real Stripe TEST Checkout (`sk_test_`) | **Blocked here** | `STRIPE_SECRET_KEY` not present in process env (empty). App Secrets catalog may list a name, but it was **not** injected; per policy we did not bind LIVE growth keys or enable LIVE. |
| Real TEST card charge | **Not run** | No live card / no TEST secret in env. Use `complete-test` or inject `sk_test_` later. |
| Stripe LIVE Checkout | **Hard OFF** | `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` unset/false; code path returns `live_blocked` for live secret prefixes. |
| Paid Genova/FAL/Kling/D-ID submit | **Not activated** | Fulfillment and provider submit require explicit authorization + quotes within ceiling; LIVE provider flags remain off for acceptance. |
| Public publish | **OFF** | Commercial acceptance / secure download gates keep `publish_ready=false`. |
| Private S3 object storage | **Opt-in off** | `NOVA_STUDIO_PRIVATE_OBJECT_STORAGE` not enabled; local media path used. Conceptual + unit tests still validate owner-scoped keys and HEAD checksums. |

## Stripe TEST verification snapshot

See `evidence/creative_studio/STRIPE_TEST_RESULTS.json`.

Summary:

- `checkout_readiness`: unconfigured / local simulation OK; LIVE unavailable.
- `complete-test`: paid + receipt OK under FakeStudioStripeClient.
- Webhook: unsigned + bad signature rejected.
- LIVE flag: false throughout.

## Pytest evidence (journey-related)

- `backend/tests/test_nova_creative_issue_351.py`
- `backend/tests/test_nova_creative_issue_351_api.py`
- `backend/tests/test_nova_creative_live_revenue_gaps.py`
- `backend/tests/test_nova_creative_commercial_acceptance.py`
- `backend/tests/test_nova_creative_offline_commercial.py`

Result (not slow): **50 passed**, 1 deselected (`@pytest.mark.slow` walking download).
