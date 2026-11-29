# Standalone application of 20261129_nova_ga_commercial

`20261129_nova_ga_commercial_standalone.sql` is the production equivalent of Alembic revision `20261129_nova_ga_commercial`. Apply that SQL file by itself. Do not run `alembic upgrade`.

The live `alembic_version` row is `20260918_nova_v3_live_infrastructure`. The repository revision id is `20260918_nova_v3_live_infra`. The commercial revision revises `20261112_nova_ga_retention`, which is not the live stamp. Running the Alembic revision would require the twelve-revision chain. This SQL does not run those revisions and does not change `alembic_version`.

Tables created:

- `nova_ga_customer_subscriptions`
- `nova_ga_growth_payment_events`
- `nova_ga_website_inquiries`

Indexes: `ix_nova_ga_subscription_org`, `ix_nova_ga_inquiry_org`.

Unique constraints: `uq_nova_ga_growth_event` on `stripe_event_id`, `uq_nova_ga_inquiry_org_key` on `(organization_id, source_key)`.

The approved revision defines no foreign keys.

Future reconciliation compares these three tables with revision `20261129_nova_ga_commercial` before anyone records that revision. Leave the existing stamp in place until a separate approval. Do not run `upgrade head` and do not replay the twelve-revision chain.
