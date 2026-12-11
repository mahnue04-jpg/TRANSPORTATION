# Commercial safeguards (Phase E)

Recorded: 2026-12-11  
LIVE customer payments: **OFF**

## LIVE Stripe dual gate

Customer LIVE checkout requires **both**:

1. `NOVA_CREATIVE_STRIPE_LIVE_ENABLED=true`
2. `NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM=OWNER_APPROVED_LIVE_CHECKOUT`

Setting only the Render activation flag during an unrelated deploy leaves mode at `live_blocked`.

Verified by:

- `test_render_flag_alone_does_not_enable_live_checkout`
- `test_gated_live_checkout_allowed_when_flag_on` (flag + confirm phrase)
- `checkout_readiness()` fields `live_flag_env_set`, `live_owner_confirm_ok`, `live_flag_enabled`

## Paid media LIVE flags

All `NOVA_CREATIVE_*_LIVE_ENABLED` remain unset/false in this environment. `FAL_KEY` may be present; presence alone never authorizes spend.

## $49 commercial cost ceiling

| Control | Value |
| --- | --- |
| Customer price | $49.00 |
| Internal COGS ceiling | $8.00 |
| Local walking commercial COGS (this run) | $0.00 provider spend |
| Checkout create | Rejects estimated render cost > $8 |
| Movies / cartoons / drama | **Not** advertised as commercially available |

## Marketing honesty

Do not claim photoreal Genova / Kling / D-ID output for the prepared studio plate path. Engine `visual_mode=genova_photoreal_plate` means the plate path is engaged, not that a licensed photoreal capture was used.
