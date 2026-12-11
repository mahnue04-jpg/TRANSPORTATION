# Hosted customer acceptance — status

LIVE payments: **OFF** (verified on production host surface). Paid generation: **not submitted**.

## Completed (zero-cost)

| Check | Result |
| --- | --- |
| Fake Stripe TEST checkout → receipt → queued production | PASS (`AUTHENTICATED_ACCEPTANCE.json` **48/48**) |
| Webhook unsigned reject (local + **hosted production**) | PASS — hosted `400 Missing Stripe-Signature header.` |
| Owner-scoped isolation (projects/orders) | PASS in TestClient |
| Secure download route fail-closed | PASS |
| Dual LIVE gate (Render flag alone insufficient) | PASS (code + tests) |
| Hosted `/nova/creative` desktop + iPhone load | PASS (`HOSTED_FUNCTIONAL_SMOKE.json`) |
| Hosted TEST / live-billing-off copy | PASS on production HTML |
| Hosted pricing/guardrails/checkout require auth | PASS (401) |
| Hosted readiness reports Postgres connected | PASS (`/api/health/readiness`) |
| Local permanent evidence MP4s + H.264/AAC 720×1280 | PASS |
| Private owner-review gallery (5 MP4s + downloads) | **Submitted** publish update `nova-studio-review` (private); local playback PASS desktop+iPhone |
| Gallery commercial playback | PASS Chromium mobile + desktop |

## Blocked without owner / staging injection

| Check | Blocker |
| --- | --- |
| Real hosted Stripe TEST Checkout (`sk_test_`) | `STRIPE_SECRET_KEY` exists as unbound app secret; **not injected into this Cloud Agent shell**. Did **not** bind LIVE Growth Stripe secrets. |
| Signed webhook end-to-end against Stripe | Needs TEST webhook secret in runtime + TEST Checkout session |
| Hosted PostgreSQL cross-tenant probe | Requires two authenticated owner sessions on staging DB |
| Private object storage permanence | `NOVA_STUDIO_PRIVATE_OBJECT_STORAGE` not enabled here |
| Physical iPhone Safari | Owner opens private gallery after publish settles |
| Photoreal Genova / paid lipsync | Needs explicit spend approval (≤ $8 for commercial) |

## Owner action (single consolidated request)

1. Confirm private gallery `nova-studio-review` on desktop + iPhone Safari (playback + download).  
2. Inject **TEST-only** Stripe keys into Cloud Agent + Render staging (never LIVE / never Growth LIVE secrets).  
3. Choose photoreal spend option in `OWNER_COST_APPROVAL_REQUEST.md` (hold / ≤ $8 commercial / ≤ $128 band).  
4. Explicit approval before commercial sales or LIVE activation.
