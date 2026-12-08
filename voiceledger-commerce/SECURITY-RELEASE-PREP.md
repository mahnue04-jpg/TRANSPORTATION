# Security release preparation — VoiceLedger commerce

Commercial sale: **BLOCKED**. Offline / staging-validation only.

## Controls already enforced in code

| Control | Mechanism |
|---|---|
| TEST-only Stripe keys | Settings reject `sk_live_*` and `mode=live` |
| Livemode webhooks | Fail closed |
| Webhook authenticity | Stripe-style HMAC; replay via `webhook_events` |
| Fulfillment trust | Server retrieve of Checkout Session; price/email/qty checks |
| Private ZIP integrity | SHA-256 + size on every deliver |
| Token storage | Hash only; recovery rotates |
| Revocation | Refund/dispute webhooks + entitlement_admin |
| Cross-product isolation | Separate package objects / entitlement rows |
| Credential isolation | Reserved buckets denied; inventory redacted |
| Secret leakage | Health/verifier never echo Access Keys, D1 tokens, download tokens |

## Pre-release security checklist (operator)

1. [ ] `python3 -m isolation_probe` → `ok: true`, `values_exposed: false`
2. [ ] `python3 verify_release_prep.py` → `ok: true`, `hosted_claimed: false`
3. [ ] Confirm delivery vars are bound **only** on `voiceledger-checkout-validation-562`
4. [ ] Confirm Operations / Receptionist / Studio services do **not** hold software-delivery secrets
5. [ ] Keep `VL_CHECKOUT_MODE=disabled` until separate TEST approval
6. [ ] No secrets in git, PR comments, issues, or chat
7. [ ] Rollback path reviewed in `OPERATOR-MIGRATION-ROLLBACK.md`

## Explicitly not proven by this agent

Hosted R2 deny-list probes against live Cloudflare, Render secret presence, or live Stripe sandbox charges. Those remain owner-only and must not be invented as success.
