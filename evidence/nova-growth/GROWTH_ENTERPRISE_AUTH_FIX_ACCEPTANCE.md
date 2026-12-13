# Nova Growth Enterprise Auth Fix — Acceptance Report

America/Chicago — 2026-12-13

## Failure confirmed (pre-fix)

| Check | Result |
| --- | --- |
| Growth deploy | `acd03336d7ac` |
| Live app | `https://nova-growth-pilot.apps.grok.bot` |
| Health ISF `/api/health/live` | HTTP 200 |
| Health ISF auth-metadata | `configured:true`, `expected_len:152`, `expected_token_fingerprint:82cf91ee4bcb`, org `AMICOR-DEFAULT` |
| Growth → dashboard | HTTP 401 after preflight 200 |
| Lengths | Growth provided **154** vs ISF expected **152** |
| Fingerprints | Mismatch |

## Root cause

`NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` resolved at Growth runtime to a **154-character** value while Render Health ISF expects the authorized **152-character** secret (fingerprint `82cf91ee4bcb`). Delta of +2 is consistent with wrapping quotation marks / conflicting env injection artifacts. App Secrets for the Growth pilot were rebound; normalize on Growth previously did not fingerprint-align across env conflicts and unpaired/escaped quote variants.

## Corrections applied

1. **Trace** — Growth reads `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` then fallback `NOVA_ENTERPRISE_SERVICE_TOKEN`; headers `X-Amicor-Nova-Growth-Service-Token` + opaque Bearer; probe uses auth-metadata then dashboard.
2. **Normalize (Growth)** — `sanitizeServiceTokenHeader` now also strips unpaired quotes and JSON-escaped wrapping quotes; new `resolveAlignedServiceToken` tries primary+alt env candidates and prefers the variant whose fingerprint matches Health ISF auth-metadata.
3. **Normalize (Health ISF code)** — `growth_enterprise_s2s.normalize_service_token` mirrors unpaired/escaped quote stripping (Render Manual Deploy still required for ISF runtime to pick this up; Growth can align to current Render fingerprint without waiting).
4. **Rebind** — Growth pilot App Secrets rebound (no values in chat): enterprise token + API base, cron, outreach, Stripe TEST/LIVE keys/webhooks/flags, owner allowlist.
5. **Tests** — Pilot unit tests cover 154→152 quote wrap and alt-env fingerprint preference.

## Verification targets (post-publish)

| Check | Target |
| --- | --- |
| New deploy SHA | (filled after publish) |
| `fingerprint_match` | `true` |
| `service_token_provided_len` | `152` |
| Dashboard probe | HTTP 200 |
| Ops report push | HTTP 200 using genuine DB counts |
| `operations_linked` / `bidirectional` | `true` after genuine report |
| Stripe LIVE / auto outreach | remain **false** |

## Owner note (only if fingerprint still mismatches after publish)

Update the **value** of `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` at [Apps → App Secrets](https://cursor.com/dashboard/apps/security/secrets) so it matches Render `amicor-health-isf-py` fingerprint `82cf91ee4bcb` (len 152). Do not paste into chat. Do not rotate Render.

## Spending

**$0** — no new infrastructure, no LIVE charges, no credential rotation.
