# AMICOR Enterprise — Engineering Completion Report

**Owner:** Saye N. Monibah · AMICOR HEALTH ISF LLC  
**Date:** 2026-12-17 (America/Chicago)  
**Priority:** P0  

This report is evidence-based. Items not executed are marked incomplete — not claimed.

---

## 1. Root causes identified

| Symptom | Root cause |
|---------|------------|
| `enterprise_api_base_configured=false` while HMAC accepts succeed | Flag checked only `NOVA_ENTERPRISE_API_BASE`; live cron uses `NOVA_WORK_REVENUE_EVIDENCE_URL` |
| `dashboard_connected_flag` / `live_dashboard_session_verified` false | Owner-session attestation stubs — cron cannot prove dashboard session; forcing true would lie |
| Recurring “failed report” from 401/403 | Unauthorized probes treated as scheduled-sender failures |
| SAM.gov HTTP 404 | Wrong host `api.sam.gov`; official is `sam.gov/api/prod/opportunities/v2/search` |
| Creative #716 incomplete | Router test-only; authenticated HTTP verify missing |
| Ops / Receptionist / Comms / Casting “offline” on Enterprise | No HQ reporter paths (product surfaces ≠ Enterprise push) |
| Divergent Growth / WR / Creative envelopes | No shared `enterprise_agent_report_v1` contract |
| Financial misreads risk | TEST / unpaid / demo could be mistaken for LIVE revenue without classifiers |

---

## 2. Corrections implemented (this session + prior tip)

| Fix | Location |
|-----|----------|
| Destination via `resolve_evidence_url()`; truthful connection flags | `hosted_cycle_evidence.py` |
| Probe classify: 401/403/422 ≠ cron failure; timeout/503/duplicate soft-fail | `enterprise_probe_classify.py` |
| SAM.gov official prod host | `sam_gov.py`, `multi_source_discovery.py` |
| Unified contract + TEST/LIVE finance | `enterprise_agent_report_contract.py` |
| Seven-agent board + honest unwired rows + owner routes | `enterprise_agent_board.py`, `work_revenue/router.py` |
| Creative auth HTTP tests + live 401 probes | PR #718 |
| Commerce #706 TEST vs LIVE review (no deploy) | `COMMERCE_706_TEST_LIVE_REVIEW_20261217.md` |
| Agent connectivity matrix | `AGENT_CONNECTIVITY_MATRIX_20261217.md` |

**Preserved (not redeployed):** WR tip `d237e156` / cron `crn-dca5uqek1f9s738t13p0` / HQ `srv-dbuvlccipgvc73d316ug` · five owner-correlated accepts · Growth bidirectional · auth/HMAC · no spend/rotation.

---

## 3. Changed files and commit IDs

### PR #717 — `cursor/enterprise-agent-integration-repair-b793`
Base: `cursor/nova-work-revenue-commercial-f277` @ `d237e156`

| Commit | Summary |
|--------|---------|
| `54bbc8ce` | Truthful WR flags, probe classify, SAM URL |
| `c8b2fc6d` | Unified contract + soft-fail regressions + commerce review |
| *(tip after board)* | Agent board + owner routes + matrix evidence |

Key paths: `backend/app/core/nova/v3/enterprise_*.py`, `hosted_cycle_evidence.py`, `work_revenue/router.py`, `sam_gov.py`, tests, `evidence/enterprise/*`.

### PR #718 — `cursor/creative-ops-auth-verify-b793`
Base: `main`

| Commit | Summary |
|--------|---------|
| `0763099d` | Auth HTTP tests (401 anonymous / 200 owner) |
| `4d3d37f4` | Evidence doc |

Related draft: [PR #716](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/716) (router regression; CI green).

### Held / not merged to main
- [PR #706](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/706) commerce tip-only (keep draft)
- [PR #705](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/705) reliability acceptance docs
- [PR #711](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/711) Receptionist h799 restore (deploy gated on `RENDER_API_KEY` / Manual Deploy)

---

## 4. Pull request links

| PR | URL | Role |
|----|-----|------|
| #717 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/717 | WR + contract + board repair package |
| #718 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/718 | Creative authenticated verification |
| #716 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/716 | Creative router regression (draft) |
| #706 | https://github.com/mahnue04-jpg/TRANSPORTATION/pull/706 | Commerce soft-fail tip (draft, hold) |

---

## 5. Regression and security test results

**Executed locally (repair tip):**

```
pytest tests/test_nova_enterprise_probe_classify.py \
       tests/test_nova_enterprise_agent_report_contract.py \
       tests/test_nova_enterprise_agent_board.py \
       tests/test_nova_work_hosted_cycle_evidence.py \
       tests/test_nova_sam_gov_discovery.py -k 'api_url or official'
```

**Result:** focused suite **PASS** (board + contract + probe + hosted evidence + SAM URL; 23+ in board/contract/probe/hosted run; SAM URL 1 passed).

**Creative (#718):** `pytest tests/test_nova_creative_ops_report.py` → **5 passed**.

**Live security probes (no credentials):**
- Creative ops-report / enterprise-status → **401** Authentication required
- Probe classify treats 401/403 as auth gates, not sender failures

**Not claimed:** full security penetration suite; authenticated owner GET of HQ evidence session; 24h continuous soak.

---

## 6. Agent-by-agent connectivity evidence

| Agent | Independent Enterprise push | Evidence / state |
|-------|----------------------------|------------------|
| Growth | **Yes** (S2S + unattended cron) | Preserved; not redeployed |
| Work & Revenue | **Yes** (HMAC cron) | Five accepts 2026-12-17 ~12:02–08:02 Central (owner logs); flags repaired in #717 tip (needs Manual Deploy) |
| Creative Studio | **Partial** (disk + owner GET) | Live 401 + TestClient 200 (#718); prepare_only / commercial BLOCKED |
| Operations | **No** → honest board row | Board `disconnected` + optional owner heartbeat |
| Receptionist | **No** → honest board row | Surface restore #711 separate; HQ reporter still gap |
| Communications | **No** → honest board row | Product APIs only |
| Casting & Auditions | Nested under Creative | No duplicate HQ channel |

Full matrix: `evidence/enterprise/AGENT_CONNECTIVITY_MATRIX_20261217.md`.

Owner board route (post-deploy of #717 tip):  
`GET /api/nova/work/enterprise/agent-board` (owner auth).

---

## 7. Dashboard reporting verification

| Check | Status |
|-------|--------|
| HMAC scheduled accepts durable on HQ | **Verified** (owner five accepts) |
| Truthful WR connection_state vocabulary | **Coded** (`degraded` when accept OK, session unverified) |
| Both dashboards consistent from authoritative records | **Partial** — contract + board normalize Growth/WR/Creative; UI wiring on main dashboard still needs merge + deploy |
| Owner session / `live_dashboard_session_verified` | **Not verified in-agent** (requires authenticated owner GET) |
| 24h sustained reliability | **Not claimed** |

---

## 8. Deployment readiness and rollback

### Ready for owner approval (do not auto-deploy)

1. Merge #717 → Manual Deploy **only** WR cron package to tip (preserve `crn-dca5uqek1f9s738t13p0`).  
2. Merge #718 (and/or #716) → optional Health ISF Manual Deploy if Creative ops routes need tip refresh.  
3. Confirm next cron line: `evidence_destination_resolved=true`, `connection_state=degraded|unverified`.  
4. Owner authenticated HQ/dashboard GET for session proof.  
5. Do **not** merge #706 to main; tip-only after Growth pin deploy if commerce package desired.

### Rollback

- WR cron: redeploy previous tip `d237e156` (known good accepts).  
- HQ receiver: keep `4f3eb58…` / current verified receiver — no change required for #717 sender-side fixes.  
- Creative: revert #718/#716 merges (test-only risk low).

### Hosting limits

Render disk may be ephemeral without `/data` mount; board/ops stores prefer `/data/onboarding_docs`. No new paid plans recommended.

---

## 9. Remaining owner actions

1. Provide or use existing Manual Deploy for WR cron → #717 tip (no new service).  
2. Authenticated owner dashboard/HQ evidence GET (session attestation).  
3. Optional: Manual Deploy Receptionist h799 to pin `28a54baf` when `RENDER_API_KEY` or console deploy available (#711).  
4. Hold Stripe LIVE / outreach / credential rotation.  
5. Collect 24h accept log evidence before any 24/7 reliability claim.  
6. Approve production release of #717/#718 explicitly.

---

## 10. Completion percentage (evidence-based)

| Area | Done | Remaining | Notes |
|------|------|-----------|-------|
| WR flag / probe / SAM repair (code) | 95% | 5% | Needs Manual Deploy + one post-deploy accept line |
| Creative auth verify | 90% | 10% | Merge/release; scheduled S2S push still absent by design |
| Unified contract + board | 85% | 15% | Dashboard UI consumers on main not fully wired |
| Agent matrix (Growth+WR live; others honest) | 70% | 30% | Ops/Receptionist/Comms independent push not built |
| Commerce TEST/LIVE honesty | 80% | 20% | #706 hold; classifier in contract; no LIVE verification run |
| Regressions listed in §7 | 75% | 25% | Timeout/dup/422/401 covered; DB persistence soak not run |
| 24h operational evidence | 0% | 100% | Explicitly not claimed |
| **Overall Enterprise P0 objective** | **~68%** | **~32%** | Blocked on owner deploy/session + 24h window + remaining agent push |

**24/7 reliability claim: NO-GO** until Manual Deploy of #717, owner session proof, and 24h consecutive accepts without false-failure noise.
