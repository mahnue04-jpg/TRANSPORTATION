# Consolidated owner approval request

LIVE payments remain **OFF**. No provider credits were purchased in this run.

## Why one request

Zero-cost acceptance is complete enough to stop and ask once. Two external items remain:

1. Real Stripe TEST credentials in the agent/staging runtime  
2. Optional paid photoreal production spend  

## Part 1 — Stripe TEST (no LIVE)

App secrets already list `STRIPE_SECRET_KEY` / `STRIPE_PUBLISHABLE_KEY` / webhook secrets, but they are **not injected into this Cloud Agent shell**. Fake checkout PASS is recorded; real Stripe TEST Checkout is not.

Please authorize injection of **TEST-only** keys into Cloud Agent secrets / Render staging:

- `STRIPE_SECRET_KEY` = `sk_test_…`
- `STRIPE_PUBLISHABLE_KEY` = `pk_test_…`
- Creative Studio webhook secret for `/api/nova/creative/stripe/webhook`

Do **not** set `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` or `NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM`.

## Part 2 — Optional paid media (still no LIVE)

Owner rejected prior local quality. Current package improves **local procedural** media and corrects classifications (plate illusion ≠ realistic walking). Photoreal still needs spend.

| Production | Path | Est. COGS | Commercial status |
| --- | --- | --- | --- |
| C — AMICOR 30s | Local procedural navy presenter (current) **or** 1× Kling/fal/D-ID pack ≤ ceiling | **$0** local / **≤ $8** paid | Only candidate for $49 sale |
| A — Short movie | Multi-shot fal/Kling + voice | $15–$40 | Not for sale |
| B — Cartoon | Image+video pack | $10–$30 | Not for sale |
| D — Drama pilot + ep2 | Multi-character voice + video | $20–$50 | Not for sale |
| **Upper band** | | **≤ $128** | Exact quotes at submit |

### Choose one

1. **Hold spend** — keep improved local procedural evidence; NO-GO for LIVE and for photoreal marketing claims.  
2. **Commercial-only ≤ $8** — photoreal walking + lip re-synthesis for the $49 offer only.  
3. **Full acceptance band ≤ $128** — still no LIVE Stripe; still no commercial listing for A/B/D until QC accepted.

## Lowest-cost viable $49 delivery

**Local procedural commercial** (edge-tts + ffmpeg + articulated illustrated presenter) stays under the $8 ceiling with ~$0 provider COGS. It is honest preview quality — not photoreal. Use until photoreal spend is approved and media is accepted.

## LIVE activation (separate, later)

Requires explicit owner approval **after** media QC review, plus **both**:

- `NOVA_CREATIVE_STRIPE_LIVE_ENABLED=true`
- `NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM=OWNER_APPROVED_LIVE_CHECKOUT`
