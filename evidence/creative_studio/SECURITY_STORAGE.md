# Creative Studio — Security, Storage & Cost Protection (Phases 5–7)

**Mode:** TEST only. LIVE Stripe / paid provider submit not enabled.

## Tenant isolation

| Surface | Enforcement | Result |
|---------|-------------|--------|
| Projects / assets | `store.get_project` / `list_assets` require matching `owner_id`; mismatch → missing | Cross-project `_project_or_404` → `NOT_FOUND` |
| Orders | `_load_order` / `get_studio_order` filter by `owner_id` (memory + `NovaCreativeOrder`) | Other owner → `None` |
| Downloads | `open_asset_file` / `open_private_remote_asset` resolve asset only via owner-scoped list | Cross-owner denied before remote open |
| Delivery grants | `DeliveryAccessStore._require_owned`; authorize mismatch → `CROSS_OWNER_DENIED` | Confirmed by probe + `test_delivery_grants_expire_revoke_and_block_cross_owner` |
| HTTP download | Bearer from query string rejected; `Authorization` header only; `Cache-Control: private, no-store` | `router.download_asset_file` |

Isolation probe (this run): cross-project `NOT_FOUND`, cross-order denied, cross-grant `CROSS_OWNER_DENIED`.

## Secure download & delivery_access

- Purposes limited to `protected_playback` | `secure_download`.
- TTL 60–3600s; revoke + expiry supported; `bearer_token_in_url: false`; `query_token_forbidden: true`.
- `commercial_production_prepare.secure_download_gates()` documents authenticated owner, checksum for private objects, cross-owner denied, publish not ready.
- Grants never substitute for signed-in owner checks on the file route.

## private_object_storage

- Opt-in via `NOVA_STUDIO_PRIVATE_OBJECT_STORAGE`. Disabled in this VM → local media path.
- Key layout: `{owner_id}/{project_id}/imported_video_*.mp4` under `private-studio-s3://`.
- `parse_owned_ref` fails closed on owner/project mismatch.
- Upload verifies sha256; HEAD re-checks length + metadata sha256 before stream (`owned_object_size` / `open_private_remote_asset`).
- No public object URLs; HTTPS endpoint required when enabled.

Tests executed: `test_nova_creative_private_master_download.py`, `test_nova_creative_remote_master_head_gate.py`, commercial pipeline grant isolation — **10 passed**.

## Cost protection — $49 price vs internal COGS

| Figure | Value | Source |
|--------|-------|--------|
| Customer price | **$49.00** | `CUSTOMER_PRICE_USD` / `CUSTOMER_PRICE_MINOR=4900` |
| Internal render ceiling (COGS cap) | **$8.00** | `RENDER_COST_CEILING_USD` |
| Gross margin at ceiling | **$41.00** (≈83.7%) | $49 − $8 |
| Local preflight quote (empty 30s project) | **$2.04** estimated | `service.preflight_quote` |
| Gross margin at quote | **$46.96** | $49 − $2.04 |
| Ceiling as % of price | **16.33%** | planning COGS cap |

Controls before spend:

1. **Checkout create** rejects `estimated_render_cost_usd > RENDER_COST_CEILING_USD`.
2. **`start_studio_checkout`** always runs `preflight_quote` and passes `estimated_total_usd` into the order.
3. **`confirm_render_budget` / `require_budget_confirmation_for_paid`** block paid live renders without matching confirmed quote ≤ ceiling.
4. **`provider_commercial_30s`** prices 6×(motion+lipsync); totals above ceiling add `above_internal_ceiling` blocker; submit requires `authorize_provider_submit is True` plus reservation/claim — no silent provider posts.
5. Customer Checkout never shows third-party vendor checkout; no auto top-up of fal/Kling/D-ID/OpenAI.

Notes: $8 is an **internal planning ceiling**, not the billed customer amount. Local walking commercial COGS in TEST can be ~$0 (edge-TTS + FFmpeg) while still charging the $49 AMICOR product price when Checkout completes.

## LIVE / credential policy for this run

- Did **not** set `NOVA_CREATIVE_STRIPE_LIVE_ENABLED`.
- Did **not** set `NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM`.
- Dual gate: Render flag alone cannot enable LIVE (`test_render_flag_alone_does_not_enable_live_checkout`).
- Did **not** use `NOVA_GROWTH_STRIPE_LIVE_*` secrets.
- `STRIPE_SECRET_KEY` was empty in process env → fake/unconfigured TEST path only.
- No real cards charged.

## Residual risks / blockers

- Full `test_nova_creative_studio.py` (including `test_ownership_isolation`) needs broader app deps (`python-docx` etc.) to import `app.main`; Studio isolation is still covered by store/service/delivery probes and private download tests.
- Real Stripe TEST Checkout needs an injected `sk_test_` secret in a later env; until then use Fake / `complete-test`.
- Private S3 readiness for production still requires enabling storage + reachable bucket (HEAD preflight).
