# WR HQ evidence accepts — reconciled 2026-12-17 (America/Chicago)

**Gate (two distinct-period accepts): MET** via owner-authorized correlated Render sender/receiver logs.  
**Production 24/7 acceptance: NOT declared.** External submission remains off.

## Owner-authorized correlated evidence

Source: TRANSPORTATION #705 comment by owner (`mahnue04-jpg`), 2026-12-17.

| Field | Value |
|-------|-------|
| Sender cron | `crn-dca5uqek1f9s738t13p0` |
| Receiver HQ | `srv-dbuvlccipgvc73d316ug` |
| Sender tip | `d237e156` |
| Matched events | **5** `WR_HQ_EVIDENCE_ACCEPTED` / HTTP 200 POST |

| UTC accept time | Inferred even-hour period |
|-----------------|---------------------------|
| 2026-12-17T06:02:40Z | `2026-12-17T06Z` |
| 2026-12-17T08:02:28Z | `2026-12-17T08Z` |
| 2026-12-17T10:02:00Z | `2026-12-17T10Z` |
| 2026-12-17T12:02:50Z | `2026-12-17T12Z` |
| 2026-12-17T14:02:28Z | `2026-12-17T14Z` |

This agent cannot re-fetch Render logs (`RENDER_API_KEY` not injected). Reconciliation treats the owner comment as authoritative correlated sender/receiver evidence.

## Probe distinction (do not weaken auth)

Agent unauthenticated probes remain expected and **are not sender failures**:

| Probe | Typical result | Meaning |
|-------|----------------|---------|
| `GET .../work-revenue-evidence` | **401** | Owner auth required |
| `POST .../work-revenue-evidence` (no/bad sig) | **403** signature required/invalid | HMAC gate healthy |

These interleaved 401/403 lines must not be read as cron failure. Auth/signature gates stay as-is.

## Durable receiver readback (this agent)

| Check | Result |
|-------|--------|
| HQ `/healthz` | 200 staging `synthetic_only=true` |
| Bridge POST gate | 403 signature required (healthy) |
| Authenticated GET evidence body | **Not verified** — 401 without owner session |
| Workspace shell `/nova/workspace` | 200; panel `#work-revenue-scheduled-evidence` + refresh control present |
| `work-revenue-evidence.js` | 200 served |

**Readback conclusion:** Scheduled accepts are proven by owner-correlated logs. In-agent durable **authenticated** readback of stored evidence is blocked by design (owner session required). Do not weaken auth to force a GET.

## Dashboard / connection flags (sender evidence — owner-reported)

| Flag | Value |
|------|-------|
| `dashboard_connected_flag` | `false` |
| `enterprise_api_base_configured` | `false` |
| `live_dashboard_session_verified` | `false` |

Authenticated owner dashboard visibility of accepted periods is therefore **not** claimed verified by this reconciliation.

## Recurring recheck logic (updated)

Prior 2-hour timers treated “agent cannot see Render logs / GET 401” as **zero accepts**. That was correct for *agent-observable* proof only and is now **superseded** for the two-period gate by owner-correlated logs.

Going forward:

1. Count owner-authorized correlated `WR_HQ_EVIDENCE_ACCEPTED` / HTTP 200 POST pairs when provided.
2. Keep treating agent 401/403 probes as auth gates, not delivery failures.
3. Do **not** declare 24/7 or enable external submission while dashboard connection flags remain false / free-tier / commerce blockers remain.
4. Stop the “wait for two accepts” timer loop — gate is met.

## Holds / constraints

- **#706** remains **draft**
- No duplicate deploy, spend, or credential rotation
- SAM.gov HTTP 404 remains a separate issue
- External submission stays disabled

Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/OWNER_CORRELATED_ACCEPTS_RECONCILE_20261217.json`
