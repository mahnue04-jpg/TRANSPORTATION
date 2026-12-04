# Software delivery production plan

Status: bucket and database created on 2026-12-03. The owner created the restricted token `amicor-software-delivery-staging` (Object Read & Write on `amicor-software-delivery` only; active 2026-12-03 through 2027-01-02). No Worker, public domain, Stripe price, or purchase button was changed. Commercial sale remains **BLOCKED**.

This plan covers VoiceLedger Pro ($39 one-time) and CFSS Budget Co-Pilot ($199 one-time). It does not change Nova Operations, Creative Studio, or Work & Revenue.

## Measured capacity, 2026-12-03

Cloudflare account `57e1b0605e486e74e990e23fbf815276`, account type `standard`. Read-only GraphQL for 2026-11-04 through 2026-12-04:

| Measure | Observed | Free allowance | Exposure |
|---|---:|---:|---|
| R2 Standard payload | 18,525,885 bytes (18.5 MB) | 10 GB-month | Inside the free tier |
| R2 objects | 6 | — | All in `amicor-prod` |
| R2 operations in that window | 68 | 1 million Class A and 10 million Class B per month | Inside the free tier |
| R2 buckets | 3 | 100,000 included | A fourth bucket has no bucket fee |
| D1 databases | 0 | 10 on Workers Free, 5 GB total | A new database fits the free database count |

Existing buckets, all Standard in ENAM, none modified:

- `amicor-nova-operations-prod`: 0 objects, 0 bytes. Operations permissions stay unchanged.
- `amicor-nova-studio-staging`: 0 objects, 0 bytes. Creative Studio stays unchanged.
- `amicor-prod`: 6 objects, 18.5 MB. Not a software-package store.

The subscriptions endpoint returned HTTP 403 for this login, so a paid-plan price was not readable. Storage and operation counts are far below the published free allowances. Infrequent Access is excluded because it has no free tier and charges retrieval. Incremental cost of the resources below, if created later and kept on Standard under the allowances: **$0**. They were not created.

## Created resources

Created only after a fresh read showed 18,525,885 bytes of Standard storage, 3 buckets, 0 D1 databases, and 71 R2 operations in the prior 30 days. No plan was upgraded.

- R2 bucket `amicor-software-delivery`, created 2026-12-04T04:22:54Z, location ENAM, default storage class Standard. Managed `r2.dev` access is disabled. Custom domains: none. Objects are private under `voiceledger-pro/1.7.0-rc.1.zip` (61,347 bytes, SHA-256 `d3514bf1d87a42b1739e940723e7cb419857cf314703d82d8f8ed3835cb1809a`) and `cfss-budget-copilot/1.4.0-rc.1.zip` (48,742 bytes, SHA-256 `c18647cf3ffc8647d583110c23db6a1da6ddb8ee93b370a6a7b4378338fa8e93`).
- D1 database `amicor-software-entitlements`, id `eafd86a8-3200-4b7d-b740-a0af4217c24e`, region ENAM. Size after staging rows: 0.04 MB. Schema: `software-delivery-schema.sql`.
- The owner created `amicor-software-delivery-staging` in the dashboard. Its S3 credential is limited to `amicor-software-delivery`. Do not store the Access Key ID or Secret Access Key in git or chat. The R2 secret is not a D1 API token, and the Wrangler OAuth login must not be copied into Render.

Object keys:

- `voiceledger-pro/<version>.zip`
- `cfss-budget-copilot/<version>.zip`
- `backups/voiceledger-pro/<timestamp>.sqlite`
- `backups/cfss-budget-copilot/<timestamp>.sqlite`

Entitlement rows keep `sku`, the purchased version, the SHA-256, the 14-day voluntary refund deadline, and the 12-month support deadline. Access to the purchased version does not expire. A voluntary `refund` after 14 days does not revoke. `chargeback`, `dispute`, `security`, and `legal_refund` revoke later downloads at any time.

## Migration

1. The bucket, database, and owner-created scoped token exist. Runtime configuration names are below. Do not deploy this configuration to production.
2. The staging tables are applied on D1. Operations and Work & Revenue data were not imported.
3. Both private ZIPs are uploaded on Standard storage. A remote download of the VoiceLedger object matched its SHA-256. A hash mismatch must still be refused.
4. Keep purchase buttons disabled. Keep Minnesota sales-tax registration at January 1, 2027. Keep CFSS independent professional validation mandatory.
5. Take a private SQLite or D1 backup before any later schema change. Restore by replacing the entitlement database and rechecking package hashes.
6. Rollback deletes only `amicor-software-delivery` and `amicor-software-entitlements`. It never deletes or re-permissions the three existing buckets.

## Staging runtime configuration

Set these only on the validation service, as secret environment variables. Use the credential page’s copy controls. Do not paste the key or secret into chat, git, Operations, or `nova-receptionist-staging-h799`. Saving Render environment variables restarts that service; do not save them on a production service.

| Name | Value |
|---|---|
| `SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID` | Access Key ID from the open credential page |
| `SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY` | Secret Access Key from the open credential page |
| `SOFTWARE_DELIVERY_R2_ENDPOINT` | `https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com` |
| `SOFTWARE_DELIVERY_R2_BUCKET` | `amicor-software-delivery` |
| `SOFTWARE_DELIVERY_D1_ACCOUNT_ID` | `57e1b0605e486e74e990e23fbf815276` |
| `SOFTWARE_DELIVERY_D1_DATABASE_ID` | `eafd86a8-3200-4b7d-b740-a0af4217c24e` |
| `SOFTWARE_DELIVERY_D1_API_TOKEN` | A separate token with D1 query permission, if one is created later. The R2 secret does not belong here. |

The endpoint is required. Requests are path-style SigV4 with region `auto`. The client refuses every bucket other than `amicor-software-delivery`.

## Decision

Restricted-credential staging integration passed at $0 incremental cost. The key read both private packages and was denied on the three existing buckets. D1 persistence, download authorization, and chargeback revocation passed on `amicor-software-entitlements`. Commercial activation and production deployment remain **BLOCKED**.
