# Software delivery production plan

Status: bucket and database created on 2026-12-03. No Worker, public domain, Stripe price, or purchase button was changed. Commercial sale remains **BLOCKED**. CFSS independent professional validation remains mandatory. This product is not DHS approved. The least-privilege API token is not created yet.

This plan covers CFSS Budget Co-Pilot ($199 one-time) and VoiceLedger Pro ($39 one-time). It does not change Nova Operations, Creative Studio, or Work & Revenue.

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
- The existing Wrangler login returned HTTP 403 for token permission groups, so it cannot mint an API token. Do not store that login in the app. The owner creates the restricted token at `https://dash.cloudflare.com/57e1b0605e486e74e990e23fbf815276/r2/api-tokens/create?type=account` with Object Read & Write on `amicor-software-delivery` only. Do not grant Admin access and do not include the three existing buckets. Do not paste the secret into chat.

Object keys:

- `voiceledger-pro/<version>.zip`
- `cfss-budget-copilot/<version>.zip`
- `backups/voiceledger-pro/<timestamp>.sqlite`
- `backups/cfss-budget-copilot/<timestamp>.sqlite`

Entitlement rows keep `sku`, the purchased version, the SHA-256, the 14-day voluntary refund deadline, and the 12-month support deadline. Access to the purchased version does not expire. A voluntary `refund` after 14 days does not revoke. `chargeback`, `dispute`, `security`, and `legal_refund` revoke later downloads at any time.

## Migration

1. The bucket and database above are created. The scoped token is the remaining step.
2. The staging tables are applied on D1. Operations and Work & Revenue data were not imported.
3. Both private ZIPs are uploaded on Standard storage. A remote download of the VoiceLedger object matched its SHA-256. A hash mismatch must still be refused.
4. Keep purchase buttons disabled. Keep Minnesota sales-tax registration at January 1, 2027. Keep CFSS independent professional validation mandatory.
5. Take a private SQLite or D1 backup before any later schema change. Restore by replacing the entitlement database and rechecking package hashes.
6. Rollback deletes only `amicor-software-delivery` and `amicor-software-entitlements`. It never deletes or re-permissions the three existing buckets.

## Decision

Bucket, database, package paths, and staging security checks passed at $0 incremental cost. Least-privilege credential creation is **BLOCKED** until the dashboard token above exists. Commercial activation and production deployment remain **BLOCKED**.
