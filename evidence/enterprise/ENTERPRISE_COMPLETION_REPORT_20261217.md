# AMICOR Enterprise — Engineering Completion Report

**Owner:** Saye N. Monibah · AMICOR HEALTH ISF LLC  
**Date:** 2026-12-17 (America/Chicago)  
**Priority:** P0  
**Owner directive:** [PR #705 comment](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/705#issuecomment-7810540804)

Evidence-based. Items not executed are incomplete — not claimed.

---

## 1. Root causes identified

| Symptom | Root cause |
|---------|------------|
| `enterprise_api_base_configured=false` while HMAC accepts succeed | Flag checked only `NOVA_ENTERPRISE_API_BASE`; live cron uses `NOVA_WORK_REVENUE_EVIDENCE_URL` |
| `dashboard_connected_flag` / `live_dashboard_session_verified` false | Owner-session attestation — cron cannot prove session; forcing true would lie |
| Recurring “failed report” from 401/403 | Unauthorized probes treated as scheduled-sender failures |
| SAM.gov HTTP 404 | Wrong host `api.sam.gov`; official is `sam.gov/api/prod/opportunities/v2/search` |
| Creative #716 incomplete | Router test-only; authenticated HTTP verify missing |
| Ops / Receptionist / Comms / Casting offline on Enterprise | No HQ reporter; dashboard lacked unified board |
| Divergent Growth / WR / Creative envelopes | No shared `enterprise_agent_report_v1` |
| Financial misreads | TEST / unpaid / demo could be mistaken for LIVE revenue |
| Stale UI / restart gaps | No durable prepare-only heartbeats or stale classifier for unwired agents |

---

## 2. Corrections implemented

| Fix | Location |
|-----|----------|
| Destination via `resolve_evidence_url()`; truthful connection flags | `hosted_cycle_evidence.py` |
| Probe classify: 401/403/422/timeout/503/duplicate/upstream 404 ≠ board failure | `enterprise_probe_classify.py` |
| SAM.gov official prod host | `sam_gov.py`, `multi_source_discovery.py` |
| Unified contract + TEST/LIVE finance | `enterprise_agent_report_contract.py` |
| Seven-agent board + prepare-only heartbeats + stale (>6h) | `enterprise_agent_board.py` |
| Owner board routes | `work_revenue/router.py` |
| **Both dashboard interfaces** embed `agent_board` (soft-isolated) | `health_isf/routes.py` → `/api/health-isf/enterprise/dashboard` and `/api/enterprise/dashboard` |
| Creative auth HTTP verify | PR #718 |
| Commerce #706 TEST vs LIVE review (no deploy) | `COMMERCE_706_TEST_LIVE_REVIEW_20261217.md` |

**Preserved:** WR `d237e156` / cron `crn-dca5uqek1f9s738t13p0` / HQ `srv-dbuvlccipgvc73d316ug` · five accepts · Growth bidirectional · auth/HMAC · no spend/rotation/redeploy.

---

## 3. Changed files and commit IDs

### PR #717 — `cursor/enterprise-agent-integration-repair-b793`
Base: `cursor/nova-work-revenue-commercial-f277` @ `d237e156`

| Commit | Summary |
|--------|---------|
| `54bbc8ce` | Truthful WR flags, probe classify, SAM URL |
| `c8b2fc6d` | Unified contract + soft-fail regressions |
| `b8a49aa9` | Seven-agent board + matrix + completion report |
| *(this tip)* | Dashboard wiring + prepare-only heartbeats + stale/persistence/upstream tests |

### PR #718 — `cursor/creative-ops-auth-verify-b793` (base `main`)
| `4d3d37f4` | Creative authenticated ops-report / enterprise-status + evidence |

Related: [#716](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/716) draft · [#706](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/706) commerce tip hold · [#705](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/705) acceptance docs

---

## 4. Pull request links

| PR | URL |
|----|-----|
| #717 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/717 |
| #718 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/718 |
| #716 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/716 |
| #706 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/706 (draft hold) |

---

## 5. Regression and security tests

**Local (repair tip):**  
`pytest` probe + contract + board + hosted evidence → **27 passed** (includes stale, persistence reload, prepare-only refresh, upstream provider 404 isolation).

**Creative (#718):** 5 passed; live unauth **401** on both Creative routes.

**Not claimed:** authenticated owner HQ session GET; 24h soak; full pen-test; production Manual Deploy.

---

## 6. Agent-by-agent connectivity

| Agent | Independent HQ push | Board / dashboard |
|-------|---------------------|-------------------|
| Growth | Yes (preserved) | Contract normalize when ops disk visible |
| Work & Revenue | Yes (HMAC cron) | Flags → `degraded` without session |
| Creative | Partial (disk + owner GET) | Auth verified (#718) |
| Operations | Prepare-only local heartbeat | `unverified`/`stale` on board + both dashboards |
| Receptionist | Prepare-only local heartbeat | Same (surface restore separate #711) |
| Communications | Prepare-only counts heartbeat | No message bodies |
| Casting | Nested under Creative | No duplicate channel |

---

## 7. Dashboard reporting verification

| Check | Status |
|-------|--------|
| Both `/api/enterprise/dashboard` and `/api/health-isf/enterprise/dashboard` | Share `_build_enterprise_dashboard_payload` → now include `agent_board` |
| HMAC accepts durable | Verified (owner five accepts) |
| Flags not forced true | Coded |
| Owner session proof | **Not verified in-agent** |
| 24h sustained | **Not claimed** |

---

## 8. Deployment readiness and rollback

### Prepare for owner approval (agent will not deploy)

1. Merge #717 → **one** Manual Deploy of existing WR cron to this tip (preserve `crn-dca5uqek1f9s738t13p0`).  
2. Merge #718/#716 when ready — optional Health ISF Manual Deploy only if needed.  
3. Owner authenticated dashboard/HQ GET for session attestation.  
4. Collect 24h accepts post-deploy before any 24/7 claim.  
5. Keep #706 draft / tip-only.

### Rollback
- WR cron → redeploy `d237e156`  
- HQ receiver → keep `4f3eb58a` (unchanged)  
- Creative → revert #718/#716 (test-heavy)

### Hosting limits
Render disk may be ephemeral without `/data`; board/ops stores prefer `/data/onboarding_docs`. No new paid plans.

---

## 9. Remaining owner blockers

1. Manual Deploy WR cron to #717 tip  
2. Authenticated owner session GET  
3. 24h consecutive accepts after deploy  
4. Explicit production release approval  
5. Optional Receptionist h799 Manual Deploy (#711) when key/console available  

---

## 10. Completion percentage

| Area | Done | Remaining |
|------|------|-----------|
| WR flags / probe / SAM (code) | 95% | Manual Deploy |
| Creative auth verify | 90% | Merge/release |
| Unified contract + both dashboards | 90% | Live owner session proof |
| Agent matrix (honest + heartbeats) | 80% | Full independent S2S push for Ops/Recv/Comms |
| Commerce TEST/LIVE | 80% | #706 hold |
| Listed regressions | 85% | Hosted soak |
| 24h operational evidence | 0% | Owner window |
| **Overall P0 objective** | **~74%** | **~26%** |

**24/7 reliability claim: NO-GO** until Manual Deploy + session proof + 24h accepts.
