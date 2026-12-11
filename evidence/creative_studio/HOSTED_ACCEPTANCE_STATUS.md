# Hosted customer acceptance — status

LIVE payments: **OFF**. Paid generation: **not submitted**.

## Completed in this environment (zero-cost)

| Check | Result |
| --- | --- |
| Fake Stripe TEST checkout → receipt → queued production | PASS (`AUTHENTICATED_ACCEPTANCE.json`, `STRIPE_TEST_RESULTS.json`) |
| Webhook unsigned reject (with secret) | PASS |
| Owner-scoped isolation (projects/orders) | PASS in TestClient |
| Secure download route fail-closed | PASS |
| Dual LIVE gate (Render flag alone insufficient) | PASS |
| Local permanent evidence files + restart-safe MP4s on disk | PASS under `evidence/creative_studio/productions/` |
| Mobile-compatible codecs (H.264/AAC 720×1280) | PASS |

## Blocked without owner / staging injection

| Check | Blocker |
| --- | --- |
| Real hosted Stripe TEST Checkout (`sk_test_`) | `STRIPE_SECRET_KEY` exists as unbound app secret; **not injected into this Cloud Agent shell** |
| Signed webhook against Stripe | Needs Creative webhook secret in runtime |
| Hosted PostgreSQL cross-tenant probe | Staging DB credentials not available here |
| Private object storage permanence | `NOVA_STUDIO_PRIVATE_OBJECT_STORAGE` disabled in this VM |
| iPhone Safari on production host | Needs published/staging URL + device; gallery publish proposed for owner Safari review |
| Payment→hosted production→customer download on Render | Requires staging deploy with TEST keys |

## Owner action (single consolidated request)

1. Bind/inject **TEST-only** Stripe keys into Cloud Agent + Render staging (never LIVE).  
2. Confirm photoreal spend option from `CINEMATIC_COST_BREAKDOWN.md` / `OWNER_COST_APPROVAL_REQUEST.md`.  
3. Review playable gallery (publish proposal) on desktop + iPhone Safari.  
4. Explicit approval before commercial sales or LIVE activation.
