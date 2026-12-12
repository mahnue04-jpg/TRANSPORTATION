# AMICOR Unified Intelligence — Enterprise dashboard backend release

Date: 2026-12-10 (America/Chicago)

## Scope completed

1. **PostgreSQL persistence** — Isolated schema `nova_central_owner_ops` with versioned migration, advisory transaction lock, durable comments/threads/assignments/audit/scheduler controls, idempotent replay, restart recovery. Staging confirmation + host/db/user match required; production and production-customer DSNs refused. Durability reports `postgresql_unverified` until `NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED=true`.
2. **Autonomous scheduler evidence** — Owner summary merges pause/next-run owner controls with genuine Commerce Growth / Work & Revenue execution ledger rows when `NOVA_CENTRAL_OWNER_OPS_EXECUTION_EVIDENCE=true`. Heartbeat/last execution/failures/progress come only from ledger records. Owner refresh never manufactures worker activity.
3. **Product integration** — Authenticated directory keeps commercial availability independent of connection health; VoiceLedger products flag offline financial privacy and never request financial payloads for health.
4. **Stripe restricted reads** — Existing least-privilege snapshot path preserved (TEST/live separation, unknown≠zero, verified revenue unset without settlement).
5. **Owner communications durability** — UI surfaces durability class, ledger heartbeat source, last execution, failures, pause/resume, and explicit “owner refresh is not a worker heartbeat”.
6. **Verification** — Node UID suite 53/53; isolated Python owner-ops/catalog/scheduler/stripe checks green.

## Env (staging only)

| Variable | Purpose |
| --- | --- |
| `NOVA_CENTRAL_OWNER_OPS_DATABASE` | SQLite path or staging Postgres DSN |
| `NOVA_CENTRAL_OWNER_OPS_POSTGRES_CONFIRMED=true` | Required for Postgres |
| `NOVA_CENTRAL_OWNER_OPS_POSTGRES_HOST/DATABASE/USER` | Optional hard match |
| `NOVA_CENTRAL_OWNER_OPS_POSTGRES_VERIFIED=true` | After restart acceptance |
| `NOVA_CENTRAL_OWNER_OPS_EXECUTION_EVIDENCE=true` | Attach ledger rows to scheduler summary |
| `NOVA_COMMERCE_GROWTH_SUMMARY_*` | Read-only ledger reader (never worker DSN) |
| `NOVA_CENTRAL_PRODUCT_HEALTH_CHECKS=true` | Opt-in allowlisted HEAD probes |
| `NOVA_VOICELEDGER_CHECKOUT_EVIDENCE` | `unknown`/`absent`/`verified` |

## Safety

- No production customer DB connections
- `dispatch_authorized: false`
- No payment writes / live spend from this package
- Staging overlay pin updated separately in `nova-central-intelligence-staging`
