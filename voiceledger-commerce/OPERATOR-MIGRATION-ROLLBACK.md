# Operator migration and rollback — VoiceLedger software delivery

Commercial sale: **BLOCKED**. This document is operator-only. It never requests secret values in chat, git, or PR comments. Hosted success is not claimed here.

## Scope

Local SQLite commerce DB (`VL_DATABASE_PATH` / Settings `db_path`), optional hosted D1 entitlements, and private R2 package objects. No public production changes, no live Stripe, no deployment from this agent.

## Preflight (offline)

1. Run `python -m isolation_probe` from `voiceledger-commerce/`. Expect `ok: true`, `commercial_sale: BLOCKED`, `values_exposed: false`.
2. Emit a checksum manifest: `python -c "from delivery_manifest import write_manifest_json; from pathlib import Path; write_manifest_json(Path('delivery-manifest.json'))"`.
3. Confirm `COMMERCIAL_SALE` remains `BLOCKED` and `VL_CHECKOUT_MODE` stays `disabled` on any staging service that receives delivery credentials.
4. Do not paste Access Key IDs, Secret Access Keys, D1 tokens, webhook secrets, or download tokens into tickets or PR comments. Use fingerprints from `verify_delivery_credentials.py` / `credential_safety.py` only.

## Migration (local / staging dual-write)

1. Back up the SQLite file named by `VL_DATABASE_PATH` (copy beside it with a dated suffix).
2. Apply schema via normal `Commerce` open (`_ensure_schema`); tables are created idempotently.
3. When hosted D1 is bound on the allowed checkout-validation service only, fulfillments dual-write: D1 first, then SQLite. A SQLite failure after D1 persist resumes from `active_entitlement` without inventing a new token plaintext.
4. Private ZIP identity must match `delivery_manifest.package_manifest("voiceledger_pro")` (version, SHA-256, size). Mismatch fails closed.
5. Voluntary refunds use `entitlement_admin` / signed `charge.refunded` only inside the 14-day window semantics already coded. Disputes and chargebacks revoke at any time.

## Rollback

1. Stop accepting new fulfillment webhooks on the staging service (`VL_CHECKOUT_MODE=disabled`).
2. Restore the dated SQLite backup over `VL_DATABASE_PATH`.
3. If a D1 entitlement was written for a session that must not remain active, revoke with an operator review reference (`revoke` / dispute path). Do not rotate tokens to “undo” a bad migration without a recovery review.
4. Re-run `isolation_probe` offline. Do not treat missing hosted credentials as a pass for cloud delivery readiness.
5. Keep commercial sale **BLOCKED** until an owner completes hosted credential binding and sandbox acceptance outside this agent.

## Guarded staging credential isolation probes

- Offline: `python -m isolation_probe` (reserved buckets denied; inventory redacted).
- Hosted binding remains an **owner-only** gate on `voiceledger-checkout-validation-562` per `HOSTED-STAGING-ACCEPTANCE.md` and `CREDENTIAL-BINDING.md`. This agent does not request or invent those secrets, and does not claim hosted probe success.

## Download recovery after revoke or exhausted token

Use `recovery.py` with an operator review reference only. Recovery rotates the token hash; raw tokens are never logged. Cross-account tokens fail closed (separate entitlement DB / token_hash).
