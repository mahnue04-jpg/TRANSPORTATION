# CFSS Budget Co-Pilot staging delivery

Commercial sale: **BLOCKED**. Independent professional validation remains mandatory. Purchase buttons stay disabled. No live Stripe price, Render disk, or R2 object was created for this work. This product is not DHS approved.

## Infrastructure audit, 2026-12-03

Read-only Cloudflare account `57e1b0605e486e74e990e23fbf815276`. Existing R2 buckets, none written:

| Bucket | Created | Use for software packages |
|---|---|---|
| `amicor-nova-operations-prod` | 2026-11-27 | No. Operations storage stays unchanged. |
| `amicor-nova-studio-staging` | 2026-11-12 | No. Studio staging stays unchanged. |
| `amicor-prod` | 2026-08-16 | No. Production object storage stays unchanged. |

There is no software-delivery bucket. Render Free has no persistent disk and was not upgraded. Platform PostgreSQL and Work & Revenue storage were not used for these entitlements.

Public R2 Standard rates checked the same day: 10 GB-month, 1 million Class A operations, and 10 million Class B operations included each month; egress is free. Standard storage above that is $0.015 per GB-month. Infrequent Access is outside the free tier and was not used. Incremental cost of this change: **$0**.

## Staging system

`staging_delivery.py` keeps a private ZIP and a SQLite entitlement file on the staging machine. It does not import the Operations storage client and it refuses the three buckets above.

A test payment proof must be `livemode` false, mode `payment`, and the approved **$199** subtotal. The record stores the purchased version, a 14-day refund deadline, and a 12-month support deadline. Access to that version does not expire. Downloads require a token whose raw value is not stored. Each download recomputes the package SHA-256. Refunds inside 14 days revoke later downloads. Recovery rotates the token after an operator review reference. `backup` and `restore` rebuild the entitlement database from a SQLite snapshot.

Customer terms: `CUSTOMER-LICENSE.md`, `CUSTOMER-PRIVACY.md`, `CUSTOMER-REFUND.md`, and `CUSTOMER-SUPPORT.md`.

## Acceptance

```bash
python -m unittest discover -s cfss-commerce -p "test_*.py" -v
```
