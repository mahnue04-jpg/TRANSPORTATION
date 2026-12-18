# AMICOR Enterprise agent → HQ connectivity matrix

**Date:** 2026-12-17 (America/Chicago)  
**Audit worktree:** `/tmp/agent-matrix-audit`  
**Branch:** `cursor/enterprise-agent-matrix-contract-b793` (from `cursor/enterprise-agent-integration-repair-b793` @ `54bbc8ce`)  
**Canonical code tips consulted:** `origin/main` @ `585dbe13` (Growth/Creative enterprise modules), repair tip for WR HMAC bridge, HQ overlay `nova-central-intelligence-staging` packages (read-only).

**Scope:** Factual code-path audit of seven named agents. No new infra, no credential rotation, no duplicate agents, no Render redeploy.

---

## Executive summary

| # | Agent | HQ reporting path exists? | Auth | Independent scheduled/push (no ChatGPT)? | Connection-state vocab | Overall |
|---|--------|---------------------------|------|------------------------------------------|------------------------|---------|
| 1 | Growth Agent | **Yes** — S2S ops-report + unattended cron + pilot sync | Shared opaque token `X-Amicor-Nova-Growth-Service-Token` | **Yes** | Bool flags (`connected`/`bidirectional`); not full 5-state enum on Growth path | **Best — bidirectional when ops disk present** |
| 2 | Work & Revenue | **Yes** — HMAC POST to HQ evidence + cron log JSON | HMAC `X-Nova-Evidence-Signature` (64-hex key) | **Yes** (Render cron) | **Yes** — `connected\|degraded\|disconnected\|stale\|unverified` | **Strong push; dashboard session still owner-attested** |
| 3 | Creative Studio | **Partial** — disk ops snapshot + owner GET; HQ panel pull | Owner JWT for read routes | **No** — event-driven write only | Implicit (`operations_linked` / `central_sync`); no 5-state classifier | **Degraded / pull-oriented** |
| 4 | Operations Agent | **No** Enterprise/HQ reporter | N/A | **No** | N/A | **Disconnected / unverified** |
| 5 | Receptionist Agent | **No** Enterprise/HQ reporter (pilot surface only) | N/A | **No** | N/A | **Disconnected / unverified** |
| 6 | Communications Agent | **No** Enterprise/HQ reporter | N/A | **No** | N/A | **Disconnected / unverified** |
| 7 | Casting & Auditions | **No** Enterprise/HQ reporter (sandbox/staging reads only) | N/A | **No** | N/A | **Disconnected / unverified** |

**Shared unified contract before this audit:** **Missing.** Growth (S2S + disk), WR (HMAC + hosted evidence), and Creative (disk) each use different envelopes.  
**Added on this branch:** `backend/app/core/nova/enterprise_agent_report_contract.py` — schema + thin adapters (no new routes/infra).

---

## Shared modules / contracts located

| Module | Role | Location |
|--------|------|----------|
| Growth S2S auth | Shared-secret service token normalize/compare | `backend/app/core/nova/growth_enterprise_s2s.py` (**on `origin/main`**, not on repair tip) |
| Growth ops-report store | Disk JSON under `/data/.../nova_growth_ops_reports.json` | `backend/app/core/nova/growth_enterprise_ops_report.py` (**main**) |
| Creative ops-report store | Disk JSON under `/data/onboarding_docs/nova_creative_ops_status.json` | `backend/app/core/nova/creative_studio/creative_ops_report.py` (**main**) |
| WR HQ sender | Allowlisted HTTPS POST + outbox | `backend/app/core/nova/v3/hq_evidence_bridge.py` |
| WR hosted evidence | Cron log JSON + connection flags | `backend/app/core/nova/v3/hosted_cycle_evidence.py` |
| Probe / connection_state | `connected\|degraded\|disconnected\|stale\|unverified` | `backend/app/core/nova/v3/enterprise_probe_classify.py` |
| HQ WR receiver (overlay) | Validate HMAC + persist period evidence | `nova-central-intelligence-staging/packages/work_revenue_evidence/work_revenue_evidence_bridge.py` |
| Enterprise dashboard aggregate | Pulls Growth + Creative ops into panel | `backend/app/modules/health_isf/routes.py` → `_build_enterprise_dashboard_payload` (**main**) |
| Enterprise routes | `/api/enterprise/dashboard`, Growth report/cron/self-check | `backend/app/main.py` (**main**) |
| Financial strip | TEST/LIVE separation echoes | `backend/app/core/nova/enterprise_financial_intelligence.py` (**main**) |
| **Unified agent report contract** | Schema + adapters for all 7 | `backend/app/core/nova/v3/enterprise_agent_report_contract.py` (**repair tip**) |
| **Enterprise agent board** | Soft-isolated seven-agent read model + heartbeats | `backend/app/core/nova/v3/enterprise_agent_board.py` + `GET /api/nova/work/enterprise/agent-board` |

**Not found:** a single pre-existing `AgentReportContract` / shared field schema covering all seven agents.

---

## Required unified contract fields (gap rubric)

For each agent, fields are marked **Y** (present in reporting path), **P** (partial / adjacent), **N** (absent).

Fields: identity · org · deploy version · last heartbeat · last report · schedule status · assignments · customer/opportunity activity · errors/recovery · financial activity · owner approvals.

---

## 1. AMICOR Growth Agent

### Code paths
| Kind | Path |
|------|------|
| S2S auth | `growth_enterprise_s2s.py` — header `X-Amicor-Nova-Growth-Service-Token`; env `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` / `NOVA_ENTERPRISE_SERVICE_TOKEN` (+ file/secret-dir fallbacks) |
| Ops ingest (HQ) | `POST /api/enterprise/nova-growth/report` → `store_ops_report` |
| Unattended cron (HQ host) | `GET\|POST /api/enterprise/nova-growth/schedules/cron` → `unattended_ops_snapshot` + disk store (**no ChatGPT**) |
| Pilot machine sync | `apps/nova-growth-customer-pilot/app/api/schedules/enterprise-sync/route.js` — cron secret; optional `?push=1` |
| Dashboard read | `GET /api/enterprise/dashboard` (JWT or Growth S2S) embeds `nova_growth` |
| Self-check / metadata | `/api/enterprise/nova-growth/self-check`, `/auth-metadata` |
| Disk store | `/data/nova_growth_ops_reports.json` or `/data/onboarding_docs/nova_growth_ops_reports.json` |

### Auth / HMAC
Opaque shared service token with `hmac.compare_digest` after aggressive normalize (quotes/BOM/CRLF). **Not** HMAC body signature. Org scoped to existing Health ISF `AMICOR-DEFAULT` / `AMICOR-ISF` (never creates tenants).

### Independent of ChatGPT?
**Yes.** Health ISF unattended cron + pilot `enterprise-sync` (with cron secret) push/read without browser/ChatGPT. ChatGPT remains optional for operator verification only.

### Field gaps vs unified contract
| Field | Status |
|-------|--------|
| agent identity | **P** — implied `nova_growth` / `source: nova_growth_pilot_s2s`; no stable `agent_id` enum in payload |
| org | **Y** — `organization_id` on stored record |
| deploy version | **P** — `deploy_sha_short` / `deploy_sha` when pilot sends them |
| last heartbeat | **P** — `received_at` used as freshness |
| last report | **Y** — `received_at` |
| schedule status | **P** — autonomous_runs / unattended flags; not a formal schedule ledger |
| assignments | **N** |
| customer/opportunity activity | **Y** — prospects, followups, runs |
| errors/recovery | **N** — auth mismatch diagnostics exist separately |
| financial activity | **Y** — stripe_live / customer_charged echoes (default false) |
| owner approvals | **Y** — outreach + Stripe LIVE gates echoed |

### Connection state
Dashboard uses boolean `connected` / `operations_linked` / `bidirectional`. Does **not** emit the WR 5-state enum. Adapter maps successful ops presence → `degraded` until owner session attested.

### Minimal fix (reuse Growth/WR patterns)
1. Stamp `agent_id: "growth"` + `contract_id` via `enterprise_agent_report_contract.adapt_growth_ops_disk` at store/read edges.  
2. Optionally call `classify_from_flags` so HQ UI shares WR vocabulary.  
3. Do **not** rotate tokens or add services.

---

## 2. AMICOR Work & Revenue

### Code paths
| Kind | Path |
|------|------|
| Cron entry | `backend/scripts/nova_work_autopilot_staging.py` → cycle → `build_hosted_acceptance_evidence` → `publish_hq_evidence` |
| Sender | `v3/hq_evidence_bridge.py` — allowlist hosts `nova-central-intelligence(-staging).onrender.com`; path `/api/nova/work/enterprise/work-revenue-evidence` |
| Outbox | `/data/onboarding_docs/nova_work_hq_evidence_outbox` (or `NOVA_WORK_INPUT_DIR` sibling) |
| Connection flags | `hosted_cycle_evidence.build_enterprise_connection_status` + `enterprise_probe_classify.summarize_connection_states` |
| Local scheduler evidence | `work_revenue/scheduler_evidence.py`, `central_scheduler_evidence.py` (owner UI; not HQ push) |
| HQ receiver | staging overlay `work_revenue_evidence_bridge.mount_work_revenue_evidence` |

### Auth / HMAC
Env: `NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED=true`, `NOVA_WORK_REVENUE_EVIDENCE_KEY` (64 hex), `NOVA_WORK_REVENUE_EVIDENCE_URL` and/or `NOVA_ENTERPRISE_API_BASE`.  
Header: `X-Nova-Evidence-Signature` = HMAC-SHA256 hex of raw body. GET readback requires owner JWT + central owner gate.

### Independent of ChatGPT?
**Yes.** Render cron publishes signed evidence and prints `WR_HOSTED_ACCEPTANCE_EVIDENCE_V1` to logs. ChatGPT/log scrape is verification, not the transport.

### Field gaps vs unified contract
| Field | Status |
|-------|--------|
| agent identity | **P** — evidence_type / action `work_revenue_scheduled_evidence_v1`; no shared `agent_id` |
| org | **P** — HQ side uses `NOVA_CENTRAL_OWNER_ORG`; sender payload is count-only (no org field) |
| deploy version | **Y** — `deployed_git_commit` in hosted evidence |
| last heartbeat | **Y** — `emitted_at` / scheduler ledger |
| last report | **Y** — period + observed_at |
| schedule status | **Y** — period, cycle_status, live_search_status |
| assignments | **N** on push (HQ assignment panel is separate owner-ops summary) |
| customer/opportunity activity | **Y** — discovery/qualification counts |
| errors/recovery | **Y** — provider failures, SAM failure_class; outbox retry |
| financial activity | **Y** — external_submission forced false in signed payload |
| owner approvals | **P** — gates in eligibility; not a dedicated approvals array on HMAC body |

### Connection state
**Full classifier present:** `connected` (owner session + dashboard), `degraded` (HMAC accept without session), `disconnected`, `unverified`, (`stale` reserved in vocabulary; freshness also on HQ `latest()`).

### Minimal fix
1. Wrap hosted evidence through `adapt_work_revenue_hosted` for HQ panel normalization.  
2. Optionally add `agent_id`/`org` as **non-breaking** metadata beside (not inside) the locked HMAC field set — or map at receiver only — to avoid invalidating signature contract.  
3. Owner Manual Deploy of existing cron tip still required for sender fixes (`ENTERPRISE_AGENT_INTEGRATION_REPAIR_20261217.md`).

---

## 3. AMICOR Creative Studio

### Code paths
| Kind | Path |
|------|------|
| Disk store | `creative_studio/creative_ops_report.py` |
| Write triggers | `creative_studio/service.py` — on conversion record + walking commercial job completion |
| Owner GET | `GET /api/nova/creative/ops-report`, `GET /api/nova/creative/enterprise-status` |
| HQ pull | `_build_enterprise_dashboard_payload` → `nova_creative` + `get_creative_ops_report` |
| Central track (HQ overlay) | `central_creative_track` assignment tracking (prepare-only; not a full ops push) |

### Auth / HMAC
Owner JWT (`_require_owner`) for read routes. **No** S2S token and **no** HMAC push to HQ. Disk write is local to Health ISF / Creative process.

### Independent of ChatGPT?
**Partial.** Disk updates happen on real studio events without ChatGPT, and Enterprise dashboard can **pull** them. There is **no** independent scheduled push to HQ. Freshness depends on owner/agent activity (or authenticated verification such as #716).

### Field gaps vs unified contract
| Field | Status |
|-------|--------|
| agent identity | **P** — `product_id: creative_studio` |
| org | **Y** |
| deploy version | **N** (usually) |
| last heartbeat / last report | **P** — `received_at` only when an event wrote the store |
| schedule status | **N** — explicitly event-driven |
| assignments | **P** — central creative assignment track is separate overlay |
| customer/opportunity activity | **P** — conversion summary / last_job |
| errors/recovery | **N** |
| financial activity | **Y** — commercial_sale BLOCKED, stripe_live false by design |
| owner approvals | **Y** — owner_approval_required, paid motion gates |

### Connection state
Boolean `operations_linked` / `central_sync` / catalog `connected`. No 5-state enum. Adapter: disk present → `degraded`; else `disconnected`.

### Minimal fix
1. Reuse Growth pattern: thin S2S **or** scheduled local tick that refreshes disk + optional POST to a Creative ops ingest sibling of `/api/enterprise/nova-growth/report` (same token family / new header only if owner requests — prefer Growth token reuse to avoid credential rotation).  
2. Until then, normalize via `adapt_creative_ops_disk` on dashboard read.  
3. Keep commercial_sale BLOCKED; no LIVE Stripe.

---

## 4. AMICOR Operations Agent

### Code paths
- Product/marketing: `website/nova-operations/`, `website/technologies/autonomous-operations-agent/`
- Runtime orchestration in monorepo: `operations_orchestration_service.py` (Health ISF operations **task/governance** domain — not an Enterprise HQ reporter)
- Cross-agent handoffs exist inside Work & Revenue (`agent_handoffs.py`) as **internal** prepare flows, not HQ connectivity

### Auth / Independent / States
No Enterprise ops-report, S2S, HMAC, or cron → HQ. **Independent push: No.** Connection: **disconnected**.

### Field gaps
All unified fields **N** for HQ reporting (local ops domain data does not publish to Enterprise agent matrix).

### Minimal fix
Add disk ops-report + optional unattended cron mirroring Growth (`store_*_ops_report` under `/data/onboarding_docs`, dashboard key `nova_operations`). Reuse `enterprise_agent_report_contract.adapt_unwired_agent` → replace with Growth-like adapter once store exists. No new Render service required if hosted on existing Health ISF process.

---

## 5. AMICOR Receptionist Agent

### Code paths
- Pilot modules under `backend/app/core/nova/growth_agent/receptionist_*.py` (on receptionist branches / historical main trees)
- Restore contract: `backend/app/receptionist_restore_contract.py` (surface restore — **not** HQ reporting)
- Docs/staging YAML under `docs/nova/growth-agent/`

### Auth / Independent / States
No Enterprise/HQ ops-report or S2S push found. **Independent push: No.** Connection: **disconnected**.

### Field gaps
All HQ unified fields **N**.

### Minimal fix
Same Growth disk+cron pattern with `agent_id: receptionist`; gate behind existing receptionist feature flags; do not duplicate pilot services.

---

## 6. AMICOR Communications Agent

### Code paths
- `backend/app/core/nova/communications/{router,service,schemas}.py` — authenticated email/calendar wrapper (`/api/nova/communications/...`)
- No `ops_report`, S2S, HMAC, or enterprise mount references

### Auth / Independent / States
Nova access JWT only for product APIs. **Independent HQ push: No.** Connection: **disconnected**.

### Field gaps
All HQ unified fields **N**.

### Minimal fix
Optional lightweight disk heartbeat (message/draft counts only, no bodies) + dashboard panel key — reuse Creative disk helper shape.

---

## 7. AMICOR Casting & Auditions

### Code paths
- Nested under Creative Studio: `casting_router_draft.py`, `casting_router_sandbox.py`, DB/media modules
- Default-off staging reads; sandbox writes flag-gated
- **No** Enterprise ops-report / HQ push

### Auth / Independent / States
Nova auth + casting membership for product APIs. **Independent HQ push: No.** Connection: **disconnected**.

### Field gaps
All HQ unified fields **N** (readiness flags exist for casting itself, not HQ matrix).

### Minimal fix
Prefer reporting **through Creative Studio** ops snapshot (`casting_readiness` subsection) rather than a eighth reporter — avoids duplicate agents/infra.

---

## Connection-state classification (canonical)

Defined in `enterprise_probe_classify.summarize_connection_states`:

| State | Meaning (as coded) |
|-------|--------------------|
| `connected` | Destination resolved **and** owner live dashboard session verified **and** dashboard_connected |
| `degraded` | Destination OK + signed/publish OK, but owner session not verified |
| `disconnected` | Destination missing, or publish explicitly failed |
| `unverified` | Destination OK but publish success unknown |
| `stale` | In vocabulary / HQ `latest()` freshness; not always set by `summarize_connection_states` today |

Growth/Creative should converge on this enum via the new contract adapters rather than inventing parallel booleans long-term.

---

## Recommended minimal code fixes (ordered, no new infra)

1. **Adopt** `enterprise_agent_report_contract.py` on Enterprise dashboard read paths (Growth + Creative + WR evidence normalize) — documentation-compatible, no secrets, no new services.  
2. **Creative:** add scheduled **local** refresh of disk ops (or Growth-style unattended cron on Health ISF) so HQ pull is not event-starved; optional S2S POST later.  
3. **WR:** keep HMAC field lock; map unified fields at adapter/receiver edges; Manual Deploy existing cron for repair tip.  
4. **Operations / Receptionist / Communications:** one shared disk reporter helper cloned from Growth ops-report (per-agent filename), wired into `_build_enterprise_dashboard_payload`.  
5. **Casting:** nest under Creative report; do not create a separate HQ agent channel.  
6. **Do not:** rotate credentials, recreate Render services, enable Stripe LIVE, or enable automatic outreach.

---

## Branch / tip caveats (audit honesty)

- Repair tip `54bbc8ce` **does not contain** `growth_enterprise_*.py` or `creative_ops_report.py` (those live on `origin/main` / Creative report branches). WR HMAC + probe classify **do** live on the repair tip.  
- This matrix branch adds only the unified contract module + this evidence doc + unit tests; it does **not** merge main’s Growth/Creative trees (avoids colliding with other agents’ checkouts).  
- Live runtime verification (accept counts, #716 Creative auth HTTP) is out of scope for this documentation pass.

---

## Artifacts on this branch

| Path | Purpose |
|------|---------|
| `evidence/enterprise/AGENT_CONNECTIVITY_MATRIX_20261217.md` | This matrix |
| `backend/app/core/nova/enterprise_agent_report_contract.py` | Shared schema + adapters |
| `backend/tests/test_nova_enterprise_agent_report_contract.py` | Adapter regressions |
